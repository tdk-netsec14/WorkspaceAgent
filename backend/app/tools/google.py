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

from app.config import Settings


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
    if not all((
        settings.google_client_id,
        settings.google_client_secret.get_secret_value(),
        settings.demo_allowed_email,
        settings.google_redirect_uri,
    )):
        raise OAuthError("GOOGLE_NOT_CONFIGURED")

    get_cipher(settings)


def build_authorization_url(
    settings: Settings,
    state: str,
    nonce: str,
    code_verifier: str,
) -> str:
    check_google_settings(settings)

    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(GOOGLE_SCOPES),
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

    if not set(GOOGLE_SCOPES).issubset(granted_scopes):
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

    if email != settings.demo_allowed_email.strip().casefold():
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