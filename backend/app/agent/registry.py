from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal
from app.schemas import (
    AddTaskArguments,
    UpdateTaskStatusArguments,
)
from app.schemas import RescheduleEventArguments
from app.schemas import (
    DraftArguments,
    EmptyArguments,
    EventArguments,
    StrictModel,
)
from app.security.manifest import ActionManifest, ToolName


@dataclass(frozen=True)
class ToolSpec:
    description: str
    schema: type[StrictModel]
    kind: Literal["read", "local", "proposal"]
    requires: tuple[ToolName, ...] = ()


REGISTRY = MappingProxyType(
    {
        "read_sheet": ToolSpec(
            "Read the confirmed task spreadsheet. Returns the row count.",
            EmptyArguments,
            "read",
        ),
        "analyse_tasks": ToolSpec(
            "Calculate task statistics and overdue tasks from the successful sheet read.",
            EmptyArguments,
            "local",
            ("read_sheet",),
        ),
        "check_availability": ToolSpec(
            "Find the first free meeting slot in the confirmed primary calendar window.",
            EmptyArguments,
            "read",
        ),
        "list_events": ToolSpec(
            "List upcoming or ongoing events in the confirmed "
            "primary calendar viewing window. Returns at most "
            "25 events and indicates whether results are partial. "
            "This is a read-only operation.",
            EmptyArguments,
            "read",
        ),
        "propose_reschedule_event": ToolSpec(
            "Propose a new start time for an eligible event returned by list_events. "
            "Use its event_id and an ISO datetime with an explicit timezone offset. "
            "Preserve the original duration. Requires human approval.",
            RescheduleEventArguments,
            "proposal",
            ("list_events",),
        ),
        "propose_draft": ToolSpec(
            "Propose a plain-text email draft for the confirmed recipient. "
            "Analyse tasks first if a spreadsheet is in scope. Requires approval.",
            DraftArguments,
            "proposal",
        ),
        "propose_event": ToolSpec(
            "Propose a calendar block using the exact available start and end. Requires approval.",
            EventArguments,
            "proposal",
            ("check_availability",),
        ),
        "propose_add_task": ToolSpec(
            "Propose adding one new task to the confirmed "
            "spreadsheet. Requires task name, owner and due "
            "date in YYYY-MM-DD format. The initial status "
            "is Pending. Requires human approval.",
            AddTaskArguments,
            "proposal",
            ("read_sheet",),
        ),
        "propose_update_task_status": ToolSpec(
            "Propose changing the status of one existing "
            "task in the confirmed spreadsheet. Identify "
            "the task by its exact name. Valid statuses are "
            "Pending, In progress and Completed. "
            "Requires human approval.",
            UpdateTaskStatusArguments,
            "proposal",
            ("read_sheet",),
        ),
    }
)


def model_tools(manifest: ActionManifest) -> list[dict]:
    tools = []

    for name in manifest.allowed_tools:
        spec = REGISTRY[name]
        schema = spec.schema.model_json_schema()
        properties = schema["properties"]

        # Advertise a minimal strict-compatible schema; enforce all constraints locally.
        if any(
            field.get("type") != "string"
            for field in properties.values()
        ):
            raise ValueError("Unsupported tool argument schema")

        tools.append({
            "type": "function",
            "name": name,
            "description": spec.description,
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    field: {"type": "string"}
                    for field in properties
                },
                "required": list(properties),
                "additionalProperties": False,
            },
        })

    return tools
