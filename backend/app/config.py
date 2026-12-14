from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _resolve_env_files() -> tuple[str, ...]:
    candidates = [
        PROJECT_ROOT / ".env.txt",
        PROJECT_ROOT / ".env",
        Path(".env.txt"),
        Path(".env"),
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

    discord_webhook_urls: str = Field(
        default="",
        validation_alias=AliasChoices("DISCORD_WEBHOOKS", "DISCORD_WEBHOOK_URLS"),
    )
    auth_password: str = Field(
        default="change-me-1234",
        validation_alias=AliasChoices("ADMIN_PASSWORD", "AUTH_PASSWORD"),
    )
    jwt_secret: str = Field(
        default="dev-secret-change-in-production-please",
        validation_alias=AliasChoices("JWT_SECRET"),
    )
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 168

    database_url: str = "sqlite+aiosqlite:///./data/drive.db"
    chunk_size_bytes: int = 8 * 1024 * 1024  # 8 MiB
    max_upload_file_bytes: int = 5 * 1024 * 1024 * 1024  # 5 GiB

    host: str = "0.0.0.0"
    port: int = 8000
    static_dir: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    discord_request_timeout: float = 120.0

    @property
    def webhook_urls(self) -> List[str]:
        """Parse comma-separated, newline-separated, or JSON-array webhook URLs."""
        raw = (self.discord_webhook_urls or "").strip()
        if not raw:
            return []

        items: list[str]
        if raw.startswith("["):
            try:
                parsed = json.loads(raw)
                items = [str(item) for item in parsed] if isinstance(parsed, list) else [raw]
            except json.JSONDecodeError:
                items = [part for line in raw.splitlines() for part in line.split(",")]
        else:
            items = [part for line in raw.splitlines() for part in line.split(",")]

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
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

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
