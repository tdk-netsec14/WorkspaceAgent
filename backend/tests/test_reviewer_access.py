import pytest
from cryptography.fernet import Fernet

from app.config import Settings
from app.tools.google import OAuthError, check_google_settings


def make_settings(reviewer_access=False, allowed_email="owner@gmail.com"):
    return Settings(
        _env_file=None,
        environment="test",
        database_url="postgresql://localhost/example",
        google_client_id="test-client-id",
        google_client_secret="test-client-secret",
        google_redirect_uri="http://localhost:5173/api/auth/callback",
        demo_allowed_email=allowed_email,
        reviewer_access_enabled=reviewer_access,
        token_encryption_key=Fernet.generate_key().decode(),
    )


def test_owner_allowed_by_default():
    settings = make_settings()

    assert settings.is_account_allowed("owner@gmail.com")


def test_other_account_denied_by_default():
    settings = make_settings()

    assert not settings.is_account_allowed("reviewer@gmail.com")


def test_email_normalization():
    settings = make_settings()

    assert settings.is_account_allowed(" OWNER@GMAIL.COM ")


def test_reviewer_access_accepts_other_account():
    settings = make_settings(reviewer_access=True)

    assert settings.is_account_allowed("reviewer@gmail.com")


def test_reviewer_access_without_demo_email():
    settings = make_settings(
        reviewer_access=True,
        allowed_email="",
    )

    assert settings.is_account_allowed("reviewer@gmail.com")


def test_disabled_reviewer_access_without_demo_email():
    settings = make_settings(allowed_email="")

    assert not settings.is_account_allowed("reviewer@gmail.com")


@pytest.mark.parametrize("reviewer_access", [False, True])
def test_empty_email_denied(reviewer_access):
    settings = make_settings(reviewer_access=reviewer_access)

    assert not settings.is_account_allowed(" ")


def test_google_settings_with_reviewer_access():
    settings = make_settings(
        reviewer_access=True,
        allowed_email="",
    )

    check_google_settings(settings)


def test_google_settings_without_authorized_account():
    settings = make_settings(allowed_email="")

    with pytest.raises(OAuthError, match="GOOGLE_NOT_CONFIGURED"):
        check_google_settings(settings)


def test_disabling_reviewer_access_restores_restriction():
    settings = make_settings(reviewer_access=True)

    assert settings.is_account_allowed("reviewer@gmail.com")

    settings.reviewer_access_enabled = False

    assert not settings.is_account_allowed("reviewer@gmail.com")
    assert settings.is_account_allowed("owner@gmail.com")
