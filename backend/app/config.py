from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"

    database_url: SecretStr

    app_origin: str = "http://localhost:5173"
    google_redirect_uri: str = "http://localhost:5173/api/auth/callback"

    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")
    demo_allowed_email: str = ""

    token_encryption_key: SecretStr = SecretStr("")

    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
