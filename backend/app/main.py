from __future__ import annotations

from contextlib import asynccontextmanager
import logging
import mimetypes
import time

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.database import async_session_factory, dispose_db, get_db, init_db
from app.routers import drive, files, folders
from app.services.webhook_pool import WebhookPool

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/manifest+json", ".webmanifest")


def _configure_logging() -> None:
    root_logger = logging.getLogger()
    if not root_logger.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S%z",
        )
    # Prevent third-party HTTP clients from logging full Discord webhook URLs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


_configure_logging()
logger = logging.getLogger("aerovault.app")


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    app_settings = custom_settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await init_db()
        app.state.settings = app_settings
        app.state.session_factory = async_session_factory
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
        app.state.webhook_pool = WebhookPool(
            webhook_urls=app_settings.webhook_urls,
            request_timeout=app_settings.discord_request_timeout,
            client=http_client,
            max_concurrent_uploads=1 if webhook_count <= 1 else max(2, min(8, webhook_count * 2)),
        )
        logger.info(
            "Storage pool initialized (endpoints=%d, mode=%s)",
            webhook_count,
            "single" if webhook_count == 1 else ("unconfigured" if webhook_count == 0 else "round-robin"),
        )
        try:
            yield
        finally:
            await app.state.webhook_pool.close()
            await http_client.aclose()
            await dispose_db()

    app = FastAPI(
        title="AeroVault",
        description="Personal cloud storage service",
        version=app_settings.app_version,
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
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
        )

        logger.info(
            "http_request method=%s path=%s status=%d duration_ms=%.1f",
            request.method,
            request.url.path,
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
