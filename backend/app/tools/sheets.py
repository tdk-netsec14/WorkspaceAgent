import re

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