import logging
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.agent import runner
from app.auth import AuthContext, require_csrf, require_session
from app.db import SessionLocal
from app.models import (
    Action, AuditEvent, Integration, Session, User, Workflow, utc_now,
)
from app.schemas import (
    ActionView, ApprovalRequest, AuditView, ManualReconciliationRequest,
    WorkflowDetail, WorkflowRequest, WorkflowSummary, ApprovalInboxItem,
)
from app.security import approvals
from app.security.audit import record_event
from app.security.manifest import build_manifest
from app.tools.google import has_google_scopes
from app.agent.registry import REGISTRY


WORKFLOW_STALE_AFTER = timedelta(minutes=5)
MAX_STARTS_PER_MINUTE = 5
AUDIT_LIMIT = 200
logger = logging.getLogger(__name__)

class PrivateRoute(APIRoute):
    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                response = await original(request)

            except RequestValidationError:
                response = JSONResponse(
                    {"detail": "INVALID_REQUEST"},
                    status_code=422,
                )

            except SQLAlchemyError:
                response = JSONResponse(
                    {"detail": "WORKFLOW_STORAGE_UNAVAILABLE"},
                    status_code=503,
                )

            response.headers["Cache-Control"] = "no-store"
            return response

        return handler


router = APIRouter(
    prefix="/api",
    tags=["Workflows"],
    route_class=PrivateRoute,
)


def _error(status: int, code: str, **headers: str) -> HTTPException:
    return HTTPException(
        status_code=status,
        detail=code,
        headers={"Cache-Control": "no-store", **headers},
    )


def _lock_actor(db, auth: AuthContext) -> None:
    user_id = db.scalar(select(User.id).where(
        User.id == auth.user_id,
    ).with_for_update())

    session_id = db.scalar(select(Session.id).where(
        Session.id == auth.session_id,
        Session.user_id == auth.user_id,
        Session.csrf_hash == auth.csrf_hash,
        Session.expires_at > func.clock_timestamp(),
    ))

    if user_id is None or session_id is None:
        raise _error(401, "AUTHENTICATION_REQUIRED")


def _owned_workflow(
    db, owner_id: UUID, workflow_id: UUID, *, lock=False,
) -> Workflow:
    statement = select(Workflow).where(
        Workflow.id == workflow_id,
        Workflow.owner_id == owner_id,
    )

    if lock:
        statement = statement.with_for_update()

    workflow = db.scalar(statement)

    if workflow is None:
        raise _error(404, "WORKFLOW_NOT_FOUND")

    return workflow


def _create(auth: AuthContext, body: WorkflowRequest) -> tuple[UUID, bool]:
    with SessionLocal.begin() as db:
        _lock_actor(db, auth)

        existing = db.scalar(select(Workflow).where(
            Workflow.owner_id == auth.user_id,
            Workflow.request_id == body.request_id,
        ))

        if existing is not None:
            # Compare the original scope even when its calendar window has elapsed.
            starts = [
                value
                for value in (
                body.window_start,
                body.calendar_list_start,
                )
                if value is not None
]

            snapshot = build_manifest(
                body,
                now=min(starts, default=None),
            ).model_dump(mode="json")

            if existing.request != body.request or existing.manifest != snapshot:
                raise _error(409, "REQUEST_ID_CONFLICT")

            return existing.id, False

        try:
            manifest = build_manifest(body)
        except ValueError:
            raise _error(422, "INVALID_MANIFEST") from None

        integration = db.scalar(select(Integration).where(
            Integration.user_id == auth.user_id,
            Integration.is_active.is_(True),
            Integration.encrypted_tokens.is_not(None),
            Integration.encrypted_tokens != "",
        ).with_for_update())

        if integration is None:
            raise _error(409, "RECONNECT_REQUIRED")

        scopes = integration.granted_scopes

        if not has_google_scopes(
        scopes,
            require_sheet_write=manifest.requires_sheet_write,
            ):
            raise _error(409, "MISSING_GOOGLE_SCOPES")

        if any(
            name not in REGISTRY
            for name in manifest.allowed_tools
        ):
            raise _error(409, "CAPABILITY_NOT_READY")

        if db.scalar(select(Workflow.id).where(
            Workflow.owner_id == auth.user_id,
            Workflow.status == "RUNNING",
        ).limit(1)) is not None:
            raise _error(409, "WORKFLOW_IN_PROGRESS")

        recent = db.scalar(select(func.count()).select_from(Workflow).where(
            Workflow.owner_id == auth.user_id,
            Workflow.created_at >= utc_now() - timedelta(minutes=1),
        ))

        if recent >= MAX_STARTS_PER_MINUTE:
            raise _error(
                429, "WORKFLOW_RATE_LIMITED", **{"Retry-After": "60"},
            )

        workflow = Workflow(
            id=uuid4(),
            owner_id=auth.user_id,
            request_id=body.request_id,
            integration_generation=integration.generation,
            manifest=manifest.model_dump(mode="json"),
            request=body.request,
            status="RUNNING",
            result=None,
        )

        db.add(workflow)
        db.flush()

        record_event(
            db, "WORKFLOW_CREATED", auth.user_id,
            workflow_id=workflow.id, status="RUNNING",
        )

        return workflow.id, True


def _detail(owner_id: UUID, workflow_id: UUID) -> WorkflowDetail:
    with SessionLocal() as db:
        workflow = _owned_workflow(db, owner_id, workflow_id)

        actions = db.scalars(select(Action).where(
            Action.workflow_id == workflow_id,
            Action.owner_id == owner_id,
        ).order_by(Action.created_at, Action.id)).all()

        events = db.scalars(select(AuditEvent).where(
            AuditEvent.workflow_id == workflow_id,
            AuditEvent.owner_id == owner_id,
        ).order_by(AuditEvent.id.desc()).limit(AUDIT_LIMIT + 1)).all()

        return WorkflowDetail(
            **WorkflowSummary.model_validate(workflow).model_dump(),
            manifest=workflow.manifest,
            result=workflow.result,
            actions=[ActionView.model_validate(a) for a in actions],
            audit_events=[
                AuditView.model_validate(e)
                for e in reversed(events[:AUDIT_LIMIT])
            ],
            audit_events_truncated=len(events) > AUDIT_LIMIT,
        )


def _run_in_background(workflow_id: UUID, owner_id: UUID) -> None:
    try:
        runner.run_workflow(workflow_id, owner_id)
    except Exception:
        # No automatic retry: the saved state remains available for recovery.
        logger.error(
            "Background workflow could not finish; inspect saved state."
        )


@router.post(
    "/workflows",
    response_model=WorkflowDetail,
    status_code=201,
    responses={
        200: {"model": WorkflowDetail},
        202: {"model": WorkflowDetail},
    },
)
def create_workflow(
    body: WorkflowRequest,
    response: Response,
    background_tasks: BackgroundTasks,
    auth: AuthContext = Depends(require_csrf),
    background: bool = Query(False),
):
    workflow_id, created = _create(auth, body)

    if not created:
        response.status_code = 200
        return _detail(auth.user_id, workflow_id)

    if background:
        detail = _detail(auth.user_id, workflow_id)

        background_tasks.add_task(
            _run_in_background,
            workflow_id,
            auth.user_id,
        )

        response.status_code = 202
        return detail

    try:
        runner.run_workflow(workflow_id, auth.user_id)
    except runner.RunnerError as exc:
        raise _error(503, str(exc)) from None

    return _detail(auth.user_id, workflow_id)

@router.get("/workflows", response_model=list[WorkflowSummary])
def list_workflows(
    auth: AuthContext = Depends(require_session),
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0, le=10_000),
):
    with SessionLocal() as db:
        rows = db.scalars(select(Workflow).where(
            Workflow.owner_id == auth.user_id,
        ).order_by(
            Workflow.created_at.desc(), Workflow.id.desc(),
        ).offset(offset).limit(limit)).all()

        return [WorkflowSummary.model_validate(row) for row in rows]


@router.get("/workflows/{workflow_id}", response_model=WorkflowDetail)
def get_workflow(
    workflow_id: UUID,
    auth: AuthContext = Depends(require_session),
):
    return _detail(auth.user_id, workflow_id)


@router.post("/workflows/{workflow_id}/recover", response_model=WorkflowDetail)
def recover_workflow(
    workflow_id: UUID,
    auth: AuthContext = Depends(require_csrf),
):
    with SessionLocal.begin() as db:
        _lock_actor(db, auth)

        workflow = _owned_workflow(
            db, auth.user_id, workflow_id, lock=True,
        )

        if (
            workflow.status != "RUNNING"
            or workflow.updated_at > utc_now() - WORKFLOW_STALE_AFTER
        ):
            raise _error(409, "WORKFLOW_NOT_STALE")

        workflow.status = "INTERRUPTED"
        workflow.result = {
            **(workflow.result or {}),
            "stop_reason": "WORKFLOW_INTERRUPTED",
        }

        record_event(
            db, "WORKFLOW_INTERRUPTED", auth.user_id,
            workflow_id=workflow.id,
            status="INTERRUPTED",
            reason_code="WORKFLOW_INTERRUPTED",
        )

    return _detail(auth.user_id, workflow_id)


def _action_result(operation, auth, action_id, body) -> ActionView:
    try:
        return ActionView.model_validate(
            operation(auth, action_id, body),
        )
    except approvals.ApprovalError as exc:
        raise _error(exc.status_code, exc.code) from None

@router.get("/actions/pending", response_model=list[ApprovalInboxItem])
def list_pending_actions(
    auth: AuthContext = Depends(require_session),
    limit: int = Query(10, ge=1, le=50),
    offset: int = Query(0, ge=0, le=10_000),
):
    with SessionLocal() as db:
        rows = db.execute(
            select(Action, Workflow)
            .join(Workflow, Action.workflow_id == Workflow.id)
            .where(
                Action.owner_id == auth.user_id,
                Workflow.owner_id == auth.user_id,
                Action.status == "PENDING",
                Action.expires_at > utc_now(),
            )
            .order_by(Action.expires_at, Action.id)
            .offset(offset)
            .limit(limit)
        ).all()

        return [
            ApprovalInboxItem(
                action=ActionView.model_validate(action),
                workflow=WorkflowSummary.model_validate(workflow),
            )
            for action, workflow in rows
        ]
    
@router.post("/actions/{action_id}/approve", response_model=ActionView)
def approve_action(
    action_id: UUID,
    body: ApprovalRequest,
    auth: AuthContext = Depends(require_csrf),
):
    return _action_result(
        approvals.approve_action, auth, action_id, body,
    )


@router.post("/actions/{action_id}/reject", response_model=ActionView)
def reject_action(
    action_id: UUID,
    body: ApprovalRequest,
    auth: AuthContext = Depends(require_csrf),
):
    return _action_result(
        approvals.reject_action, auth, action_id, body,
    )


@router.post("/actions/recover")
def recover_actions(auth: AuthContext = Depends(require_csrf)):
    try:
        return {"recovered": approvals.recover_stale_executions(auth)}
    except approvals.ApprovalError as exc:
        raise _error(exc.status_code, exc.code) from None


@router.post("/actions/{action_id}/reconcile-calendar", response_model=ActionView)
def reconcile_calendar(
    action_id: UUID,
    body: ApprovalRequest,
    auth: AuthContext = Depends(require_csrf),
):
    return _action_result(
        approvals.reconcile_calendar, auth, action_id, body,
    )


@router.post("/actions/{action_id}/acknowledge-unknown", response_model=ActionView)
def acknowledge_unknown(
    action_id: UUID,
    body: ManualReconciliationRequest,
    auth: AuthContext = Depends(require_csrf),
):
    return _action_result(
        approvals.acknowledge_unknown, auth, action_id, body,
    )