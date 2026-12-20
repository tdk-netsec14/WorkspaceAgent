from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.tools import google, sheets

OWNER = uuid4()
GENERATION = uuid4()

OLD = sheets.TaskRow(
    "Review",
    "Developer",
    "Pending",
    date(2030, 1, 2),
)

NEW = sheets.TaskRow(
    "=1+1",
    "Developer",
    "Pending",
    date(2030, 1, 2),
)

COMPLETED = replace(
    OLD,
    status="Completed",
)

BASE = [
    sheets.HEADERS,
    sheets._task_values(OLD),
]


@contextmanager
def provider(rows, raw, target, cells):
    service = MagicMock()

    api = service.__enter__.return_value.spreadsheets.return_value.values.return_value

    first = MagicMock()
    first.execute.return_value = {
        "range": sheets.SHEET_RANGE,
        "values": rows,
    }

    second = MagicMock()
    second.execute.return_value = {
        "range": target,
        "values": raw,
    }

    api.get.side_effect = [first, second]

    request = api.update.return_value

    request.execute.return_value = {
        "spreadsheetId": "demo_sheet",
        "updatedRange": target,
        "updatedCells": len(cells),
        "updatedData": {
            "values": [cells],
        },
    }

    with patch.object(
        sheets,
        "build_google_service",
        return_value=service,
    ) as factory:
        yield api, request, factory


def execute(row, task, previous, callback):
    return sheets.write_task(
        OWNER,
        GENERATION,
        "demo_sheet",
        row,
        task,
        previous,
        before_write=callback,
    )


def test_add_task_writes_exact_range_as_raw():
    with provider(
        BASE,
        [],
        "Tasks!A3:D3",
        sheets._task_values(NEW),
    ) as (api, request, factory):
        callback = MagicMock()

        assert execute(3, NEW, None, callback) == "Tasks!A3:D3"

        factory.assert_called_once_with(
            "sheets",
            OWNER,
            GENERATION,
            require_sheet_write=True,
        )

        arguments = api.update.call_args.kwargs

        assert arguments["range"] == "Tasks!A3:D3"
        assert arguments["valueInputOption"] == "RAW"
        assert arguments["body"]["values"][0][0] == "=1+1"

        callback.assert_called_once()
        request.execute.assert_called_once_with(
            num_retries=0,
        )


def test_update_task_writes_only_status():
    with provider(
        BASE,
        [["Pending"]],
        "Tasks!C2",
        ["Completed"],
    ) as (api, request, _):
        assert (
            execute(
                2,
                COMPLETED,
                OLD,
                MagicMock(),
            )
            == "Tasks!C2"
        )

        arguments = api.update.call_args.kwargs

        assert arguments["range"] == "Tasks!C2"
        assert arguments["body"]["values"] == [
            ["Completed"],
        ]

        request.execute.assert_called_once_with(
            num_retries=0,
        )


@pytest.mark.parametrize(
    "rows, raw, row, task, previous",
    [
        (
            BASE + [sheets._task_values(NEW)],
            [],
            3,
            NEW,
            None,
        ),
        (
            [sheets.HEADERS],
            [],
            3,
            NEW,
            None,
        ),
        (
            BASE,
            [['=IF(TRUE,"","")']],
            3,
            NEW,
            None,
        ),
        (
            BASE,
            [['=IF(TRUE,"Pending","")']],
            2,
            COMPLETED,
            OLD,
        ),
        (
            BASE + [sheets._task_values(OLD)],
            [["Pending"]],
            2,
            COMPLETED,
            OLD,
        ),
        (
            [
                sheets.HEADERS,
                sheets._task_values(replace(OLD, owner="Other")),
            ],
            [["Pending"]],
            2,
            COMPLETED,
            OLD,
        ),
    ],
)
def test_stale_sheet_write_is_blocked(
    rows,
    raw,
    row,
    task,
    previous,
):
    target = "Tasks!A3:D3" if previous is None else "Tasks!C2"

    with provider(
        rows,
        raw,
        target,
        [],
    ) as (api, request, _):
        with pytest.raises(
            google.GoogleAPIError,
            match="SHEET_STALE",
        ):
            execute(
                row,
                task,
                previous,
                MagicMock(),
            )

        api.update.assert_not_called()
        request.execute.assert_not_called()


def test_write_transport_failure_is_unknown():
    with provider(
        BASE,
        [],
        "Tasks!A3:D3",
        sheets._task_values(NEW),
    ) as (_, request, _):
        request.execute.side_effect = OSError("Synthetic connection failure")

        with pytest.raises(
            google.GoogleAPIError,
            match="GOOGLE_WRITE_UNKNOWN",
        ):
            execute(3, NEW, None, MagicMock())

        request.execute.assert_called_once_with(
            num_retries=0,
        )


def test_unconfirmed_write_response_is_unknown():
    with provider(
        BASE,
        [],
        "Tasks!A3:D3",
        sheets._task_values(NEW),
    ) as (_, request, _):
        request.execute.return_value = {}

        with pytest.raises(
            google.GoogleAPIError,
            match="GOOGLE_WRITE_UNKNOWN",
        ):
            execute(3, NEW, None, MagicMock())


def test_failed_claim_recheck_prevents_execution():
    with provider(
        BASE,
        [],
        "Tasks!A3:D3",
        sheets._task_values(NEW),
    ) as (_, request, _):
        callback = MagicMock(
            side_effect=RuntimeError("Claim changed"),
        )

        with pytest.raises(RuntimeError):
            execute(3, NEW, None, callback)

        request.execute.assert_not_called()
