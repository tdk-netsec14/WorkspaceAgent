import re
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

from app.tools.calendar import validate_window
from app.tools.gmail import validate_draft_content, validate_recipient
from app.tools.google import GoogleAPIError
from app.tools.sheets import SHEET_ID, parse_sheet_url


def _parse_datetime(value: object) -> datetime:
    try:
        if (
            isinstance(value, str)
            and "T" in value
            and len(value) <= 64
        ):
            value = datetime.fromisoformat(value)

        if (
            not isinstance(value, datetime)
            or value.utcoffset() is None
        ):
            raise ValueError

        return value.astimezone(timezone.utc)

    except (ValueError, OverflowError):
        raise ValueError(
            "Use an ISO datetime with an explicit offset"
        ) from None


def _validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError("Invalid timezone") from None

    return value


def _validate_recipient(value: str) -> str:
    try:
        return validate_recipient(value)
    except GoogleAPIError:
        raise ValueError("Invalid single recipient") from None


UTCDateTime = Annotated[
    AwareDatetime,
    BeforeValidator(_parse_datetime),
]

TimezoneName = Annotated[
    str,
    Field(min_length=1, max_length=100),
    AfterValidator(_validate_timezone),
]

Recipient = Annotated[
    str,
    Field(min_length=1, max_length=254),
    AfterValidator(_validate_recipient),
]

DurationMinutes = Annotated[
    StrictInt,
    Field(ge=15, le=120),
]


class StrictModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        hide_input_in_errors=True,
    )


def validate_calendar_fields(
    start: datetime | None,
    end: datetime | None,
    duration: int | None,
) -> None:
    if start is None or end is None or duration is None:
        raise ValueError(
            "Calendar window and duration are required"
        )

    try:
        start, end = validate_window(start, end)
    except GoogleAPIError:
        raise ValueError("Invalid calendar window") from None

    if end - start < timedelta(minutes=duration):
        raise ValueError(
            "Calendar window is shorter than the requested duration"
        )

def validate_listing_fields(
    enabled: bool,
    start: datetime | None,
    end: datetime | None,
) -> None:
    if not enabled:
        if start is not None or end is not None:
            raise ValueError(
                "Calendar list fields require listing permission"
            )
        return

    if start is None or end is None:
        raise ValueError("Calendar listing window is required")

    if not timedelta(0) < end - start <= timedelta(days=7):
        raise ValueError(
            "Calendar listing window must be at most seven days"
        )


class WorkflowRequest(StrictModel):
    request_id: UUID
    request: str = Field(min_length=1, max_length=2000)
    confirmed: StrictBool

    sheet_url: str | None = Field(
        default=None,
        min_length=1,
        max_length=2048,
    )

    allow_draft: StrictBool = False
    allow_event: StrictBool = False

    allow_add_task: StrictBool = False
    allow_update_task_status: StrictBool = False
    allow_list_events: StrictBool = False
    allow_reschedule_event: StrictBool = False
    calendar_list_start: UTCDateTime | None = None
    calendar_list_end: UTCDateTime | None = None

    recipient: Recipient | None = None
    timezone: TimezoneName

    window_start: UTCDateTime | None = None
    window_end: UTCDateTime | None = None
    duration_minutes: DurationMinutes | None = None

    @field_validator("request")
    @classmethod
    def validate_request(cls, value: str) -> str:
        if not value.strip() or not all(
            char.isprintable() or char in "\n\t"
            for char in value
        ):
            raise ValueError("Invalid request text")

        return value.strip()

    @field_validator("sheet_url")
    @classmethod
    def validate_sheet_url(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        try:
            parse_sheet_url(value)
        except GoogleAPIError:
            raise ValueError(
                "Invalid Google Sheets URL"
            ) from None

        return value

    @model_validator(mode="after")
    def validate_permissions(self) -> Self:
        if not self.confirmed:
            raise ValueError(
                "Confirm the workflow scope before starting"
            )

        if (
            self.sheet_url is None
            and not self.allow_draft
            and not self.allow_event
            and not self.allow_list_events
        ):
            raise ValueError("Select at least one workspace capability")

        if (
            self.allow_add_task or self.allow_update_task_status
        ) and self.sheet_url is None:
            raise ValueError("Spreadsheet writes require a spreadsheet")

        if self.allow_reschedule_event and not self.allow_list_events:
            raise ValueError(
                "Rescheduling requires calendar listing permission"
            )

        validate_listing_fields(
            self.allow_list_events,
            self.calendar_list_start,
            self.calendar_list_end,
        )

        if self.allow_draft != (self.recipient is not None):
            raise ValueError(
                "Provide a recipient only when drafts are enabled"
            )

        fields = (
            self.window_start,
            self.window_end,
            self.duration_minutes,
        )

        if self.allow_event:
            validate_calendar_fields(*fields)
        elif any(value is not None for value in fields):
            raise ValueError("Calendar fields require event permission")

        return self


class EmptyArguments(StrictModel):
    pass


class DraftArguments(StrictModel):
    subject: str = Field(min_length=1, max_length=160)
    body: str = Field(min_length=1, max_length=4000)

    @model_validator(mode="after")
    def validate_content(self) -> Self:
        try:
            validate_draft_content(self.subject, self.body)
        except GoogleAPIError as exc:
            raise ValueError(str(exc)) from None

        return self


class EventArguments(StrictModel):
    title: str = Field(min_length=1, max_length=120)
    start: UTCDateTime
    end: UTCDateTime

    @model_validator(mode="after")
    def validate_event(self) -> Self:
        seconds = (self.end - self.start).total_seconds()

        if not self.title.strip() or not self.title.isprintable():
            raise ValueError("Invalid event title")

        if not 900 <= seconds <= 7200 or seconds % 60:
            raise ValueError("Invalid event duration")

        return self


class DraftPayload(DraftArguments):
    recipient: Recipient


class EventPayload(EventArguments):
    calendar_id: Literal["primary"]
    timezone: TimezoneName

def _clean_task_text(value: str) -> str:
    if not value.strip() or not value.isprintable():
        raise ValueError("Invalid task text")
    return value.strip()


def _parse_task_date(value: object) -> date:
    if type(value) is date:
        return value

    if isinstance(value, str) and re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value
    ):
        return date.fromisoformat(value)

    raise ValueError("Use YYYY-MM-DD")


TaskName = Annotated[
    str,
    Field(strict=True, min_length=1, max_length=200),
    AfterValidator(_clean_task_text),
]

TaskOwner = Annotated[
    str,
    Field(strict=True, min_length=1, max_length=100),
    AfterValidator(_clean_task_text),
]

TaskDate = Annotated[
    date,
    BeforeValidator(_parse_task_date),
]

TaskStatus = Literal[
    "Pending",
    "In progress",
    "Completed",
]

SpreadsheetId = Annotated[
    str,
    Field(strict=True, pattern=rf"^{SHEET_ID}$"),
]

CalendarEventId = Annotated[
    str,
    Field(strict=True, pattern=r"^[A-Za-z0-9_-]{1,1024}$"),
]

EventETag = Annotated[
    str,
    Field(
        strict=True,
        max_length=256,
        pattern=r'^"[\x21\x23-\x7E]+"$',
    ),
]


class AddTaskArguments(StrictModel):
    task: TaskName
    owner: TaskOwner
    due_date: TaskDate


class UpdateTaskStatusArguments(StrictModel):
    task: TaskName
    new_status: TaskStatus


class RescheduleEventArguments(StrictModel):
    event_id: CalendarEventId
    start: UTCDateTime


class AddTaskPayload(AddTaskArguments):
    sheet_id: SpreadsheetId
    row_number: Annotated[StrictInt, Field(ge=2, le=51)]
    status: Literal["Pending"]


class TaskSnapshot(AddTaskArguments):
    status: TaskStatus


class UpdateTaskStatusPayload(StrictModel):
    sheet_id: SpreadsheetId
    row_number: Annotated[StrictInt, Field(ge=2, le=51)]
    previous: TaskSnapshot
    new_status: TaskStatus

    @model_validator(mode="after")
    def validate_change(self) -> Self:
        if self.previous.status == self.new_status:
            raise ValueError("Task status is unchanged")

        return self


class RescheduleEventPayload(RescheduleEventArguments):
    calendar_id: Literal["primary"]
    timezone: TimezoneName

    title: Annotated[
        str,
        Field(strict=True, min_length=1, max_length=120),
        AfterValidator(_clean_task_text),
    ]

    etag: EventETag
    old_start: UTCDateTime
    old_end: UTCDateTime
    end: UTCDateTime

    @model_validator(mode="after")
    def validate_change(self) -> Self:
        duration = self.old_end - self.old_start
        seconds = duration.total_seconds()

        if not 900 <= seconds <= 7200 or seconds % 60:
            raise ValueError("Invalid event duration")

        if (
            self.end - self.start != duration
            or self.start == self.old_start
        ):
            raise ValueError(
                "Rescheduling must preserve duration "
                "and change the start time"
            )

        return self


class ApprovalRequest(StrictModel):
    payload_hash: str = Field(
        min_length=64,
        max_length=64,
        pattern=r"^[0-9a-f]{64}$",
    )

class ManualReconciliationRequest(ApprovalRequest):
    inspected: StrictBool

    @model_validator(mode="after")
    def require_inspection(self) -> Self:
        if not self.inspected:
            raise ValueError(
                "Confirm manual inspection before acknowledging uncertainty"
            )

        return self

class ActionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workflow_id: UUID
    kind: str
    payload: dict
    payload_hash: str
    status: str
    expires_at: datetime
    claimed_at: datetime | None
    provider_id: str | None
    error_code: str | None
    reconciled_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AuditView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    event: str
    action_id: UUID | None
    tool_name: str | None
    reason_code: str | None
    latency_ms: int | None
    details: dict
    created_at: datetime


class WorkflowSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    request_id: UUID
    request: str
    status: str
    created_at: datetime
    updated_at: datetime


class WorkflowDetail(WorkflowSummary):
    manifest: dict
    result: dict | None
    actions: list[ActionView]
    audit_events: list[AuditView]
    audit_events_truncated: bool

class ApprovalInboxItem(BaseModel):
    action: ActionView
    workflow: WorkflowSummary

ActionPayload = DraftPayload | EventPayload | AddTaskPayload | UpdateTaskStatusPayload
