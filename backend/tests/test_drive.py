from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth import limiter
from app.config import Settings, get_settings
from app.database import create_engine_from_url, dispose_db, get_db, init_db
from app.main import create_app
from app.models import FileChunk, User


@pytest.mark.asyncio
async def test_multi_user_auth_bcrypt_rate_limit_and_headers(
    client: httpx.AsyncClient,
    test_app,
) -> None:
    _app, session_factory, test_settings = test_app

    # Unauthenticated endpoints must return 401
    assert (await client.get("/api/drive")).status_code == 401
    assert (await client.get("/api/auth/me")).status_code == 401
    assert (await client.post("/api/folders", json={"name": "Nope"})).status_code == 401

    # Health check & security headers
    health = await client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "database": "connected"}
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert health.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in health.headers["permissions-policy"]

    # Auth config before first user
    cfg_before = (await client.get("/api/auth/config")).json()
    assert cfg_before == {"allow_registration": True, "has_users": False}

    # First registered user receives admin role & hashed bcrypt password
    reg1 = await client.post(
        "/api/auth/register",
        json={
            "email": "Admin@Example.com",
            "username": "Deva",
            "password": "StrongPassword123!",
        },
    )
    assert reg1.status_code == 201
    reg1_data = reg1.json()
    assert reg1_data["authenticated"] is True
    assert reg1_data["user"]["email"] == "admin@example.com"
    assert reg1_data["user"]["role"] == "admin"
    assert "drive_session" in reg1.cookies

    async with session_factory() as db:
        db_user = await db.scalar(select(User).where(User.email == "admin@example.com"))
        assert db_user is not None
        assert db_user.password_hash.startswith("$2b$")
        assert db_user.password_hash != "StrongPassword123!"

    # /api/auth/me works with Bearer or cookie
    me_res = await client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {reg1_data['access_token']}"},
    )
    assert me_res.status_code == 200
    assert me_res.json()["username"] == "Deva"

    # Second user receives standard 'user' role
    reg2 = await client.post(
        "/api/auth/register",
        json={
            "email": "second@example.com",
            "username": "Second",
            "password": "AnotherPassword123!",
        },
    )
    assert reg2.status_code == 201
    assert reg2.json()["user"]["role"] == "user"

    # Duplicate email rejected
    dup = await client.post(
        "/api/auth/register",
        json={
            "email": "admin@example.com",
            "username": "Dup",
            "password": "StrongPassword123!",
        },
    )
    assert dup.status_code == 409

    # Registration lock flag prevents new signups
    test_settings.allow_registration = False
    locked_reg = await client.post(
        "/api/auth/register",
        json={
            "email": "third@example.com",
            "username": "Third",
            "password": "StrongPassword123!",
        },
    )
    assert locked_reg.status_code == 403

    # Wrong password returns 401 and triggers slowapi rate limit after 10 attempts/minute
    limiter.reset()
    for _ in range(10):
        bad = await client.post(
            "/api/auth/login",
            json={"email": "admin@example.com", "password": "wrong-password"},
        )
        assert bad.status_code == 401

    throttled = await client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "StrongPassword123!"},
    )
    assert throttled.status_code == 429

    limiter.reset()
    ok_login = await client.post(
        "/api/auth/login",
        json={"email": "admin@example.com", "password": "StrongPassword123!"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["user"]["email"] == "admin@example.com"

    logout = await client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert logout.json()["authenticated"] is False


@pytest.mark.asyncio
async def test_owner_isolation_across_users(
    client: httpx.AsyncClient,
    mock_discord,
) -> None:
    u1 = (
        await client.post(
            "/api/auth/register",
            json={
                "email": "user1@example.com",
                "username": "UserOne",
                "password": "PasswordOne123!",
            },
        )
    ).json()
    u2 = (
        await client.post(
            "/api/auth/register",
            json={
                "email": "user2@example.com",
                "username": "UserTwo",
                "password": "PasswordTwo123!",
            },
        )
    ).json()

    h1 = {"Authorization": f"Bearer {u1['access_token']}"}
    h2 = {"Authorization": f"Bearer {u2['access_token']}"}

    folder = (
        await client.post("/api/folders", json={"name": "PrivateDocs"}, headers=h1)
    ).json()
    uploaded = (
        await client.post(
            "/api/files/upload",
            data={"folder_id": folder["id"]},
            files={"file": ("secret.txt", b"private-data", "text/plain")},
            headers=h1,
        )
    ).json()

    # User 2 sees empty drive and cannot read/modify/stream/delete User 1's items
    u2_drive = (await client.get("/api/drive", headers=h2)).json()
    assert u2_drive["folders"] == []
    assert u2_drive["files"] == []
    assert (await client.get(f"/api/files/{uploaded['id']}", headers=h2)).status_code == 404
    assert (await client.get(f"/api/files/{uploaded['id']}/content", headers=h2)).status_code == 404
    assert (
        await client.patch(
            f"/api/folders/{folder['id']}", json={"name": "Stolen"}, headers=h2
        )
    ).status_code == 404
    assert (await client.delete(f"/api/files/{uploaded['id']}", headers=h2)).status_code == 404


@pytest.mark.asyncio
async def test_legacy_sqlite_migration_preserves_files_and_claims_for_first_admin(
    tmp_path: Path,
) -> None:
    legacy_db = tmp_path / "legacy.db"
    con = sqlite3.connect(legacy_db)
    con.executescript(
        """
        CREATE TABLE folders (
            id VARCHAR(36) PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            parent_id VARCHAR(36),
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        );
        CREATE TABLE files (
            id VARCHAR(36) PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            mime_type VARCHAR(255) NOT NULL,
            size BIGINT NOT NULL,
            folder_id VARCHAR(36),
            status VARCHAR(32) NOT NULL,
            chunk_size INTEGER NOT NULL,
            total_chunks INTEGER NOT NULL,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        );
        CREATE TABLE file_chunks (
            id VARCHAR(36) PRIMARY KEY,
            file_id VARCHAR(36) NOT NULL,
            chunk_index INTEGER NOT NULL,
            size INTEGER NOT NULL,
            sha256 VARCHAR(64),
            webhook_id VARCHAR(64) NOT NULL,
            message_id VARCHAR(64) NOT NULL,
            attachment_id VARCHAR(64),
            attachment_url TEXT NOT NULL,
            url_expires_at DATETIME,
            created_at DATETIME NOT NULL
        );
        INSERT INTO folders VALUES ('f1', 'LegacyFolder', NULL, '2026-01-01 00:00:00', '2026-01-01 00:00:00');
        INSERT INTO files VALUES ('file1', 'legacy.bin', 'application/octet-stream', 100, 'f1', 'ready', 8388608, 1, '2026-01-01 00:00:00', '2026-01-01 00:00:00');
        INSERT INTO file_chunks VALUES ('c1', 'file1', 0, 100, NULL, 'wh1', 'msg1', NULL, 'https://example.com/c1', NULL, '2026-01-01 00:00:00');
        """
    )
    con.commit()
    con.close()

    limiter.reset()
    mig_settings = Settings(
        ENVIRONMENT="development",
        JWT_SECRET="migration-test-jwt-secret-with-32-bytes",
        ALLOW_REGISTRATION=True,
        database_url=f"sqlite+aiosqlite:///{legacy_db.as_posix()}",
        static_dir="",
    )
    mig_engine = create_engine_from_url(mig_settings.async_database_url)
    await init_db(mig_engine)
    session_factory = async_sessionmaker(mig_engine, class_=AsyncSession, expire_on_commit=False)

    app = create_app(custom_settings=mig_settings)
    app.state.settings = mig_settings
    app.state.session_factory = session_factory

    async def override_db():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_settings] = lambda: mig_settings
    app.dependency_overrides[get_db] = override_db

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as ac:
        reg = await ac.post(
            "/api/auth/register",
            json={
                "email": "first@example.com",
                "username": "FirstAdmin",
                "password": "AdminPassword123!",
            },
        )
        assert reg.status_code == 201
        assert reg.json()["user"]["role"] == "admin"
        headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

        root = (await ac.get("/api/drive", headers=headers)).json()
        assert [f["name"] for f in root["folders"]] == ["LegacyFolder"]

        inside = (await ac.get("/api/drive?folder_id=f1", headers=headers)).json()
        assert [f["name"] for f in inside["files"]] == ["legacy.bin"]

    await dispose_db(mig_engine)


@pytest.mark.asyncio
async def test_production_requires_strong_jwt_secret() -> None:
    prod_settings = Settings(ENVIRONMENT="production", JWT_SECRET="")
    with pytest.raises(RuntimeError):
        prod_settings.get_signing_key()


@pytest.mark.asyncio
async def test_chunked_upload_round_robin_and_range_streaming(
    auth_client: httpx.AsyncClient,
    test_app,
    mock_discord,
) -> None:
    _app, session_factory, _settings = test_app
    payload = bytes((i * 37) % 256 for i in range(4500))

    init_res = await auth_client.post(
        "/api/files/uploads/init",
        json={
            "filename": "sample-video.mp4",
            "mime_type": "video/mp4",
            "total_size": len(payload),
            "folder_id": None,
        },
    )
    assert init_res.status_code == 201
    init_data = init_res.json()
    upload_id = init_data["upload_id"]
    chunk_size = init_data["chunk_size"]
    assert chunk_size == 1024
    assert init_data["total_chunks"] == 5

    for idx in range(5):
        piece = payload[idx * chunk_size : (idx + 1) * chunk_size]
        chunk_res = await auth_client.put(
            f"/api/files/uploads/{upload_id}/chunks/{idx}",
            files={"chunk": (f"part_{idx}.bin", piece, "application/octet-stream")},
        )
        assert chunk_res.status_code == 200
        assert chunk_res.json()["uploaded_chunks"] == idx + 1

    complete_res = await auth_client.post(f"/api/files/uploads/{upload_id}/complete")
    assert complete_res.status_code == 200
    file_meta = complete_res.json()
    assert file_meta["name"] == "sample-video.mp4"
    assert file_meta["size"] == 4500
    assert file_meta["total_chunks"] == 5
    assert file_meta["preview_kind"] == "video"

    serialized = json.dumps(file_meta).lower()
    assert "discord" not in serialized
    assert "webhook" not in serialized

    used_webhooks = [wh_id for wh_id, _msg_id, _data in mock_discord.uploads]
    assert used_webhooks == ["wh1", "wh2", "wh3", "wh4", "wh1"]

    async with session_factory() as db:
        db_chunks = (
            await db.scalars(
                select(FileChunk)
                .where(FileChunk.file_id == upload_id)
                .order_by(FileChunk.chunk_index.asc())
            )
        ).all()
        assert [c.webhook_index for c in db_chunks] == [0, 1, 2, 3, 0]
        assert all(bool(c.message_id) for c in db_chunks)

    head_res = await auth_client.head(f"/api/files/{upload_id}/content")
    assert head_res.status_code == 200
    assert head_res.headers["accept-ranges"] == "bytes"
    assert head_res.headers["content-length"] == "4500"

    full_res = await auth_client.get(f"/api/files/{upload_id}/content?download=1")
    assert full_res.status_code == 200
    assert "attachment;" in full_res.headers["content-disposition"]
    assert full_res.content == payload

    range_res = await auth_client.get(
        f"/api/files/{upload_id}/content",
        headers={"Range": "bytes=900-2200"},
    )
    assert range_res.status_code == 206
    assert range_res.headers["content-range"] == "bytes 900-2200/4500"
    assert range_res.headers["content-length"] == str(2200 - 900 + 1)
    assert range_res.content == payload[900:2201]

    bad_range = await auth_client.get(
        f"/api/files/{upload_id}/content",
        headers={"Range": "bytes=5000-6000"},
    )
    assert bad_range.status_code == 416


@pytest.mark.asyncio
async def test_inline_xss_sanitization_and_path_traversal(
    auth_client: httpx.AsyncClient,
) -> None:
    res = await auth_client.post(
        "/api/files/upload",
        files={"file": ("../../payload.html", b"<script>alert(1)</script>", "text/html")},
    )
    assert res.status_code == 201
    meta = res.json()
    assert meta["name"] == "payload.html"

    inline = await auth_client.get(f"/api/files/{meta['id']}/content")
    assert inline.status_code == 200
    assert inline.headers["content-type"].startswith("text/plain")
    assert "payload.txt" in inline.headers["content-disposition"]
    assert "sandbox" in inline.headers["content-security-policy"]

    dl = await auth_client.get(f"/api/files/{meta['id']}/content?download=1")
    assert dl.status_code == 200
    assert "attachment;" in dl.headers["content-disposition"]
    assert "payload.html" in dl.headers["content-disposition"]


@pytest.mark.asyncio
async def test_webhook_429_rotates_and_expired_url_auto_refreshes(
    auth_client: httpx.AsyncClient,
    test_app,
    mock_discord,
) -> None:
    _app, session_factory, _settings = test_app
    mock_discord.rate_limit_once_webhook = "wh1"
    data = b"hello-world-chunked-content-" * 80

    upload_res = await auth_client.post(
        "/api/files/upload",
        files={"file": ("notes.txt", data, "text/plain")},
    )
    assert upload_res.status_code == 201
    file_id = upload_res.json()["id"]
    assert len(mock_discord.uploads) == 3
    assert [u[0] for u in mock_discord.uploads] == ["wh2", "wh3", "wh4"]

    async with session_factory() as db:
        chunks = (
            await db.scalars(
                select(FileChunk)
                .where(FileChunk.file_id == file_id)
                .order_by(FileChunk.chunk_index)
            )
        ).all()
        mock_discord.expired_urls.add(chunks[0].attachment_url)
        chunks[1].url_expires_at = None
        await db.commit()

    stream_res = await auth_client.get(f"/api/files/{file_id}/content")
    assert stream_res.status_code == 200
    assert stream_res.content == data
    assert len(mock_discord.refreshed) == 2

    async with session_factory() as db:
        refreshed_chunk = await db.scalar(
            select(FileChunk).where(
                FileChunk.file_id == file_id, FileChunk.chunk_index == 0
            )
        )
        assert "/v2/" in refreshed_chunk.attachment_url


@pytest.mark.asyncio
async def test_folders_hierarchy_move_search_and_cascade_delete(
    auth_client: httpx.AsyncClient,
    mock_discord,
) -> None:
    root_folder = (
        await auth_client.post("/api/folders", json={"name": "Projects"})
    ).json()
    sub_folder = (
        await auth_client.post(
            "/api/folders",
            json={"name": "Media", "parent_id": root_folder["id"]},
        )
    ).json()

    dup = await auth_client.post(
        "/api/folders",
        json={"name": "Media", "parent_id": root_folder["id"]},
    )
    assert dup.status_code == 409

    bad_move = await auth_client.patch(
        f"/api/folders/{root_folder['id']}",
        json={"parent_id": sub_folder["id"]},
    )
    assert bad_move.status_code == 400

    up = await auth_client.post(
        "/api/files/upload",
        data={"folder_id": sub_folder["id"]},
        files={"file": ("cover.png", b"\x89PNG\r\n\x1a\n" + b"x" * 1500, "image/png")},
    )
    assert up.status_code == 201
    file_id = up.json()["id"]

    listing = (
        await auth_client.get(f"/api/drive?folder_id={sub_folder['id']}")
    ).json()
    assert [b["name"] for b in listing["breadcrumbs"]] == [
        "My Drive",
        "Projects",
        "Media",
    ]
    assert len(listing["files"]) == 1

    search_res = (
        await auth_client.get("/api/drive/search?q=cover")
    ).json()
    assert len(search_res["files"]) == 1
    assert search_res["files"][0]["folder_path"] == "My Drive / Projects / Media"

    stats = (await auth_client.get("/api/drive/stats")).json()
    assert stats["total_files"] == 1
    assert stats["total_folders"] == 2
    assert stats["total_bytes"] == 1508

    moved = await auth_client.patch(
        f"/api/files/{file_id}",
        json={"folder_id": None, "name": "hero-cover.png"},
    )
    assert moved.status_code == 200
    assert moved.json()["folder_id"] is None
    assert moved.json()["name"] == "hero-cover.png"

    await auth_client.patch(
        f"/api/files/{file_id}",
        json={"folder_id": sub_folder["id"]},
    )
    del_res = await auth_client.delete(f"/api/folders/{root_folder['id']}")
    assert del_res.status_code == 204
    await asyncio.sleep(0.05)

    assert len(mock_discord.deleted) == 2
    after_stats = (await auth_client.get("/api/drive/stats")).json()
    assert after_stats["total_files"] == 0
    assert after_stats["total_folders"] == 0


@pytest.mark.asyncio
async def test_zero_byte_file_and_cancel_upload(
    auth_client: httpx.AsyncClient,
    mock_discord,
) -> None:
    init_zero = await auth_client.post(
        "/api/files/uploads/init",
        json={"filename": "empty.txt", "mime_type": "text/plain", "total_size": 0},
    )
    assert init_zero.status_code == 201
    zero_id = init_zero.json()["upload_id"]
    assert init_zero.json()["total_chunks"] == 0

    done = await auth_client.post(f"/api/files/uploads/{zero_id}/complete")
    assert done.status_code == 200
    content = await auth_client.get(f"/api/files/{zero_id}/content")
    assert content.status_code == 200
    assert content.content == b""

    init_cancel = await auth_client.post(
        "/api/files/uploads/init",
        json={"filename": "aborted.bin", "total_size": 2048},
    )
    cid = init_cancel.json()["upload_id"]
    await auth_client.put(
        f"/api/files/uploads/{cid}/chunks/0",
        files={"chunk": ("part_0.bin", b"a" * 1024, "application/octet-stream")},
    )
    cancel_res = await auth_client.delete(f"/api/files/uploads/{cid}")
    assert cancel_res.status_code == 204
    await asyncio.sleep(0.05)
    assert len(mock_discord.deleted) == 1


@pytest.mark.asyncio
async def test_parallel_raw_binary_chunk_uploads(
    auth_client: httpx.AsyncClient,
) -> None:
    payload = bytes((i * 19 + 7) % 256 for i in range(4200))
    init_res = await auth_client.post(
        "/api/files/uploads/init",
        json={
            "filename": "parallel-binary.bin",
            "mime_type": "application/octet-stream",
            "total_size": len(payload),
        },
    )
    assert init_res.status_code == 201
    uid = init_res.json()["upload_id"]
    csize = init_res.json()["chunk_size"]
    total_chunks = init_res.json()["total_chunks"]
    assert total_chunks == 5

    async def _send_raw(idx: int) -> httpx.Response:
        piece = payload[idx * csize : (idx + 1) * csize]
        return await auth_client.put(
            f"/api/files/uploads/{uid}/chunks/{idx}",
            content=piece,
            headers={"Content-Type": "application/octet-stream"},
        )

    responses = await asyncio.gather(*(_send_raw(i) for i in range(total_chunks)))
    assert all(r.status_code == 200 for r in responses)

    done = await auth_client.post(f"/api/files/uploads/{uid}/complete")
    assert done.status_code == 200
    assert done.json()["size"] == len(payload)

    downloaded = await auth_client.get(f"/api/files/{uid}/content")
    assert downloaded.status_code == 200
    assert downloaded.content == payload


@pytest.mark.asyncio
async def test_built_frontend_pwa_assets_served(tmp_path) -> None:
    built_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    assert (built_dist / "manifest.json").is_file()
    assert (built_dist / "service-worker.js").is_file()

    pwa_settings = Settings(
        ENVIRONMENT="development",
        discord_webhook_urls="",
        jwt_secret="secret-key-for-pwa-test-with-32-bytes",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'pwa.db').as_posix()}",
        static_dir=str(built_dist),
    )
    pwa_app = create_app(custom_settings=pwa_settings)
    engine = create_engine_from_url(pwa_settings.async_database_url)
    await init_db(engine)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def override_db():
        async with session_factory() as s:
            yield s

    pwa_app.dependency_overrides[get_db] = override_db

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=pwa_app),
        base_url="http://testserver",
    ) as ac:
        manifest_res = await ac.get("/manifest.json")
        assert manifest_res.status_code == 200
        assert manifest_res.json()["name"] == "AeroVault"

        sw_res = await ac.get("/service-worker.js")
        assert sw_res.status_code == 200
        assert "javascript" in sw_res.headers["content-type"].lower()
        assert "aerovault-shell-v4" in sw_res.text

        index_res = await ac.get("/")
        assert index_res.status_code == 200
        assert 'rel="manifest"' in index_res.text

        missing_api = await ac.get("/api/does-not-exist")
        assert missing_api.status_code == 404

    await dispose_db(engine)
