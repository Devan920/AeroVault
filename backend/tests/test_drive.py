from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import Settings, get_settings
from app.database import create_engine_from_url, dispose_db, get_db, init_db
from app.main import create_app
from app.models import FileChunk
from app.services.metadata_backup import MetadataBackupManager
from app.services.webhook_pool import WebhookPool


@pytest.mark.asyncio
async def test_open_access_health_and_security_headers(
    client: httpx.AsyncClient,
) -> None:
    health = await client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "database": "connected"}
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert health.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in health.headers["permissions-policy"]

    version_res = await client.get("/api/version")
    assert version_res.status_code == 200
    version_json = version_res.json()
    assert version_json["version"] == "2.0.0"
    assert version_json["min_apk_version"] == "2.0.0"
    assert version_json["apk_download_url"].startswith("https://")

    drive = await client.get("/api/drive")
    assert drive.status_code == 200
    assert drive.json()["folders"] == []
    assert drive.json()["files"] == []

    stats = await client.get("/api/drive/stats")
    assert stats.status_code == 200
    stats_json = stats.json()
    assert stats_json["total_files"] == 0
    assert stats_json["total_folders"] == 0
    assert stats_json["total_bytes"] == 0
    assert isinstance(stats_json["category_breakdown"], dict)

    created = await client.post("/api/folders", json={"name": "DirectAccess"})
    assert created.status_code == 201
    assert created.json()["name"] == "DirectAccess"


@pytest.mark.asyncio
async def test_legacy_sqlite_migration_preserves_files_directly(
    tmp_path: Path,
    mock_discord,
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

    mig_settings = Settings(
        ENVIRONMENT="development",
        DISCORD_WEBHOOKS="https://discord.com/api/webhooks/wh1/tok1",
        database_url=f"sqlite+aiosqlite:///{legacy_db.as_posix()}",
        chunk_size_bytes=1024,
        static_dir="",
    )
    mig_engine = create_engine_from_url(mig_settings.async_database_url)
    await init_db(mig_engine)
    session_factory = async_sessionmaker(mig_engine, class_=AsyncSession, expire_on_commit=False)

    app = create_app(custom_settings=mig_settings)
    app.state.settings = mig_settings
    app.state.session_factory = session_factory
    pool = WebhookPool(
        webhook_urls=mig_settings.webhook_urls,
        transport=mock_discord.build_transport(),
    )
    app.state.webhook_pool = pool

    async def override_db():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_settings] = lambda: mig_settings
    app.dependency_overrides[get_db] = override_db

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as ac:
        root = (await ac.get("/api/drive")).json()
        assert [f["name"] for f in root["folders"]] == ["LegacyFolder"]

        inside = (await ac.get("/api/drive?folder_id=f1")).json()
        assert [f["name"] for f in inside["files"]] == ["legacy.bin"]

        up = await ac.post(
            "/api/files/uploads/init",
            json={"filename": "new.txt", "mime_type": "text/plain", "total_size": 5, "folder_id": "f1"},
        )
        assert up.status_code == 201

    await pool.close()
    await dispose_db(mig_engine)


@pytest.mark.asyncio
async def test_auth_era_sqlite_with_owner_id_column_works_without_login(
    tmp_path: Path,
    mock_discord,
) -> None:
    auth_era_db = tmp_path / "auth_era.db"
    con = sqlite3.connect(auth_era_db)
    con.executescript(
        """
        CREATE TABLE users (id VARCHAR(36) PRIMARY KEY);
        CREATE TABLE folders (
            id VARCHAR(36) PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            parent_id VARCHAR(36),
            owner_id VARCHAR(36),
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        );
        CREATE TABLE files (
            id VARCHAR(36) PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            mime_type VARCHAR(255) NOT NULL,
            size BIGINT NOT NULL,
            folder_id VARCHAR(36),
            owner_id VARCHAR(36),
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
            webhook_index INTEGER NOT NULL DEFAULT 0,
            webhook_id VARCHAR(64) NOT NULL,
            message_id VARCHAR(64) NOT NULL,
            attachment_id VARCHAR(64),
            attachment_url TEXT NOT NULL,
            url_expires_at DATETIME,
            created_at DATETIME NOT NULL
        );
        """
    )
    con.commit()
    con.close()

    settings = Settings(
        ENVIRONMENT="development",
        DISCORD_WEBHOOKS="https://discord.com/api/webhooks/wh1/tok1",
        database_url=f"sqlite+aiosqlite:///{auth_era_db.as_posix()}",
        chunk_size_bytes=1024,
        static_dir="",
    )
    engine = create_engine_from_url(settings.async_database_url)
    await init_db(engine)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    app = create_app(custom_settings=settings)
    app.state.settings = settings
    app.state.session_factory = session_factory
    pool = WebhookPool(
        webhook_urls=settings.webhook_urls,
        transport=mock_discord.build_transport(),
    )
    app.state.webhook_pool = pool

    async def override_db():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db] = override_db

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as ac:
        created_folder = await ac.post("/api/folders", json={"name": "OwnedEra"})
        assert created_folder.status_code == 201
        fid = created_folder.json()["id"]

        up = await ac.post(
            "/api/files/upload",
            data={"folder_id": fid},
            files={"file": ("hello.txt", b"hello-world", "text/plain")},
        )
        assert up.status_code == 201
        assert up.json()["name"] == "hello.txt"

    await pool.close()
    await dispose_db(engine)


@pytest.mark.asyncio
async def test_chunked_upload_round_robin_and_range_streaming(
    client: httpx.AsyncClient,
    test_app,
    mock_discord,
    caplog,
) -> None:
    _app, session_factory, _settings = test_app
    payload = bytes((i * 37) % 256 for i in range(4500))

    with caplog.at_level("INFO"):
        init_res = await client.post(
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
        assert init_data["concurrency"] == 2

        for idx in range(5):
            piece = payload[idx * chunk_size : (idx + 1) * chunk_size]
            chunk_res = await client.put(
                f"/api/files/uploads/{upload_id}/chunks/{idx}",
                files={"chunk": (f"part_{idx}.bin", piece, "application/octet-stream")},
            )
            assert chunk_res.status_code == 200
            assert chunk_res.json()["uploaded_chunks"] == idx + 1

        complete_res = await client.post(f"/api/files/uploads/{upload_id}/complete")
        assert complete_res.status_code == 200
        file_meta = complete_res.json()

    joined_logs = "\n".join(rec.message for rec in caplog.records)
    assert "all_chunks_done" in joined_logs
    assert "sqlite_commit_start" in joined_logs
    assert "sqlite_commit_done" in joined_logs
    assert "returning_200" in joined_logs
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

    head_res = await client.head(f"/api/files/{upload_id}/content")
    assert head_res.status_code == 200
    assert head_res.headers["accept-ranges"] == "bytes"
    assert head_res.headers["content-length"] == "4500"

    full_res = await client.get(f"/api/files/{upload_id}/content?download=1")
    assert full_res.status_code == 200
    assert "attachment;" in full_res.headers["content-disposition"]
    assert full_res.content == payload

    range_res = await client.get(
        f"/api/files/{upload_id}/content",
        headers={"Range": "bytes=900-2200"},
    )
    assert range_res.status_code == 206
    assert range_res.headers["content-range"] == "bytes 900-2200/4500"
    assert range_res.headers["content-length"] == str(2200 - 900 + 1)
    assert range_res.content == payload[900:2201]

    bad_range = await client.get(
        f"/api/files/{upload_id}/content",
        headers={"Range": "bytes=5000-6000"},
    )
    assert bad_range.status_code == 416


@pytest.mark.asyncio
async def test_inline_xss_sanitization_and_path_traversal(
    client: httpx.AsyncClient,
) -> None:
    res = await client.post(
        "/api/files/upload",
        files={"file": ("../../payload.html", b"<script>alert(1)</script>", "text/html")},
    )
    assert res.status_code == 201
    meta = res.json()
    assert meta["name"] == "payload.html"

    inline = await client.get(f"/api/files/{meta['id']}/content")
    assert inline.status_code == 200
    assert inline.headers["content-type"].startswith("text/plain")
    assert "payload.txt" in inline.headers["content-disposition"]
    assert "sandbox" in inline.headers["content-security-policy"]

    dl = await client.get(f"/api/files/{meta['id']}/content?download=1")
    assert dl.status_code == 200
    assert "attachment;" in dl.headers["content-disposition"]
    assert "payload.html" in dl.headers["content-disposition"]


@pytest.mark.asyncio
async def test_webhook_429_rotates_and_expired_url_auto_refreshes(
    client: httpx.AsyncClient,
    test_app,
    mock_discord,
) -> None:
    _app, session_factory, _settings = test_app
    mock_discord.rate_limit_once_webhook = "wh1"
    data = b"hello-world-chunked-content-" * 80

    upload_res = await client.post(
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

    stream_res = await client.get(f"/api/files/{file_id}/content")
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
    client: httpx.AsyncClient,
    mock_discord,
) -> None:
    root_folder = (
        await client.post("/api/folders", json={"name": "Projects"})
    ).json()
    sub_folder = (
        await client.post(
            "/api/folders",
            json={"name": "Media", "parent_id": root_folder["id"]},
        )
    ).json()

    dup = await client.post(
        "/api/folders",
        json={"name": "Media", "parent_id": root_folder["id"]},
    )
    assert dup.status_code == 409

    bad_move = await client.patch(
        f"/api/folders/{root_folder['id']}",
        json={"parent_id": sub_folder["id"]},
    )
    assert bad_move.status_code == 400

    up = await client.post(
        "/api/files/upload",
        data={"folder_id": sub_folder["id"]},
        files={"file": ("cover.png", b"\x89PNG\r\n\x1a\n" + b"x" * 1500, "image/png")},
    )
    assert up.status_code == 201
    file_id = up.json()["id"]

    listing = (
        await client.get(f"/api/drive?folder_id={sub_folder['id']}")
    ).json()
    assert [b["name"] for b in listing["breadcrumbs"]] == [
        "My Drive",
        "Projects",
        "Media",
    ]
    assert len(listing["files"]) == 1

    search_res = (
        await client.get("/api/drive/search?q=cover")
    ).json()
    assert len(search_res["files"]) == 1
    assert search_res["files"][0]["folder_path"] == "My Drive / Projects / Media"

    stats = (await client.get("/api/drive/stats")).json()
    assert stats["total_files"] == 1
    assert stats["total_folders"] == 2
    assert stats["total_bytes"] == 1508

    moved = await client.patch(
        f"/api/files/{file_id}",
        json={"folder_id": None, "name": "hero-cover.png"},
    )
    assert moved.status_code == 200
    assert moved.json()["folder_id"] is None
    assert moved.json()["name"] == "hero-cover.png"

    await client.patch(
        f"/api/files/{file_id}",
        json={"folder_id": sub_folder["id"]},
    )
    del_res = await client.delete(f"/api/folders/{root_folder['id']}")
    assert del_res.status_code == 204
    await asyncio.sleep(0.05)

    assert len(mock_discord.deleted) == 2
    after_stats = (await client.get("/api/drive/stats")).json()
    assert after_stats["total_files"] == 0
    assert after_stats["total_folders"] == 0


@pytest.mark.asyncio
async def test_zero_byte_file_and_cancel_upload(
    client: httpx.AsyncClient,
    mock_discord,
) -> None:
    init_zero = await client.post(
        "/api/files/uploads/init",
        json={"filename": "empty.txt", "mime_type": "text/plain", "total_size": 0},
    )
    assert init_zero.status_code == 201
    zero_id = init_zero.json()["upload_id"]
    assert init_zero.json()["total_chunks"] == 0

    done = await client.post(f"/api/files/uploads/{zero_id}/complete")
    assert done.status_code == 200
    content = await client.get(f"/api/files/{zero_id}/content")
    assert content.status_code == 200
    assert content.content == b""

    init_cancel = await client.post(
        "/api/files/uploads/init",
        json={"filename": "aborted.bin", "total_size": 2048},
    )
    cid = init_cancel.json()["upload_id"]
    await client.put(
        f"/api/files/uploads/{cid}/chunks/0",
        files={"chunk": ("part_0.bin", b"a" * 1024, "application/octet-stream")},
    )
    cancel_res = await client.delete(f"/api/files/uploads/{cid}")
    assert cancel_res.status_code == 204
    await asyncio.sleep(0.05)
    assert len(mock_discord.deleted) == 1


@pytest.mark.asyncio
async def test_parallel_raw_binary_chunk_uploads(
    client: httpx.AsyncClient,
) -> None:
    payload = bytes((i * 19 + 7) % 256 for i in range(4200))
    init_res = await client.post(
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
        return await client.put(
            f"/api/files/uploads/{uid}/chunks/{idx}",
            content=piece,
            headers={"Content-Type": "application/octet-stream"},
        )

    responses = await asyncio.gather(*(_send_raw(i) for i in range(total_chunks)))
    assert all(r.status_code == 200 for r in responses)

    done = await client.post(f"/api/files/uploads/{uid}/complete")
    assert done.status_code == 200
    assert done.json()["size"] == len(payload)

    downloaded = await client.get(f"/api/files/{uid}/content")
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
        assert "aerovault-shell-v11" in sw_res.text
        assert 'cache: "no-store"' in sw_res.text

        index_res = await ac.get("/")
        assert index_res.status_code == 200
        assert 'rel="manifest"' in index_res.text

        asset_js = next((built_dist / "assets").glob("*.js"))
        assert "/api/auth" not in asset_js.read_text(encoding="utf-8")

        missing_api = await ac.get("/api/does-not-exist")
        assert missing_api.status_code == 404

    await dispose_db(engine)


@pytest.mark.asyncio
async def test_single_webhook_parallel_uploads_and_query_params(
    tmp_path: Path,
    mock_discord,
) -> None:
    single_settings = Settings(
        ENVIRONMENT="development",
        DISCORD_WEBHOOKS="https://discord.com/api/webhooks/wh1/tok1?wait=true&thread_id=42",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'single.db').as_posix()}",
        chunk_size_bytes=1024,
        static_dir="",
    )
    assert single_settings.webhook_urls == [
        "https://discord.com/api/webhooks/wh1/tok1?wait=true&thread_id=42"
    ]

    engine = create_engine_from_url(single_settings.async_database_url)
    await init_db(engine)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    app = create_app(custom_settings=single_settings)
    app.state.settings = single_settings
    app.state.session_factory = session_factory
    pool = WebhookPool(
        webhook_urls=single_settings.webhook_urls,
        transport=mock_discord.build_transport(),
    )
    assert pool.node_count == 1
    assert pool._nodes[0].upload_url() == (
        "https://discord.com/api/webhooks/wh1/tok1?thread_id=42&wait=true"
    )
    assert pool._nodes[0].message_url("999") == (
        "https://discord.com/api/webhooks/wh1/tok1/messages/999?thread_id=42"
    )
    app.state.webhook_pool = pool

    async def override_db():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_settings] = lambda: single_settings
    app.dependency_overrides[get_db] = override_db

    mock_discord.rate_limit_once_webhook = "wh1"
    payload = b"single-webhook-chunk-" * 200  # 4200 bytes -> 5 chunks

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as ac:
        init_res = await ac.post(
            "/api/files/uploads/init",
            json={
                "filename": ("long_" * 60) + "archive.bin",
                "mime_type": None,
                "total_size": len(payload),
                "folder_id": "",
            },
        )
        assert init_res.status_code == 201
        assert init_res.json()["concurrency"] == 1
        uid = init_res.json()["upload_id"]
        csize = init_res.json()["chunk_size"]
        total_chunks = init_res.json()["total_chunks"]
        assert total_chunks == 5

        async def _send_raw(idx: int) -> httpx.Response:
            return await ac.put(
                f"/api/files/uploads/{uid}/chunks/{idx}",
                content=payload[idx * csize : (idx + 1) * csize],
                headers={"Content-Type": "application/octet-stream"},
            )

        responses = await asyncio.gather(*(_send_raw(i) for i in range(total_chunks)))
        assert all(r.status_code == 200 for r in responses)

        # Retry duplicate chunk idempotently without IntegrityError
        dup_res = await ac.put(
            f"/api/files/uploads/{uid}/chunks/0",
            files={"file": ("part_0.bin", payload[:csize], "application/octet-stream")},
        )
        assert dup_res.status_code == 200

        done = await ac.post(f"/api/files/uploads/{uid}/complete")
        assert done.status_code == 200
        assert done.json()["name"].endswith(".bin")
        assert len(done.json()["name"]) <= 255

        streamed = await ac.get(f"/api/files/{uid}/content")
        assert streamed.status_code == 200
        assert streamed.content == payload

    await pool.close()
    await dispose_db(engine)


@pytest.mark.asyncio
async def test_unconfigured_webhooks_returns_clean_503(tmp_path: Path) -> None:
    empty_settings = Settings(
        ENVIRONMENT="development",
        discord_webhook_urls="",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'empty.db').as_posix()}",
        static_dir="",
    )
    engine = create_engine_from_url(empty_settings.async_database_url)
    await init_db(engine)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    app = create_app(custom_settings=empty_settings)
    app.state.settings = empty_settings
    app.state.session_factory = session_factory
    pool = WebhookPool(webhook_urls=[])
    app.state.webhook_pool = pool

    async def override_db():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_settings] = lambda: empty_settings
    app.dependency_overrides[get_db] = override_db

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as ac:
        res = await ac.post(
            "/api/files/uploads/init",
            json={"filename": "photo.png", "mime_type": "image/png", "total_size": 128},
        )
        assert res.status_code == 503
        assert "DISCORD_WEBHOOKS" in res.json()["detail"]

    await pool.close()
    await dispose_db(engine)


@pytest.mark.asyncio
async def test_chunk_size_capped_and_retry_limit_raises_502(tmp_path: Path) -> None:
    calls = {"count": 0}

    async def always_500(_request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(502, json={"message": "Bad Gateway"})

    cap_settings = Settings(
        ENVIRONMENT="development",
        DISCORD_WEBHOOKS="https://discord.com/api/webhooks/wh1/tok1",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'cap.db').as_posix()}",
        chunk_size_bytes=32 * 1024 * 1024,  # oversized -> must cap at 8 MiB
        static_dir="",
    )
    engine = create_engine_from_url(cap_settings.async_database_url)
    await init_db(engine)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    app = create_app(custom_settings=cap_settings)
    app.state.settings = cap_settings
    app.state.session_factory = session_factory
    pool = WebhookPool(
        webhook_urls=cap_settings.webhook_urls,
        transport=httpx.MockTransport(always_500),
    )
    app.state.webhook_pool = pool

    async def override_db():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_settings] = lambda: cap_settings
    app.dependency_overrides[get_db] = override_db

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as ac:
        init_res = await ac.post(
            "/api/files/uploads/init",
            json={"filename": "fail.bin", "mime_type": "application/octet-stream", "total_size": 1024},
        )
        assert init_res.status_code == 201
        assert init_res.json()["chunk_size"] == 8 * 1024 * 1024
        assert init_res.json()["concurrency"] == 1
        uid = init_res.json()["upload_id"]

        # Patch asyncio.sleep inside webhook_pool only for fast retry verification, or let real <8s run?
        chunk_res = await ac.put(
            f"/api/files/uploads/{uid}/chunks/0",
            content=b"x" * 1024,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert chunk_res.status_code == 502
        assert calls["count"] == 6  # 1 initial + 5 retries max

    await pool.close()
    await dispose_db(engine)


@pytest.mark.asyncio
async def test_mkv_and_exe_upload_as_neutral_bin_and_log_discord_errors(
    tmp_path: Path,
    mock_discord,
    caplog,
) -> None:
    single_settings = Settings(
        ENVIRONMENT="development",
        DISCORD_WEBHOOKS="https://discord.com/api/webhooks/wh1/tok1",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'mkv_exe.db').as_posix()}",
        chunk_size_bytes=1024,
        static_dir="",
    )
    engine = create_engine_from_url(single_settings.async_database_url)
    await init_db(engine)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    app = create_app(custom_settings=single_settings)
    app.state.settings = single_settings
    app.state.session_factory = session_factory
    pool = WebhookPool(
        webhook_urls=single_settings.webhook_urls,
        transport=mock_discord.build_transport(),
        single_webhook_delay=0.05,
    )
    app.state.webhook_pool = pool

    async def override_db():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_settings] = lambda: single_settings
    app.dependency_overrides[get_db] = override_db

    mkv_bytes = b"\x1a\x45\xdf\xa3" + (b"video-frame-" * 220)  # > 2 chunks
    exe_bytes = b"MZ\x90\x00" + (b"pe-section-" * 180)  # > 1 chunk

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as ac:
        init_mkv = await ac.post(
            "/api/files/uploads/init",
            json={
                "filename": "movie.mkv",
                "mime_type": "video/x-matroska",
                "total_size": len(mkv_bytes),
            },
        )
        assert init_mkv.status_code == 201
        assert init_mkv.json()["concurrency"] == 1
        mkv_id = init_mkv.json()["upload_id"]
        csize = init_mkv.json()["chunk_size"]
        for i in range(init_mkv.json()["total_chunks"]):
            part = mkv_bytes[i * csize : (i + 1) * csize]
            r = await ac.put(
                f"/api/files/uploads/{mkv_id}/chunks/{i}",
                content=part,
                headers={"Content-Type": "application/octet-stream"},
            )
            assert r.status_code == 200
        done_mkv = await ac.post(f"/api/files/uploads/{mkv_id}/complete")
        assert done_mkv.status_code == 200
        assert done_mkv.json()["name"] == "movie.mkv"
        assert done_mkv.json()["mime_type"] == "video/x-matroska"

        exe_res = await ac.post(
            "/api/files/upload",
            files={"file": ("installer.exe", exe_bytes, "application/x-msdownload")},
        )
        assert exe_res.status_code == 201
        assert exe_res.json()["name"] == "installer.exe"
        assert exe_res.json()["mime_type"] == "application/x-msdownload"

    # Discord received neutral chunk_{idx}.bin filenames and application/octet-stream only
    assert [m["filename"] for m in mock_discord.upload_metadata] == [
        "chunk_0.bin",
        "chunk_1.bin",
        "chunk_2.bin",
        "chunk_0.bin",
        "chunk_1.bin",
    ]
    assert all(m["content_type"] == "application/octet-stream" for m in mock_discord.upload_metadata)

    # Verify Discord HTTP 400 error status & snippet are logged at ERROR level
    async def reject_400(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"message": "Request entity rejected", "code": 40005})

    bad_pool = WebhookPool(
        webhook_urls=single_settings.webhook_urls,
        transport=httpx.MockTransport(reject_400),
    )
    with caplog.at_level("ERROR"):
        with pytest.raises(Exception):
            await bad_pool.upload_chunk(b"test", "chunk_0.bin")

    assert any(
        "discord_chunk_failed" in rec.message and "400" in rec.message and "40005" in rec.message
        for rec in caplog.records
    )

    await bad_pool.close()
    await pool.close()
    await dispose_db(engine)


@pytest.mark.asyncio
async def test_image_uploads_and_unhealthy_webhook_failover_across_pool(
    tmp_path: Path,
    mock_discord,
    caplog,
) -> None:
    """Images (.jpg/.png/.webp) upload as neutral .bin chunks and survive 404 webhooks in multi-node pools."""
    inner_transport = mock_discord.build_transport()

    class UnhealthyFirstWebhookTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if (
                request.method == "POST"
                and "/api/webhooks/wh1/" in path
                and "/messages/" not in path
            ):
                return httpx.Response(
                    404,
                    json={"message": "Unknown Webhook", "code": 10015},
                )
            return await inner_transport.handle_async_request(request)

        async def aclose(self) -> None:
            await inner_transport.aclose()

    multi_settings = Settings(
        ENVIRONMENT="development",
        DISCORD_WEBHOOKS=(
            "https://discord.com/api/webhooks/wh1/tok1,"
            "https://discord.com/api/webhooks/wh2/tok2,"
            "https://discord.com/api/webhooks/wh3/tok3"
        ),
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'images_failover.db').as_posix()}",
        chunk_size_bytes=1024,
        static_dir="",
    )
    engine = create_engine_from_url(multi_settings.async_database_url)
    await init_db(engine)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    app = create_app(custom_settings=multi_settings)
    app.state.settings = multi_settings
    app.state.session_factory = session_factory
    pool = WebhookPool(
        webhook_urls=multi_settings.webhook_urls,
        transport=UnhealthyFirstWebhookTransport(),
    )
    app.state.webhook_pool = pool

    async def override_db():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_settings] = lambda: multi_settings
    app.dependency_overrides[get_db] = override_db

    jpg_bytes = b"\xff\xd8\xff\xe0" + (b"jpeg-data-" * 60)
    png_bytes = b"\x89PNG\r\n\x1a\n" + (b"png-data-" * 60)
    webp_bytes = b"RIFF\x24\x00\x00\x00WEBPVP8 " + (b"webp-data-" * 60)

    with caplog.at_level("INFO"):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as ac:
            # 1) Chunked .jpg upload hitting broken wh1 first -> rotates cleanly to wh2
            init_jpg = await ac.post(
                "/api/files/uploads/init",
                json={
                    "filename": "photo.jpg",
                    "mime_type": "image/jpeg",
                    "total_size": len(jpg_bytes),
                },
            )
            assert init_jpg.status_code == 201
            jpg_id = init_jpg.json()["upload_id"]
            put_jpg = await ac.put(
                f"/api/files/uploads/{jpg_id}/chunks/0",
                files={"chunk": ("part_0.bin", jpg_bytes, "application/octet-stream")},
            )
            assert put_jpg.status_code == 200
            done_jpg = await ac.post(f"/api/files/uploads/{jpg_id}/complete")
            assert done_jpg.status_code == 200
            jpg_meta = done_jpg.json()
            assert jpg_meta["name"] == "photo.jpg"
            assert jpg_meta["mime_type"] == "image/jpeg"
            assert jpg_meta["preview_kind"] == "image"

            # 2) Direct single-file .png upload
            up_png = await ac.post(
                "/api/files/upload",
                files={"file": ("graphic.png", png_bytes, "image/png")},
            )
            assert up_png.status_code == 201
            png_meta = up_png.json()
            assert png_meta["name"] == "graphic.png"
            assert png_meta["mime_type"] == "image/png"
            assert png_meta["preview_kind"] == "image"

            # 3) Chunked .webp upload using raw octet-stream body
            init_webp = await ac.post(
                "/api/files/uploads/init",
                json={
                    "filename": "banner.webp",
                    "mime_type": "image/webp",
                    "total_size": len(webp_bytes),
                },
            )
            assert init_webp.status_code == 201
            webp_id = init_webp.json()["upload_id"]
            put_webp = await ac.put(
                f"/api/files/uploads/{webp_id}/chunks/0",
                content=webp_bytes,
                headers={"Content-Type": "application/octet-stream"},
            )
            assert put_webp.status_code == 200
            done_webp = await ac.post(f"/api/files/uploads/{webp_id}/complete")
            assert done_webp.status_code == 200
            webp_meta = done_webp.json()
            assert webp_meta["name"] == "banner.webp"
            assert webp_meta["mime_type"] == "image/webp"
            assert webp_meta["preview_kind"] == "image"

            # All three images stream back byte-for-byte
            assert (await ac.get(f"/api/files/{jpg_id}/content")).content == jpg_bytes
            assert (await ac.get(f"/api/files/{png_meta['id']}/content")).content == png_bytes
            assert (await ac.get(f"/api/files/{webp_id}/content")).content == webp_bytes

    log_text = "\n".join(rec.message for rec in caplog.records)
    assert "discord_chunk_failed_rotating" in log_text
    assert "404" in log_text
    assert "all_chunks_done" in log_text
    assert "returning_200" in log_text

    assert len(mock_discord.uploads) == 3
    assert all(wh_id in {"wh2", "wh3"} for wh_id, _msg_id, _raw in mock_discord.uploads)
    assert all(meta["filename"] == "chunk_0.bin" for meta in mock_discord.upload_metadata)
    assert all(
        meta["content_type"] == "application/octet-stream"
        for meta in mock_discord.upload_metadata
    )

    await pool.close()
    await dispose_db(engine)


@pytest.mark.asyncio
async def test_discord_metadata_backup_and_startup_restore(
    tmp_path: Path,
    mock_discord,
) -> None:
    """Verify SQLite metadata snapshots back up to Discord and auto-restore onto fresh ephemeral DBs."""
    webhooks = (
        "https://discord.com/api/webhooks/wh1/tok1,"
        "https://discord.com/api/webhooks/wh2/tok2"
    )

    async def _boot_instance(db_name: str):
        cfg = Settings(
            ENVIRONMENT="production",
            DEBUG=False,
            DISCORD_WEBHOOKS=webhooks,
            database_url=f"sqlite+aiosqlite:///{(tmp_path / db_name).as_posix()}",
            chunk_size_bytes=1024,
            static_dir="",
        )
        eng = create_engine_from_url(cfg.async_database_url)
        await init_db(eng)
        sf = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)
        pool = WebhookPool(webhook_urls=cfg.webhook_urls, transport=mock_discord.build_transport())
        backup = MetadataBackupManager(pool=pool)
        app = create_app(custom_settings=cfg)
        app.state.settings = cfg
        app.state.session_factory = sf
        app.state.webhook_pool = pool
        app.state.metadata_backup = backup

        async def _override_db():
            async with sf() as s:
                yield s

        app.dependency_overrides[get_settings] = lambda: cfg
        app.dependency_overrides[get_db] = _override_db
        restore_summary = await backup.restore_if_empty(sf)
        return app, eng, sf, pool, restore_summary

    # Boot 1: upload nested image and PDF -> automatically snapped to Discord
    app1, eng1, sf1, pool1, boot1_restore = await _boot_instance("ephemeral_boot1.db")
    assert boot1_restore["restored"] is False
    jpg_bytes = b"\xff\xd8\xff\xe0" + b"img-persist-" * 50
    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app1), base_url="http://testserver"
    ) as ac1:
        docs_res = await ac1.post("/api/folders", json={"name": "Docs"})
        assert docs_res.status_code == 201
        docs_id = docs_res.json()["id"]

        work_res = await ac1.post("/api/folders", json={"name": "Work", "parent_id": docs_id})
        assert work_res.status_code == 201
        work_id = work_res.json()["id"]

        up_jpg = await ac1.post(
            "/api/files/upload",
            data={"folder_id": work_id},
            files={"file": ("photo.jpg", jpg_bytes, "image/jpeg")},
        )
        assert up_jpg.status_code == 201
        jpg_id = up_jpg.json()["id"]

        up_pdf = await ac1.post(
            "/api/files/upload",
            files={"file": ("spec.pdf", pdf_bytes, "application/pdf")},
        )
        assert up_pdf.status_code == 201
        pdf_id = up_pdf.json()["id"]

    assert "|" in mock_discord.webhook_names.get("wh1", "")
    await pool1.close()
    await dispose_db(eng1)

    # Boot 2: brand new empty SQLite DB simulates ephemeral container restart
    app2, eng2, _sf2, pool2, boot2_restore = await _boot_instance("ephemeral_boot2.db")
    assert boot2_restore["restored"] is True
    assert boot2_restore["restored_folders"] == 2
    assert boot2_restore["restored_files"] == 2
    assert boot2_restore["restored_chunks"] == 2

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app2), base_url="http://testserver"
    ) as ac2:
        root_res = await ac2.get("/api/drive")
        assert root_res.status_code == 200
        assert [f["name"] for f in root_res.json()["folders"]] == ["Docs"]
        assert [f["name"] for f in root_res.json()["files"]] == ["spec.pdf"]

        work_drive = await ac2.get(f"/api/drive?folder_id={work_id}")
        assert work_drive.status_code == 200
        assert [f["name"] for f in work_drive.json()["files"]] == ["photo.jpg"]

        assert (await ac2.get(f"/api/files/{jpg_id}/content")).content == jpg_bytes
        assert (await ac2.get(f"/api/files/{pdf_id}/content")).content == pdf_bytes

        # Delete spec.pdf -> updated snapshot must persist deletion across next restart
        del_res = await ac2.delete(f"/api/files/{pdf_id}")
        assert del_res.status_code == 204

    await pool2.close()
    await dispose_db(eng2)

    # Boot 3: fresh DB must restore only surviving file + folders
    app3, eng3, _sf3, pool3, boot3_restore = await _boot_instance("ephemeral_boot3.db")
    assert boot3_restore["restored"] is True
    assert boot3_restore["restored_files"] == 1
    assert boot3_restore["restored_folders"] == 2

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app3), base_url="http://testserver"
    ) as ac3:
        root3 = await ac3.get("/api/drive")
        assert root3.json()["files"] == []
        media3 = await ac3.get("/api/drive?view=media")
        assert [f["name"] for f in media3.json()["files"]] == ["photo.jpg"]

    await pool3.close()
    await dispose_db(eng3)


@pytest.mark.asyncio
async def test_postgres_url_normalization_and_production_mode(tmp_path: Path, caplog) -> None:
    """Verify DATABASE_URL normalization, disabled production docs, and no-store API headers."""
    pg_settings = Settings(
        ENVIRONMENT="production",
        DEBUG=False,
        DATABASE_URL="postgres://user:pass@db.neon.tech:5432/neondb?sslmode=require",
    )
    assert pg_settings.is_external_database is True
    assert pg_settings.async_database_url.startswith("postgresql+asyncpg://")

    prod_settings = Settings(
        ENVIRONMENT="production",
        DEBUG=False,
        DISCORD_WEBHOOKS="https://discord.com/api/webhooks/wh1/tok1",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'prod.db').as_posix()}",
        metadata_backup_enabled=False,
        static_dir="",
    )
    prod_app = create_app(custom_settings=prod_settings)
    assert prod_app.debug is False
    assert prod_app.docs_url is None
    assert prod_app.redoc_url is None
    assert prod_app.openapi_url is None

    with caplog.at_level("INFO"):
        async with prod_app.router.lifespan_context(prod_app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=prod_app), base_url="http://testserver"
            ) as ac:
                drive_res = await ac.get("/api/drive")
                assert drive_res.status_code == 200
                assert "no-store" in drive_res.headers.get("cache-control", "")

                ver_res = await ac.get("/api/version")
                assert ver_res.status_code == 200
                assert "no-store" in ver_res.headers.get("cache-control", "")

                docs_res = await ac.get("/docs")
                assert docs_res.status_code == 404

    assert any("startup_persistence" in rec.message and "loaded_files=0" in rec.message for rec in caplog.records)


