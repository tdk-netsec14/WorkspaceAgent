import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Event
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, update

from app.auth import AuthContext
from app.models import (
    Action,
    Approval,
    Integration,
    Session,
    User,
    Workflow,
)
from app.schemas import ApprovalRequest, WorkflowRequest
from app.security import approvals, policy
from app.security.manifest import build_manifest
from app.tools import calendar, gmail, google, sheets


NOW = datetime(2030, 1, 1, tzinfo=timezone.utc)

SLOT = {
    "start": "2030-01-02T10:00:00+05:30",
    "end": "2030-01-02T10:30:00+05:30",
}


@pytest.fixture
def case(postgres_sessions, monkeypatch):
    owner, generation, workflow_id, session_id = (
        uuid4() for _ in range(4)
    )

    auth = AuthContext(
        owner,
        session_id,
        "tester@gmail.com",
        "a" * 64,
    )

    clock = [NOW]

    request = WorkflowRequest(
        request_id=uuid4(),
        request="Prepare a task report and meeting",
        confirmed=True,
        sheet_url=(
            "https://docs.google.com/spreadsheets/"
            "d/demo_sheet/edit"
        ),
        timezone="Asia/Kolkata",
        allow_draft=True,
        recipient="reviewer@gmail.com",
        allow_event=True,
        window_start="2030-01-02T09:00:00+05:30",
        window_end="2030-01-02T12:00:00+05:30",
        duration_minutes=30,
    )

    manifest = build_manifest(request, now=NOW)

    with postgres_sessions.begin() as db:
        db.add(User(
            id=owner,
            google_sub=str(owner),
            email=auth.email,
        ))

        db.flush()

        db.add(Session(
            id=session_id,
            user_id=owner,
            token_hash="b" * 64,
            csrf_hash=auth.csrf_hash,
            expires_at=NOW + timedelta(days=1),
        ))

        db.add(Integration(
            user_id=owner,
            generation=generation,
            encrypted_tokens="placeholder",
            granted_scopes=list(google.GOOGLE_SCOPES),
            is_active=True,
        ))

        db.add(Workflow(
            id=workflow_id,
            owner_id=owner,
            request_id=request.request_id,
            integration_generation=generation,
            manifest=manifest.model_dump(mode="json"),
            request=request.request,
            status="RUNNING",
        ))

    read = MagicMock(return_value=[])
    availability = MagicMock(return_value=SLOT)
    draft = MagicMock(return_value="draft-123")

    event = MagicMock(
        side_effect=lambda owner, generation, action, *args: action.hex
    )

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

    monkeypatch.setattr(sheets, "read_sheet", read)

    monkeypatch.setattr(
        calendar,
        "check_availability",
        availability,
    )

    monkeypatch.setattr(gmail, "create_draft", draft)
    monkeypatch.setattr(calendar, "create_event", event)

    monkeypatch.setattr(
        google,
        "get_google_access_token",
        MagicMock(
            side_effect=AssertionError(
                "Real Google access forbidden"
            )
        ),
    )

    context = policy.load_context(workflow_id, owner)

    def stage(kind="GMAIL_DRAFT", ctx=context):
        def call(name, args="{}"):
            return policy.dispatch_tool(
                ctx,
                name,
                args,
                now=clock[0],
            )

        if kind == "GMAIL_DRAFT":
            call("read_sheet")
            call("analyse_tasks")

            result = call(
                "propose_draft",
                '{"subject":"Report","body":"Reviewed tasks"}',
            )

        else:
            call("check_availability")

            result = call(
                "propose_event",
                json.dumps({"title": "Review", **SLOT}),
            )

        return approvals.stage_action(ctx, result), result

    def complete(ctx=context):
        with postgres_sessions.begin() as db:
            db.execute(
                update(Workflow)
                .where(Workflow.id == ctx.workflow_id)
                .values(status="COMPLETED")
            )

    return SimpleNamespace(
        auth=auth,
        context=context,
        clock=clock,
        stage=stage,
        complete=complete,
        draft=draft,
        event=event,
        availability=availability,
    )


def request_for(action):
    return ApprovalRequest(
        payload_hash=action.payload_hash
    )


def approve(case, action):
    return approvals.approve_action(
        case.auth,
        action.id,
        request_for(action),
    )


def assert_no_write(case):
    case.draft.assert_not_called()
    case.event.assert_not_called()


def test_payload_hash_canonical_and_action_specific():
    action_id = uuid4()

    first = {
        "subject": "Report",
        "body": "Body",
    }

    second = {
        "body": "Body",
        "subject": "Report",
    }

    digest = approvals.payload_hash(
        action_id,
        "GMAIL_DRAFT",
        first,
    )

    assert digest == approvals.payload_hash(
        action_id, "GMAIL_DRAFT", second
    )

    assert digest != approvals.payload_hash(
        uuid4(), "GMAIL_DRAFT", first
    )

    assert digest != approvals.payload_hash(
        action_id, "CALENDAR_EVENT", first
    )

    assert len(digest) == 64


def test_stage_exact_payload(case, postgres_sessions):
    action, result = case.stage()

    assert action.status == "PENDING"

    assert action.payload == result.proposal.model_dump(
        mode="json"
    )

    assert action.payload_hash == approvals.payload_hash(
        action.id,
        action.kind,
        action.payload,
    )

    assert action.expires_at == NOW + timedelta(minutes=15)

    with postgres_sessions() as db:
        assert db.scalar(select(Approval.id)) is None

    with pytest.raises(
        approvals.ApprovalError,
        match="ACTION_ALREADY_EXISTS",
    ):
        approvals.stage_action(case.context, result)

    assert_no_write(case)


def test_workflow_must_finish(case):
    action, _ = case.stage()

    with pytest.raises(
        approvals.ApprovalError,
        match="WORKFLOW_NOT_READY",
    ):
        approve(case, action)

    assert_no_write(case)


def test_approval_is_committed_before_dispatch(
    case,
    postgres_sessions,
):
    action, _ = case.stage()
    case.complete()

    def provider(*args):
        with postgres_sessions() as db:
            stored = db.get(Action, action.id)

            approval = db.scalar(
                select(Approval).where(
                    Approval.action_id == action.id
                )
            )

            assert stored.status == "EXECUTING"
            assert approval.decision == "APPROVED"
            assert approval.actor_id == case.auth.user_id
            assert approval.payload_hash == stored.payload_hash

        return "draft-123"

    case.draft.side_effect = provider

    result = approve(case, action)

    assert result.status == "SUCCEEDED"
    assert result.provider_id == "draft-123"

    case.draft.assert_called_once_with(
        case.auth.user_id,
        case.context.generation,
        "reviewer@gmail.com",
        "Report",
        "Reviewed tasks",
    )

    with pytest.raises(
        approvals.ApprovalError,
        match="ACTION_NOT_PENDING",
    ):
        approve(case, action)

    case.draft.assert_called_once()


def test_rejection_no_write(case, postgres_sessions):
    action, _ = case.stage()
    case.complete()

    result = approvals.reject_action(
        case.auth,
        action.id,
        request_for(action),
    )

    assert result.status == "REJECTED"

    with postgres_sessions() as db:
        approval = db.scalar(
            select(Approval).where(
                Approval.action_id == action.id
            )
        )

        assert approval.decision == "REJECTED"

    with pytest.raises(
        approvals.ApprovalError,
        match="ACTION_NOT_PENDING",
    ):
        approve(case, action)

    assert_no_write(case)


def test_expired_action(case, postgres_sessions):
    action, _ = case.stage()
    case.complete()

    case.clock[0] += timedelta(minutes=16)

    assert approve(case, action).status == "EXPIRED"

    with postgres_sessions() as db:
        assert db.scalar(select(Approval.id)) is None

    assert_no_write(case)


def test_hash_mismatch(case):
    action, _ = case.stage()
    case.complete()

    with pytest.raises(
        approvals.ApprovalError,
        match="PAYLOAD_MISMATCH",
    ):
        approvals.approve_action(
            case.auth,
            action.id,
            ApprovalRequest(payload_hash="f" * 64),
        )

    assert_no_write(case)


def test_stored_payload_tampering(case, postgres_sessions):
    action, _ = case.stage()
    case.complete()

    with postgres_sessions.begin() as db:
        db.execute(
            update(Action)
            .where(Action.id == action.id)
            .values(payload={
                **action.payload,
                "body": "Changed after review",
            })
        )

    with pytest.raises(
        approvals.ApprovalError,
        match="PAYLOAD_MISMATCH",
    ):
        approve(case, action)

    assert_no_write(case)


def test_wrong_owner(case, postgres_sessions):
    action, _ = case.stage()
    case.complete()

    other = AuthContext(
        uuid4(),
        uuid4(),
        "other@gmail.com",
        "c" * 64,
    )

    with postgres_sessions.begin() as db:
        db.add(User(
            id=other.user_id,
            google_sub=str(other.user_id),
            email=other.email,
        ))

        db.flush()

        db.add(Session(
            id=other.session_id,
            user_id=other.user_id,
            token_hash="d" * 64,
            csrf_hash=other.csrf_hash,
            expires_at=NOW + timedelta(days=1),
        ))

    with pytest.raises(
        approvals.ApprovalError,
        match="ACTION_NOT_FOUND",
    ):
        approvals.approve_action(
            other,
            action.id,
            request_for(action),
        )

    assert_no_write(case)


def test_expired_session(case, postgres_sessions):
    action, _ = case.stage()
    case.complete()

    with postgres_sessions.begin() as db:
        db.execute(
            delete(Session).where(
                Session.id == case.auth.session_id
            )
        )

    with pytest.raises(
        approvals.ApprovalError,
        match="AUTHENTICATION_REQUIRED",
    ):
        approve(case, action)

    assert_no_write(case)


@pytest.mark.parametrize("changes,reason", [
    ({"is_active": False}, "RECONNECT_REQUIRED"),
    ({"generation": uuid4()}, "RECONNECT_REQUIRED"),
    ({"granted_scopes": []}, "MISSING_GOOGLE_SCOPES"),
])
def test_integration_rechecked_at_approval(
    case,
    postgres_sessions,
    changes,
    reason,
):
    action, _ = case.stage()
    case.complete()

    with postgres_sessions.begin() as db:
        db.execute(
            update(Integration)
            .where(
                Integration.user_id == case.auth.user_id
            )
            .values(**changes)
        )

    with pytest.raises(
        approvals.ApprovalError,
        match=reason,
    ):
        approve(case, action)

    assert_no_write(case)


def test_recipient_scope_rechecked(
    case,
    postgres_sessions,
):
    action, _ = case.stage()
    case.complete()

    snapshot = case.context.manifest.model_dump(
        mode="json"
    )

    snapshot["recipient"] = "other@example.com"

    with postgres_sessions.begin() as db:
        db.execute(
            update(Workflow)
            .where(
                Workflow.id == case.context.workflow_id
            )
            .values(manifest=snapshot)
        )

    with pytest.raises(
        approvals.ApprovalError,
        match="RECIPIENT_OUT_OF_SCOPE",
    ):
        approve(case, action)

    assert_no_write(case)


def test_calendar_rechecked_before_write(case):
    action, _ = case.stage("CALENDAR_EVENT")
    case.complete()

    case.availability.reset_mock()

    result = approve(case, action)

    assert result.status == "SUCCEEDED"
    assert result.provider_id == action.id.hex

    case.availability.assert_called_once()

    args = case.availability.call_args.args

    assert args[2].isoformat() == (
        "2030-01-02T04:30:00+00:00"
    )

    assert args[3].isoformat() == (
        "2030-01-02T05:00:00+00:00"
    )

    case.event.assert_called_once()


def test_calendar_stale_slot(case):
    action, _ = case.stage("CALENDAR_EVENT")
    case.complete()

    case.availability.return_value = None

    result = approve(case, action)

    assert result.status == "STALE"
    assert result.error_code == "SLOT_NO_LONGER_AVAILABLE"

    assert_no_write(case)


def test_calendar_read_failure(case):
    action, _ = case.stage("CALENDAR_EVENT")
    case.complete()

    case.availability.side_effect = google.GoogleAPIError(
        "sensitive error"
    )

    result = approve(case, action)

    assert result.status == "FAILED"
    assert result.error_code == "PRE_EXECUTION_CHECK_FAILED"

    assert_no_write(case)


def test_disconnect_during_calendar_check(
    case,
    postgres_sessions,
):
    action, _ = case.stage("CALENDAR_EVENT")
    case.complete()

    def disconnect(*args):
        with postgres_sessions.begin() as db:
            db.execute(
                update(Integration)
                .where(
                    Integration.user_id == case.auth.user_id
                )
                .values(is_active=False)
            )

        return SLOT

    case.availability.side_effect = disconnect

    assert approve(case, action).status == "STALE"

    assert_no_write(case)


@pytest.mark.parametrize("failure,status", [
    ("GOOGLE_WRITE_UNKNOWN", "UNKNOWN"),
    ("GOOGLE_ACCESS_DENIED", "FAILED"),
    ("unrecognized provider error", "UNKNOWN"),
])
def test_write_failure_no_retry(
    case,
    failure,
    status,
):
    action, _ = case.stage()
    case.complete()

    case.draft.side_effect = google.GoogleAPIError(
        failure
    )

    result = approve(case, action)

    assert result.status == status

    case.draft.assert_called_once()

    with pytest.raises(
        approvals.ApprovalError,
        match="ACTION_NOT_PENDING",
    ):
        approve(case, action)

    case.draft.assert_called_once()


def test_unknown_blocks_later_same_kind(
    case,
    postgres_sessions,
):
    action, _ = case.stage()
    case.complete()

    case.draft.side_effect = google.GoogleAPIError(
        "GOOGLE_WRITE_UNKNOWN"
    )

    assert approve(case, action).status == "UNKNOWN"

    workflow_id = uuid4()

    with postgres_sessions.begin() as db:
        db.add(Workflow(
            id=workflow_id,
            owner_id=case.auth.user_id,
            request_id=uuid4(),
            integration_generation=case.context.generation,
            manifest=case.context.manifest.model_dump(
                mode="json"
            ),
            request="Try a new report",
            status="RUNNING",
        ))

    context = policy.load_context(
        workflow_id,
        case.auth.user_id,
    )

    second, _ = case.stage(ctx=context)

    case.complete(context)

    with pytest.raises(
        approvals.ApprovalError,
        match="UNRESOLVED_ACTION",
    ):
        approve(case, second)

    case.draft.assert_called_once()


def test_concurrent_approvals_and_owner_serialization(case):
    first, _ = case.stage()
    second, _ = case.stage("CALENDAR_EVENT")

    case.complete()

    entered, release = Event(), Event()

    def provider(*args):
        entered.set()

        if not release.wait(5):
            raise AssertionError(
                "Test synchronization timeout"
            )

        return "draft-123"

    case.draft.side_effect = provider

    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(
            approve,
            case,
            first,
        )

        try:
            assert entered.wait(5)

            with pytest.raises(
                approvals.ApprovalError,
                match="ACTION_NOT_PENDING",
            ):
                approve(case, first)

            with pytest.raises(
                approvals.ApprovalError,
                match="ACTION_IN_PROGRESS",
            ):
                approve(case, second)

            case.event.assert_not_called()

        finally:
            release.set()

        assert future.result(timeout=5).status == "SUCCEEDED"

    case.draft.assert_called_once()