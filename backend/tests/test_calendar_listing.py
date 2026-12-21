from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
from uuid import uuid4

import httpx
import pytest

from app.tools import calendar, google

START = datetime(2030, 1, 1, tzinfo=timezone.utc)
END = START + timedelta(days=7)

OWNER = uuid4()
GENERATION = uuid4()

EVENT = {
    "id": "event123",
    "etag": '"v1"',
    "status": "confirmed",
    "summary": "Review",
    "start": {
        "dateTime": "2030-01-02T10:00:00Z",
    },
    "end": {
        "dateTime": "2030-01-02T10:30:00Z",
    },
    "eventType": "default",
    "organizer": {"self": True},
}


@pytest.fixture
def provider(monkeypatch):
    request = MagicMock()

    token = MagicMock(
        return_value="synthetic-token",
    )

    monkeypatch.setattr(
        calendar,
        "get_google_access_token",
        token,
    )

    monkeypatch.setattr(
        calendar.httpx,
        "get",
        request,
    )

    return request, token


def read(provider, data=None, status=200):
    provider[0].return_value = httpx.Response(
        status,
        json=({"items": [EVENT]} if data is None else data),
    )

    return calendar.list_events(
        OWNER,
        GENERATION,
        START,
        END,
        "UTC",
    )


def test_list_event_private_fields(provider):
    events, truncated = read(
        provider,
        {
            "items": [
                {
                    **EVENT,
                    "description": "secret notes",
                    "location": "private",
                }
            ],
        },
    )

    event = events[0]

    assert not truncated
    assert event.reschedulable
    assert event.etag == '"v1"'

    assert event.public() == {
        "event_id": "event123",
        "title": "Review",
        "start": "2030-01-02T10:00:00+00:00",
        "end": "2030-01-02T10:30:00+00:00",
        "all_day": False,
        "status": "confirmed",
        "reschedulable": True,
    }

    provider[1].assert_called_once_with(
        OWNER,
        GENERATION,
    )

    args, kwargs = provider[0].call_args

    assert args[0].endswith("/calendars/primary/events")

    assert kwargs["params"]["timeMin"] == START.isoformat()
    assert kwargs["params"]["timeMax"] == END.isoformat()
    assert kwargs["params"]["maxResults"] == 25
    assert kwargs["follow_redirects"] is False


@pytest.mark.parametrize(
    "data, truncated",
    [
        ({"items": []}, False),
        (
            {
                "items": [],
                "nextPageToken": "next",
            },
            True,
        ),
    ],
)
def test_empty_or_partial_listing(
    provider,
    data,
    truncated,
):
    assert read(provider, data) == ([], truncated)


@pytest.mark.parametrize(
    "changes",
    [
        {
            "start": {"date": "2030-01-02"},
            "end": {"date": "2030-01-03"},
        },
        {"recurringEventId": "series"},
        {"attendees": [{}]},
        {"attendeesOmitted": True},
        {"status": "tentative"},
        {"organizer": {"self": False}},
        {"etag": "bad"},
    ],
)
def test_event_ineligible_for_reschedule(
    provider,
    changes,
):
    events, _ = read(
        provider,
        {
            "items": [{**EVENT, **changes}],
        },
    )

    assert len(events) == 1
    assert not events[0].reschedulable
    assert events[0].etag is None


@pytest.mark.parametrize(
    "changes",
    [
        {"status": "cancelled"},
        {
            "start": {
                "dateTime": "2030-01-09T10:00:00Z",
            },
            "end": {
                "dateTime": "2030-01-09T10:30:00Z",
            },
        },
    ],
)
def test_event_excluded(provider, changes):
    assert read(
        provider,
        {
            "items": [{**EVENT, **changes}],
        },
    ) == ([], False)


@pytest.mark.parametrize(
    "start, end",
    [
        (START, END + timedelta(seconds=1)),
        (START, START),
        (START.replace(tzinfo=None), END),
    ],
)
def test_invalid_list_window(provider, start, end):
    with pytest.raises(
        google.GoogleAPIError,
        match="INVALID_CALENDAR_LIST_WINDOW",
    ):
        calendar.list_events(
            OWNER,
            GENERATION,
            start,
            end,
            "UTC",
        )

    provider[0].assert_not_called()
    provider[1].assert_not_called()


@pytest.mark.parametrize(
    "status, code",
    [
        (401, "RECONNECT_REQUIRED"),
        (403, "GOOGLE_ACCESS_DENIED"),
        (429, "GOOGLE_RATE_LIMITED"),
        (500, "CALENDAR_LIST_FAILED"),
    ],
)
def test_calendar_list_provider_error(
    provider,
    status,
    code,
):
    with pytest.raises(
        google.GoogleAPIError,
        match=code,
    ):
        read(provider, status=status)


@pytest.mark.parametrize(
    "data",
    [
        {"items": {}},
        {"items": [{"id": "bad"}]},
        {"items": [EVENT, EVENT]},
        {
            "items": [
                {
                    **EVENT,
                    "end": {
                        "dateTime": "2030-01-02T09:30:00Z",
                    },
                }
            ],
        },
    ],
)
def test_malformed_list_response(provider, data):
    with pytest.raises(
        google.GoogleAPIError,
        match="CALENDAR_LIST_FAILED",
    ):
        read(provider, data)
