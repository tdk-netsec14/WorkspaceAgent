from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import MagicMock, patch
from uuid import uuid4

import httpx

from app.tools import calendar
from app.tools.google import GoogleAPIError


class TestCalendarReschedule(TestCase):
    def setUp(self):
        self.owner, self.generation = uuid4(), uuid4()

        old = (datetime.now(timezone.utc) + timedelta(days=2)).replace(
            hour=10,
            minute=0,
            second=0,
            microsecond=0,
        )

        self.params = {
            "event_id": "review123",
            "etag": '"v1"',
            "title": "Project review",
            "old_start": old,
            "old_end": old + timedelta(minutes=30),
            "start": old + timedelta(days=1),
            "end": old + timedelta(days=1, minutes=30),
            "timezone_name": "UTC",
            "before_write": MagicMock(),
        }

        self.event = {
            "id": "review123",
            "etag": '"v1"',
            "status": "confirmed",
            "summary": "Project review",
            "start": {
                "dateTime": old.isoformat(),
            },
            "end": {
                "dateTime": self.params["old_end"].isoformat(),
            },
            "eventType": "default",
            "organizer": {"self": True},
        }

        self.updated = {
            **self.event,
            "etag": '"v2"',
            "start": {
                "dateTime": self.params["start"].isoformat(),
            },
            "end": {
                "dateTime": self.params["end"].isoformat(),
            },
        }

        self.freebusy = {
            "timeMin": self.params["start"].isoformat(),
            "timeMax": self.params["end"].isoformat(),
            "calendars": {
                "primary": {"busy": []},
            },
        }

        self.token = self.mock(
            calendar,
            "get_google_access_token",
        )

        self.token.return_value = "synthetic-token"

        self.get = self.mock(calendar.httpx, "get")
        self.get.return_value = httpx.Response(
            200,
            json=self.event,
        )

        self.free = self.mock(
            calendar,
            "post_google_json",
        )

        self.free.return_value = self.freebusy

        self.write = self.mock(calendar.httpx, "patch")
        self.write.return_value = httpx.Response(
            200,
            json=self.updated,
        )

    def mock(self, target, name):
        patcher = patch.object(target, name)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def run_action(self):
        return calendar.reschedule_event(
            self.owner,
            self.generation,
            **self.params,
        )

    def assert_no_write(self, code):
        with self.assertRaisesRegex(
            GoogleAPIError,
            "^" + code + "$",
        ):
            self.run_action()

        self.write.assert_not_called()

    def test_reschedule_existing_event(self):
        def write_after_claim(*args, **kwargs):
            self.params["before_write"].assert_called_once_with()

            return httpx.Response(
                200,
                json=self.updated,
            )

        self.write.side_effect = write_after_claim

        self.assertEqual(
            self.run_action(),
            "review123",
        )

        self.write.assert_called_once()

        args, kwargs = self.write.call_args

        self.assertTrue(args[0].endswith("/primary/events/review123"))

        self.assertEqual(
            kwargs["headers"]["If-Match"],
            '"v1"',
        )

        self.assertEqual(
            kwargs["params"]["sendUpdates"],
            "none",
        )

        self.assertFalse(kwargs["follow_redirects"])

        self.assertEqual(
            set(kwargs["json"]),
            {"start", "end"},
        )

        self.assertEqual(
            kwargs["json"]["start"]["dateTime"],
            self.params["start"].isoformat(),
        )

        self.assertEqual(
            kwargs["json"]["end"]["dateTime"],
            self.params["end"].isoformat(),
        )

        self.free.assert_called_once()

    def test_changed_etag(self):
        self.get.return_value = httpx.Response(
            200,
            json={
                **self.event,
                "etag": '"changed"',
            },
        )

        self.assert_no_write("CALENDAR_EVENT_STALE")

    def test_changed_event_permissions(self):
        for changes in (
            {
                "attendees": [{"email": "guest@example.com"}],
            },
            {"attendeesOmitted": True},
            {"recurringEventId": "series123"},
            {"organizer": {"self": False}},
            {"locked": True},
        ):
            with self.subTest(changes=changes):
                self.get.return_value = httpx.Response(
                    200,
                    json={
                        **self.event,
                        **changes,
                    },
                )

                self.assert_no_write("CALENDAR_EVENT_STALE")

    def test_changed_original_time(self):
        self.get.return_value = httpx.Response(
            200,
            json=self.updated,
        )

        self.assert_no_write("CALENDAR_EVENT_STALE")

    def test_deleted_event(self):
        self.get.return_value = httpx.Response(404)

        self.assert_no_write("CALENDAR_EVENT_STALE")

    def test_busy_target(self):
        self.freebusy["calendars"]["primary"]["busy"] = [
            {
                "start": self.params["start"].isoformat(),
                "end": self.params["end"].isoformat(),
            }
        ]

        self.assert_no_write("SLOT_NO_LONGER_AVAILABLE")

        self.params["before_write"].assert_not_called()

    def test_original_slot_overlap(self):
        self.params["start"] = self.params["old_start"] + timedelta(minutes=15)

        self.params["end"] = self.params["start"] + timedelta(minutes=30)

        self.assert_no_write("SLOT_OVERLAPS_ORIGINAL")

        self.get.assert_not_called()

    def test_duration_change(self):
        self.params["end"] += timedelta(minutes=15)

        self.assert_no_write("INVALID_EVENT_DURATION")

    def test_invalid_target(self):
        self.params["event_id"] = "../other"

        self.assert_no_write("INVALID_RESCHEDULE_TARGET")

        self.token.assert_not_called()

    def test_claim_invalidated_before_write(self):
        self.params["before_write"].side_effect = RuntimeError("stale claim")

        with self.assertRaisesRegex(
            RuntimeError,
            "stale claim",
        ):
            self.run_action()

        self.write.assert_not_called()

    def test_concurrent_change(self):
        self.write.return_value = httpx.Response(412)

        with self.assertRaisesRegex(
            GoogleAPIError,
            "CALENDAR_EVENT_STALE",
        ):
            self.run_action()

        self.write.assert_called_once()

    def test_unknown_write_timeout(self):
        self.write.side_effect = httpx.ReadTimeout("synthetic timeout")

        with self.assertRaisesRegex(
            GoogleAPIError,
            "GOOGLE_WRITE_UNKNOWN",
        ):
            self.run_action()

        self.write.assert_called_once()

    def test_unknown_write_response(self):
        self.write.return_value = httpx.Response(
            200,
            json={
                **self.updated,
                "id": "other",
            },
        )

        with self.assertRaisesRegex(
            GoogleAPIError,
            "GOOGLE_WRITE_UNKNOWN",
        ):
            self.run_action()

        self.write.assert_called_once()

    def test_lookup_failure(self):
        self.get.return_value = httpx.Response(500)

        self.assert_no_write("CALENDAR_LOOKUP_FAILED")
