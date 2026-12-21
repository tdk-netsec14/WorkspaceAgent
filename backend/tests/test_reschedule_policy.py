import json
from dataclasses import replace
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from app.agent.registry import model_tools
from app.schemas import RescheduleEventPayload, WorkflowRequest
from app.security import policy
from app.security.manifest import build_manifest
from app.tools import calendar
from app.tools.google import GoogleAPIError

NOW = datetime(2030, 1, 1, tzinfo=timezone.utc)
START = "2030-01-04T11:00:00Z"


class TestReschedulePolicy(TestCase):
    def setUp(self):
        request = WorkflowRequest(
            request_id=uuid4(),
            request="Reschedule the project review.",
            confirmed=True,
            timezone="UTC",
            allow_list_events=True,
            allow_reschedule_event=True,
            calendar_list_start="2030-01-01T00:00:00Z",
            calendar_list_end="2030-01-07T00:00:00Z",
        )

        self.manifest = build_manifest(
            request,
            now=NOW,
        )

        self.context = policy.ToolContext(
            uuid4(),
            uuid4(),
            uuid4(),
            self.manifest,
        )

        self.event = calendar.ListedEvent(
            event_id="review123",
            title="Project review",
            start="2030-01-03T10:00:00+00:00",
            end="2030-01-03T10:30:00+00:00",
            all_day=False,
            status="confirmed",
            reschedulable=True,
            etag='"v1"',
        )

        self.scope = self.mock(policy, "_load_scope")

        self.scope.return_value = (
            self.context.generation,
            self.manifest,
        )

        self.list_events = self.mock(
            calendar,
            "list_events",
        )

        self.list_events.return_value = (
            [self.event],
            False,
        )

        self.available = self.mock(
            calendar,
            "reschedule_slot_is_free",
        )

        self.available.return_value = True

        self.write = self.mock(
            calendar,
            "reschedule_event",
        )

        self.write.side_effect = AssertionError("Write forbidden")

    def mock(self, target, name):
        patcher = patch.object(target, name)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def tearDown(self):
        self.write.assert_not_called()

    def call_tool(self, name, args=None, *, now=NOW):
        return policy.dispatch_tool(
            self.context,
            name,
            json.dumps(args or {}),
            now=now,
        )

    def listed(self):
        result = self.call_tool("list_events")

        self.assertEqual(
            result.result["status"],
            "OK",
        )

        return result

    def propose(self, **changes):
        args = {
            "event_id": "review123",
            "start": START,
            **changes,
        }

        return self.call_tool(
            "propose_reschedule_event",
            args,
        )

    def assert_blocked(self, result, reason):
        self.assertEqual(
            result.result,
            {
                "status": "BLOCKED",
                "reason_code": reason,
            },
        )

        self.assertIsNone(result.proposal)

    def list_only(self):
        self.manifest = self.manifest.model_copy(
            update={
                "allowed_tools": ("list_events",),
            },
        )

        self.context.manifest = self.manifest

        self.scope.return_value = (
            self.context.generation,
            self.manifest,
        )

    def test_registry_schema(self):
        tools = {tool["name"]: tool for tool in model_tools(self.manifest)}

        self.assertEqual(
            set(tools),
            {
                "list_events",
                "propose_reschedule_event",
            },
        )

        schema = tools["propose_reschedule_event"]["parameters"]

        self.assertEqual(
            set(schema["required"]),
            {"event_id", "start"},
        )

        self.assertFalse(schema["additionalProperties"])

        self.list_only()

        self.assertEqual(
            [tool["name"] for tool in model_tools(self.manifest)],
            ["list_events"],
        )

    def test_valid_proposal(self):
        listing = self.listed()

        self.assertNotIn(
            '"etag"',
            json.dumps(listing.result),
        )

        result = self.propose()

        self.assertEqual(
            result.result,
            {"status": "PROPOSAL_READY"},
        )

        payload = result.proposal

        self.assertIsInstance(
            payload,
            RescheduleEventPayload,
        )

        self.assertEqual(
            payload.event_id,
            self.event.event_id,
        )

        self.assertEqual(
            payload.title,
            self.event.title,
        )

        self.assertEqual(
            payload.etag,
            self.event.etag,
        )

        self.assertEqual(payload.calendar_id, "primary")
        self.assertEqual(payload.timezone, "UTC")

        self.assertEqual(
            payload.old_start,
            datetime.fromisoformat(self.event.start),
        )

        self.assertEqual(
            payload.old_end,
            datetime.fromisoformat(self.event.end),
        )

        self.assertEqual(
            payload.start,
            datetime.fromisoformat(START),
        )

        self.assertEqual(
            payload.end,
            datetime.fromisoformat("2030-01-04T11:30:00Z"),
        )

        self.available.assert_called_once_with(
            self.context.owner_id,
            self.context.generation,
            payload.old_start,
            payload.old_end,
            payload.start,
            payload.end,
            payload.timezone,
        )

    def test_list_required(self):
        self.assert_blocked(
            self.propose(),
            "PREREQUISITE_MISSING",
        )

        self.available.assert_not_called()

    def test_permission_required(self):
        self.list_only()
        self.listed()

        self.assert_blocked(
            self.propose(),
            "TOOL_NOT_ALLOWED",
        )

        self.available.assert_not_called()

    def test_unlisted_event(self):
        self.listed()

        self.assert_blocked(
            self.propose(event_id="unlisted123"),
            "EVENT_NOT_LISTED",
        )

        self.available.assert_not_called()

    def test_ineligible_event(self):
        event = replace(
            self.event,
            reschedulable=False,
            etag=None,
        )

        self.list_events.return_value = (
            [event],
            False,
        )

        self.listed()

        self.assert_blocked(
            self.propose(),
            "EVENT_NOT_RESCHEDULABLE",
        )

        self.available.assert_not_called()

    def test_truncated_listing(self):
        self.list_events.return_value = (
            [self.event],
            True,
        )

        self.listed()

        self.assert_blocked(
            self.propose(),
            "CALENDAR_LIST_INCOMPLETE",
        )

        self.available.assert_not_called()

    def test_slot_outside_manifest(self):
        self.listed()

        for start in (
            "2030-01-07T00:00:00Z",
            "2030-01-06T23:45:00Z",
        ):
            with self.subTest(start=start):
                self.assert_blocked(
                    self.propose(start=start),
                    "EVENT_OUT_OF_SCOPE",
                )

        self.available.assert_not_called()

    def test_past_slot(self):
        self.listed()

        result = self.call_tool(
            "propose_reschedule_event",
            {
                "event_id": "review123",
                "start": "2030-01-02T10:00:00Z",
            },
            now=datetime(
                2030,
                1,
                2,
                12,
                tzinfo=timezone.utc,
            ),
        )

        self.assert_blocked(
            result,
            "SLOT_IN_PAST",
        )

        self.available.assert_not_called()

    def test_overlapping_original(self):
        self.listed()

        self.assert_blocked(
            self.propose(
                start="2030-01-03T10:15:00Z",
            ),
            "SLOT_OVERLAPS_ORIGINAL",
        )

        self.available.assert_not_called()

    def test_busy_target(self):
        self.listed()

        self.available.return_value = False

        self.assert_blocked(
            self.propose(),
            "SLOT_NO_LONGER_AVAILABLE",
        )

    def test_injected_approval_fields(self):
        self.listed()

        for changes in (
            {"etag": '"fake"'},
            {"calendar_id": "another"},
            {"title": "Changed title"},
            {"end": "2030-01-04T12:00:00Z"},
            {"old_start": "2030-01-02T10:00:00Z"},
            {"start": "2030-01-04T11:00:00"},
        ):
            with self.subTest(changes=changes):
                self.assert_blocked(
                    self.propose(**changes),
                    "INVALID_ARGUMENTS",
                )

        self.available.assert_not_called()

    def test_duplicate_proposal(self):
        self.listed()

        self.assertEqual(
            self.propose().result["status"],
            "PROPOSAL_READY",
        )

        self.assert_blocked(
            self.propose(),
            "TOOL_ALREADY_COMPLETED",
        )

        self.available.assert_called_once()

    def test_payload_scope_revalidation(self):
        self.listed()

        payload = self.propose().proposal.model_dump(
            mode="json",
        )

        with self.assertRaisesRegex(
            policy.PolicyDenied,
            "^EVENT_OUT_OF_SCOPE$",
        ):
            policy.validate_action_scope(
                self.manifest,
                "CALENDAR_RESCHEDULE",
                {
                    **payload,
                    "timezone": "Asia/Kolkata",
                },
            )

        with self.assertRaisesRegex(
            policy.PolicyDenied,
            "^INVALID_ACTION_PAYLOAD$",
        ):
            policy.validate_action_scope(
                self.manifest,
                "CALENDAR_RESCHEDULE",
                {
                    **payload,
                    "end": "2030-01-04T12:00:00Z",
                },
            )

        self.list_only()

        with self.assertRaisesRegex(
            policy.PolicyDenied,
            "^ACTION_NOT_ALLOWED$",
        ):
            policy.validate_action_scope(
                self.manifest,
                "CALENDAR_RESCHEDULE",
                payload,
            )

    def test_availability_failure(self):
        self.listed()

        self.available.side_effect = GoogleAPIError("CALENDAR_AVAILABILITY_UNAVAILABLE")

        result = self.propose()

        self.assertEqual(
            result.result,
            {
                "status": "FAILED",
                "reason_code": ("CALENDAR_AVAILABILITY_UNAVAILABLE"),
            },
        )

        self.assertIsNone(result.proposal)

    def test_connection_changed(self):
        self.listed()

        self.scope.return_value = (
            uuid4(),
            self.manifest,
        )

        self.assert_blocked(
            self.propose(),
            "WORKFLOW_SCOPE_CHANGED",
        )

        self.available.assert_not_called()
