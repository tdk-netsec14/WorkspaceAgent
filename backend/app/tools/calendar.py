import httpx
from datetime import datetime, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.tools.google import (
    GoogleAPIError,
    get_google_access_token,
    post_google_json,
)


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("An aware datetime is required")

    return value.astimezone(timezone.utc)


def _zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (TypeError, ValueError, ZoneInfoNotFoundError):
        raise GoogleAPIError("INVALID_TIMEZONE") from None


def validate_window(
    start: datetime,
    end: datetime,
) -> tuple[datetime, datetime]:
    try:
        start, end = _utc(start), _utc(end)
    except ValueError:
        raise GoogleAPIError("INVALID_CALENDAR_WINDOW") from None

    if not timedelta(0) < end - start <= timedelta(days=1):
        raise GoogleAPIError("INVALID_CALENDAR_WINDOW")

    return start, end


def _busy_intervals(
    data: dict,
    start: datetime,
    end: datetime,
) -> list[tuple[datetime, datetime]]:
    try:
        response_start = _utc(
            datetime.fromisoformat(data["timeMin"])
        )
        response_end = _utc(
            datetime.fromisoformat(data["timeMax"])
        )

        if response_start > start or response_end < end:
            raise ValueError

        calendars = data["calendars"]

        if not isinstance(calendars, dict) or len(calendars) != 1:
            raise ValueError

        # Exactly one calendar was requested.
        calendar = next(iter(calendars.values()))

        if (
            not isinstance(calendar, dict)
            or calendar.get("errors", []) != []
        ):
            raise ValueError

        busy = calendar["busy"]

        if not isinstance(busy, list):
            raise ValueError

        intervals = []

        for item in busy:
            left = _utc(datetime.fromisoformat(item["start"]))
            right = _utc(datetime.fromisoformat(item["end"]))

            if left >= right:
                raise ValueError

            left = max(start, left)
            right = min(end, right)

            if left < right:
                intervals.append((left, right))

        return sorted(intervals)

    except (KeyError, TypeError, ValueError, OverflowError):
        raise GoogleAPIError(
            "CALENDAR_AVAILABILITY_UNAVAILABLE"
        ) from None


def check_availability(
    owner_id: UUID,
    generation: UUID,
    window_start: datetime,
    window_end: datetime,
    duration_minutes: int,
    timezone_name: str,
) -> dict[str, str] | None:
    start, end = validate_window(window_start, window_end)
    zone = _zone(timezone_name)

    if type(duration_minutes) is not int or not 15 <= duration_minutes <= 120:
        raise GoogleAPIError("INVALID_EVENT_DURATION")

    duration = timedelta(minutes=duration_minutes)

    if duration > end - start:
        raise GoogleAPIError("INVALID_EVENT_DURATION")

    data = post_google_json(
        "freebusy",
        owner_id,
        generation,
        {
            "timeMin": start.isoformat(),
            "timeMax": end.isoformat(),
            "timeZone": timezone_name,
            "items": [{"id": "primary"}],
        },
    )

    cursor = start

    for left, right in _busy_intervals(data, start, end):
        if left - cursor >= duration:
            break

        cursor = max(cursor, right)

    if cursor + duration > end:
        return None

    return {
        "start": cursor.astimezone(zone).isoformat(),
        "end": (cursor + duration).astimezone(zone).isoformat(),
    }


def create_event(
    owner_id: UUID,
    generation: UUID,
    action_id: UUID,
    title: str,
    start: datetime,
    end: datetime,
    timezone_name: str,
) -> str:
    start, end = validate_window(start, end)
    zone = _zone(timezone_name)

    seconds = (end - start).total_seconds()

    if not 900 <= seconds <= 7200 or seconds % 60:
        raise GoogleAPIError("INVALID_EVENT_DURATION")

    if (
        not isinstance(title, str)
        or not title.strip()
        or len(title) > 120
        or not title.isprintable()
    ):
        raise GoogleAPIError("INVALID_EVENT_TITLE")

    event_id = action_id.hex

    data = post_google_json(
        "create_event",
        owner_id,
        generation,
        {
            "id": event_id,
            "summary": title,
            "start": {
                "dateTime": start.astimezone(zone).isoformat(),
                "timeZone": timezone_name,
            },
            "end": {
                "dateTime": end.astimezone(zone).isoformat(),
                "timeZone": timezone_name,
            },
        },
    )

    if data.get("id") != event_id:
        raise GoogleAPIError("GOOGLE_WRITE_UNKNOWN")

    return event_id

def get_event(
    owner_id: UUID,
    generation: UUID,
    action_id: UUID,
) -> dict | None:
    token = get_google_access_token(
        owner_id,
        generation,
    )

    try:
        response = httpx.get(
            (
                "https://www.googleapis.com/calendar/v3/"
                f"calendars/primary/events/{action_id.hex}"
            ),
            headers={
                "Authorization": f"Bearer {token}"
            },
            params={
                "fields": (
                    "id,status,summary,start,end,"
                    "attendees,attendeesOmitted,"
                    "recurrence,recurringEventId,"
                    "description,location,"
                    "conferenceData,attachments"
                ),
            },
            timeout=10,
            follow_redirects=False,
        )

    except httpx.RequestError:
        raise GoogleAPIError(
            "CALENDAR_LOOKUP_FAILED"
        ) from None

    if response.status_code == 404:
        return None

    if not response.is_success:
        raise GoogleAPIError(
            "CALENDAR_LOOKUP_FAILED"
        )

    try:
        data = response.json()

    except ValueError:
        raise GoogleAPIError(
            "CALENDAR_LOOKUP_FAILED"
        ) from None

    if not isinstance(data, dict):
        raise GoogleAPIError(
            "CALENDAR_LOOKUP_FAILED"
        )

    return data
