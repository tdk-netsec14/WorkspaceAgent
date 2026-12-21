import logging
import re

from datetime import datetime, timedelta, timezone
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, HTTPException
from fastapi.responses import RedirectResponse, JSONResponse

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as DBSession

from app.config import Settings, get_settings
from app.db import get_db

from app.models import (
    User,
    Session,
    OAuthState,
    Integration,
)

from app.tools.google import (
    OAuthError,
    GoogleGrant,
    generate_token,
    hash_token,
    tokens_match,
    generate_code_verifier,
    build_authorization_url,
    exchange_google_code,
)


router = APIRouter(
    prefix="/api/auth",
    tags=["Authentication"],
)

logger = logging.getLogger(__name__)


OAUTH_COOKIE = "workspaceagent_oauth"
SESSION_COOKIE = "workspaceagent_session"
CSRF_COOKIE = "workspaceagent_csrf"

OAUTH_TTL = 600
SESSION_TTL = 8 * 60 * 60


def valid_token(value: str | None) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z0-9_-]{43}", value)
        is not None
    )


def secure_cookies(settings: Settings) -> bool:
    return settings.environment == "production"


def private_redirect(url: str) -> RedirectResponse:
    return RedirectResponse(
        url=url,
        status_code=303,
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
        },
    )


def callback_result(
    settings: Settings,
    success: bool,
    clear_oauth: bool = True,
) -> RedirectResponse:
    status = "connected" if success else "error"

    response = private_redirect(
        f"{settings.app_origin.rstrip('/')}/?auth={status}"
    )

    if clear_oauth:
        response.delete_cookie(
            OAUTH_COOKIE,
            path="/api/auth",
            httponly=True,
            secure=secure_cookies(settings),
            samesite="lax",
        )

    return response

@router.get("/google")
def google_login(
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    sheet_write: bool = False,
):
    state = generate_token()
    browser_token = generate_token()
    nonce = generate_token()
    verifier = generate_code_verifier()

    try:
        scope_options = {"sheet_write": True} if sheet_write else {}

        authorization_url = build_authorization_url(
        settings,
        state=state,
        nonce=nonce,
        code_verifier=verifier,
        **scope_options,
)

    except OAuthError:
        raise HTTPException(
            status_code=503,
            detail="Google authentication unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    now = datetime.now(timezone.utc)

    try:
        db.execute(
            delete(OAuthState).where(
                OAuthState.expires_at <= func.now()
            )
        )

        db.add(
            OAuthState(
                state_hash=hash_token(state),
                browser_hash=hash_token(browser_token),
                nonce=nonce,
                code_verifier=verifier,
                expires_at=now + timedelta(
                    seconds=OAUTH_TTL
                ),
            )
        )

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        raise HTTPException(
            status_code=503,
            detail="Authentication unavailable",
            headers={"Cache-Control": "no-store"},
        ) from None

    response = private_redirect(authorization_url)

    response.set_cookie(
        key=OAUTH_COOKIE,
        value=browser_token,
        max_age=OAUTH_TTL,
        httponly=True,
        secure=secure_cookies(settings),
        samesite="lax",
        path="/api/auth",
    )

    return response

def consume_oauth_state(
    db: DBSession,
    state: str,
    browser_token: str,
) -> tuple[str, str] | None:
    statement = (
        delete(OAuthState)
        .where(
            OAuthState.state_hash == hash_token(state),
            OAuthState.browser_hash == hash_token(
                browser_token
            ),
            OAuthState.expires_at > func.now(),
        )
        .returning(
            OAuthState.nonce,
            OAuthState.code_verifier,
        )
    )

    row = db.execute(statement).one_or_none()

    db.commit()

    if row is None:
        return None

    return row.nonce, row.code_verifier


def persist_login(
    db: DBSession,
    grant: GoogleGrant,
) -> tuple[str, str]:
    now = datetime.now(timezone.utc)

    user_statement = (
        insert(User)
        .values(
            id=uuid4(),
            google_sub=grant.sub,
            email=grant.email,
        )
        .on_conflict_do_update(
            index_elements=[User.google_sub],
            set_={"email": grant.email},
        )
        .returning(User.id)
    )

    user_id = db.execute(user_statement).scalar_one()

    integration_values = {
        "encrypted_tokens": grant.encrypted_tokens,
        "granted_scopes": list(grant.scopes),
        "generation": uuid4(),
        "is_active": True,
        "updated_at": now,
    }

    integration_statement = (
        insert(Integration)
        .values(
            id=uuid4(),
            user_id=user_id,
            **integration_values,
        )
        .on_conflict_do_update(
            index_elements=[Integration.user_id],
            set_=integration_values,
        )
    )

    db.execute(integration_statement)

    db.execute(
        delete(Session).where(
            Session.user_id == user_id
        )
    )

    session_token = generate_token()
    csrf_token = generate_token()

    db.add(
        Session(
            user_id=user_id,
            token_hash=hash_token(session_token),
            csrf_hash=hash_token(csrf_token),
            expires_at=now + timedelta(
                seconds=SESSION_TTL
            ),
        )
    )

    db.commit()

    return session_token, csrf_token

@router.get("/callback")
def google_callback(
    request: Request,
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    state = request.query_params.get("state")
    code = request.query_params.get("code")
    error = request.query_params.get("error")

    browser_token = request.cookies.get(OAUTH_COOKIE)

    if (
        not valid_token(state)
        or not valid_token(browser_token)
        or len(request.query_params.getlist("state")) != 1
    ):
        return callback_result(
            settings,
            success=False,
            clear_oauth=False,
        )

    try:
        consumed = consume_oauth_state(
            db,
            state,
            browser_token,
        )

    except SQLAlchemyError:
        db.rollback()
        logger.warning("OAuth state database error")

        return callback_result(
            settings,
            success=False,
            clear_oauth=False,
        )

    if consumed is None:
        return callback_result(
            settings,
            success=False,
            clear_oauth=False,
        )

    nonce, verifier = consumed

    if (
        error
        or not code
        or len(code) > 4096
        or len(request.query_params.getlist("code")) != 1
    ):
        return callback_result(
            settings,
            success=False,
        )

    try:
        grant = exchange_google_code(
            settings,
            code=code,
            expected_nonce=nonce,
            code_verifier=verifier,
        )

        session_token, csrf_token = persist_login(
            db,
            grant,
        )

    except OAuthError as exc:
        logger.warning(
            "Google authentication rejected: %s",
            exc,
        )

        return callback_result(
            settings,
            success=False,
        )

    except SQLAlchemyError:
        db.rollback()
        logger.warning("Login persistence failed")

        return callback_result(
            settings,
            success=False,
        )

    response = callback_result(
        settings,
        success=True,
    )

    response.set_cookie(
        key=SESSION_COOKIE,
        value=session_token,
        max_age=SESSION_TTL,
        httponly=True,
        secure=secure_cookies(settings),
        samesite="lax",
        path="/",
    )

    response.set_cookie(
        key=CSRF_COOKIE,
        value=csrf_token,
        max_age=SESSION_TTL,
        httponly=False,
        secure=secure_cookies(settings),
        samesite="strict",
        path="/",
    )

    return response

account_router = APIRouter(
    prefix="/api",
    tags=["Account"],
)


@dataclass(frozen=True)
class AuthContext:
    user_id: UUID
    session_id: UUID
    email: str
    csrf_hash: str = field(repr=False)


def auth_error(
    status_code: int,
    detail: str,
) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail=detail,
        headers={"Cache-Control": "no-store"},
    )

def require_session(
    request: Request,
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthContext:

    token = request.cookies.get(SESSION_COOKIE)

    if not valid_token(token):
        raise auth_error(
            401, "Authentication required"
        )

    statement = (
        select(
            Session.id.label("session_id"),
            User.id.label("user_id"),
            User.email,
            Session.csrf_hash,
        )
        .join(User, Session.user_id == User.id)
        .where(
            Session.token_hash == hash_token(token),
            Session.expires_at > func.clock_timestamp(),
        )
    )

    try:
        row = db.execute(statement).one_or_none()

    except SQLAlchemyError:
        db.rollback()

        raise auth_error(
            503, "Authentication unavailable"
        ) from None

    db.rollback()

    if row is None:
        raise auth_error(
            401, "Authentication required"
        )

    allowed_email = (
        settings.demo_allowed_email.strip().casefold()
    )

    if (
        not allowed_email
        or row.email.strip().casefold() != allowed_email
    ):
        raise auth_error(
            403, "Account not allowed"
        )

    return AuthContext(
        user_id=row.user_id,
        session_id=row.session_id,
        email=row.email,
        csrf_hash=row.csrf_hash,
    )

def require_csrf(
    request: Request,
    context: AuthContext = Depends(require_session),
    settings: Settings = Depends(get_settings),
) -> AuthContext:

    expected_origin = settings.app_origin.rstrip("/")

    if request.headers.getlist("origin") != [
        expected_origin
    ]:
        raise auth_error(
            403, "Invalid request origin"
        )

    csrf_cookie = request.cookies.get(CSRF_COOKIE)
    csrf_header = request.headers.get("X-CSRF-Token")

    if (
        not valid_token(csrf_cookie)
        or not valid_token(csrf_header)
        or len(
            request.headers.getlist("X-CSRF-Token")
        ) != 1
    ):
        raise auth_error(
            403, "CSRF validation failed"
        )

    if not tokens_match(
        csrf_cookie, csrf_header
    ):
        raise auth_error(
            403, "CSRF validation failed"
        )

    if not tokens_match(
        hash_token(csrf_header),
        context.csrf_hash,
    ):
        raise auth_error(
            403, "CSRF validation failed"
        )

    return context

@account_router.get("/me")
def get_me(
    context: AuthContext = Depends(require_session),
    db: DBSession = Depends(get_db),
):
    statement = (
        select(
            Integration.is_active,
            Integration.granted_scopes,
            Integration.encrypted_tokens.is_not(
                None
            ).label("has_tokens"),
        )
        .where(
            Integration.user_id == context.user_id
        )
    )

    try:
        integration = db.execute(
            statement
        ).one_or_none()

    except SQLAlchemyError:
        db.rollback()

        raise auth_error(
            503, "Account information unavailable"
        ) from None

    connected = bool(
        integration
        and integration.is_active
        and integration.has_tokens
    )

    return JSONResponse(
        content={
            "authenticated": True,
            "email": context.email,
            "connected": connected,
            "granted_scopes": (
                integration.granted_scopes
                if connected
                else []
            ),
        },
        headers={
            "Cache-Control": "no-store",
        },
    )

@account_router.post("/disconnect")
def disconnect(
    context: AuthContext = Depends(require_csrf),
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    try:
        locked_user = db.execute(
            select(User.id)
            .where(User.id == context.user_id)
            .with_for_update()
        ).scalar_one_or_none()

        active_session = db.execute(
            select(Session.id).where(
                Session.id == context.session_id,
                Session.user_id == context.user_id,
                Session.expires_at > func.clock_timestamp(),
            )
        ).scalar_one_or_none()

        if locked_user is None or active_session is None:
            db.rollback()

            raise auth_error(
                401, "Authentication required"
            )

        db.execute(
            update(Integration)
            .where(
                Integration.user_id == context.user_id
            )
            .values(
                encrypted_tokens=None,
                granted_scopes=[],
                is_active=False,
                generation=uuid4(),
                updated_at=datetime.now(timezone.utc),
            )
        )

        db.execute(
            delete(Session).where(
                Session.user_id == context.user_id
            )
        )

        db.commit()

    except SQLAlchemyError:
        db.rollback()

        raise auth_error(
            503, "Disconnection unavailable"
        ) from None

    response = JSONResponse(
        content={"disconnected": True},
        headers={"Cache-Control": "no-store"},
    )

    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        httponly=True,
        secure=secure_cookies(settings),
        samesite="lax",
    )

    response.delete_cookie(
        CSRF_COOKIE,
        path="/",
        httponly=False,
        secure=secure_cookies(settings),
        samesite="strict",
    )

    response.delete_cookie(
        OAUTH_COOKIE,
        path="/api/auth",
        httponly=True,
        secure=secure_cookies(settings),
        samesite="lax",
    )

    return response
