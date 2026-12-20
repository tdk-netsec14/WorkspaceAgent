from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas import WorkflowRequest
from app.security.manifest import ActionManifest, build_manifest
from app.tools.google import (
    GOOGLE_SCOPES,
    SHEET_READ_SCOPE,
    SHEET_WRITE_SCOPE,
    has_google_scopes,
)

NOW = datetime(2030, 1, 1, tzinfo=timezone.utc)

BASE = {
    "request_id": str(uuid4()),
    "request": "Verify advanced permissions",
    "confirmed": True,
    "timezone": "UTC",
}

SHEET = {
    "sheet_url": ("https://docs.google.com/spreadsheets/d/demo_sheet/edit"),
}

LISTING = {
    "allow_list_events": True,
    "calendar_list_start": "2030-01-01T00:00:00Z",
    "calendar_list_end": "2030-01-07T00:00:00Z",
}


def manifest(**changes):
    return build_manifest(
        WorkflowRequest(**BASE, **changes),
        now=NOW,
    )


def test_add_task_permission():
    result = manifest(
        **SHEET,
        allow_add_task=True,
    )

    assert result.allowed_tools == (
        "read_sheet",
        "analyse_tasks",
        "propose_add_task",
    )

    assert result.requires_sheet_write


def test_update_task_permission():
    result = manifest(
        **SHEET,
        allow_update_task_status=True,
    )

    assert "propose_update_task_status" in result.allowed_tools
    assert "propose_add_task" not in result.allowed_tools
    assert result.requires_sheet_write


def test_calendar_listing_only():
    result = manifest(**LISTING)

    assert result.allowed_tools == ("list_events",)
    assert result.calendar_id == "primary"
    assert result.duration_minutes is None
    assert not result.requires_sheet_write


def test_rescheduling_permission():
    result = manifest(
        **LISTING,
        allow_reschedule_event=True,
    )

    assert result.allowed_tools == (
        "list_events",
        "propose_reschedule_event",
    )


def test_expanded_manifest_round_trip():
    result = manifest(
        **SHEET,
        **LISTING,
        allow_add_task=True,
        allow_reschedule_event=True,
    )

    snapshot = result.model_dump(mode="json")

    assert ActionManifest.model_validate(snapshot) == result


def test_legacy_manifest_is_preserved():
    result = manifest(**SHEET)

    snapshot = result.model_dump(mode="json")

    assert snapshot == {
        "allowed_tools": [
            "read_sheet",
            "analyse_tasks",
        ],
        "sheet_id": "demo_sheet",
        "sheet_range": "Tasks!A1:D51",
        "recipient": None,
        "calendar_id": None,
        "timezone": "UTC",
        "window_start": None,
        "window_end": None,
        "duration_minutes": None,
    }

    assert not result.requires_sheet_write


@pytest.mark.parametrize(
    "changes",
    [
        {
            **LISTING,
            "allow_add_task": True,
        },
        {
            **SHEET,
            "allow_reschedule_event": True,
        },
        {
            **SHEET,
            "allow_list_events": True,
        },
        {
            **SHEET,
            "calendar_list_start": "2030-01-01T00:00:00Z",
        },
        {
            **LISTING,
            "calendar_list_end": "2030-01-09T00:00:00Z",
        },
        {
            **SHEET,
            "allow_update_task_status": "true",
        },
    ],
)
def test_invalid_expanded_permissions(changes):
    with pytest.raises(ValidationError):
        WorkflowRequest(**BASE, **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {
            "allowed_tools": [
                "read_sheet",
                "analyse_tasks",
                "propose_reschedule_event",
            ],
        },
        {
            "allowed_tools": [
                "read_sheet",
                "analyse_tasks",
                "list_events",
            ],
        },
        {
            "allowed_tools": [
                "read_sheet",
                "analyse_tasks",
                "propose_add_task",
            ],
            "sheet_id": None,
            "sheet_range": None,
        },
    ],
)
def test_inconsistent_expanded_manifest(changes):
    snapshot = manifest(**SHEET).model_dump(mode="json")

    with pytest.raises(ValidationError):
        ActionManifest.model_validate(
            {
                **snapshot,
                **changes,
            }
        )


def test_expired_calendar_listing_window():
    request = WorkflowRequest(**BASE, **LISTING)

    with pytest.raises(
        ValueError,
        match="CALENDAR_LIST_WINDOW_IN_PAST",
    ):
        build_manifest(
            request,
            now=datetime(2030, 1, 8, tzinfo=timezone.utc),
        )


READ_SCOPES = list(GOOGLE_SCOPES)

WRITE_SCOPES = [scope for scope in GOOGLE_SCOPES if scope != SHEET_READ_SCOPE] + [
    SHEET_WRITE_SCOPE
]


@pytest.mark.parametrize(
    "scopes, require_write, expected",
    [
        (READ_SCOPES, True, False),
        (READ_SCOPES, False, True),
        (WRITE_SCOPES, False, True),
        (WRITE_SCOPES, True, True),
        (
            [scope for scope in WRITE_SCOPES if not scope.endswith("gmail.compose")],
            True,
            False,
        ),
        ("openid", False, False),
        ([*READ_SCOPES, 123], False, False),
    ],
)
def test_google_scope_authorization(
    scopes,
    require_write,
    expected,
):
    assert (
        has_google_scopes(
            scopes,
            require_sheet_write=require_write,
        )
        is expected
    )
