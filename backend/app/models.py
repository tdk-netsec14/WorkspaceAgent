from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)

class User(Base):
    __tablename__ = "users"

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid4
    )
    google_sub: Mapped[str] = mapped_column(
        String(255), unique=True
    )
    email: Mapped[str] = mapped_column(String(320))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    token_hash: Mapped[str] = mapped_column(
        String(64), unique=True
    )
    csrf_hash: Mapped[str] = mapped_column(String(64))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True
    )


class OAuthState(Base):
    __tablename__ = "oauth_states"

    state_hash: Mapped[str] = mapped_column(
        String(64), primary_key=True
    )
    browser_hash: Mapped[str] = mapped_column(String(64))
    nonce: Mapped[str] = mapped_column(String(255))
    code_verifier: Mapped[str] = mapped_column(String(128))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True
    )


class Integration(Base):
    __tablename__ = "integrations"

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid4
    )
    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"), unique=True
    )

    encrypted_tokens: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )
    granted_scopes: Mapped[list[str]] = mapped_column(
        JSONB, default=list
    )

    generation: Mapped[UUID] = mapped_column(
        Uuid, default=uuid4
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=utc_now,
    )

class Workflow(Base):
    __tablename__ = "workflows"

    __table_args__ = (
        UniqueConstraint(
            "owner_id", "request_id",
            name="uq_workflows_owner_request",
        ),
        UniqueConstraint(
            "id", "owner_id",
            name="uq_workflows_id_owner",
        ),
        CheckConstraint(
            "status IN ('RUNNING', 'COMPLETED', "
            "'PARTIAL', 'FAILED', 'INTERRUPTED')",
            name="ck_workflows_status",
        ),
        Index(
            "uq_workflows_one_running",
            "owner_id",
            unique=True,
            postgresql_where=text("status = 'RUNNING'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid4
    )
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"), index=True
    )
    request_id: Mapped[UUID] = mapped_column(Uuid)

    integration_generation: Mapped[UUID] = mapped_column(
        Uuid
    )

    manifest: Mapped[dict] = mapped_column(JSONB)
    request: Mapped[str] = mapped_column(Text)

    status: Mapped[str] = mapped_column(
        String(20), default="RUNNING"
    )
    result: Mapped[dict | None] = mapped_column(
        JSONB, nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=utc_now,
    )
class Action(Base):
    __tablename__ = "actions"

    __table_args__ = (
        ForeignKeyConstraint(
            ["workflow_id", "owner_id"],
            ["workflows.id", "workflows.owner_id"],
            name="fk_actions_workflow_owner",
        ),
        UniqueConstraint(
            "workflow_id",
            "kind",
            name="uq_actions_workflow_kind",
        ),
        CheckConstraint(
            "kind IN ("
            "'GMAIL_DRAFT', "
            "'CALENDAR_EVENT', "
            "'SHEET_ADD_TASK', "
            "'SHEET_UPDATE_STATUS', "
            "'CALENDAR_RESCHEDULE'"
            ")",
            name="ck_actions_kind",
        ),
        CheckConstraint(
            "status IN ('PENDING', 'EXECUTING', "
            "'SUCCEEDED', 'REJECTED', 'EXPIRED', "
            "'FAILED', 'STALE', 'UNKNOWN')",
            name="ck_actions_status",
        ),
        Index(
            "uq_actions_one_executing",
            "owner_id",
            unique=True,
            postgresql_where=text("status = 'EXECUTING'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid4
    )
    workflow_id: Mapped[UUID] = mapped_column(
        Uuid, index=True
    )
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    kind: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(JSONB)
    payload_hash: Mapped[str] = mapped_column(String(64))

    status: Mapped[str] = mapped_column(
        String(20), default="PENDING"
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True)
    )
    claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    provider_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True
    )
    provider_url: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )
    error_code: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )
    reconciled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=utc_now,
    )

class Approval(Base):
    __tablename__ = "approvals"

    __table_args__ = (
        CheckConstraint(
            "decision IN ('APPROVED', 'REJECTED')",
            name="ck_approvals_decision",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid4
    )
    action_id: Mapped[UUID] = mapped_column(
        ForeignKey("actions.id"), unique=True
    )
    actor_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"), index=True
    )

    decision: Mapped[str] = mapped_column(String(20))
    payload_hash: Mapped[str] = mapped_column(String(64))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(
        BigInteger, primary_key=True, autoincrement=True
    )
    owner_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"), index=True
    )
    workflow_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("workflows.id"),
        nullable=True,
        index=True,
    )
    action_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("actions.id"),
        nullable=True,
        index=True,
    )

    event: Mapped[str] = mapped_column(String(100))
    tool_name: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )
    reason_code: Mapped[str | None] = mapped_column(
        String(100), nullable=True
    )

    details: Mapped[dict] = mapped_column(
        JSONB, default=dict
    )
    latency_ms: Mapped[int | None] = mapped_column(
        Integer, nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        index=True,
    )
