from datetime import datetime, timezone
from typing import Literal, Self

from pydantic import Field, model_validator

from app.schemas import (
    DurationMinutes,
    Recipient,
    StrictModel,
    TimezoneName,
    UTCDateTime,
    WorkflowRequest,
    validate_calendar_fields,
)
from app.tools.sheets import SHEET_ID, SHEET_RANGE, parse_sheet_url


ToolName = Literal[
    "read_sheet",
    "analyse_tasks",
    "check_availability",
    "propose_draft",
    "propose_event",
]


def allowed_tools(
    allow_draft: bool,
    allow_event: bool,
) -> tuple[ToolName, ...]:
    tools: list[ToolName] = [
        "read_sheet",
        "analyse_tasks",
    ]

    if allow_event:
        tools.append("check_availability")

    if allow_draft:
        tools.append("propose_draft")

    if allow_event:
        tools.append("propose_event")

    return tuple(tools)


class ActionManifest(StrictModel):
    allowed_tools: tuple[ToolName, ...]

    sheet_id: str = Field(
        pattern=rf"^{SHEET_ID}$",
        min_length=1,
        max_length=128,
    )

    sheet_range: Literal["Tasks!A1:D51"] = SHEET_RANGE

    recipient: Recipient | None = None
    calendar_id: Literal["primary"] | None = None
    timezone: TimezoneName

    window_start: UTCDateTime | None = None
    window_end: UTCDateTime | None = None
    duration_minutes: DurationMinutes | None = None

    @model_validator(mode="after")
    def validate_scope(self) -> Self:
        has_calendar = self.calendar_id == "primary"

        fields = (
            self.window_start,
            self.window_end,
            self.duration_minutes,
        )

        if has_calendar:
            validate_calendar_fields(*fields)

        elif any(value is not None for value in fields):
            raise ValueError("Calendar scope is inconsistent")

        expected = allowed_tools(
            self.recipient is not None,
            has_calendar,
        )

        if self.allowed_tools != expected:
            raise ValueError(
                "Tool permissions do not match resource scope"
            )

        return self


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

    return ActionManifest(
        allowed_tools=allowed_tools(
            request.allow_draft,
            request.allow_event,
        ),
        sheet_id=parse_sheet_url(request.sheet_url),
        recipient=request.recipient,
        calendar_id="primary" if request.allow_event else None,
        timezone=request.timezone,
        window_start=request.window_start,
        window_end=request.window_end,
        duration_minutes=request.duration_minutes,
    )