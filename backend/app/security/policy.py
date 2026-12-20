import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.agent.registry import REGISTRY
from app.db import SessionLocal
from app.models import Integration, Workflow
from app.schemas import (
    DraftPayload,
    EventPayload,
    StrictModel,
    UTCDateTime,
)
from app.schemas import RescheduleEventPayload
from app.schemas import (
    ActionPayload,
    AddTaskPayload,
    UpdateTaskStatusPayload,
)
from app.security.manifest import ActionManifest
from app.tools import calendar, sheets
from app.tools.analysis import analyse_tasks
from app.tools.google import GoogleAPIError, has_google_scopes
from app.tools.sheets import TaskRow


class PolicyDenied(Exception):
    pass


@dataclass
class ToolContext:
    workflow_id: UUID
    owner_id: UUID
    generation: UUID
    manifest: ActionManifest = field(repr=False)
    tasks: list[TaskRow] | None = field(default=None, repr=False)
    slot: tuple[datetime, datetime] | None = None
    completed: set[str] = field(default_factory=set)
    calendar_events: dict[str, calendar.ListedEvent] = field(
        default_factory=dict,
        repr=False,
    )
    reschedule_candidates: dict[str, calendar.ListedEvent] | None = field(
        default=None,
        repr=False,
    )


@dataclass(frozen=True)
class ToolResult:
    result: dict
    proposal: ActionPayload | RescheduleEventPayload | None = field(
        default=None,
        repr=False,
    )


def _load_scope(
    workflow_id: UUID,
    owner_id: UUID,
) -> tuple[UUID, ActionManifest]:
    try:
        with SessionLocal() as db:
            row = db.execute(
                select(
                    Workflow.integration_generation,
                    Workflow.manifest,
                    Integration.granted_scopes,
                )
                .select_from(Workflow)
                .join(
                    Integration,
                    Integration.user_id == Workflow.owner_id,
                )
                .where(
                    Workflow.id == workflow_id,
                    Workflow.owner_id == owner_id,
                    Workflow.status == "RUNNING",
                    Integration.is_active.is_(True),
                    Integration.generation
                    == Workflow.integration_generation,
                    Integration.encrypted_tokens.is_not(None),
                    Integration.encrypted_tokens != "",
                )
            ).one_or_none()

        if row is None:
            raise PolicyDenied("WORKFLOW_NOT_AUTHORIZED")

        generation, snapshot, scopes = row

        manifest = ActionManifest.model_validate(snapshot)

        if not has_google_scopes(
            scopes,
            require_sheet_write=manifest.requires_sheet_write,
        ):
            raise PolicyDenied("MISSING_GOOGLE_SCOPES")

        return generation, manifest

    except SQLAlchemyError:
        raise PolicyDenied("POLICY_STORAGE_UNAVAILABLE") from None

    except ValidationError:
        raise PolicyDenied("INVALID_MANIFEST") from None


def load_context(
    workflow_id: UUID,
    owner_id: UUID,
) -> ToolContext:
    generation, manifest = _load_scope(workflow_id, owner_id)

    return ToolContext(
        workflow_id,
        owner_id,
        generation,
        manifest,
    )


def _unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}

    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")

        result[key] = value

    return result


def _validate_arguments(
    schema: type[StrictModel],
    arguments: str,
) -> StrictModel:
    if not isinstance(arguments, str) or len(arguments) > 64_000:
        raise PolicyDenied("INVALID_ARGUMENTS")

    try:
        data = json.loads(
            arguments,
            object_pairs_hook=_unique_object,
        )

        return schema.model_validate(data)

    except (ValueError, TypeError, RecursionError):
        raise PolicyDenied("INVALID_ARGUMENTS") from None


class _Slot(StrictModel):
    start: UTCDateTime
    end: UTCDateTime


def _validate_event_window(
    manifest: ActionManifest,
    start: datetime,
    end: datetime,
) -> None:
    if (
        manifest.window_start is None
        or manifest.window_end is None
        or manifest.duration_minutes is None
        or start < manifest.window_start
        or end > manifest.window_end
        or end - start
        != timedelta(minutes=manifest.duration_minutes)
    ):
        raise PolicyDenied("EVENT_OUT_OF_SCOPE")


def validate_action_scope(
    manifest: ActionManifest,
    kind: str,
    payload: dict,
) -> ActionPayload | RescheduleEventPayload:
    try:
        if kind == "GMAIL_DRAFT":
            if "propose_draft" not in manifest.allowed_tools:
                raise PolicyDenied("ACTION_NOT_ALLOWED")

            draft = DraftPayload.model_validate(payload)

            if draft.recipient != manifest.recipient:
                raise PolicyDenied("RECIPIENT_OUT_OF_SCOPE")

            return draft

        if kind == "CALENDAR_EVENT":
            if "propose_event" not in manifest.allowed_tools:
                raise PolicyDenied("ACTION_NOT_ALLOWED")

            event = EventPayload.model_validate(payload)

            if (
                manifest.calendar_id != event.calendar_id
                or manifest.timezone != event.timezone
            ):
                raise PolicyDenied("EVENT_OUT_OF_SCOPE")

            _validate_event_window(
                manifest,
                event.start,
                event.end,
            )

            return event

        if kind == "SHEET_ADD_TASK":
            if "propose_add_task" not in manifest.allowed_tools:
                raise PolicyDenied("ACTION_NOT_ALLOWED")

            addition = AddTaskPayload.model_validate(payload)

            if (
                addition.sheet_id != manifest.sheet_id
                or manifest.sheet_range != sheets.SHEET_RANGE
            ):
                raise PolicyDenied("SHEET_OUT_OF_SCOPE")

            return addition

        if kind == "SHEET_UPDATE_STATUS":
            if "propose_update_task_status" not in manifest.allowed_tools:
                raise PolicyDenied("ACTION_NOT_ALLOWED")

            modification = UpdateTaskStatusPayload.model_validate(payload)

            if (
                modification.sheet_id != manifest.sheet_id
                or manifest.sheet_range != sheets.SHEET_RANGE
            ):
                raise PolicyDenied("SHEET_OUT_OF_SCOPE")

            return modification

        if kind == "CALENDAR_RESCHEDULE":
            if (
                "propose_reschedule_event" not in manifest.allowed_tools
                or "list_events" not in manifest.allowed_tools
            ):
                raise PolicyDenied("ACTION_NOT_ALLOWED")

            event = RescheduleEventPayload.model_validate(payload)

            if (
                event.calendar_id != manifest.calendar_id
                or event.timezone != manifest.timezone
                or len(event.event_id) > 255
                or manifest.calendar_list_start is None
                or manifest.calendar_list_end is None
                or event.old_start < manifest.calendar_list_start
                or event.old_end > manifest.calendar_list_end
                or event.start < manifest.calendar_list_start
                or event.end > manifest.calendar_list_end
            ):
                raise PolicyDenied("EVENT_OUT_OF_SCOPE")

            try:
                calendar.validate_reschedule_times(
                    event.old_start,
                    event.old_end,
                    event.start,
                    event.end,
                )

            except GoogleAPIError as exc:
                raise PolicyDenied(str(exc)) from None

            return event

        raise PolicyDenied("ACTION_NOT_ALLOWED")

    except ValidationError:
        raise PolicyDenied("INVALID_ACTION_PAYLOAD") from None


def _run_tool(
    context: ToolContext,
    name: str,
    args: StrictModel,
    now: datetime,
) -> ToolResult:
    manifest = context.manifest

    if name == "read_sheet":
        if manifest.sheet_id is None or manifest.sheet_range is None:
            raise PolicyDenied("TOOL_NOT_ALLOWED")

        context.tasks = sheets.read_sheet(
        context.owner_id,
        context.generation,
        manifest.sheet_id,
        )

        return ToolResult({
            "status": "OK",
            "data": {"row_count": len(context.tasks)},
        })

    if name == "analyse_tasks":
        if context.tasks is None:
            raise PolicyDenied("PREREQUISITE_MISSING")

        today = now.astimezone(
            ZoneInfo(manifest.timezone)
        ).date()

        summary = analyse_tasks(context.tasks, today)

        return ToolResult({
            "status": "OK",
            "data": summary,
            "data_is_untrusted": True,
        })

    if name == "check_availability":
        if manifest.window_start <= now:
            raise PolicyDenied("CALENDAR_WINDOW_IN_PAST")

        slot = calendar.check_availability(
            context.owner_id,
            context.generation,
            manifest.window_start,
            manifest.window_end,
            manifest.duration_minutes,
            manifest.timezone,
        )

        context.slot = None

        if slot is not None:
            try:
                candidate = _Slot.model_validate(slot)

                _validate_event_window(
                    manifest,
                    candidate.start,
                    candidate.end,
                )

            except (ValidationError, PolicyDenied):
                raise GoogleAPIError(
                    "CALENDAR_AVAILABILITY_UNAVAILABLE"
                ) from None

            context.slot = (
                candidate.start,
                candidate.end,
            )

            zone = ZoneInfo(manifest.timezone)

            slot = {
                "start": candidate.start.astimezone(
                    zone
                ).isoformat(),
                "end": candidate.end.astimezone(
                    zone
                ).isoformat(),
            }

        return ToolResult({
            "status": "OK",
            "data": {"slot": slot},
        })
    if name == "list_events":
        if (
        manifest.calendar_id != "primary"
        or manifest.calendar_list_start is None
        or manifest.calendar_list_end is None
    ):
            raise PolicyDenied("TOOL_NOT_ALLOWED")

        if manifest.calendar_list_end <= now:
            raise PolicyDenied(
            "CALENDAR_LIST_WINDOW_IN_PAST"
        )

        start = max(
            manifest.calendar_list_start,
            now,
    )

        events, truncated = calendar.list_events(
            context.owner_id,
            context.generation,
            start,
            manifest.calendar_list_end,
            manifest.timezone,
    )
        context.reschedule_candidates = (
            None
            if truncated
            else {
                event.event_id: event
                for event in events
            }
        )

        context.calendar_events = {
        event.event_id: event
        for event in events
        }

        return ToolResult({
            "status": "OK",
            "data": {
                "events": [
                event.public()
                for event in events
                ],
                "truncated": truncated,
            },
            "data_is_untrusted": True,
        })

    if name == "propose_add_task":
        if context.tasks is None:
            raise PolicyDenied("PREREQUISITE_MISSING")

        if len(context.tasks) >= 50:
            raise PolicyDenied("SHEET_FULL")

        if sheets.matching_tasks(
            context.tasks,
            args.task,
        ):
            raise PolicyDenied("TASK_ALREADY_EXISTS")

        payload = validate_action_scope(
            manifest,
            "SHEET_ADD_TASK",
            {
                **args.model_dump(mode="json"),
                "sheet_id": manifest.sheet_id,
                "row_number": len(context.tasks) + 2,
                "status": "Pending",
            },
        )

        return ToolResult(
            {"status": "PROPOSAL_READY"},
            payload,
        )

    if name == "propose_update_task_status":
        if context.tasks is None:
            raise PolicyDenied("PREREQUISITE_MISSING")

        matches = sheets.matching_tasks(
            context.tasks,
            args.task,
        )

        if not matches:
            raise PolicyDenied("TASK_NOT_FOUND")

        if len(matches) != 1:
            raise PolicyDenied("TASK_AMBIGUOUS")

        row_number, previous = matches[0]

        if previous.status == args.new_status:
            raise PolicyDenied("TASK_STATUS_UNCHANGED")

        payload = validate_action_scope(
            manifest,
            "SHEET_UPDATE_STATUS",
            {
                "sheet_id": manifest.sheet_id,
                "row_number": row_number,
                "previous": asdict(previous),
                "new_status": args.new_status,
            },
        )

        return ToolResult(
            {"status": "PROPOSAL_READY"},
            payload,
        )

    if name == "propose_draft":
        payload = validate_action_scope(
            manifest,
            "GMAIL_DRAFT",
            {
                **args.model_dump(mode="json"),
                "recipient": manifest.recipient,
            },
        )

        return ToolResult(
            {"status": "PROPOSAL_READY"},
            payload,
        )

    if name == "propose_event":
        if context.slot is None:
            raise PolicyDenied("NO_AVAILABLE_SLOT")

        payload = validate_action_scope(
            manifest,
            "CALENDAR_EVENT",
            {
                **args.model_dump(mode="json"),
                "calendar_id": manifest.calendar_id,
                "timezone": manifest.timezone,
            },
        )

        if (payload.start, payload.end) != context.slot:
            raise PolicyDenied("SLOT_MISMATCH")

        if payload.start <= now:
            raise PolicyDenied("SLOT_IN_PAST")

        return ToolResult(
            {"status": "PROPOSAL_READY"},
            payload,
        )
    if name == "propose_reschedule_event":
        if context.reschedule_candidates is None:
            raise PolicyDenied("CALENDAR_LIST_INCOMPLETE")

        event = context.reschedule_candidates.get(
            args.event_id
        )

        if event is None:
            raise PolicyDenied("EVENT_NOT_LISTED")

        if (
            not event.reschedulable
            or event.all_day
            or event.status != "confirmed"
            or event.etag is None
        ):
            raise PolicyDenied("EVENT_NOT_RESCHEDULABLE")

        try:
            original = _Slot.model_validate({
                "start": event.start,
                "end": event.end,
            })

            end = args.start + (
                original.end - original.start
            )

        except (ValidationError, OverflowError):
            raise PolicyDenied("INVALID_ACTION_PAYLOAD") from None

        payload = validate_action_scope(
            manifest,
            "CALENDAR_RESCHEDULE",
            {
                "event_id": event.event_id,
                "title": event.title,
                "etag": event.etag,
                "old_start": original.start,
                "old_end": original.end,
                "start": args.start,
                "end": end,
                "calendar_id": manifest.calendar_id,
                "timezone": manifest.timezone,
            },
        )

        if min(payload.old_start, payload.start) <= now:
            raise PolicyDenied("SLOT_IN_PAST")

        if not calendar.reschedule_slot_is_free(
            context.owner_id,
            context.generation,
            payload.old_start,
            payload.old_end,
            payload.start,
            payload.end,
            payload.timezone,
        ):
            raise PolicyDenied("SLOT_NO_LONGER_AVAILABLE")

        return ToolResult(
            {"status": "PROPOSAL_READY"},
            payload,
        )

    raise PolicyDenied("TOOL_NOT_ALLOWED")


SAFE_READ_ERRORS = frozenset(
    {
        "RECONNECT_REQUIRED",
        "CREDENTIAL_STORE_UNAVAILABLE",
        "GOOGLE_REFRESH_FAILED",
        "INVALID_REFRESH_RESPONSE",
        "GOOGLE_ACCESS_DENIED",
        "GOOGLE_RATE_LIMITED",
        "GOOGLE_RESOURCE_NOT_FOUND",
        "GOOGLE_REQUEST_REJECTED",
        "SHEET_LAYOUT_UNAVAILABLE",
        "SHEET_NOT_FOUND",
        "INVALID_SHEET_HEADERS",
        "SHEET_TOO_LARGE",
        "INVALID_TASK_ROW",
        "TASK_FIELD_TOO_LONG",
        "INVALID_TASK_STATUS",
        "INVALID_DUE_DATE",
        "INVALID_SHEET_RESPONSE",
        "CALENDAR_AVAILABILITY_UNAVAILABLE",
        "CALENDAR_LIST_FAILED",
        "INVALID_CALENDAR_LIST_WINDOW",
        "INVALID_TIMEZONE",
    }
)


def dispatch_tool(
    context: ToolContext,
    name: str,
    arguments: str,
    *,
    now: datetime | None = None,
) -> ToolResult:
    try:
        if (
            not isinstance(name, str)
            or name not in REGISTRY
            or name not in context.manifest.allowed_tools
        ):
            raise PolicyDenied("TOOL_NOT_ALLOWED")

        spec = REGISTRY[name]

        args = _validate_arguments(
            spec.schema,
            arguments,
        )

        generation, manifest = _load_scope(
            context.workflow_id,
            context.owner_id,
        )

        if (
            generation != context.generation
            or manifest != context.manifest
        ):
            raise PolicyDenied("WORKFLOW_SCOPE_CHANGED")

        required = set(spec.requires)

        # A draft only depends on task analysis when a sheet is in scope.
        if name == "propose_draft" and manifest.sheet_id is not None:
            required.add("analyse_tasks")

        if not required.issubset(context.completed):
            raise PolicyDenied("PREREQUISITE_MISSING")

        if name in context.completed:
            raise PolicyDenied("TOOL_ALREADY_COMPLETED")

        now = now if now is not None else datetime.now(timezone.utc)

        if now.utcoffset() is None:
            raise PolicyDenied("INVALID_CLOCK")

        result = _run_tool(
            context,
            name,
            args,
            now,
        )

        context.completed.add(name)

        return result

    except PolicyDenied as exc:
        return ToolResult({
            "status": "BLOCKED",
            "reason_code": str(exc),
        })

    except GoogleAPIError as exc:
        code = (
            str(exc)
            if str(exc) in SAFE_READ_ERRORS
            else "GOOGLE_READ_FAILED"
        )

        return ToolResult({
            "status": "FAILED",
            "reason_code": code,
        })
