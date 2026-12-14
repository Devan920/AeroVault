from __future__ import annotations

import json
import logging
import re
import secrets
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import AliasChoices, Field, PrivateAttr
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]

WEAK_JWT_SECRETS = {
    "",
    "replace-with-a-long-random-secret-key",
    "dev-secret-change-in-production-please",
    "changeme",
    "secret",
}


def _resolve_env_files() -> tuple[str, ...]:
    candidates = [
        PROJECT_ROOT / ".env.txt",
        PROJECT_ROOT / ".env",
        Path(".env.txt"),
        Path(".env"),
        Path("/etc/secrets/.env"),
    ]
    seen: set[Path] = set()
    existing: list[str] = []
    for candidate in candidates:
        resolved = candidate.resolve()
        if candidate.is_file() and resolved not in seen:
            seen.add(resolved)
            existing.append(str(candidate))
    return tuple(existing) if existing else (".env",)


class Settings(BaseSettings):
    """Application configuration loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=_resolve_env_files(),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    environment: str = Field(
        default="development",
        validation_alias=AliasChoices("ENVIRONMENT", "ENV"),
    )
    discord_webhook_urls: str = Field(
        default="",
        validation_alias=AliasChoices(
            "DISCORD_WEBHOOKS",
            "DISCORD_WEBHOOK_URLS",
            "DISCORD_WEBHOOK",
            "WEBHOOK_URLS",
        ),
    )
    jwt_secret: str = Field(
        default="",
        validation_alias=AliasChoices("JWT_SECRET"),
    )
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 168

    allow_registration: bool = Field(
        default=True,
        validation_alias=AliasChoices("ALLOW_REGISTRATION"),
    )

    database_url: str = "sqlite+aiosqlite:///./data/drive.db"
    chunk_size_bytes: int = 8 * 1024 * 1024  # 8 MiB
    max_upload_file_bytes: int = Field(
        default=5 * 1024 * 1024 * 1024,  # 5 GiB
        validation_alias=AliasChoices("MAX_UPLOAD_FILE_BYTES"),
    )

    host: str = "0.0.0.0"
    port: int = 8000
    static_dir: str = ""
    allowed_origins: str = Field(
        default=(
            "https://desktop-k9ggiuq.tailad05a7.ts.net,"
            "http://localhost:5173,http://127.0.0.1:5173,"
            "http://localhost:8000,http://127.0.0.1:8000"
        ),
        validation_alias=AliasChoices("ALLOWED_ORIGINS", "CORS_ORIGINS"),
    )
    discord_request_timeout: float = 120.0

    _ephemeral_jwt_secret: str = PrivateAttr(default="")

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in {"production", "prod"}

    def get_signing_key(self) -> str:
        """Return configured JWT_SECRET or raise in production if missing/weak."""
        raw = (self.jwt_secret or "").strip()
        if raw and raw.lower() not in WEAK_JWT_SECRETS and len(raw) >= 16:
            return raw

        if self.is_production:
            raise RuntimeError(
                "JWT_SECRET must be set to a strong random secret (at least 16 characters) when ENVIRONMENT=production."
            )

        if not self._ephemeral_jwt_secret:
            logger.warning(
                "JWT_SECRET is missing or weak; generating an ephemeral signing key for this process. Set a strong JWT_SECRET in .env."
            )
            self._ephemeral_jwt_secret = secrets.token_hex(32)
        return self._ephemeral_jwt_secret

    @property
    def webhook_urls(self) -> List[str]:
        """Parse comma-, semicolon-, newline-separated, or JSON-array webhook URLs."""
        raw = (self.discord_webhook_urls or "").strip()
        if not raw:
            return []

        items: list[str]
        if raw.startswith("["):
            try:
                parsed = json.loads(raw)
                items = [str(item) for item in parsed] if isinstance(parsed, list) else [raw]
            except json.JSONDecodeError:
                items = [part for part in re.split(r"[\r\n,;]+", raw)]
        else:
            items = [part for part in re.split(r"[\r\n,;]+", raw)]

        seen: set[str] = set()
        cleaned: list[str] = []
        for item in items:
            url = item.strip().strip('"').strip("'").rstrip("/")
            if url and url not in seen:
                seen.add(url)
                cleaned.append(url)
        return cleaned

    @property
    def async_database_url(self) -> str:
        """Normalize SQLite and PostgreSQL URLs to async drivers."""
        url = (self.database_url or "").strip()
        if url.startswith("postgres://"):
            return "postgresql+asyncpg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+asyncpg://" + url[len("postgresql://") :]
        if url.startswith("sqlite:///") and not url.startswith("sqlite+aiosqlite:///"):
            return "sqlite+aiosqlite:///" + url[len("sqlite:///") :]
        return url

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def resolved_static_dir(self) -> Path | None:
        if self.static_dir:
            candidate = Path(self.static_dir)
            return candidate if candidate.exists() else None
        default_dist = PROJECT_ROOT / "frontend" / "dist"
        return default_dist if default_dist.exists() else None


@lru_cache
def get_settings() -> Settings:
    return Settings()
