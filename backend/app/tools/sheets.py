import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit
from uuid import UUID

import httplib2
from google.auth.exceptions import GoogleAuthError
from googleapiclient.errors import HttpError

from app.tools.google import GoogleAPIError, build_google_service


SHEET_RANGE = "Tasks!A1:D51"

HEADERS = ["Task", "Owner", "Status", "DueDate"]

STATUSES = {
    status.casefold(): status
    for status in ("Pending", "In progress", "Completed")
}

SHEET_ID = r"[A-Za-z0-9_-]{1,128}"


@dataclass(frozen=True)
class TaskRow:
    task: str
    owner: str
    status: str
    due_date: date


def parse_sheet_url(url: str) -> str:
    if len(url) > 2048 or not url.isprintable():
        raise GoogleAPIError("INVALID_SHEET_URL")

    try:
        parsed = urlsplit(url.strip())

    except ValueError:
        raise GoogleAPIError("INVALID_SHEET_URL") from None

    match = re.fullmatch(
        rf"/spreadsheets/d/({SHEET_ID})(?:/(?:edit|view))?/?",
        parsed.path,
    )

    if (
        parsed.scheme != "https"
        or parsed.netloc.lower() != "docs.google.com"
        or not match
    ):
        raise GoogleAPIError("INVALID_SHEET_URL")

    return match.group(1)


def normalize_rows(rows: list) -> list[TaskRow]:
    if not isinstance(rows, list) or not rows:
        raise GoogleAPIError("INVALID_SHEET_HEADERS")

    if len(rows) > 51:
        raise GoogleAPIError("SHEET_TOO_LARGE")

    if rows[0] != HEADERS:
        raise GoogleAPIError("INVALID_SHEET_HEADERS")

    tasks = []

    for row in rows[1:]:
        if (
            not isinstance(row, list)
            or len(row) != 4
            or not all(
                isinstance(cell, str)
                and cell.strip()
                and cell.isprintable()
                for cell in row
            )
        ):
            raise GoogleAPIError("INVALID_TASK_ROW")

        task, owner, status, due = (
            cell.strip() for cell in row
        )

        if (
            len(task) > 200
            or len(owner) > 100
            or len(status) > 20
        ):
            raise GoogleAPIError("TASK_FIELD_TOO_LONG")

        normalized_status = STATUSES.get(status.casefold())

        if normalized_status is None:
            raise GoogleAPIError("INVALID_TASK_STATUS")

        try:
            if not re.fullmatch(
                r"[0-9]{4}-[0-9]{2}-[0-9]{2}", due
            ):
                raise ValueError

            due_date = date.fromisoformat(due)

        except ValueError:
            raise GoogleAPIError("INVALID_DUE_DATE") from None

        tasks.append(
            TaskRow(task, owner, normalized_status, due_date)
        )

    return tasks


def read_sheet(
    owner_id: UUID,
    generation: UUID,
    sheet_id: str,
) -> list[TaskRow]:

    if not re.fullmatch(SHEET_ID, sheet_id):
        raise GoogleAPIError("INVALID_SHEET_ID")

    try:
        with build_google_service(
            "sheets", owner_id, generation
        ) as service:

            result = service.spreadsheets().values().get(
                spreadsheetId=sheet_id,
                range=SHEET_RANGE,
                majorDimension="ROWS",
                valueRenderOption="FORMATTED_VALUE",
            ).execute(num_retries=0)

    except HttpError as exc:
        errors = {
            400: "SHEET_LAYOUT_UNAVAILABLE",
            401: "RECONNECT_REQUIRED",
            403: "GOOGLE_ACCESS_DENIED",
            404: "SHEET_NOT_FOUND",
            429: "GOOGLE_RATE_LIMITED",
        }

        raise GoogleAPIError(
            errors.get(exc.resp.status, "GOOGLE_READ_FAILED")
        ) from None

    except (
        GoogleAuthError,
        httplib2.HttpLib2Error,
        OSError,
        ValueError,
    ):
        raise GoogleAPIError("GOOGLE_READ_FAILED") from None

    if not isinstance(result, dict):
        raise GoogleAPIError("INVALID_SHEET_RESPONSE")

    return normalize_rows(result.get("values", []))


def matching_tasks(
    tasks: list[TaskRow],
    name: str,
) -> list[tuple[int, TaskRow]]:
    return [
        (index, task)
        for index, task in enumerate(tasks, start=2)
        if task.task.casefold() == name.strip().casefold()
    ]


def _task_values(task: TaskRow) -> list[str]:
    return [
        task.task,
        task.owner,
        task.status,
        task.due_date.isoformat(),
    ]


def _range_names(cell_range: str) -> set[str]:
    names = {
        cell_range,
        cell_range.replace("Tasks!", "'Tasks'!"),
    }

    if ":" not in cell_range:
        cell = cell_range.split("!")[1]

        names.update(f"{name}:{cell}" for name in tuple(names))

    return names


def _read_values(
    api,
    sheet_id: str,
    cell_range: str,
    render: str,
) -> list:
    result = api.get(
        spreadsheetId=sheet_id,
        range=cell_range,
        majorDimension="ROWS",
        valueRenderOption=render,
    ).execute(num_retries=0)

    if (
        not isinstance(result, dict)
        or result.get("range") not in _range_names(cell_range)
        or not isinstance(result.get("values", []), list)
    ):
        raise GoogleAPIError("SHEET_PRECHECK_FAILED")

    return result.get("values", [])


def write_task(
    owner_id: UUID,
    generation: UUID,
    sheet_id: str,
    row_number: int,
    new_task: TaskRow,
    previous: TaskRow | None,
    *,
    before_write: Callable[[], None],
) -> str:
    if (
        not re.fullmatch(SHEET_ID, sheet_id)
        or type(row_number) is not int
        or not 2 <= row_number <= 51
    ):
        raise GoogleAPIError("SHEET_PRECHECK_FAILED")

    try:
        if normalize_rows(
            [
                HEADERS,
                _task_values(new_task),
            ]
        ) != [new_task]:
            raise ValueError

    except (
        GoogleAPIError,
        ValueError,
        TypeError,
        AttributeError,
    ):
        raise GoogleAPIError("SHEET_PRECHECK_FAILED") from None

    if previous is None:
        if new_task.status != "Pending":
            raise GoogleAPIError("SHEET_PRECHECK_FAILED")

        target = f"Tasks!A{row_number}:D{row_number}"
        cells = _task_values(new_task)

    else:
        if (
            new_task.task != previous.task
            or new_task.owner != previous.owner
            or new_task.due_date != previous.due_date
            or new_task.status == previous.status
        ):
            raise GoogleAPIError("SHEET_PRECHECK_FAILED")

        target = f"Tasks!C{row_number}"
        cells = [new_task.status]

    started = False

    try:
        with build_google_service(
            "sheets",
            owner_id,
            generation,
            require_sheet_write=True,
        ) as service:
            api = service.spreadsheets().values()

            rows = normalize_rows(
                _read_values(
                    api,
                    sheet_id,
                    SHEET_RANGE,
                    "FORMATTED_VALUE",
                )
            )

            matches = matching_tasks(
                rows,
                new_task.task,
            )

            if previous is None:
                if matches or len(rows) >= 50 or len(rows) + 2 != row_number:
                    raise GoogleAPIError("SHEET_STALE")

                raw = _read_values(
                    api,
                    sheet_id,
                    target,
                    "FORMULA",
                )

                if raw not in ([], [[]]) and not (
                    len(raw) == 1
                    and isinstance(raw[0], list)
                    and len(raw[0]) <= 4
                    and all(cell == "" for cell in raw[0])
                ):
                    raise GoogleAPIError("SHEET_STALE")

            else:
                if matches != [(row_number, previous)]:
                    raise GoogleAPIError("SHEET_STALE")

                raw = _read_values(
                    api,
                    sheet_id,
                    target,
                    "FORMULA",
                )

                if not (
                    len(raw) == 1
                    and isinstance(raw[0], list)
                    and len(raw[0]) == 1
                    and isinstance(raw[0][0], str)
                    and STATUSES.get(raw[0][0].strip().casefold()) == previous.status
                ):
                    raise GoogleAPIError("SHEET_STALE")

            request = api.update(
                spreadsheetId=sheet_id,
                range=target,
                valueInputOption="RAW",
                includeValuesInResponse=True,
                responseValueRenderOption="UNFORMATTED_VALUE",
                body={
                    "majorDimension": "ROWS",
                    "values": [cells],
                },
            )

            before_write()

            started = True

            result = request.execute(num_retries=0)

            if (
                not isinstance(result, dict)
                or result.get("spreadsheetId") != sheet_id
                or result.get("updatedRange") not in _range_names(target)
                or result.get("updatedCells") != len(cells)
                or not isinstance(result.get("updatedData"), dict)
                or result["updatedData"].get("values") != [cells]
            ):
                raise GoogleAPIError("GOOGLE_WRITE_UNKNOWN")

            return target

    except GoogleAPIError as exc:
        if started:
            raise GoogleAPIError("GOOGLE_WRITE_UNKNOWN") from None

        if str(exc) in {
            "SHEET_STALE",
            "MISSING_GOOGLE_SCOPES",
            "RECONNECT_REQUIRED",
            "GOOGLE_ACCESS_DENIED",
            "CREDENTIAL_STORE_UNAVAILABLE",
            "GOOGLE_REFRESH_FAILED",
            "INVALID_REFRESH_RESPONSE",
        }:
            raise

        raise GoogleAPIError("SHEET_PRECHECK_FAILED") from None

    except HttpError as exc:
        errors = {
            400: "GOOGLE_REQUEST_REJECTED",
            401: "RECONNECT_REQUIRED",
            403: "GOOGLE_ACCESS_DENIED",
            404: "GOOGLE_RESOURCE_NOT_FOUND",
            429: "GOOGLE_RATE_LIMITED",
        }

        fallback = "GOOGLE_WRITE_UNKNOWN" if started else "SHEET_PRECHECK_FAILED"

        raise GoogleAPIError(errors.get(exc.resp.status, fallback)) from None

    except (
        GoogleAuthError,
        httplib2.HttpLib2Error,
        OSError,
        ValueError,
        TypeError,
    ):
        code = "GOOGLE_WRITE_UNKNOWN" if started else "SHEET_PRECHECK_FAILED"

        raise GoogleAPIError(code) from None
