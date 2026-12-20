import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import select, update

from app.auth import AuthContext
from app.models import (
    Action,
    Approval,
    Integration,
    Session,
    User,
    Workflow,
)
from app.schemas import (
    ApprovalRequest,
    ManualReconciliationRequest,
    WorkflowRequest,
)
from app.security import approvals, policy
from app.security.manifest import build_manifest
from app.tools import calendar, google


@pytest.fixture
def reschedule_case(postgres_sessions, monkeypatch):
    now = datetime.now(timezone.utc).replace(microsecond=0)

    clock = [now]

    owner = uuid4()
    generation = uuid4()
    workflow_id = uuid4()

    auth = AuthContext(
        owner,
        uuid4(),
        "tester@gmail.com",
        "a" * 64,
    )

    old_start = now + timedelta(days=2)
    new_start = now + timedelta(days=3)
    create_start = now + timedelta(days=4)

    request = WorkflowRequest(
        request_id=uuid4(),
        request="Manage upcoming calendar meetings.",
        confirmed=True,
        timezone="UTC",
        allow_list_events=True,
        allow_reschedule_event=True,
        calendar_list_start=now,
        calendar_list_end=now + timedelta(days=6),
        allow_event=True,
        window_start=create_start,
        window_end=create_start + timedelta(hours=2),
        duration_minutes=30,
    )

    manifest = build_manifest(request, now=now)

    with postgres_sessions.begin() as db:
        db.add(
            User(
                id=owner,
                google_sub=str(owner),
                email=auth.email,
            )
        )

        db.flush()

        db.add(
            Session(
                id=auth.session_id,
                user_id=owner,
                token_hash="b" * 64,
                csrf_hash=auth.csrf_hash,
                expires_at=now + timedelta(days=10),
            )
        )

        db.add(
            Integration(
                user_id=owner,
                generation=generation,
                encrypted_tokens="test-placeholder",
                granted_scopes=list(google.GOOGLE_SCOPES),
                is_active=True,
            )
        )

        db.add(
            Workflow(
                id=workflow_id,
                owner_id=owner,
                request_id=request.request_id,
                integration_generation=generation,
                manifest=manifest.model_dump(mode="json"),
                request=request.request,
                status="RUNNING",
            )
        )

    event = calendar.ListedEvent(
        event_id="review123",
        title="Project review",
        start=old_start.isoformat(),
        end=(old_start + timedelta(minutes=30)).isoformat(),
        all_day=False,
        status="confirmed",
        reschedulable=True,
        etag='"v1"',
    )

    slot = {
        "start": create_start.isoformat(),
        "end": (create_start + timedelta(minutes=30)).isoformat(),
    }

    monkeypatch.setattr(
        policy,
        "SessionLocal",
        postgres_sessions,
    )

    monkeypatch.setattr(
        approvals,
        "SessionLocal",
        postgres_sessions,
    )

    monkeypatch.setattr(
        approvals,
        "utc_now",
        lambda: clock[0],
    )

    monkeypatch.setattr(
        calendar,
        "list_events",
        MagicMock(return_value=([event], False)),
    )

    monkeypatch.setattr(
        calendar,
        "reschedule_slot_is_free",
        MagicMock(return_value=True),
    )

    monkeypatch.setattr(
        calendar,
        "check_availability",
        MagicMock(return_value=slot),
    )

    network = MagicMock(side_effect=AssertionError("Real Google access forbidden"))

    monkeypatch.setattr(
        calendar,
        "get_google_access_token",
        network,
    )

    def reschedule_provider(*args, **kwargs):
        kwargs["before_write"]()
        return kwargs["event_id"]

    write = MagicMock(side_effect=reschedule_provider)

    create = MagicMock(
        side_effect=lambda owner, generation, action, *args: (action.hex)
    )

    monkeypatch.setattr(
        calendar,
        "reschedule_event",
        write,
    )

    monkeypatch.setattr(
        calendar,
        "create_event",
        create,
    )

    lookup = MagicMock(side_effect=AssertionError("Unexpected reconciliation lookup"))

    monkeypatch.setattr(
        calendar,
        "get_event",
        lookup,
    )

    context = policy.load_context(
        workflow_id,
        owner,
    )

    def call(name, args=None):
        result = policy.dispatch_tool(
            context,
            name,
            json.dumps(args or {}),
            now=clock[0],
        )

        return result

    def propose():
        listed = call("list_events")

        assert listed.result["status"] == "OK"

        result = call(
            "propose_reschedule_event",
            {
                "event_id": event.event_id,
                "start": new_start.isoformat(),
            },
        )

        assert result.result == {
            "status": "PROPOSAL_READY",
        }

        return result

    def stage_reschedule():
        return approvals.stage_action(
            context,
            propose(),
        )

    def stage_create():
        checked = call("check_availability")

        assert checked.result["status"] == "OK"

        result = call(
            "propose_event",
            {
                "title": "New meeting",
                **slot,
            },
        )

        assert result.result["status"] == "PROPOSAL_READY"

        return approvals.stage_action(
            context,
            result,
        )

    def complete():
        with postgres_sessions.begin() as db:
            db.execute(
                update(Workflow)
                .where(Workflow.id == workflow_id)
                .values(status="COMPLETED")
            )

    yield SimpleNamespace(
        auth=auth,
        context=context,
        clock=clock,
        old_start=old_start,
        new_start=new_start,
        event=event,
        propose=propose,
        stage_reschedule=stage_reschedule,
        stage_create=stage_create,
        complete=complete,
        write=write,
        create=create,
        lookup=lookup,
    )

    network.assert_not_called()


def approval_request(action):
    return ApprovalRequest(
        payload_hash=action.payload_hash,
    )


def approve(case, action):
    return approvals.approve_action(
        case.auth,
        action.id,
        approval_request(action),
    )


def test_reschedule_stages_immutable_payload(
    reschedule_case,
    postgres_sessions,
):
    case = reschedule_case
    action = case.stage_reschedule()

    assert action.kind == "CALENDAR_RESCHEDULE"
    assert action.status == "PENDING"

    assert action.payload["event_id"] == "review123"
    assert action.payload["etag"] == '"v1"'

    assert action.payload_hash == approvals.payload_hash(
        action.id,
        action.kind,
        action.payload,
    )

    assert action.expires_at == (case.clock[0] + timedelta(minutes=15))

    with postgres_sessions() as db:
        assert db.scalar(select(Approval.id)) is None

    case.write.assert_not_called()


def test_reschedule_commits_before_write(
    reschedule_case,
    postgres_sessions,
):
    case = reschedule_case
    action = case.stage_reschedule()

    case.complete()

    def provider(*args, **kwargs):
        with postgres_sessions() as db:
            stored = db.get(Action, action.id)

            approval = db.scalar(
                select(Approval).where(Approval.action_id == action.id)
            )

            assert stored.status == "EXECUTING"
            assert approval.decision == "APPROVED"
            assert approval.actor_id == case.auth.user_id

            assert approval.payload_hash == stored.payload_hash

        kwargs["before_write"]()

        return kwargs["event_id"]

    case.write.side_effect = provider

    result = approve(case, action)

    assert result.status == "SUCCEEDED"
    assert result.provider_id == "review123"

    case.write.assert_called_once()
    case.create.assert_not_called()

    with pytest.raises(
        approvals.ApprovalError,
        match="ACTION_NOT_PENDING",
    ):
        approve(case, action)

    case.write.assert_called_once()


def test_reschedule_rejection(reschedule_case):
    case = reschedule_case

    action = case.stage_reschedule()

    case.complete()

    rejected = approvals.reject_action(
        case.auth,
        action.id,
        approval_request(action),
    )

    assert rejected.status == "REJECTED"

    case.write.assert_not_called()


def test_reschedule_payload_tampering(
    reschedule_case,
    postgres_sessions,
):
    case = reschedule_case

    action = case.stage_reschedule()

    case.complete()

    with postgres_sessions.begin() as db:
        db.execute(
            update(Action)
            .where(Action.id == action.id)
            .values(
                payload={
                    **action.payload,
                    "etag": '"tampered"',
                },
            )
        )

    with pytest.raises(
        approvals.ApprovalError,
        match="PAYLOAD_MISMATCH",
    ):
        approve(case, action)

    case.write.assert_not_called()


@pytest.mark.parametrize(
    "code,after_claim",
    [
        ("CALENDAR_EVENT_STALE", True),
        ("SLOT_NO_LONGER_AVAILABLE", False),
    ],
)
def test_reschedule_stale(
    reschedule_case,
    code,
    after_claim,
):
    case = reschedule_case

    action = case.stage_reschedule()

    case.complete()

    def provider(*args, **kwargs):
        if after_claim:
            kwargs["before_write"]()

        raise google.GoogleAPIError(code)

    case.write.side_effect = provider

    result = approve(case, action)

    assert result.status == "STALE"
    assert result.error_code == code

    case.write.assert_called_once()


def test_reschedule_lookup_failure(
    reschedule_case,
):
    case = reschedule_case

    action = case.stage_reschedule()

    case.complete()

    case.write.side_effect = google.GoogleAPIError("CALENDAR_LOOKUP_FAILED")

    result = approve(case, action)

    assert result.status == "FAILED"

    assert result.error_code == "CALENDAR_LOOKUP_FAILED"

    case.write.assert_called_once()


def test_reschedule_connection_changes_before_write(
    reschedule_case,
    postgres_sessions,
):
    case = reschedule_case

    action = case.stage_reschedule()

    case.complete()

    def provider(*args, **kwargs):
        with postgres_sessions.begin() as db:
            db.execute(
                update(Integration)
                .where(Integration.user_id == case.auth.user_id)
                .values(is_active=False)
            )

        kwargs["before_write"]()

        raise AssertionError("Execution should have been blocked")

    case.write.side_effect = provider

    result = approve(case, action)

    assert result.status == "STALE"
    assert result.error_code == "RECONNECT_REQUIRED"

    case.write.assert_called_once()


@pytest.mark.parametrize(
    "unknown_kind",
    ["reschedule", "create"],
)
def test_unknown_calendar_action_blocks_other_mutation(
    reschedule_case,
    unknown_kind,
):
    case = reschedule_case

    rescheduling = case.stage_reschedule()
    creation = case.stage_create()

    case.complete()

    def uncertain_reschedule(*args, **kwargs):
        kwargs["before_write"]()

        raise google.GoogleAPIError("GOOGLE_WRITE_UNKNOWN")

    if unknown_kind == "reschedule":
        first = rescheduling
        second = creation

        case.write.side_effect = uncertain_reschedule

    else:
        first = creation
        second = rescheduling

        case.create.side_effect = google.GoogleAPIError("GOOGLE_WRITE_UNKNOWN")

    result = approve(case, first)

    assert result.status == "UNKNOWN"

    with pytest.raises(
        approvals.ApprovalError,
        match="UNRESOLVED_ACTION",
    ):
        approve(case, second)

    if unknown_kind == "reschedule":
        case.create.assert_not_called()

        with pytest.raises(
            approvals.ApprovalError,
            match="ACTION_NOT_CALENDAR",
        ):
            approvals.reconcile_calendar(
                case.auth,
                first.id,
                approval_request(first),
            )

        case.lookup.assert_not_called()

    else:
        case.write.assert_not_called()

    acknowledged = approvals.acknowledge_unknown(
        case.auth,
        first.id,
        ManualReconciliationRequest(
            payload_hash=first.payload_hash,
            inspected=True,
        ),
    )

    assert acknowledged.status == "UNKNOWN"
    assert acknowledged.reconciled_at is not None

    assert approve(case, second).status == "SUCCEEDED"

    with pytest.raises(
        approvals.ApprovalError,
        match="ACTION_NOT_PENDING",
    ):
        approve(case, first)

    case.write.assert_called_once()
    case.create.assert_called_once()


@pytest.mark.parametrize(
    "callback_called",
    [True, False],
)
def test_reschedule_unverified_provider_result(
    reschedule_case,
    callback_called,
):
    case = reschedule_case

    action = case.stage_reschedule()

    case.complete()

    def provider(*args, **kwargs):
        if callback_called:
            kwargs["before_write"]()
            return "wrong-event-id"

        return "review123"

    case.write.side_effect = provider

    result = approve(case, action)

    assert result.status == "UNKNOWN"
    assert result.error_code == "GOOGLE_WRITE_UNKNOWN"

    case.write.assert_called_once()


def test_reschedule_expired_approval(
    reschedule_case,
):
    case = reschedule_case

    action = case.stage_reschedule()

    case.complete()

    case.clock[0] += timedelta(minutes=16)

    result = approve(case, action)

    assert result.status == "EXPIRED"

    case.write.assert_not_called()


def test_reschedule_expiry_bounded_by_original_start(
    reschedule_case,
):
    case = reschedule_case

    case.clock[0] = case.old_start - timedelta(minutes=5)

    action = case.stage_reschedule()

    assert action.expires_at == case.old_start

    case.complete()

    case.clock[0] = case.old_start + timedelta(seconds=1)

    assert approve(case, action).status == "EXPIRED"

    case.write.assert_not_called()


def test_reschedule_snapshot_tampering(
    reschedule_case,
):
    case = reschedule_case

    result = case.propose()

    modified = replace(
        result,
        proposal=result.proposal.model_copy(
            update={"etag": '"changed"'},
        ),
    )

    with pytest.raises(
        approvals.ApprovalError,
        match="INVALID_PROPOSAL",
    ):
        approvals.stage_action(
            case.context,
            modified,
        )

    case.write.assert_not_called()
