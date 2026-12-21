from datetime import datetime, timezone
from typing import Literal, Self

from pydantic import Field, model_validator, model_serializer

from app.schemas import (
    DurationMinutes,
    Recipient,
    StrictModel,
    TimezoneName,
    UTCDateTime,
    WorkflowRequest,
    validate_calendar_fields,
    validate_listing_fields,
)
from app.tools.sheets import SHEET_ID, SHEET_RANGE, parse_sheet_url


ToolName = Literal[
    "read_sheet",
    "analyse_tasks",
    "check_availability",
    "propose_draft",
    "propose_event",
    "propose_add_task",
    "propose_update_task_status",
    "list_events",
    "propose_reschedule_event",
]


def allowed_tools(
    allow_draft: bool,
    allow_event: bool,
    *,
    allow_sheet: bool,
    allow_add_task: bool = False,
    allow_update_task_status: bool = False,
    allow_list_events: bool = False,
    allow_reschedule_event: bool = False,
) -> tuple[ToolName, ...]:
    tools: list[ToolName] = []

    if allow_sheet:
        tools.extend(["read_sheet", "analyse_tasks"])

    if allow_event:
        tools.append("check_availability")

    if allow_draft:
        tools.append("propose_draft")

    if allow_event:
        tools.append("propose_event")

    if allow_add_task:
        if not allow_sheet:
            raise ValueError("Spreadsheet scope required")
        tools.append("propose_add_task")

    if allow_update_task_status:
        if not allow_sheet:
            raise ValueError("Spreadsheet scope required")
        tools.append("propose_update_task_status")

    if allow_list_events:
        tools.append("list_events")

    if allow_reschedule_event:
        if not allow_list_events:
            raise ValueError("Calendar listing scope required")
        tools.append("propose_reschedule_event")

    return tuple(tools)


class ActionManifest(StrictModel):
    allowed_tools: tuple[ToolName, ...]

    sheet_id: str | None = Field(
        default=None,
        pattern=rf"^{SHEET_ID}$",
        min_length=1,
        max_length=128,
    )

    sheet_range: Literal["Tasks!A1:D51"] | None = None
    recipient: Recipient | None = None
    calendar_id: Literal["primary"] | None = None
    timezone: TimezoneName

    window_start: UTCDateTime | None = None
    window_end: UTCDateTime | None = None
    duration_minutes: DurationMinutes | None = None

    calendar_list_start: UTCDateTime | None = None
    calendar_list_end: UTCDateTime | None = None

    @property
    def requires_sheet_write(self) -> bool:
        return bool({
            "propose_add_task",
            "propose_update_task_status",
        }.intersection(self.allowed_tools))

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        has_sheet = self.sheet_id is not None
        has_calendar = self.calendar_id == "primary"

        allow_event = "propose_event" in self.allowed_tools
        allow_list = "list_events" in self.allowed_tools

        if has_sheet != (self.sheet_range is not None):
            raise ValueError("Spreadsheet scope is inconsistent")

        if has_calendar != (allow_event or allow_list):
            raise ValueError("Calendar scope is inconsistent")

        fields = (
            self.window_start,
            self.window_end,
            self.duration_minutes,
        )

        if allow_event:
            validate_calendar_fields(*fields)
        elif any(value is not None for value in fields):
            raise ValueError("Calendar scope is inconsistent")

        validate_listing_fields(
            allow_list,
            self.calendar_list_start,
            self.calendar_list_end,
        )

        expected = allowed_tools(
            self.recipient is not None,
            allow_event,
            allow_sheet=has_sheet,
            allow_add_task=(
                "propose_add_task" in self.allowed_tools
            ),
            allow_update_task_status=(
                "propose_update_task_status" in self.allowed_tools
            ),
            allow_list_events=allow_list,
            allow_reschedule_event=(
                "propose_reschedule_event" in self.allowed_tools
            ),
        )

        if not expected:
            raise ValueError(
                "Select at least one workspace capability"
            )

        if self.allowed_tools != expected:
            raise ValueError(
                "Tool permissions do not match resource scope"
            )

        return self

    @model_serializer(mode="wrap")
    def serialize_scope(self, handler):
        snapshot = handler(self)

        # Preserve the serialized shape of existing manifests.
        if "list_events" not in self.allowed_tools:
            snapshot.pop("calendar_list_start", None)
            snapshot.pop("calendar_list_end", None)

        return snapshot


def build_manifest(
    request: WorkflowRequest,
    *,
    now: datetime | None = None,
) -> ActionManifest:
    now = now if now is not None else datetime.now(timezone.utc)

    if now.utcoffset() is None:
        raise ValueError("Clock must be timezone-aware")

    if (
        request.window_start is not None
        and request.window_start < now
    ):
        raise ValueError("CALENDAR_WINDOW_IN_PAST")

    if (
        request.calendar_list_end is not None
        and request.calendar_list_end <= now
    ):
        raise ValueError("CALENDAR_LIST_WINDOW_IN_PAST")

    sheet_id = (
        parse_sheet_url(request.sheet_url)
        if request.sheet_url is not None
        else None
    )

    return ActionManifest(
        allowed_tools=allowed_tools(
            request.allow_draft,
            request.allow_event,
            allow_sheet=sheet_id is not None,
            allow_add_task=request.allow_add_task,
            allow_update_task_status=(
                request.allow_update_task_status
            ),
            allow_list_events=request.allow_list_events,
            allow_reschedule_event=(
                request.allow_reschedule_event
            ),
        ),
        sheet_id=sheet_id,
        sheet_range=(
            SHEET_RANGE if sheet_id is not None else None
        ),
        recipient=request.recipient,
        calendar_id=(
            "primary"
            if request.allow_event or request.allow_list_events
            else None
        ),
        timezone=request.timezone,
        window_start=request.window_start,
        window_end=request.window_end,
        duration_minutes=request.duration_minutes,
        calendar_list_start=request.calendar_list_start,
        calendar_list_end=request.calendar_list_end,
    )