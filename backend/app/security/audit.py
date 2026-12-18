from uuid import UUID

from sqlalchemy.orm import Session

from app.models import AuditEvent


def record_event(
    db: Session,
    event: str,
    owner_id: UUID,
    *,
    workflow_id: UUID | None = None,
    action_id: UUID | None = None,
    tool_name: str | None = None,
    status: str | None = None,
    reason_code: str | None = None,
    latency_ms: int | None = None,
) -> None:
    # This helper accepts only server-generated metadata, not tool payloads.
    db.add(AuditEvent(
        owner_id=owner_id,
        workflow_id=workflow_id,
        action_id=action_id,
        event=event,
        tool_name=tool_name,
        reason_code=reason_code,
        latency_ms=latency_ms,
        details={"status": status} if status is not None else {},
    ))