from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.auth import login_rate_limiter
from app.config import Settings, get_settings
from app.database import create_engine_from_url, dispose_db, get_db, init_db
from app.main import create_app
from app.services.webhook_pool import WebhookPool


class MockDiscordServer:
    """In-memory mock of Discord Webhook API + signed CDN attachments."""

    def __init__(self) -> None:
        self.uploads: list[tuple[str, str, bytes]] = []
        self.messages: dict[tuple[str, str], dict] = {}
        self.deleted: list[tuple[str, str]] = []
        self.refreshed: list[tuple[str, str]] = []
        self.rate_limit_once_webhook: str | None = None
        self.expired_urls: set[str] = set()
        self._seq = 1000

    def build_transport(self) -> httpx.AsyncBaseTransport:
        server = self

        async def handler(request: httpx.Request) -> httpx.Response:
            url_str = str(request.url)
            path = request.url.path

            # CDN download: /cdn/{wh_id}/{msg_id}/{version}/{filename}
            if path.startswith("/cdn/"):
                if url_str in server.expired_urls:
                    return httpx.Response(403, json={"message": "Signed URL expired"})
                parts = path.strip("/").split("/")
                wh_id, msg_id = parts[1], parts[2]
                msg = server.messages.get((wh_id, msg_id))
                if not msg:
                    return httpx.Response(404, json={"message": "Not Found"})
                payload: bytes = msg["data"]
                range_hdr = request.headers.get("range")
                if range_hdr and range_hdr.startswith("bytes="):
                    start_s, end_s = range_hdr[6:].split("-", 1)
                    start = int(start_s)
                    end = int(end_s) if end_s else len(payload) - 1
                    sliced = payload[start : end + 1]
                    return httpx.Response(
                        206,
                        content=sliced,
                        headers={
                            "Content-Range": f"bytes {start}-{end}/{len(payload)}",
                            "Content-Length": str(len(sliced)),
                        },
                    )
                return httpx.Response(200, content=payload)

            # Webhook upload: POST /api/webhooks/{wh_id}/{token}?wait=true
            if request.method == "POST" and "/api/webhooks/" in path and "/messages/" not in path:
                segs = path.strip("/").split("/")
                wh_id = segs[2]

                if server.rate_limit_once_webhook == wh_id:
                    server.rate_limit_once_webhook = None
                    return httpx.Response(
                        429,
                        json={"message": "You are being rate limited.", "retry_after": 2.0},
                        headers={"Retry-After": "2.0"},
                    )

                body = request.content
                # Extract binary part from multipart/form-data
                marker = b"\r\n\r\n"
                first = body.find(marker)
                last = body.rfind(b"\r\n--")
                raw_chunk = body[first + 4 : last] if first != -1 and last != -1 else body

                server._seq += 1
                msg_id = str(server._seq)
                att_id = str(server._seq + 90000)
                cdn_url = (
                    f"https://cdn.mock.local/cdn/{wh_id}/{msg_id}/v1/chunk.bin"
                    "?ex=7fffffff&is=67000000&hm=abc123"
                )
                server.uploads.append((wh_id, msg_id, raw_chunk))
                server.messages[(wh_id, msg_id)] = {
                    "id": msg_id,
                    "webhook_id": wh_id,
                    "data": raw_chunk,
                    "url": cdn_url,
                }
                return httpx.Response(
                    200,
                    json={
                        "id": msg_id,
                        "webhook_id": wh_id,
                        "attachments": [
                            {
                                "id": att_id,
                                "filename": "chunk.bin",
                                "size": len(raw_chunk),
                                "url": cdn_url,
                            }
                        ],
                    },
                )

            # Message refresh: GET /api/webhooks/{wh_id}/{token}/messages/{msg_id}
            if request.method == "GET" and "/messages/" in path:
                segs = path.strip("/").split("/")
                wh_id = segs[2]
                msg_id = segs[-1]
                msg = server.messages.get((wh_id, msg_id))
                if not msg:
                    return httpx.Response(404, json={"message": "Unknown Message"})
                server.refreshed.append((wh_id, msg_id))
                fresh_url = (
                    f"https://cdn.mock.local/cdn/{wh_id}/{msg_id}/v2/chunk.bin"
                    "?ex=7fffffff&is=67000000&hm=refreshed"
                )
                msg["url"] = fresh_url
                return httpx.Response(
                    200,
                    json={
                        "id": msg_id,
                        "webhook_id": wh_id,
                        "attachments": [
                            {
                                "id": "99999",
                                "filename": "chunk.bin",
                                "size": len(msg["data"]),
                                "url": fresh_url,
                            }
                        ],
                    },
                )

            # Message delete: DELETE /api/webhooks/{wh_id}/{token}/messages/{msg_id}
            if request.method == "DELETE" and "/messages/" in path:
                segs = path.strip("/").split("/")
                wh_id = segs[2]
                msg_id = segs[-1]
                server.deleted.append((wh_id, msg_id))
                server.messages.pop((wh_id, msg_id), None)
                return httpx.Response(204)

            return httpx.Response(404, json={"detail": f"Unhandled mock route: {request.method} {url_str}"})

        return httpx.MockTransport(handler)


@pytest.fixture
def mock_discord() -> MockDiscordServer:
    return MockDiscordServer()


@pytest_asyncio.fixture
async def test_app(tmp_path: Path, mock_discord: MockDiscordServer):
    login_rate_limiter._attempts.clear()
    db_file = tmp_path / "test_drive.db"
    webhook_list = [
        "https://discord.com/api/webhooks/wh1/tok1",
        "https://discord.com/api/webhooks/wh2/tok2",
        "https://discord.com/api/webhooks/wh3/tok3",
        "https://discord.com/api/webhooks/wh4/tok4",
    ]
    test_settings = Settings(
        DISCORD_WEBHOOKS=",".join(webhook_list),
        ADMIN_PASSWORD="pin-9876",
        JWT_SECRET="test-jwt-secret-key-with-at-least-32-bytes",
        jwt_expire_hours=24,
        database_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
        chunk_size_bytes=1024,
        static_dir="",
    )

    test_engine = create_engine_from_url(test_settings.async_database_url)
    await init_db(test_engine)
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )

    app = create_app(custom_settings=test_settings)
    app.state.settings = test_settings
    app.state.session_factory = session_factory
    pool = WebhookPool(
        webhook_urls=test_settings.webhook_urls,
        transport=mock_discord.build_transport(),
    )
    app.state.webhook_pool = pool

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_db] = override_get_db

    yield app, session_factory

    await pool.close()
    await dispose_db(test_engine)


@pytest_asyncio.fixture
async def client(test_app):
    app, _ = test_app
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac


@pytest_asyncio.fixture
async def auth_client(client: httpx.AsyncClient) -> httpx.AsyncClient:
    resp = await client.post("/api/auth/login", json={"password": "pin-9876"})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client
