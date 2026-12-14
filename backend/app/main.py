from __future__ import annotations

from contextlib import asynccontextmanager
import mimetypes
from pathlib import Path

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/manifest+json", ".webmanifest")

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import Settings, get_settings
from app.database import async_session_factory, dispose_db, init_db
from app.routers import auth, drive, files, folders
from app.services.webhook_pool import WebhookPool


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    app_settings = custom_settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await init_db()
        app.state.settings = app_settings
        app.state.session_factory = async_session_factory
        app.state.webhook_pool = WebhookPool(
            webhook_urls=app_settings.webhook_urls,
            request_timeout=app_settings.discord_request_timeout,
        )
        try:
            yield
        finally:
            await app.state.webhook_pool.close()
            await dispose_db()

    app = FastAPI(
        title="AeroDrive",
        description="Personal cloud storage backed by chunked object storage",
        version="1.0.0",
        lifespan=lifespan,
    )

    if app_settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=app_settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.get("/health", tags=["system"])
    async def health_check() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(drive.router)
    app.include_router(folders.router)
    app.include_router(files.router)

    static_dir = app_settings.resolved_static_dir
    if static_dir is not None and static_dir.is_dir():
        assets_dir = static_dir / "assets"
        if assets_dir.is_dir():
            app.mount(
                "/assets",
                StaticFiles(directory=str(assets_dir)),
                name="frontend-assets",
            )

        index_file = static_dir / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path.startswith("api/") or full_path == "api":
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="API route not found",
                )
            candidate = (static_dir / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and static_dir.resolve() in candidate.parents
            ):
                return FileResponse(str(candidate))
            return FileResponse(str(index_file))

    return app


app = create_app()
