from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

from sqlalchemy import select, update

from app.models import User, Session, Integration, OAuthState

from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from cryptography.fernet import Fernet

from app.config import Settings
from app.tools import google


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        database_url=(
            "postgresql+psycopg://test:test@localhost/test"
        ),
        google_client_id="test-client-id",
        google_client_secret="test-client-secret",
        google_redirect_uri=(
            "http://localhost:5173/api/auth/callback"
        ),
        demo_allowed_email="tester@gmail.com",
        token_encryption_key=Fernet.generate_key().decode(),
    )


@pytest.fixture
def sample_tokens():
    return {
        "access_token": "fake-access-token",
        "refresh_token": "fake-refresh-token",
        "expires_at": "2030-01-01T00:00:00+00:00",
    }


def test_random_token_hashing():
    first = google.generate_token()
    second = google.generate_token()

    assert first != second
    assert len(google.hash_token(first)) == 64
    assert google.hash_token(first) == google.hash_token(first)
    assert google.tokens_match(first, first)
    assert not google.tokens_match(first, second)


def test_pkce_challenge():
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"

    expected = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"

    assert google.create_code_challenge(verifier) == expected

    generated = google.generate_code_verifier()
    assert 43 <= len(generated) <= 128


def test_authorization_url(settings):
    url = google.build_authorization_url(
        settings,
        state="test-state",
        nonce="test-nonce",
        code_verifier="test-verifier",
    )

    parsed = urlparse(url)
    params = parse_qs(parsed.query)

    assert parsed.scheme == "https"
    assert parsed.netloc == "accounts.google.com"
    assert params["state"] == ["test-state"]
    assert params["nonce"] == ["test-nonce"]
    assert params["response_type"] == ["code"]
    assert params["code_challenge_method"] == ["S256"]
    assert params["access_type"] == ["offline"]
    assert params["code_challenge"] == [
        google.create_code_challenge("test-verifier")
    ]
    assert set(params["scope"][0].split()) == set(
        google.GOOGLE_SCOPES
    )

    assert "client_secret" not in params
    assert "code_verifier" not in params


def test_token_encryption(settings, sample_tokens):
    encrypted = google.encrypt_tokens(
        sample_tokens, settings
    )

    assert "fake-access-token" not in encrypted
    assert "fake-refresh-token" not in encrypted

    assert google.decrypt_tokens(
        encrypted, settings
    ) == sample_tokens


def test_tampered_token_rejected(settings, sample_tokens):
    encrypted = google.encrypt_tokens(
        sample_tokens, settings
    )

    tampered = encrypted[:10] + "!" + encrypted[11:]

    with pytest.raises(
        google.OAuthError,
        match="TOKEN_DECRYPTION_FAILED",
    ):
        google.decrypt_tokens(tampered, settings)


@pytest.fixture
def mock_google(monkeypatch):
    tokens = {
        "access_token": "fake-access-token",
        "refresh_token": "fake-refresh-token",
        "id_token": "fake-id-token",
        "scope": " ".join(google.GOOGLE_SCOPES),
        "token_type": "Bearer",
        "expires_in": 3600,
    }

    claims = {
        "sub": "google-user-123",
        "email": "tester@gmail.com",
        "email_verified": True,
        "nonce": "expected-nonce",
    }

    def fake_post(url, **kwargs):
        return httpx.Response(
            200,
            json=tokens,
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(google.httpx, "post", fake_post)

    monkeypatch.setattr(
        google.id_token,
        "verify_oauth2_token",
        lambda *args, **kwargs: claims,
    )

    return tokens, claims


def test_google_code_exchange(settings, mock_google):
    grant = google.exchange_google_code(
        settings,
        code="fake-code",
        expected_nonce="expected-nonce",
        code_verifier="fake-verifier",
    )

    assert grant.sub == "google-user-123"
    assert grant.email == "tester@gmail.com"

    assert set(grant.scopes) == set(google.GOOGLE_SCOPES)

    decrypted = google.decrypt_tokens(
        grant.encrypted_tokens, settings
    )

    assert decrypted["access_token"] == "fake-access-token"
    assert decrypted["refresh_token"] == "fake-refresh-token"


@pytest.mark.parametrize(
    "scenario,expected_error",
    [
        ("missing_scope", "REQUIRED_SCOPES_MISSING"),
        ("wrong_nonce", "INVALID_NONCE"),
        ("wrong_email", "ACCOUNT_NOT_ALLOWED"),
        ("missing_refresh", "INCOMPLETE_TOKEN_RESPONSE"),
    ],
)
def test_invalid_google_grant(
    settings,
    mock_google,
    scenario,
    expected_error,
):
    tokens, claims = mock_google

    if scenario == "missing_scope":
        tokens["scope"] = "openid"

    elif scenario == "wrong_nonce":
        claims["nonce"] = "incorrect-nonce"

    elif scenario == "wrong_email":
        claims["email"] = "unauthorized@gmail.com"

    elif scenario == "missing_refresh":
        tokens.pop("refresh_token")

    with pytest.raises(
        google.OAuthError,
        match=expected_error,
    ):
        google.exchange_google_code(
            settings,
            code="fake-code",
            expected_nonce="expected-nonce",
            code_verifier="fake-verifier",
        )

from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app import auth, main
from app.db import get_db
from app.config import get_settings


@pytest.fixture
def auth_client(settings):
    db = MagicMock()

    main.app.dependency_overrides[get_db] = lambda: db

    main.app.dependency_overrides[get_settings] = (
        lambda: settings
    )

    try:
        with TestClient(
            main.app,
            base_url="http://localhost:5173",
        ) as client:
            yield client, db

    finally:
        main.app.dependency_overrides.pop(
            get_db, None
        )
        main.app.dependency_overrides.pop(
            get_settings, None
        )


def test_google_login_endpoint(auth_client):
    client, db = auth_client

    response = client.get(
        "/api/auth/google",
        follow_redirects=False,
    )

    assert response.status_code == 303

    location = urlparse(response.headers["location"])
    params = parse_qs(location.query)

    assert location.netloc == "accounts.google.com"

    browser_token = response.cookies.get(
        auth.OAUTH_COOKIE
    )

    assert browser_token
    assert "httponly" in response.headers[
        "set-cookie"
    ].lower()

    saved_state = db.add.call_args.args[0]

    assert saved_state.state_hash == google.hash_token(
        params["state"][0]
    )

    assert saved_state.browser_hash == google.hash_token(
        browser_token
    )

    db.commit.assert_called_once()


def test_callback_missing_browser_cookie(
    auth_client,
    monkeypatch,
):
    client, db = auth_client

    exchange = MagicMock()

    monkeypatch.setattr(
        auth, "exchange_google_code", exchange
    )

    response = client.get(
        "/api/auth/callback",
        params={
            "state": google.generate_token(),
            "code": "fake-code",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].endswith(
        "?auth=error"
    )

    db.execute.assert_not_called()
    exchange.assert_not_called()


def test_callback_unknown_state(
    auth_client,
    monkeypatch,
):
    client, db = auth_client

    client.cookies.set(
        auth.OAUTH_COOKIE,
        google.generate_token(),
        path="/api/auth",
    )

    db.execute.return_value.one_or_none.return_value = None

    exchange = MagicMock()

    monkeypatch.setattr(
        auth, "exchange_google_code", exchange
    )

    response = client.get(
        "/api/auth/callback",
        params={
            "state": google.generate_token(),
            "code": "fake-code",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].endswith(
        "?auth=error"
    )

    exchange.assert_not_called()
    db.commit.assert_called_once()


def test_successful_callback(
    auth_client,
    monkeypatch,
):
    client, db = auth_client

    client.cookies.set(
        auth.OAUTH_COOKIE,
        google.generate_token(),
        path="/api/auth",
    )

    grant = google.GoogleGrant(
        sub="test-user",
        email="tester@gmail.com",
        scopes=google.GOOGLE_SCOPES,
        encrypted_tokens="fake-encrypted-tokens",
    )

    consume = MagicMock(
        return_value=("test-nonce", "test-verifier")
    )

    exchange = MagicMock(return_value=grant)

    session_token = google.generate_token()
    csrf_token = google.generate_token()

    persist = MagicMock(
        return_value=(session_token, csrf_token)
    )

    monkeypatch.setattr(
        auth, "consume_oauth_state", consume
    )

    monkeypatch.setattr(
        auth, "exchange_google_code", exchange
    )

    monkeypatch.setattr(
        auth, "persist_login", persist
    )

    response = client.get(
        "/api/auth/callback",
        params={
            "state": google.generate_token(),
            "code": "fake-code",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].endswith(
        "?auth=connected"
    )

    assert response.cookies.get(
        auth.SESSION_COOKIE
    ) == session_token

    assert response.cookies.get(
        auth.CSRF_COOKIE
    ) == csrf_token

    consume.assert_called_once()
    exchange.assert_called_once()
    persist.assert_called_once_with(db, grant)


from types import SimpleNamespace
from uuid import uuid4


def mock_authenticated_session(
    client,
    db,
    settings,
):
    session_token = google.generate_token()
    csrf_token = google.generate_token()

    row = SimpleNamespace(
        user_id=uuid4(),
        session_id=uuid4(),
        email=settings.demo_allowed_email,
        csrf_hash=google.hash_token(csrf_token),
    )

    client.cookies.set(
        auth.SESSION_COOKIE,
        session_token,
        path="/",
    )

    client.cookies.set(
        auth.CSRF_COOKIE,
        csrf_token,
        path="/",
    )

    db.execute.return_value.one_or_none.return_value = row

    return row, csrf_token


def test_me_no_session(auth_client):
    client, db = auth_client

    response = client.get("/api/me")

    assert response.status_code == 401
    assert response.json() == {
        "detail": "Authentication required"
    }

    db.execute.assert_not_called()


def test_me_unknown_session(auth_client):
    client, db = auth_client

    client.cookies.set(
        auth.SESSION_COOKIE,
        google.generate_token(),
        path="/",
    )

    db.execute.return_value.one_or_none.return_value = None

    response = client.get("/api/me")

    assert response.status_code == 401


def test_me_connected(auth_client, settings):
    client, db = auth_client

    mock_authenticated_session(
        client, db, settings
    )

    session_result = db.execute.return_value

    integration_result = MagicMock()

    integration_result.one_or_none.return_value = (
        SimpleNamespace(
            is_active=True,
            has_tokens=True,
            granted_scopes=list(google.GOOGLE_SCOPES),
        )
    )

    db.execute.side_effect = [
        session_result,
        integration_result,
    ]

    response = client.get("/api/me")

    assert response.status_code == 200

    data = response.json()

    assert data["authenticated"] is True
    assert data["connected"] is True
    assert data["email"] == settings.demo_allowed_email

    assert set(data["granted_scopes"]) == set(
        google.GOOGLE_SCOPES
    )

    assert "access_token" not in data
    assert "refresh_token" not in data
    assert "encrypted_tokens" not in data
    assert "csrf_hash" not in data

    assert response.headers["cache-control"] == "no-store"


def test_me_inactive(auth_client, settings):
    client, db = auth_client

    mock_authenticated_session(
        client, db, settings
    )

    session_result = db.execute.return_value

    integration_result = MagicMock()

    integration_result.one_or_none.return_value = (
        SimpleNamespace(
            is_active=False,
            has_tokens=False,
            granted_scopes=[],
        )
    )

    db.execute.side_effect = [
        session_result,
        integration_result,
    ]

    response = client.get("/api/me")

    assert response.status_code == 200
    assert response.json()["connected"] is False
    assert response.json()["granted_scopes"] == []


def test_me_disallowed_email(auth_client, settings):
    client, db = auth_client

    row, _ = mock_authenticated_session(
        client, db, settings
    )

    row.email = "unauthorized@gmail.com"

    response = client.get("/api/me")

    assert response.status_code == 403

@pytest.mark.parametrize(
    "scenario",
    [
        "missing_origin",
        "wrong_origin",
        "missing_header",
        "wrong_header",
        "missing_cookie",
        "wrong_hash",
    ],
)
def test_disconnect_csrf_rejected(
    auth_client,
    settings,
    scenario,
):
    client, db = auth_client

    row, csrf_token = mock_authenticated_session(
        client, db, settings
    )

    headers = {
        "Origin": settings.app_origin,
        "X-CSRF-Token": csrf_token,
    }

    if scenario == "missing_origin":
        headers.pop("Origin")

    elif scenario == "wrong_origin":
        headers["Origin"] = "https://untrusted.example"

    elif scenario == "missing_header":
        headers.pop("X-CSRF-Token")

    elif scenario == "wrong_header":
        headers["X-CSRF-Token"] = google.generate_token()

    elif scenario == "missing_cookie":
        client.cookies.delete(auth.CSRF_COOKIE)

    elif scenario == "wrong_hash":
        row.csrf_hash = google.hash_token(
            google.generate_token()
        )

    response = client.post(
        "/api/disconnect",
        headers=headers,
    )

    assert response.status_code == 403

    # Only the session lookup should have occurred.
    assert db.execute.call_count == 1

    # No disconnection transaction should be committed.
    db.commit.assert_not_called()

def test_disconnect_success(
    auth_client,
    settings,
):
    client, db = auth_client

    row, csrf_token = mock_authenticated_session(
        client, db, settings
    )

    session_result = db.execute.return_value

    user_result = MagicMock()
    user_result.scalar_one_or_none.return_value = row.user_id

    active_result = MagicMock()
    active_result.scalar_one_or_none.return_value = (
        row.session_id
    )

    db.execute.side_effect = [
        session_result,
        user_result,
        active_result,
        MagicMock(),
        MagicMock(),
    ]

    response = client.post(
        "/api/disconnect",
        headers={
            "Origin": settings.app_origin,
            "X-CSRF-Token": csrf_token,
        },
    )

    assert response.status_code == 200
    assert response.json() == {"disconnected": True}

    db.commit.assert_called_once()

    assert db.execute.call_count == 5

    update_statement = db.execute.call_args_list[3].args[0]
    delete_statement = db.execute.call_args_list[4].args[0]

    assert "UPDATE integrations" in str(update_statement)
    assert "DELETE FROM sessions" in str(delete_statement)

    cookies = response.headers.get_list("set-cookie")

    for name in (
        auth.SESSION_COOKIE,
        auth.CSRF_COOKIE,
        auth.OAUTH_COOKIE,
    ):
        assert any(
            cookie.startswith(f"{name}=")
            and "max-age=0" in cookie.lower()
            for cookie in cookies
        )


def test_disconnect_stale_session(
    auth_client,
    settings,
):
    client, db = auth_client

    row, csrf_token = mock_authenticated_session(
        client, db, settings
    )

    session_result = db.execute.return_value

    user_result = MagicMock()
    user_result.scalar_one_or_none.return_value = row.user_id

    active_result = MagicMock()
    active_result.scalar_one_or_none.return_value = None

    db.execute.side_effect = [
        session_result,
        user_result,
        active_result,
    ]

    response = client.post(
        "/api/disconnect",
        headers={
            "Origin": settings.app_origin,
            "X-CSRF-Token": csrf_token,
        },
    )

    assert response.status_code == 401

    assert db.execute.call_count == 3

    db.commit.assert_not_called()

    # Authentication cleanup and stale-session rollback.
    assert db.rollback.call_count == 2

@pytest.fixture
def pg_auth(postgres_sessions, settings, monkeypatch):
    settings = settings.model_copy(update={
        "environment": "test",
        "app_origin": "http://localhost:5173",
    })

    grant = google.GoogleGrant(
        sub="pg-test-user",
        email=settings.demo_allowed_email,
        scopes=google.GOOGLE_SCOPES,
        encrypted_tokens=google.encrypt_tokens({
            "access_token": "fake-access",
            "refresh_token": "fake-refresh",
            "expires_at": "2030-01-01T00:00:00+00:00",
        }, settings),
    )

    exchange = MagicMock(return_value=grant)

    monkeypatch.setattr(
        auth, "exchange_google_code", exchange
    )

    def test_db():
        with postgres_sessions() as db:
            yield db

    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_db,
        test_db,
    )

    monkeypatch.setitem(
        main.app.dependency_overrides,
        get_settings,
        lambda: settings,
    )

    with TestClient(
        main.app,
        base_url=settings.app_origin,
        follow_redirects=False,
    ) as client:
        yield client, exchange, grant

def begin_pg_login(client):
    response = client.get("/api/auth/google")

    assert response.status_code == 303

    params = parse_qs(
        urlparse(response.headers["location"]).query
    )

    return (
        params["state"][0],
        response.cookies[auth.OAUTH_COOKIE],
    )


def finish_pg_login(client, state, browser_token):
    return client.get(
        "/api/auth/callback",
        params={
            "state": state,
            "code": "fake-google-code",
        },
        headers={
            "Cookie": f"{auth.OAUTH_COOKIE}={browser_token}"
        },
    )


def login_pg(client):
    state, browser = begin_pg_login(client)

    response = finish_pg_login(
        client, state, browser
    )

    assert response.status_code == 303

    assert response.headers["location"].endswith(
        "?auth=connected"
    )

    return (
        response.cookies[auth.SESSION_COOKIE],
        response.cookies[auth.CSRF_COOKIE],
    )

def test_pg_login_and_replay(pg_auth, postgres_sessions):
    client, exchange, grant = pg_auth

    state, browser = begin_pg_login(client)

    with postgres_sessions() as db:
        saved = db.get(
            OAuthState, google.hash_token(state)
        )

        assert saved is not None

        assert saved.browser_hash == google.hash_token(
            browser
        )

    response = finish_pg_login(client, state, browser)

    assert response.headers["location"].endswith(
        "?auth=connected"
    )

    with postgres_sessions() as db:
        user = db.scalars(select(User)).one()
        integration = db.scalars(select(Integration)).one()
        session = db.scalars(select(Session)).one()

        assert user.google_sub == grant.sub
        assert integration.user_id == user.id
        assert integration.encrypted_tokens == grant.encrypted_tokens

        assert session.user_id == user.id

        assert session.token_hash == google.hash_token(
            response.cookies[auth.SESSION_COOKIE]
        )

        assert session.csrf_hash == google.hash_token(
            response.cookies[auth.CSRF_COOKIE]
        )

        assert db.get(
            OAuthState, google.hash_token(state)
        ) is None

    account = client.get("/api/me")

    assert account.status_code == 200
    assert account.json()["connected"] is True

    replay = finish_pg_login(client, state, browser)

    assert replay.headers["location"].endswith(
        "?auth=error"
    )

    exchange.assert_called_once()

def test_pg_wrong_browser(pg_auth, postgres_sessions):
    client, exchange, _ = pg_auth

    state, browser = begin_pg_login(client)

    response = finish_pg_login(
        client,
        state,
        google.generate_token(),
    )

    assert response.headers["location"].endswith(
        "?auth=error"
    )

    exchange.assert_not_called()

    with postgres_sessions() as db:
        assert db.get(
            OAuthState, google.hash_token(state)
        ) is not None

    response = finish_pg_login(client, state, browser)

    assert response.headers["location"].endswith(
        "?auth=connected"
    )

    exchange.assert_called_once()

def test_pg_expired_oauth_state(
    pg_auth,
    postgres_sessions,
):
    client, exchange, _ = pg_auth

    state, browser = begin_pg_login(client)

    with postgres_sessions.begin() as db:
        db.execute(
            update(OAuthState).values(
                expires_at=(
                    datetime.now(timezone.utc)
                    - timedelta(seconds=1)
                )
            )
        )

    response = finish_pg_login(client, state, browser)

    assert response.headers["location"].endswith(
        "?auth=error"
    )

    exchange.assert_not_called()

def test_pg_concurrent_state_consumption(
    pg_auth,
    postgres_sessions,
):
    client, _, _ = pg_auth

    state, browser = begin_pg_login(client)

    barrier = Barrier(2)

    def consume():
        with postgres_sessions() as db:
            barrier.wait(timeout=5)

            return auth.consume_oauth_state(
                db, state, browser
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(consume)
        second = pool.submit(consume)

        results = [
            first.result(timeout=10),
            second.result(timeout=10),
        ]

    assert sum(
        result is not None for result in results
    ) == 1

    with postgres_sessions() as db:
        assert db.get(
            OAuthState, google.hash_token(state)
        ) is None

def test_pg_rejected_grant(
    pg_auth,
    postgres_sessions,
):
    client, exchange, _ = pg_auth

    state, browser = begin_pg_login(client)

    exchange.side_effect = google.OAuthError(
        "REQUIRED_SCOPES_MISSING"
    )

    response = finish_pg_login(client, state, browser)

    assert response.headers["location"].endswith(
        "?auth=error"
    )

    with postgres_sessions() as db:
        assert db.get(
            OAuthState, google.hash_token(state)
        ) is None

        assert db.scalars(
            select(Session)
        ).first() is None

    replay = finish_pg_login(client, state, browser)

    assert replay.headers["location"].endswith(
        "?auth=error"
    )

    exchange.assert_called_once()

def test_pg_expired_session(
    pg_auth,
    postgres_sessions,
):
    client, _, _ = pg_auth

    login_pg(client)

    with postgres_sessions.begin() as db:
        db.execute(
            update(Session).values(
                expires_at=(
                    datetime.now(timezone.utc)
                    - timedelta(seconds=1)
                )
            )
        )

    assert client.get("/api/me").status_code == 401

def test_pg_csrf_rejection(
    pg_auth,
    postgres_sessions,
):
    client, _, _ = pg_auth

    login_pg(client)

    response = client.post(
        "/api/disconnect",
        headers={
            "Origin": "http://localhost:5173",
            "X-CSRF-Token": google.generate_token(),
        },
    )

    assert response.status_code == 403

    with postgres_sessions() as db:
        integration = db.scalars(
            select(Integration)
        ).one()

        assert integration.is_active is True
        assert integration.encrypted_tokens is not None

        assert db.scalars(
            select(Session)
        ).one() is not None

    assert client.get("/api/me").status_code == 200

def test_pg_disconnect(
    pg_auth,
    postgres_sessions,
):
    client, _, _ = pg_auth

    token, csrf = login_pg(client)

    with postgres_sessions() as db:
        generation = db.scalars(
            select(Integration)
        ).one().generation

    response = client.post(
        "/api/disconnect",
        headers={
            "Origin": "http://localhost:5173",
            "X-CSRF-Token": csrf,
        },
    )

    assert response.status_code == 200

    with postgres_sessions() as db:
        integration = db.scalars(
            select(Integration)
        ).one()

        assert integration.is_active is False
        assert integration.encrypted_tokens is None
        assert integration.granted_scopes == []
        assert integration.generation != generation

        assert db.scalars(
            select(Session)
        ).first() is None

    replay = client.get(
        "/api/me",
        headers={
            "Cookie": f"{auth.SESSION_COOKIE}={token}"
        },
    )

    assert replay.status_code == 401

def test_pg_reconnect(
    pg_auth,
    postgres_sessions,
):
    client, _, _ = pg_auth

    old_token, _ = login_pg(client)

    with postgres_sessions() as db:
        old_generation = db.scalars(
            select(Integration)
        ).one().generation

    new_token, _ = login_pg(client)

    assert new_token != old_token

    with postgres_sessions() as db:
        assert db.scalars(
            select(User)
        ).one() is not None

        integration = db.scalars(
            select(Integration)
        ).one()

        assert integration.generation != old_generation

        session = db.scalars(select(Session)).one()

        assert session.token_hash == google.hash_token(
            new_token
        )

    old_session = client.get(
        "/api/me",
        headers={
            "Cookie": f"{auth.SESSION_COOKIE}={old_token}"
        },
    )

    assert old_session.status_code == 401

    assert client.get("/api/me").status_code == 200

