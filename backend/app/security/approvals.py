from app.security.audit import record_event

import hashlib
import json
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as DBSession

from app.auth import AuthContext
from app.db import SessionLocal
from app.models import (
    Action,
    Approval,
    Integration,
    Session,
    User,
    Workflow,
    utc_now,
)
from app.schemas import (
    ApprovalRequest,
    DraftPayload,
    EventPayload,
    ManualReconciliationRequest,
)
from app.schemas import RescheduleEventPayload
from app.schemas import (
    ActionPayload,
    AddTaskPayload,
    UpdateTaskStatusPayload,
)
from app.security.manifest import ActionManifest
from app.security.policy import (
    PolicyDenied,
    ToolContext,
    ToolResult,
    validate_action_scope,
)
from app.tools import calendar, gmail, sheets
from app.tools.google import GoogleAPIError, has_google_scopes

APPROVAL_TTL = timedelta(minutes=15)
WRITABLE_WORKFLOW_STATES = {"COMPLETED", "PARTIAL"}
SHEET_ACTION_KINDS = {
    "SHEET_ADD_TASK",
    "SHEET_UPDATE_STATUS",
}

class ApprovalError(Exception):
    def __init__(self, code: str, status_code: int = 409):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class _Claim:
    action_id: UUID
    owner_id: UUID
    generation: UUID
    payload_hash: str
    payload: ActionPayload | RescheduleEventPayload = field(
        repr=False,
    )


@contextmanager
def _transaction():
    try:
        with SessionLocal.begin() as db:
            yield db

    except SQLAlchemyError:
        raise ApprovalError("APPROVAL_STORAGE_UNAVAILABLE", 503) from None


def _audit_action(db: DBSession, action: Action, event: str) -> None:
    record_event(
        db,
        event,
        action.owner_id,
        workflow_id=action.workflow_id,
        action_id=action.id,
        status=action.status,
        reason_code=action.error_code,
    )


def payload_hash(
    action_id: UUID,
    kind: str,
    payload: dict,
) -> str:
    canonical = json.dumps(
        {
            "action_id": str(action_id),
            "kind": kind,
            "payload": payload,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )

    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _lock_user(db: DBSession, owner_id: UUID) -> None:
    user = db.scalar(select(User.id).where(User.id == owner_id).with_for_update())

    if user is None:
        raise ApprovalError("AUTHENTICATION_REQUIRED", 401)


def _lock_actor(db: DBSession, auth: AuthContext) -> None:
    _lock_user(db, auth.user_id)

    session = db.scalar(
        select(Session.id).where(
            Session.id == auth.session_id,
            Session.user_id == auth.user_id,
            Session.csrf_hash == auth.csrf_hash,
            Session.expires_at > func.clock_timestamp(),
        )
    )

    if session is None:
        raise ApprovalError("AUTHENTICATION_REQUIRED", 401)


def _get_action(
    db: DBSession,
    owner_id: UUID,
    action_id: UUID,
) -> Action:
    action = db.scalar(
        select(Action)
        .where(
            Action.id == action_id,
            Action.owner_id == owner_id,
        )
        .with_for_update()
    )

    if action is None:
        raise ApprovalError("ACTION_NOT_FOUND", 404)

    return action


def _get_workflow(
    db: DBSession,
    owner_id: UUID,
    workflow_id: UUID,
) -> Workflow:
    workflow = db.scalar(
        select(Workflow)
        .where(
            Workflow.id == workflow_id,
            Workflow.owner_id == owner_id,
        )
        .with_for_update()
    )

    if workflow is None:
        raise ApprovalError("WORKFLOW_NOT_FOUND", 404)

    return workflow


def _require_integration(
    db: DBSession,
    workflow: Workflow,
) -> None:
    integration = db.scalar(
        select(Integration)
        .where(
            Integration.user_id == workflow.owner_id,
            Integration.generation == workflow.integration_generation,
            Integration.is_active.is_(True),
            Integration.encrypted_tokens.is_not(None),
            Integration.encrypted_tokens != "",
        )
        .with_for_update()
    )

    if integration is None:
        raise ApprovalError("RECONNECT_REQUIRED")

    scopes = integration.granted_scopes
    manifest = _manifest(workflow)

    if not has_google_scopes(
        scopes,
        require_sheet_write=manifest.requires_sheet_write,
    ):
        raise ApprovalError("MISSING_GOOGLE_SCOPES")


def _manifest(workflow: Workflow) -> ActionManifest:
    try:
        return ActionManifest.model_validate(workflow.manifest)

    except ValidationError:
        raise ApprovalError("INVALID_MANIFEST") from None


def _validated_payload(
    manifest: ActionManifest,
    kind: str,
    payload: dict,
) -> ActionPayload | RescheduleEventPayload:
    try:
        return validate_action_scope(manifest, kind, payload)

    except PolicyDenied as exc:
        raise ApprovalError(str(exc)) from None


def _require_hash(action: Action, expected: str) -> None:
    try:
        actual = payload_hash(
            action.id,
            action.kind,
            action.payload,
        )

    except (TypeError, ValueError, UnicodeError):
        raise ApprovalError("PAYLOAD_MISMATCH") from None

    if actual != action.payload_hash or actual != expected:
        raise ApprovalError("PAYLOAD_MISMATCH")


def stage_action(
    context: ToolContext,
    result: ToolResult,
) -> Action:
    proposal = result.proposal

    if result.result != {"status": "PROPOSAL_READY"}:
        raise ApprovalError("INVALID_PROPOSAL")

    if isinstance(proposal, DraftPayload):
        kind, tool = "GMAIL_DRAFT", "propose_draft"

    elif isinstance(proposal, EventPayload):
        kind, tool = "CALENDAR_EVENT", "propose_event"

    elif isinstance(proposal, AddTaskPayload):
        kind, tool = "SHEET_ADD_TASK", "propose_add_task"

    elif isinstance(proposal, UpdateTaskStatusPayload):
        kind, tool = (
            "SHEET_UPDATE_STATUS",
            "propose_update_task_status",
        )

    elif isinstance(proposal, RescheduleEventPayload):
        kind, tool = (
            "CALENDAR_RESCHEDULE",
            "propose_reschedule_event",
        )

    else:
        raise ApprovalError("INVALID_PROPOSAL")

    if tool not in context.completed:
        raise ApprovalError("INVALID_PROPOSAL")

    with _transaction() as db:
        _lock_user(db, context.owner_id)

        workflow = _get_workflow(
            db,
            context.owner_id,
            context.workflow_id,
        )

        _require_integration(db, workflow)
        manifest = _manifest(workflow)

        if (
            workflow.status != "RUNNING"
            or workflow.integration_generation != context.generation
            or manifest != context.manifest
        ):
            raise ApprovalError("WORKFLOW_SCOPE_CHANGED")

        payload = proposal.model_dump(mode="json")

        _validated_payload(manifest, kind, payload)

        now = utc_now()
        expires_at = now + APPROVAL_TTL

        if isinstance(proposal, EventPayload):
            if (proposal.start, proposal.end) != context.slot:
                raise ApprovalError("SLOT_MISMATCH")

            expires_at = min(expires_at, proposal.start)
        if isinstance(proposal, RescheduleEventPayload):
            candidate = (context.reschedule_candidates or {}).get(proposal.event_id)

            if (
                "list_events" not in context.completed
                or candidate is None
                or not candidate.reschedulable
                or candidate.all_day
                or candidate.status != "confirmed"
                or candidate.etag != proposal.etag
                or candidate.title != proposal.title
            ):
                raise ApprovalError("INVALID_PROPOSAL")

            try:
                original_start = datetime.fromisoformat(candidate.start)

                original_end = datetime.fromisoformat(candidate.end)

            except (TypeError, ValueError, OverflowError):
                raise ApprovalError("INVALID_PROPOSAL") from None

            if original_start != proposal.old_start or original_end != proposal.old_end:
                raise ApprovalError("INVALID_PROPOSAL")

            expires_at = min(
                expires_at,
                proposal.old_start,
                proposal.start,
            )
        if expires_at <= now:
            raise ApprovalError("PROPOSAL_EXPIRED")

        existing = db.scalar(
            select(Action.id).where(
                Action.workflow_id == workflow.id,
                Action.kind == kind,
            )
        )

        if existing is not None:
            raise ApprovalError("ACTION_ALREADY_EXISTS")

        action_id = uuid4()

        action = Action(
            id=action_id,
            workflow_id=workflow.id,
            owner_id=context.owner_id,
            kind=kind,
            payload=payload,
            payload_hash=payload_hash(action_id, kind, payload),
            status="PENDING",
            expires_at=expires_at,
        )

        db.add(action)
        db.flush()
        _audit_action(db, action, "ACTION_STAGED")

    return action


def _require_execution_scope(
    db: DBSession,
    action: Action,
) -> tuple[Workflow, ActionPayload | RescheduleEventPayload]:
    workflow = _get_workflow(
        db,
        action.owner_id,
        action.workflow_id,
    )

    if workflow.status not in WRITABLE_WORKFLOW_STATES:
        raise ApprovalError("WORKFLOW_NOT_READY")

    _require_integration(db, workflow)

    payload = _validated_payload(
        _manifest(workflow),
        action.kind,
        action.payload,
    )

    if payload.model_dump(mode="json") != action.payload:
        raise ApprovalError("PAYLOAD_MISMATCH")

    return workflow, payload


def _conflicting_action_kinds(
    kind: str,
) -> tuple[str, ...]:
    if kind in {
        "SHEET_ADD_TASK",
        "SHEET_UPDATE_STATUS",
    }:
        return (
            "SHEET_ADD_TASK",
            "SHEET_UPDATE_STATUS",
        )

    if kind in {
        "CALENDAR_EVENT",
        "CALENDAR_RESCHEDULE",
    }:
        return (
            "CALENDAR_EVENT",
            "CALENDAR_RESCHEDULE",
        )

    return (kind,)


def _record_decision(
    auth: AuthContext,
    action_id: UUID,
    request: ApprovalRequest,
    *,
    approve: bool,
) -> tuple[Action, _Claim | None]:
    with _transaction() as db:
        _lock_actor(db, auth)

        action = _get_action(
            db,
            auth.user_id,
            action_id,
        )

        if action.status != "PENDING":
            raise ApprovalError("ACTION_NOT_PENDING")

        _require_hash(action, request.payload_hash)

        now = utc_now()

        if action.expires_at <= now:
            action.status = "EXPIRED"
            action.error_code = "APPROVAL_EXPIRED"
            _audit_action(db, action, "ACTION_EXPIRED")
            return action, None

        if not approve:
            action.status = "REJECTED"

            db.add(
                Approval(
                    action_id=action.id,
                    actor_id=auth.user_id,
                    decision="REJECTED",
                    payload_hash=action.payload_hash,
                )
            )

            _audit_action(db, action, "ACTION_REJECTED")
            return action, None

        workflow, payload = _require_execution_scope(
            db,
            action,
        )

        executing = db.scalar(
            select(Action.id)
            .where(
                Action.owner_id == auth.user_id,
                Action.status == "EXECUTING",
            )
            .limit(1)
        )

        if executing is not None:
            raise ApprovalError("ACTION_IN_PROGRESS")

        kind_filter = (
            Action.kind.in_(SHEET_ACTION_KINDS)
            if action.kind in SHEET_ACTION_KINDS
            else Action.kind == action.kind
        )

        unresolved = db.scalar(
            select(Action.id)
            .where(
                Action.owner_id == auth.user_id,
                Action.kind.in_(
                _conflicting_action_kinds(action.kind)
                    ),
                Action.status == "UNKNOWN",
                Action.reconciled_at.is_(None),
            )
            .limit(1)
        )

        if unresolved is not None:
            raise ApprovalError("UNRESOLVED_ACTION")

        if (
            isinstance(payload, EventPayload)
            and payload.start <= now
        ) or (
            isinstance(payload, RescheduleEventPayload)
            and min(
                payload.old_start,
                payload.start,
            ) <= now
        ):
            action.status = "STALE"
            action.error_code = "SLOT_IN_PAST"
            _audit_action(db, action, "ACTION_STALE")
            return action, None

        action.status = "EXECUTING"
        action.claimed_at = now

        db.add(
            Approval(
                action_id=action.id,
                actor_id=auth.user_id,
                decision="APPROVED",
                payload_hash=action.payload_hash,
            )
        )

        _audit_action(db, action, "ACTION_APPROVED")

        claim = _Claim(
            action.id,
            auth.user_id,
            workflow.integration_generation,
            action.payload_hash,
            payload,
        )

    return action, claim


def reject_action(
    auth: AuthContext,
    action_id: UUID,
    request: ApprovalRequest,
) -> Action:
    action, _ = _record_decision(
        auth,
        action_id,
        request,
        approve=False,
    )

    return action


def _verify_claim(
    auth: AuthContext,
    claim: _Claim,
) -> None:
    with _transaction() as db:
        _lock_actor(db, auth)

        action = _get_action(
            db,
            claim.owner_id,
            claim.action_id,
        )

        if auth.user_id != claim.owner_id or action.status != "EXECUTING":
            raise ApprovalError("ACTION_STATE_CHANGED")

        _require_hash(action, claim.payload_hash)

        approval = db.scalar(
            select(Approval.id).where(
                Approval.action_id == action.id,
                Approval.actor_id == claim.owner_id,
                Approval.decision == "APPROVED",
                Approval.payload_hash == claim.payload_hash,
            )
        )

        if approval is None:
            raise ApprovalError("APPROVAL_REQUIRED")

        workflow, payload = _require_execution_scope(
            db,
            action,
        )

        if (
            workflow.integration_generation != claim.generation
            or payload != claim.payload
        ):
            raise ApprovalError("WORKFLOW_SCOPE_CHANGED")

        now = utc_now()

        if action.expires_at <= now:
            raise ApprovalError("APPROVAL_EXPIRED")

        if (
            isinstance(payload, EventPayload)
            and payload.start <= now
        ) or (
            isinstance(payload, RescheduleEventPayload)
            and min(
                payload.old_start,
                payload.start,
            ) <= now
        ):
            raise ApprovalError("SLOT_IN_PAST")


def _finish(
    claim: _Claim,
    status: str,
    error_code: str | None = None,
    provider_id: str | None = None,
) -> Action:
    with _transaction() as db:
        _lock_user(db, claim.owner_id)

        action = _get_action(
            db,
            claim.owner_id,
            claim.action_id,
        )

        if action.status != "EXECUTING":
            raise ApprovalError("ACTION_STATE_CHANGED")

        _require_hash(action, claim.payload_hash)

        action.status = status
        action.error_code = error_code
        action.provider_id = provider_id
        _audit_action(db, action, "ACTION_FINISHED")

    return action


def _slot_is_free(
    claim: _Claim,
    payload: EventPayload,
) -> bool:
    minutes = int((payload.end - payload.start).total_seconds() / 60)

    slot = calendar.check_availability(
        claim.owner_id,
        claim.generation,
        payload.start,
        payload.end,
        minutes,
        payload.timezone,
    )

    if slot is None:
        return False

    try:
        start = datetime.fromisoformat(slot["start"])
        end = datetime.fromisoformat(slot["end"])

    except (KeyError, ValueError, TypeError):
        raise GoogleAPIError("CALENDAR_AVAILABILITY_UNAVAILABLE") from None

    return start == payload.start and end == payload.end


DEFINITE_WRITE_FAILURES = frozenset(
    {
        "GOOGLE_REQUEST_REJECTED",
        "RECONNECT_REQUIRED",
        "GOOGLE_ACCESS_DENIED",
        "GOOGLE_RESOURCE_NOT_FOUND",
        "GOOGLE_RATE_LIMITED",
        "GOOGLE_REFRESH_FAILED",
        "INVALID_REFRESH_RESPONSE",
        "CREDENTIAL_STORE_UNAVAILABLE",
        "MISSING_GOOGLE_SCOPES",
        "SHEET_PRECHECK_FAILED",
    }
)
def _execute_reschedule(
    auth: AuthContext,
    claim: _Claim,
    payload: RescheduleEventPayload,
) -> Action:
    try:
        _verify_claim(auth, claim)

    except ApprovalError as exc:
        return _finish(
            claim,
            "STALE",
            exc.code,
        )

    except Exception:
        return _finish(
            claim,
            "FAILED",
            "PRE_EXECUTION_CHECK_FAILED",
        )

    write_authorized = False

    def before_write():
        nonlocal write_authorized

        _verify_claim(auth, claim)

        write_authorized = True

    try:
        provider_id = calendar.reschedule_event(
            claim.owner_id,
            claim.generation,
            event_id=payload.event_id,
            etag=payload.etag,
            title=payload.title,
            old_start=payload.old_start,
            old_end=payload.old_end,
            start=payload.start,
            end=payload.end,
            timezone_name=payload.timezone,
            before_write=before_write,
        )

    except ApprovalError as exc:
        if not write_authorized:
            return _finish(
                claim,
                "STALE",
                exc.code,
            )

        return _finish(
            claim,
            "UNKNOWN",
            "GOOGLE_WRITE_UNKNOWN",
        )

    except GoogleAPIError as exc:
        code = str(exc)

        if code in {
            "CALENDAR_EVENT_STALE",
            "SLOT_NO_LONGER_AVAILABLE",
        }:
            return _finish(
                claim,
                "STALE",
                code,
            )

        if code in DEFINITE_WRITE_FAILURES:
            return _finish(
                claim,
                "FAILED",
                code,
            )

        if not write_authorized and code != "GOOGLE_WRITE_UNKNOWN":
            if code in {
                "CALENDAR_LOOKUP_FAILED",
                "CALENDAR_AVAILABILITY_UNAVAILABLE",
            }:
                return _finish(
                    claim,
                    "FAILED",
                    code,
                )

            return _finish(
                claim,
                "FAILED",
                "PRE_EXECUTION_CHECK_FAILED",
            )

        return _finish(
            claim,
            "UNKNOWN",
            "GOOGLE_WRITE_UNKNOWN",
        )

    except Exception:
        if not write_authorized:
            return _finish(
                claim,
                "FAILED",
                "PRE_EXECUTION_CHECK_FAILED",
            )

        return _finish(
            claim,
            "UNKNOWN",
            "GOOGLE_WRITE_UNKNOWN",
        )

    if (
        not write_authorized
        or not isinstance(provider_id, str)
        or provider_id != payload.event_id
    ):
        return _finish(
            claim,
            "UNKNOWN",
            "GOOGLE_WRITE_UNKNOWN",
        )

    return _finish(
        claim,
        "SUCCEEDED",
        provider_id=provider_id,
    )


def _execute(
    auth: AuthContext,
    claim: _Claim,
) -> Action:
    payload = claim.payload
    
    if isinstance(payload, RescheduleEventPayload):
        return _execute_reschedule(
            auth,
            claim,
            payload,
        )
    try:
        _verify_claim(auth, claim)
        available = True

        if isinstance(payload, EventPayload):
            available = _slot_is_free(claim, payload)

            if available:
                _verify_claim(auth, claim)

    except ApprovalError as exc:
        return _finish(claim, "STALE", exc.code)

    except Exception:
        return _finish(
            claim,
            "FAILED",
            "PRE_EXECUTION_CHECK_FAILED",
        )

    if not available:
        return _finish(
            claim,
            "STALE",
            "SLOT_NO_LONGER_AVAILABLE",
        )

    try:
        if isinstance(payload, DraftPayload):
            provider_id = gmail.create_draft(
                claim.owner_id,
                claim.generation,
                payload.recipient,
                payload.subject,
                payload.body,
            )

        elif isinstance(payload, EventPayload):
            provider_id = calendar.create_event(
                claim.owner_id,
                claim.generation,
                claim.action_id,
                payload.title,
                payload.start,
                payload.end,
                payload.timezone,
            )

        elif isinstance(payload, AddTaskPayload):
            task = sheets.TaskRow(
                task=payload.task,
                owner=payload.owner,
                status=payload.status,
                due_date=payload.due_date,
            )

            provider_id = sheets.write_task(
                claim.owner_id,
                claim.generation,
                payload.sheet_id,
                payload.row_number,
                task,
                None,
                before_write=lambda: _verify_claim(
                    auth,
                    claim,
                ),
            )

        elif isinstance(payload, UpdateTaskStatusPayload):
            previous = sheets.TaskRow(
                task=payload.previous.task,
                owner=payload.previous.owner,
                status=payload.previous.status,
                due_date=payload.previous.due_date,
            )

            updated = replace(
                previous,
                status=payload.new_status,
            )

            provider_id = sheets.write_task(
                claim.owner_id,
                claim.generation,
                payload.sheet_id,
                payload.row_number,
                updated,
                previous,
                before_write=lambda: _verify_claim(
                    auth,
                    claim,
                ),
            )

        else:
            return _finish(
                claim,
                "FAILED",
                "INVALID_PROPOSAL",
            )

    except ApprovalError as exc:
        return _finish(claim, "STALE", exc.code)

    except GoogleAPIError as exc:
        if str(exc) == "SHEET_STALE":
            return _finish(
                claim,
                "STALE",
                "SHEET_STALE",
            )

        if str(exc) in DEFINITE_WRITE_FAILURES:
            return _finish(claim, "FAILED", str(exc))

        return _finish(
            claim,
            "UNKNOWN",
            "GOOGLE_WRITE_UNKNOWN",
        )

    except Exception:
        return _finish(
            claim,
            "UNKNOWN",
            "GOOGLE_WRITE_UNKNOWN",
        )

    if (
    not isinstance(provider_id, str)
    or not provider_id.strip()
):
        return _finish(
        claim,
        "UNKNOWN",
        "GOOGLE_WRITE_UNKNOWN",
    )

    return _finish(
        claim,
        "SUCCEEDED",
        provider_id=provider_id,
)


def approve_action(
    auth: AuthContext,
    action_id: UUID,
    request: ApprovalRequest,
) -> Action:
    action, claim = _record_decision(
        auth,
        action_id,
        request,
        approve=True,
    )

    if claim is None:
        return action

    # Approval and execution claim have committed before provider I/O.
    return _execute(auth, claim)


EXECUTION_STALE_AFTER = timedelta(minutes=5)


def recover_stale_executions(
    auth: AuthContext,
) -> int:
    with _transaction() as db:
        _lock_actor(db, auth)

        cutoff = utc_now() - EXECUTION_STALE_AFTER

        actions = db.scalars(
            select(Action)
            .where(
                Action.owner_id == auth.user_id,
                Action.status == "EXECUTING",
                Action.claimed_at <= cutoff,
            )
            .with_for_update()
        ).all()

        for action in actions:
            action.status = "UNKNOWN"
            action.error_code = "EXECUTION_UNCONFIRMED"
            _audit_action(db, action, "ACTION_RECOVERED")

        return len(actions)


def _get_unresolved(
    db: DBSession,
    auth: AuthContext,
    action_id: UUID,
    expected_hash: str,
) -> Action:
    _lock_actor(db, auth)

    action = _get_action(
        db,
        auth.user_id,
        action_id,
    )

    if action.status != "UNKNOWN" or action.reconciled_at is not None:
        raise ApprovalError("ACTION_NOT_UNRESOLVED")

    _require_hash(action, expected_hash)

    approval = db.scalar(
        select(Approval.id).where(
            Approval.action_id == action.id,
            Approval.actor_id == auth.user_id,
            Approval.decision == "APPROVED",
            Approval.payload_hash == expected_hash,
        )
    )

    if approval is None:
        raise ApprovalError("APPROVAL_REQUIRED")

    return action


def _calendar_event_matches(
    action_id: UUID,
    event: dict,
    payload: EventPayload,
) -> bool:
    if (
        event.get("id") != action_id.hex
        or event.get("status") != "confirmed"
        or event.get("summary") != payload.title
        or event.get("attendeesOmitted", False) is not False
        or any(
            event.get(key) not in (None, [])
            for key in (
                "attendees",
                "recurrence",
                "attachments",
            )
        )
        or any(
            event.get(key) not in (None, "")
            for key in (
                "recurringEventId",
                "description",
                "location",
            )
        )
        or event.get("conferenceData") not in (None, {})
    ):
        return False

    try:
        start = datetime.fromisoformat(event["start"]["dateTime"])

        end = datetime.fromisoformat(event["end"]["dateTime"])

    except (KeyError, ValueError, TypeError, OverflowError):
        return False

    return (
        start.utcoffset() is not None
        and end.utcoffset() is not None
        and start == payload.start
        and end == payload.end
    )


def reconcile_calendar(
    auth: AuthContext,
    action_id: UUID,
    request: ApprovalRequest,
) -> Action:
    with _transaction() as db:
        action = _get_unresolved(
            db,
            auth,
            action_id,
            request.payload_hash,
        )

        if action.kind != "CALENDAR_EVENT":
            raise ApprovalError("ACTION_NOT_CALENDAR")

        workflow, payload = _require_execution_scope(
            db,
            action,
        )

        generation = workflow.integration_generation

    try:
        event = calendar.get_event(
            auth.user_id,
            generation,
            action_id,
        )

    except GoogleAPIError:
        raise ApprovalError(
            "CALENDAR_LOOKUP_FAILED",
            502,
        ) from None

    matches = event is not None and _calendar_event_matches(
        action_id,
        event,
        payload,
    )

    with _transaction() as db:
        action = _get_unresolved(
            db,
            auth,
            action_id,
            request.payload_hash,
        )

        workflow, current = _require_execution_scope(
            db,
            action,
        )

        if workflow.integration_generation != generation or current != payload:
            raise ApprovalError("WORKFLOW_SCOPE_CHANGED")

        if matches:
            action.status = "SUCCEEDED"
            action.provider_id = action.id.hex
            action.error_code = None
            action.reconciled_at = utc_now()

        else:
            action.error_code = (
                "CALENDAR_EVENT_NOT_FOUND"
                if event is None
                else "CALENDAR_EVENT_MISMATCH"
            )
        _audit_action(db, action, "ACTION_RECONCILED")

    return action


def acknowledge_unknown(
    auth: AuthContext,
    action_id: UUID,
    request: ManualReconciliationRequest,
) -> Action:
    if request.inspected is not True:
        raise ApprovalError("INSPECTION_REQUIRED")

    with _transaction() as db:
        action = _get_unresolved(
            db,
            auth,
            action_id,
            request.payload_hash,
        )

        # Human acknowledgement is not proof that Google created the resource.
        action.reconciled_at = utc_now()
        _audit_action(db, action, "ACTION_ACKNOWLEDGED")

    return action
