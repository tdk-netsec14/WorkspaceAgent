import json
from time import monotonic
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.agent import llm
from app.agent.registry import REGISTRY, model_tools
from app.db import SessionLocal
from app.models import User, Workflow
from app.security.audit import record_event
from app.security import approvals, policy


MAX_MODEL_CALLS = 8
WORKFLOW_TIMEOUT = 90.0
MODEL_TIMEOUT = 25.0


class RunnerError(Exception):
    pass


def _lock_workflow(db, workflow_id: UUID, owner_id: UUID) -> Workflow:
    db.scalar(select(User.id).where(
        User.id == owner_id,
    ).with_for_update())

    workflow = db.scalar(select(Workflow).where(
        Workflow.id == workflow_id,
        Workflow.owner_id == owner_id,
        Workflow.status == "RUNNING",
    ).with_for_update())

    if workflow is None:
        raise RunnerError("WORKFLOW_NOT_RUNNING")

    return workflow


def _start(workflow_id: UUID, owner_id: UUID, result: dict) -> str:
    try:
        with SessionLocal.begin() as db:
            workflow = _lock_workflow(db, workflow_id, owner_id)

            if workflow.result is not None:
                raise RunnerError("WORKFLOW_ALREADY_STARTED")

            request = workflow.request
            workflow.result = result

            record_event(
                db, "WORKFLOW_STARTED", owner_id,
                workflow_id=workflow_id, status="RUNNING",
            )

        return request

    except SQLAlchemyError:
        raise RunnerError("RUNNER_STORAGE_UNAVAILABLE") from None


def _persist(
    workflow_id: UUID,
    owner_id: UUID,
    result: dict,
    status: str = "RUNNING",
    *,
    step: dict | None = None,
) -> Workflow:
    try:
        with SessionLocal.begin() as db:
            workflow = _lock_workflow(db, workflow_id, owner_id)
            workflow.result = result
            workflow.status = status

            if step is not None:
                record_event(
                    db, "TOOL_RESULT", owner_id,
                    workflow_id=workflow_id,
                    tool_name=step["tool"],
                    status=step["status"],
                    reason_code=step["reason_code"],
                    latency_ms=step["latency_ms"],
                )

            if status != "RUNNING":
                record_event(
                    db, "WORKFLOW_FINISHED", owner_id,
                    workflow_id=workflow_id,
                    status=status,
                    reason_code=result["stop_reason"],
                )

        return workflow

    except SQLAlchemyError:
        raise RunnerError("RUNNER_STORAGE_UNAVAILABLE") from None

def _record_requested(
    workflow_id: UUID,
    owner_id: UUID,
    tool_name: str,
) -> None:
    try:
        with SessionLocal.begin() as db:
            _lock_workflow(db, workflow_id, owner_id)

            record_event(
                db, "TOOL_REQUESTED", owner_id,
                workflow_id=workflow_id,
                tool_name=tool_name,
            )

    except SQLAlchemyError:
        raise RunnerError("RUNNER_STORAGE_UNAVAILABLE") from None


def run_workflow(workflow_id: UUID, owner_id: UUID) -> Workflow:
    result = {
        "message": None,
        "analysis": None,
        "availability": None,
        "steps": [],
        "action_ids": [],
        "model_calls": 0,
        "stop_reason": None,
    }
    # The first checkpoint is also a durable one-shot runner claim.
    request = _start(workflow_id, owner_id, result)
    items = [{"role": "user", "content": request}]
    seen_calls = set()
    deadline = monotonic() + WORKFLOW_TIMEOUT
    stop_reason = "STEP_LIMIT"

    try:
        context = policy.load_context(workflow_id, owner_id)
        tools = model_tools(context.manifest)

        for _ in range(MAX_MODEL_CALLS):
            remaining = deadline - monotonic()
            if remaining <= 0:
                stop_reason = "TIME_LIMIT"
                break

            result["model_calls"] += 1
            response = llm.request_model(
                items, tools, min(MODEL_TIMEOUT, remaining),
            )

            if monotonic() >= deadline:
                stop_reason = "TIME_LIMIT"
                break

            if response.status != "completed":
                stop_reason = "INCOMPLETE_MODEL_RESPONSE"
                break

            calls = [item for item in response.output
                     if item.type == "function_call"]

            if not calls:
                message = response.output_text.strip()

                if message and not result["steps"]:
                    result["message"] = "No workspace tools were executed."
                    stop_reason = "NO_TOOL_EXECUTED"
                elif message:
                    result["message"] = message[:4000]
                    stop_reason = "COMPLETED"
                else:
                    stop_reason = "EMPTY_MODEL_RESPONSE"

                break

            if len(calls) != 1:
                stop_reason = "PARALLEL_CALLS_BLOCKED"
                break

            call = calls[0]
            if not isinstance(call.call_id, str) or not call.call_id:
                stop_reason = "INVALID_CALL_ID"
                break
            if call.call_id in seen_calls:
                stop_reason = "DUPLICATE_CALL_ID"
                break
            seen_calls.add(call.call_id)

            tool_name = (
             call.name
             if isinstance(call.name, str) and call.name in REGISTRY
             else "unknown"
            )

            _record_requested(workflow_id, owner_id, tool_name)

            started = monotonic()
            tool_result = policy.dispatch_tool(context, call.name, call.arguments)
            output = tool_result.result

            if output["status"] == "PROPOSAL_READY":
                try:
                    action = approvals.stage_action(context, tool_result)
                    action_id = str(action.id)
                    result["action_ids"].append(action_id)
                    output = {"status": "PENDING", "action_id": action_id}
                except approvals.ApprovalError as exc:
                    output = {"status": "FAILED", "reason_code": exc.code}

            if output["status"] == "OK":
                if call.name == "analyse_tasks":
                    result["analysis"] = output["data"]
                elif call.name == "check_availability":
                    result["availability"] = output["data"]
                elif call.name == "list_events":
                    result["calendar_events"] = output["data"]

            result["steps"].append({
                "tool": tool_name,
                "status": output["status"],
                "reason_code": output.get("reason_code"),
                "latency_ms": round((monotonic() - started) * 1000),
            })
            _persist(
            workflow_id, owner_id, result,
            step=result["steps"][-1],
                )

            # Replay complete response items, including reasoning items, in memory.
            items.extend(response.output)
            items.append({
                "type": "function_call_output",
                "call_id": call.call_id,
                "output": json.dumps(output, ensure_ascii=False),
            })

    except (llm.LLMError, policy.PolicyDenied) as exc:
        stop_reason = str(exc)
    except RunnerError:
        raise
    except Exception:
        stop_reason = "RUNNER_ERROR"

    steps = result["steps"]
    has_progress = any(step["status"] in {"OK", "PENDING"} for step in steps)
    has_errors = any(step["status"] in {"BLOCKED", "FAILED"} for step in steps)

    if stop_reason == "COMPLETED" and not has_errors:
        status = "COMPLETED"
    else:
        status = "PARTIAL" if has_progress else "FAILED"

    result["stop_reason"] = stop_reason
    return _persist(workflow_id, owner_id, result, status)