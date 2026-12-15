from __future__ import annotations

from contextlib import asynccontextmanager
import asyncio
import logging
import mimetypes
import time

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import httpx
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings, get_settings
from app.database import (
    async_session_factory,
    create_engine_from_url,
    dispose_db,
    engine as default_engine,
    get_db,
    init_db,
)
from app.models import FileRecord, Folder
from app.routers import drive, files, folders
from app.services.metadata_backup import MetadataBackupManager
from app.services.webhook_pool import WebhookPool

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/manifest+json", ".webmanifest")


def _configure_logging(debug: bool = False) -> None:
    root_logger = logging.getLogger()
    level = logging.DEBUG if debug else logging.INFO
    if not root_logger.handlers:
        logging.basicConfig(
            level=level,
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S%z",
        )
    else:
        root_logger.setLevel(level)
    # Prevent third-party HTTP clients from logging full Discord webhook URLs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


_configure_logging(get_settings().debug)
logger = logging.getLogger("aerovault.app")


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    app_settings = custom_settings or get_settings()
    _configure_logging(app_settings.debug)
    strict_prod = app_settings.is_production and not app_settings.debug

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        uses_custom_engine = (
            custom_settings is not None
            and custom_settings.async_database_url != get_settings().async_database_url
        )
        active_engine = (
            create_engine_from_url(app_settings.async_database_url)
            if uses_custom_engine
            else default_engine
        )
        active_session_factory = (
            async_sessionmaker(active_engine, class_=AsyncSession, expire_on_commit=False)
            if uses_custom_engine
            else async_session_factory
        )

        await init_db(active_engine)
        app.state.settings = app_settings
        app.state.session_factory = active_session_factory
        http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=15.0,
                read=app_settings.discord_request_timeout,
                write=app_settings.discord_request_timeout,
                pool=30.0,
            ),
            follow_redirects=True,
            limits=httpx.Limits(
                max_connections=32 if len(app_settings.webhook_urls) <= 1 else 100,
                max_keepalive_connections=10 if len(app_settings.webhook_urls) <= 1 else 40,
                keepalive_expiry=60.0,
            ),
        )
        app.state.http_client = http_client
        webhook_count = len(app_settings.webhook_urls)
        webhook_pool = WebhookPool(
            webhook_urls=app_settings.webhook_urls,
            request_timeout=app_settings.discord_request_timeout,
            client=http_client,
            max_concurrent_uploads=1 if webhook_count <= 1 else max(2, min(8, webhook_count * 2)),
        )
        app.state.webhook_pool = webhook_pool

        backup_manager = None
        if app_settings.metadata_backup_enabled and (
            app_settings.metadata_backup_webhook_url or webhook_count > 0
        ):
            backup_manager = MetadataBackupManager(
                pool=webhook_pool,
                dedicated_webhook_url=app_settings.metadata_backup_webhook_url,
                configured_message_id=app_settings.metadata_snapshot_message_id,
            )
        app.state.metadata_backup = backup_manager

        if backup_manager is not None:
            try:
                stats_res = await asyncio.wait_for(
                    backup_manager.restore_if_empty(active_session_factory),
                    timeout=20.0,
                )
            except Exception as exc:
                logger.warning("startup_restore_skipped reason=%s", type(exc).__name__)
                async with active_session_factory() as db:
                    stats_res = {
                        "loaded_files": int(
                            await db.scalar(
                                select(func.count(FileRecord.id)).where(
                                    FileRecord.status == "ready"
                                )
                            )
                            or 0
                        ),
                        "loaded_folders": int(
                            await db.scalar(select(func.count(Folder.id))) or 0
                        ),
                        "restored_files": 0,
                        "restored_folders": 0,
                        "restored_chunks": 0,
                    }
        else:
            async with active_session_factory() as db:
                stats_res = {
                    "loaded_files": int(
                        await db.scalar(
                            select(func.count(FileRecord.id)).where(
                                FileRecord.status == "ready"
                            )
                        )
                        or 0
                    ),
                    "loaded_folders": int(
                        await db.scalar(select(func.count(Folder.id))) or 0
                    ),
                    "restored_files": 0,
                    "restored_folders": 0,
                    "restored_chunks": 0,
                }

        persistence_mode = (
            "database_url"
            if app_settings.is_external_database
            else ("sqlite_discord_backup" if backup_manager is not None else "sqlite_local")
        )
        logger.info(
            "startup_persistence mode=%s loaded_files=%d loaded_folders=%d restored_files=%d restored_folders=%d restored_chunks=%d",
            persistence_mode,
            stats_res["loaded_files"],
            stats_res["loaded_folders"],
            stats_res["restored_files"],
            stats_res["restored_folders"],
            stats_res["restored_chunks"],
        )
        logger.info(
            "Storage pool initialized (endpoints=%d, mode=%s, env=%s, debug=%s)",
            webhook_count,
            "single" if webhook_count == 1 else ("unconfigured" if webhook_count == 0 else "round-robin"),
            app_settings.environment,
            app_settings.debug,
        )
        try:
            yield
        finally:
            await webhook_pool.close()
            await http_client.aclose()
            await dispose_db(active_engine)

    app = FastAPI(
        title="AeroVault",
        description="Personal cloud storage service",
        version=app_settings.app_version,
        debug=app_settings.debug,
        docs_url=None if strict_prod else "/docs",
        redoc_url=None if strict_prod else "/redoc",
        openapi_url=None if strict_prod else "/openapi.json",
        lifespan=lifespan,
    )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = exc.errors()
        message = "Invalid request input"
        if errors:
            first = errors[0]
            msg = str(first.get("msg") or message)
            message = msg.removeprefix("Value error, ").strip() or message
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": message},
        )

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception(
            "Unhandled error on %s %s: %s",
            request.method,
            request.url.path,
            type(exc).__name__,
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error"},
        )

    @app.middleware("http")
    async def security_and_access_middleware(request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000, 1)

        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
        )

        req_path = request.url.path
        if req_path.startswith("/api/") and not req_path.endswith("/content"):
            response.headers.setdefault(
                "Cache-Control", "no-store, no-cache, must-revalidate, max-age=0"
            )
            response.headers.setdefault("Pragma", "no-cache")

        log_level = (
            logging.WARNING
            if response.status_code >= 400
            else (
                logging.INFO
                if (not strict_prod or duration_ms >= 500 or req_path.startswith("/api/files/uploads"))
                else logging.DEBUG
            )
        )
        logger.log(
            log_level,
            "http_request method=%s path=%s status=%d duration_ms=%.1f",
            request.method,
            req_path,
            response.status_code,
            duration_ms,
        )
        return response

    if app_settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=app_settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
            allow_headers=["Authorization", "Content-Type", "X-Requested-With", "Range"],
            expose_headers=[
                "Content-Range",
                "Content-Length",
                "Accept-Ranges",
                "Content-Disposition",
            ],
        )

    @app.get("/health", tags=["system"])
    @app.get("/api/health", tags=["system"])
    async def health_check(db: AsyncSession = Depends(get_db)) -> dict[str, str]:
        try:
            await db.execute(text("SELECT 1"))
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database unavailable",
            ) from exc
        return {"status": "ok", "database": "connected"}

    @app.get("/api/version", tags=["system"])
    async def get_app_version(
        settings: Settings = Depends(get_settings),
    ) -> dict[str, str]:
        return {
            "version": settings.app_version,
            "min_apk_version": settings.min_apk_version,
            "apk_download_url": settings.apk_download_url,
        }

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
            if strict_prod and full_path.strip("/") in {"docs", "redoc", "openapi.json"}:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Not found",
                )
            candidate = (static_dir / full_path).resolve()
            if (
                full_path
                and candidate.is_file()
                and static_dir.resolve() in candidate.parents
            ):
                no_store_headers = (
                    {"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"}
                    if candidate.name in {"service-worker.js", "index.html", "manifest.json"}
                    else None
                )
                return FileResponse(str(candidate), headers=no_store_headers)
            return FileResponse(
                str(index_file),
                headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
            )

    return app


app = create_app()
