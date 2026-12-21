from uuid import UUID, uuid4

import httplib2
from google.oauth2.credentials import Credentials
from google_auth_httplib2 import AuthorizedHttp
from googleapiclient.discovery import build
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.db import SessionLocal
from app.models import Integration

import base64
import hashlib
import hmac
import json
import secrets

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import partial
from urllib.parse import urlencode

import httpx

from cryptography.fernet import Fernet, InvalidToken
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2 import id_token

from app.config import Settings, get_settings


GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"


GOOGLE_SCOPES = (
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/calendar.events.owned",
    "https://www.googleapis.com/auth/calendar.freebusy",
)

SHEET_READ_SCOPE = (
    "https://www.googleapis.com/auth/spreadsheets.readonly"
)

SHEET_WRITE_SCOPE = (
    "https://www.googleapis.com/auth/spreadsheets"
)


def has_google_scopes(
    granted: object,
    *,
    require_sheet_write: bool = False,
) -> bool:
    if not isinstance(granted, (list, tuple, set, frozenset)):
        return False

    if not all(isinstance(scope, str) for scope in granted):
        return False

    scopes = set(granted)
    required = set(GOOGLE_SCOPES) - {SHEET_READ_SCOPE}

    if not required.issubset(scopes):
        return False

    if require_sheet_write:
        return SHEET_WRITE_SCOPE in scopes

    return bool(
        {SHEET_READ_SCOPE, SHEET_WRITE_SCOPE}.intersection(scopes)
    )

class OAuthError(Exception):
    pass


@dataclass(frozen=True)
class GoogleGrant:
    sub: str
    email: str
    scopes: tuple[str, ...]
    encrypted_tokens: str = field(repr=False)

def generate_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(first: str, second: str) -> bool:
    return hmac.compare_digest(
        first.encode("utf-8"),
        second.encode("utf-8"),
    )


def generate_code_verifier() -> str:
    return secrets.token_urlsafe(64)


def create_code_challenge(verifier: str) -> str:
    digest = hashlib.sha256(
        verifier.encode("ascii")
    ).digest()

    return base64.urlsafe_b64encode(
        digest
    ).decode("ascii").rstrip("=")


def get_cipher(settings: Settings) -> Fernet:
    key = settings.token_encryption_key.get_secret_value()

    if not key:
        raise OAuthError("ENCRYPTION_KEY_MISSING")

    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeError):
        raise OAuthError("INVALID_ENCRYPTION_KEY") from None


def encrypt_tokens(
    tokens: dict[str, str],
    settings: Settings,
) -> str:
    cipher = get_cipher(settings)

    data = json.dumps(
        tokens, separators=(",", ":")
    ).encode("utf-8")

    return cipher.encrypt(data).decode("ascii")


def decrypt_tokens(
    encrypted: str,
    settings: Settings,
) -> dict[str, str]:
    cipher = get_cipher(settings)

    try:
        data = cipher.decrypt(encrypted.encode("ascii"))
        tokens = json.loads(data.decode("utf-8"))

        required = ("access_token", "refresh_token", "expires_at")

        if not isinstance(tokens, dict):
            raise ValueError

        if not all(
            isinstance(tokens.get(key), str) and tokens[key]
            for key in required
        ):
            raise ValueError

        expiry = datetime.fromisoformat(tokens["expires_at"])

        if expiry.tzinfo is None:
            raise ValueError

        return {key: tokens[key] for key in required}

    except (InvalidToken, ValueError, TypeError):
        raise OAuthError("TOKEN_DECRYPTION_FAILED") from None


def check_google_settings(settings: Settings) -> None:
    if not all(
        (
            settings.google_client_id,
            settings.google_client_secret.get_secret_value(),
            settings.google_redirect_uri,
        )
    ):
        raise OAuthError("GOOGLE_NOT_CONFIGURED")

    if not settings.reviewer_access_enabled and not settings.demo_allowed_email.strip():
        raise OAuthError("GOOGLE_NOT_CONFIGURED")

    get_cipher(settings)


def build_authorization_url(
    settings: Settings,
    state: str,
    nonce: str,
    code_verifier: str,
    sheet_write: bool = False,
) -> str:
    check_google_settings(settings)

    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(
    (*GOOGLE_SCOPES, SHEET_WRITE_SCOPE)
    if sheet_write
    else GOOGLE_SCOPES
),
        "access_type": "offline",
        "prompt": "consent select_account",
        "include_granted_scopes": "false",
        "state": state,
        "nonce": nonce,
        "code_challenge": create_code_challenge(code_verifier),
        "code_challenge_method": "S256",
    }

    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def normalize_scopes(raw_scopes: str) -> set[str]:
    aliases = {
        "email": "https://www.googleapis.com/auth/userinfo.email",
    }

    return {
        aliases.get(scope, scope)
        for scope in raw_scopes.split()
    }

def exchange_google_code(
    settings: Settings,
    code: str,
    expected_nonce: str,
    code_verifier: str,
) -> GoogleGrant:
    check_google_settings(settings)

    try:
        response = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": settings.google_client_id,
                "client_secret": (
                    settings.google_client_secret.get_secret_value()
                ),
                "code": code,
                "code_verifier": code_verifier,
                "redirect_uri": settings.google_redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=15.0,
        )

        response.raise_for_status()
        tokens = response.json()

    except (httpx.HTTPError, ValueError):
        raise OAuthError("TOKEN_EXCHANGE_FAILED") from None

    if not isinstance(tokens, dict):
        raise OAuthError("INVALID_TOKEN_RESPONSE")

    required_fields = (
        "access_token",
        "refresh_token",
        "id_token",
        "scope",
    )

    for key in required_fields:
        if not isinstance(tokens.get(key), str) or not tokens[key]:
            raise OAuthError("INCOMPLETE_TOKEN_RESPONSE")

    if tokens.get("token_type") != "Bearer":
        raise OAuthError("INVALID_TOKEN_TYPE")

    granted_scopes = normalize_scopes(tokens["scope"])

    if not has_google_scopes(granted_scopes):
        raise OAuthError("REQUIRED_SCOPES_MISSING")

    try:
        claims = id_token.verify_oauth2_token(
            tokens["id_token"],
            partial(Request(), timeout=10),
            settings.google_client_id,
        )

    except (GoogleAuthError, ValueError):
        raise OAuthError("ID_TOKEN_VERIFICATION_FAILED") from None

    nonce = claims.get("nonce")

    if not isinstance(nonce, str) or not tokens_match(
        nonce, expected_nonce
    ):
        raise OAuthError("INVALID_NONCE")

    sub = claims.get("sub")
    email = claims.get("email")

    if (
        not isinstance(sub, str)
        or not sub
        or len(sub) > 255
    ):
        raise OAuthError("INVALID_GOOGLE_IDENTITY")

    if (
        not isinstance(email, str)
        or len(email) > 320
        or claims.get("email_verified") is not True
    ):
        raise OAuthError("EMAIL_NOT_VERIFIED")

    email = email.strip().casefold()

    if not (
        email.endswith("@gmail.com") or claims.get("hd")
    ):
        raise OAuthError("UNSUPPORTED_GOOGLE_ACCOUNT")

    if not settings.is_account_allowed(email):
        raise OAuthError("ACCOUNT_NOT_ALLOWED")

    expires_in = tokens.get("expires_in")

    if type(expires_in) is not int or not (
        0 < expires_in <= 86400
    ):
        raise OAuthError("INVALID_TOKEN_EXPIRY")

    expires_at = datetime.now(timezone.utc) + timedelta(
        seconds=expires_in
    )

    encrypted = encrypt_tokens(
        {
            "access_token": tokens["access_token"],
            "refresh_token": tokens["refresh_token"],
            "expires_at": expires_at.isoformat(),
        },
        settings,
    )

    return GoogleGrant(
        sub=sub,
        email=email,
        scopes=tuple(sorted(granted_scopes)),
        encrypted_tokens=encrypted,
    )

class GoogleAPIError(Exception):
    pass


def refresh_google_tokens(
    tokens: dict[str, str],
    scopes: set[str],
    settings: Settings,
) -> tuple[dict[str, str], set[str]]:

    try:
        response = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": settings.google_client_id,
                "client_secret": (
                    settings.google_client_secret.get_secret_value()
                ),
                "refresh_token": tokens["refresh_token"],
                "grant_type": "refresh_token",
            },
            timeout=10.0,
            follow_redirects=False,
        )

        data = response.json()

    except (httpx.HTTPError, ValueError):
        raise GoogleAPIError("GOOGLE_REFRESH_FAILED") from None

    if (
        response.status_code == 400
        and isinstance(data, dict)
        and data.get("error") == "invalid_grant"
    ):
        raise GoogleAPIError("RECONNECT_REQUIRED")

    if not response.is_success or not isinstance(data, dict):
        raise GoogleAPIError("GOOGLE_REFRESH_FAILED")

    access_token = data.get("access_token")

    refresh_token = data.get(
        "refresh_token",
        tokens["refresh_token"],
    )

    expires_in = data.get("expires_in")
    token_type = data.get("token_type")

    if (
        not isinstance(access_token, str) or not access_token
        or not isinstance(refresh_token, str) or not refresh_token
        or type(expires_in) is not int
        or not 60 < expires_in <= 86400
        or not isinstance(token_type, str)
        or token_type.casefold() != "bearer"
    ):
        raise GoogleAPIError("INVALID_REFRESH_RESPONSE")

    if "scope" in data:
        if not isinstance(data["scope"], str):
            raise GoogleAPIError("INVALID_REFRESH_RESPONSE")

        scopes = normalize_scopes(data["scope"])

    if not has_google_scopes(scopes):
        raise GoogleAPIError("RECONNECT_REQUIRED")

    expiry = datetime.now(timezone.utc) + timedelta(
        seconds=expires_in
    )

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_at": expiry.isoformat(),
    }, scopes


def get_google_access_token(
    owner_id: UUID,
    generation: UUID,
    *,
    require_sheet_write: bool = False,
) -> str:
    settings = get_settings()

    try:
        check_google_settings(settings)

        with SessionLocal() as db:
            integration = db.scalar(
                select(Integration)
                .where(
                    Integration.user_id == owner_id,
                    Integration.generation == generation,
                    Integration.is_active.is_(True),
                )
                .with_for_update()
            )

            if integration is None or not integration.encrypted_tokens:
                raise GoogleAPIError("RECONNECT_REQUIRED")

            if not has_google_scopes(integration.granted_scopes):
                raise GoogleAPIError("RECONNECT_REQUIRED")

            scopes = set(integration.granted_scopes)

            if not has_google_scopes(
                scopes,
                require_sheet_write=require_sheet_write,
            ):
                raise GoogleAPIError("MISSING_GOOGLE_SCOPES")

            tokens = decrypt_tokens(
                integration.encrypted_tokens,
                settings,
            )

            expiry = datetime.fromisoformat(tokens["expires_at"])

            if expiry <= datetime.now(timezone.utc) + timedelta(seconds=60):
                try:
                    tokens, scopes = refresh_google_tokens(tokens, scopes, settings)

                except GoogleAPIError as exc:
                    if str(exc) == "RECONNECT_REQUIRED":
                        integration.is_active = False
                        integration.encrypted_tokens = None
                        integration.granted_scopes = []
                        integration.generation = uuid4()

                        db.commit()

                    raise

                integration.encrypted_tokens = encrypt_tokens(tokens, settings)

                integration.granted_scopes = sorted(scopes)

                db.commit()

            if not has_google_scopes(
                scopes,
                require_sheet_write=require_sheet_write,
            ):
                raise GoogleAPIError("MISSING_GOOGLE_SCOPES")

            return tokens["access_token"]

    except (SQLAlchemyError, OAuthError):
        raise GoogleAPIError("CREDENTIAL_STORE_UNAVAILABLE") from None


def build_google_service(
    name: str,
    owner_id: UUID,
    generation: UUID,
    *,
    require_sheet_write: bool = False,
):
    versions = {
        "sheets": "v4",
        "calendar": "v3",
        "gmail": "v1",
    }

    if name not in versions:
        raise GoogleAPIError("GOOGLE_SERVICE_NOT_ALLOWED")

    if require_sheet_write:
        if name != "sheets":
            raise GoogleAPIError("GOOGLE_SERVICE_NOT_ALLOWED")

        token = get_google_access_token(
        owner_id,
        generation,
        require_sheet_write=True,
    )
    else:
        token = get_google_access_token(owner_id, generation)

    transport = httplib2.Http(timeout=10)
    transport.follow_redirects = False

    authorized = AuthorizedHttp(
        Credentials(token=token),
        http=transport,
        max_refresh_attempts=0,
    )

    try:
        return build(
            name,
            versions[name],
            http=authorized,
            cache_discovery=False,
            static_discovery=True,
            num_retries=0,
        )

    except Exception:
        transport.close()
        raise

def post_google_json(
    operation: str,
    owner_id: UUID,
    generation: UUID,
    payload: dict,
) -> dict:
    operations = {
        "freebusy": "https://www.googleapis.com/calendar/v3/freeBusy",
        "create_draft": "https://gmail.googleapis.com/gmail/v1/users/me/drafts",
        "create_event": "https://www.googleapis.com/calendar/v3/calendars/primary/events",
    }

    if operation not in operations:
        raise GoogleAPIError("GOOGLE_OPERATION_NOT_ALLOWED")

    is_write = operation != "freebusy"
    failure = "GOOGLE_WRITE_UNKNOWN" if is_write else "GOOGLE_READ_FAILED"
    token = get_google_access_token(owner_id, generation)

    try:
        response = httpx.post(
            operations[operation],
            headers={"Authorization": f"Bearer {token}"},
            params={"sendUpdates": "none"} if operation == "create_event" else None,
            json=payload,
            timeout=10,
            follow_redirects=False,
        )
    except httpx.RequestError:
        raise GoogleAPIError(failure) from None

    if not response.is_success:
        known_errors = {
            400: "GOOGLE_REQUEST_REJECTED",
            401: "RECONNECT_REQUIRED",
            403: "GOOGLE_ACCESS_DENIED",
            404: "GOOGLE_RESOURCE_NOT_FOUND",
            429: "GOOGLE_RATE_LIMITED",
        }
        raise GoogleAPIError(
            known_errors.get(response.status_code, failure)
        )

    try:
        data = response.json()
    except ValueError:
        raise GoogleAPIError(failure) from None

    if not isinstance(data, dict):
        raise GoogleAPIError(failure)

    return data
