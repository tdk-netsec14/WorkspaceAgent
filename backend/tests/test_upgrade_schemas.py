import pytest
from pydantic import ValidationError

from app.schemas import (
    AddTaskArguments,
    AddTaskPayload,
    RescheduleEventArguments,
    RescheduleEventPayload,
    UpdateTaskStatusArguments,
    UpdateTaskStatusPayload,
)


TASK = {
    "task": "API testing",
    "owner": "Developer",
    "due_date": "2026-12-25",
}

UPDATE = {
    "sheet_id": "demo_sheet",
    "row_number": 2,
    "previous": {
        **TASK,
        "status": "Pending",
    },
    "new_status": "Completed",
}

MOVE = {
    "event_id": "event123",
    "calendar_id": "primary",
    "timezone": "UTC",
    "title": "Review",
    "etag": '"version1"',
    "old_start": "2026-12-22T10:00:00Z",
    "old_end": "2026-12-22T10:30:00Z",
    "start": "2026-12-23T10:00:00Z",
    "end": "2026-12-23T10:30:00Z",
}


def test_add_task_arguments():
    result = AddTaskArguments.model_validate(TASK)

    assert result.model_dump(mode="json") == TASK


def test_add_task_payload():
    result = AddTaskPayload.model_validate(
        {
            **TASK,
            "sheet_id": "demo_sheet",
            "row_number": 2,
            "status": "Pending",
        }
    )

    assert result.status == "Pending"


def test_update_task_status_payload():
    result = UpdateTaskStatusPayload.model_validate(UPDATE)

    assert result.previous.status == "Pending"
    assert result.new_status == "Completed"


def test_reschedule_event_payload():
    result = RescheduleEventPayload.model_validate(MOVE)

    assert result.event_id == "event123"

    assert (
        result.old_end - result.old_start
        == result.end - result.start
    )


@pytest.mark.parametrize(
    "schema, data",
    [
        (
            AddTaskArguments,
            {**TASK, "due_date": "2026-02-30"},
        ),
        (
            AddTaskArguments,
            {**TASK, "task": "  "},
        ),
        (
            AddTaskArguments,
            {**TASK, "sheet_id": "unauthorized_sheet"},
        ),
        (
            AddTaskPayload,
            {
                **TASK,
                "sheet_id": "demo_sheet",
                "status": "Completed",
            },
        ),
        (
            UpdateTaskStatusArguments,
            {
                "task": "API testing",
                "new_status": "Deleted",
            },
        ),
        (
            UpdateTaskStatusPayload,
            {**UPDATE, "row_number": 1},
        ),
        (
            UpdateTaskStatusPayload,
            {**UPDATE, "new_status": "Pending"},
        ),
        (
            RescheduleEventArguments,
            {
                "event_id": "event123",
                "start": "2026-12-23T10:00:00",
            },
        ),
        (
            RescheduleEventPayload,
            {
                **MOVE,
                "end": "2026-12-23T11:00:00Z",
            },
        ),
        (
            RescheduleEventPayload,
            {**MOVE, "calendar_id": "other"},
        ),
        (
            RescheduleEventPayload,
            {**MOVE, "etag": '"bad\nvalue"'},
        ),
    ],
)
def test_invalid_upgrade_payloads(schema, data):
    with pytest.raises(ValidationError):
        schema.model_validate(data)


def test_upgrade_tool_schemas_support_function_calling():
    schemas = (
        AddTaskArguments,
        UpdateTaskStatusArguments,
        RescheduleEventArguments,
    )

    for schema in schemas:
        properties = schema.model_json_schema()["properties"]

        assert all(
            field.get("type") == "string"
            for field in properties.values()
        )
