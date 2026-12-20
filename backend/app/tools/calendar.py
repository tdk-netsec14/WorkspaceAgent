import httpx
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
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

MAX_LISTED_EVENTS = 25


@dataclass(frozen=True)
class ListedEvent:
    event_id: str
    title: str
    start: str
    end: str
    all_day: bool
    status: str
    reschedulable: bool
    etag: str | None = field(default=None, repr=False)

    def public(self) -> dict:
        return {
            "event_id": self.event_id,
            "title": self.title,
            "start": self.start,
            "end": self.end,
            "all_day": self.all_day,
            "status": self.status,
            "reschedulable": self.reschedulable,
        }


def _listed_event(
    item: dict,
    window_start: datetime,
    window_end: datetime,
    zone: ZoneInfo,
    calendar_zone: ZoneInfo,
) -> ListedEvent | None:
    if not isinstance(item, dict):
        raise ValueError("Invalid event")

    status = item.get("status")

    if status == "cancelled":
        return None

    if status not in {"confirmed", "tentative"}:
        raise ValueError("Invalid event status")

    event_id = item["id"]

    if not isinstance(event_id, str) or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,1024}", event_id
    ):
        raise ValueError("Invalid event identifier")

    first, last = item["start"], item["end"]
    all_day = "date" in first or "date" in last

    if all_day:
        start = date.fromisoformat(first["date"])
        end = date.fromisoformat(last["date"])

        if "dateTime" in first or "dateTime" in last or start >= end:
            raise ValueError("Invalid all-day event")

        left = datetime.combine(
            start,
            datetime.min.time(),
            tzinfo=calendar_zone,
        )

        right = datetime.combine(
            end,
            datetime.min.time(),
            tzinfo=calendar_zone,
        )

        display_start = start.isoformat()
        display_end = end.isoformat()

    else:
        left = _utc(datetime.fromisoformat(first["dateTime"]))

        right = _utc(datetime.fromisoformat(last["dateTime"]))

        if left >= right:
            raise ValueError("Invalid event times")

        display_start = left.astimezone(zone).isoformat()
        display_end = right.astimezone(zone).isoformat()

    if right <= window_start or left >= window_end:
        return None

    raw_title = item.get("summary", "")

    if not isinstance(raw_title, str):
        raise ValueError("Invalid event title")

    title = "".join(
        char if char.isprintable() else " " for char in raw_title[:120]
    ).strip()

    title = title or "Untitled event"

    etag = item.get("etag")

    valid_etag = (
        isinstance(etag, str)
        and len(etag) <= 256
        and re.fullmatch(r'^"[\x21\x23-\x7E]+"$', etag) is not None
    )

    duration = (right - left).total_seconds()
    organizer = item.get("organizer")

    reschedulable = (
        not all_day
        and status == "confirmed"
        and window_start <= left
        and right <= window_end
        and 900 <= duration <= 7200
        and duration % 60 == 0
        and len(event_id) <= 255
        and bool(raw_title)
        and title == raw_title
        and valid_etag
        and item.get("eventType") == "default"
        and isinstance(organizer, dict)
        and organizer.get("self") is True
        and not item.get("attendees")
        and not item.get("attendeesOmitted")
        and not item.get("recurrence")
        and not item.get("recurringEventId")
        and not item.get("locked")
        and not item.get("endTimeUnspecified")
    )

    return ListedEvent(
        event_id=event_id,
        title=title,
        start=display_start,
        end=display_end,
        all_day=all_day,
        status=status,
        reschedulable=bool(reschedulable),
        etag=etag if reschedulable else None,
    )


def list_events(
    owner_id: UUID,
    generation: UUID,
    window_start: datetime,
    window_end: datetime,
    timezone_name: str,
) -> tuple[list[ListedEvent], bool]:
    try:
        start = _utc(window_start)
        end = _utc(window_end)
    except ValueError:
        raise GoogleAPIError("INVALID_CALENDAR_LIST_WINDOW") from None

    if not timedelta(0) < end - start <= timedelta(days=7):
        raise GoogleAPIError("INVALID_CALENDAR_LIST_WINDOW")

    zone = _zone(timezone_name)

    token = get_google_access_token(
        owner_id,
        generation,
    )

    try:
        response = httpx.get(
            "https://www.googleapis.com/calendar/v3/" "calendars/primary/events",
            headers={
                "Authorization": f"Bearer {token}",
            },
            params={
                "timeMin": start.isoformat(),
                "timeMax": end.isoformat(),
                "timeZone": timezone_name,
                "singleEvents": "true",
                "showDeleted": "false",
                "orderBy": "startTime",
                "maxResults": MAX_LISTED_EVENTS,
                "fields": (
                    "nextPageToken,timeZone,"
                    "items(id,etag,status,summary,start,end,"
                    "recurrence,recurringEventId,"
                    "attendees(self),attendeesOmitted,"
                    "organizer(self),eventType,locked,"
                    "endTimeUnspecified)"
                ),
            },
            timeout=10,
            follow_redirects=False,
        )
    except httpx.RequestError:
        raise GoogleAPIError("CALENDAR_LIST_FAILED") from None

    if not response.is_success:
        errors = {
            401: "RECONNECT_REQUIRED",
            403: "GOOGLE_ACCESS_DENIED",
            429: "GOOGLE_RATE_LIMITED",
        }

        raise GoogleAPIError(
            errors.get(
                response.status_code,
                "CALENDAR_LIST_FAILED",
            )
        )

    try:
        data = response.json()

        if not isinstance(data, dict):
            raise ValueError

        if not any(key in data for key in ("items", "timeZone", "nextPageToken")):
            raise ValueError

        calendar_zone = ZoneInfo(data.get("timeZone", timezone_name))

        items = data.get("items", [])

        if not isinstance(items, list) or len(items) > MAX_LISTED_EVENTS:
            raise ValueError

        page_token = data.get("nextPageToken")

        if page_token is not None and not isinstance(page_token, str):
            raise ValueError

        events = []
        seen = set()

        for item in items:
            event = _listed_event(
                item,
                start,
                end,
                zone,
                calendar_zone,
            )

            if event is not None:
                if event.event_id in seen:
                    raise ValueError

                seen.add(event.event_id)
                events.append(event)

        return events, bool(page_token)

    except (
        KeyError,
        TypeError,
        ValueError,
        OverflowError,
        AttributeError,
    ):
        raise GoogleAPIError("CALENDAR_LIST_FAILED") from None


def validate_reschedule_times(
    old_start: datetime,
    old_end: datetime,
    start: datetime,
    end: datetime,
) -> tuple[datetime, datetime, datetime, datetime]:
    old_start, old_end = validate_window(old_start, old_end)
    start, end = validate_window(start, end)

    duration = old_end - old_start
    seconds = duration.total_seconds()

    if not 900 <= seconds <= 7200 or seconds % 60 or end - start != duration:
        raise GoogleAPIError("INVALID_EVENT_DURATION")

    if start < old_end and old_start < end:
        raise GoogleAPIError("SLOT_OVERLAPS_ORIGINAL")

    return old_start, old_end, start, end


def reschedule_slot_is_free(
    owner_id: UUID,
    generation: UUID,
    old_start: datetime,
    old_end: datetime,
    start: datetime,
    end: datetime,
    timezone_name: str,
) -> bool:
    _, _, start, end = validate_reschedule_times(
        old_start,
        old_end,
        start,
        end,
    )

    return (
        check_availability(
            owner_id,
            generation,
            start,
            end,
            int((end - start).total_seconds() // 60),
            timezone_name,
        )
        is not None
    )


def reschedule_event(
    owner_id: UUID,
    generation: UUID,
    *,
    event_id: str,
    etag: str,
    title: str,
    old_start: datetime,
    old_end: datetime,
    start: datetime,
    end: datetime,
    timezone_name: str,
    before_write: Callable[[], None],
) -> str:
    old_start, old_end, start, end = validate_reschedule_times(
        old_start,
        old_end,
        start,
        end,
    )

    zone = _zone(timezone_name)

    if (
        not isinstance(event_id, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,255}", event_id)
        or not isinstance(etag, str)
        or len(etag) > 256
        or not re.fullmatch(r'"[\x21\x23-\x7E]+"', etag)
    ):
        raise GoogleAPIError("INVALID_RESCHEDULE_TARGET")

    if min(old_start, start) <= datetime.now(timezone.utc):
        raise GoogleAPIError("CALENDAR_EVENT_STALE")

    token = get_google_access_token(owner_id, generation)

    url = "https://www.googleapis.com/calendar/v3/calendars/primary/events/" + event_id

    headers = {"Authorization": f"Bearer {token}"}

    try:
        response = httpx.get(
            url,
            headers=headers,
            params={
                "fields": (
                    "id,etag,status,summary,start,end,eventType,organizer(self),"
                    "attendees(email),attendeesOmitted,recurrence,recurringEventId,"
                    "locked,endTimeUnspecified"
                ),
            },
            timeout=10,
            follow_redirects=False,
        )

    except httpx.RequestError:
        raise GoogleAPIError("CALENDAR_LOOKUP_FAILED") from None

    if response.status_code in {404, 410}:
        raise GoogleAPIError("CALENDAR_EVENT_STALE")

    if not response.is_success:
        raise GoogleAPIError("CALENDAR_LOOKUP_FAILED")

    try:
        current = _listed_event(
            response.json(),
            old_start,
            old_end,
            zone,
            zone,
        )

    except (
        KeyError,
        TypeError,
        ValueError,
        OverflowError,
        AttributeError,
    ):
        raise GoogleAPIError("CALENDAR_LOOKUP_FAILED") from None

    if (
        current is None
        or not current.reschedulable
        or current.event_id != event_id
        or current.etag != etag
        or current.title != title
        or _utc(datetime.fromisoformat(current.start)) != old_start
        or _utc(datetime.fromisoformat(current.end)) != old_end
    ):
        raise GoogleAPIError("CALENDAR_EVENT_STALE")

    if not reschedule_slot_is_free(
        owner_id,
        generation,
        old_start,
        old_end,
        start,
        end,
        timezone_name,
    ):
        raise GoogleAPIError("SLOT_NO_LONGER_AVAILABLE")

    if min(old_start, start) <= datetime.now(timezone.utc):
        raise GoogleAPIError("CALENDAR_EVENT_STALE")

    before_write()

    try:
        response = httpx.patch(
            url,
            headers={**headers, "If-Match": etag},
            params={
                "sendUpdates": "none",
                "supportsAttachments": "true",
                "conferenceDataVersion": 1,
                "fields": "id,status,summary,start,end",
            },
            json={
                "start": {
                    "dateTime": start.astimezone(zone).isoformat(),
                    "timeZone": timezone_name,
                },
                "end": {
                    "dateTime": end.astimezone(zone).isoformat(),
                    "timeZone": timezone_name,
                },
            },
            timeout=10,
            follow_redirects=False,
        )

    except httpx.RequestError:
        raise GoogleAPIError("GOOGLE_WRITE_UNKNOWN") from None

    if response.status_code in {404, 410, 412}:
        raise GoogleAPIError("CALENDAR_EVENT_STALE")

    if not response.is_success:
        errors = {
            400: "GOOGLE_REQUEST_REJECTED",
            401: "RECONNECT_REQUIRED",
            403: "GOOGLE_ACCESS_DENIED",
            429: "GOOGLE_RATE_LIMITED",
        }

        raise GoogleAPIError(errors.get(response.status_code, "GOOGLE_WRITE_UNKNOWN"))

    try:
        data = response.json()

        if (
            data["id"] != event_id
            or data["status"] != "confirmed"
            or data["summary"] != title
            or _utc(datetime.fromisoformat(data["start"]["dateTime"])) != start
            or _utc(datetime.fromisoformat(data["end"]["dateTime"])) != end
        ):
            raise ValueError

    except (
        KeyError,
        TypeError,
        ValueError,
        OverflowError,
        AttributeError,
    ):
        raise GoogleAPIError("GOOGLE_WRITE_UNKNOWN") from None

    return event_id
