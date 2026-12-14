from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from sqlalchemy import select

from app.auth import login_rate_limiter
from app.models import FileChunk


@pytest.mark.asyncio
async def test_auth_protection_and_rate_limit(client: httpx.AsyncClient) -> None:
    unauth = await client.get("/api/drive")
    assert unauth.status_code == 401

    session_res = await client.get("/api/auth/session")
    assert session_res.status_code == 200
    assert session_res.json()["authenticated"] is False

    bad = await client.post("/api/auth/login", json={"password": "wrong"})
    assert bad.status_code == 401

    for _ in range(9):
        await client.post("/api/auth/login", json={"password": "wrong"})

    locked = await client.post("/api/auth/login", json={"password": "pin-9876"})
    assert locked.status_code == 429

    login_rate_limiter._attempts.clear()
    ok = await client.post("/api/auth/login", json={"password": "pin-9876"})
    assert ok.status_code == 200
    assert ok.json()["authenticated"] is True
    assert "drive_session" in ok.cookies

    authed_session = await client.get("/api/auth/session")
    assert authed_session.json()["authenticated"] is True

    logout = await client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert logout.json()["authenticated"] is False


@pytest.mark.asyncio
async def test_chunked_upload_round_robin_and_range_streaming(
    auth_client: httpx.AsyncClient,
    test_app,
    mock_discord,
) -> None:
    _app, session_factory = test_app
    # 4500 bytes with 1024-byte chunk size -> 5 chunks (1024, 1024, 1024, 1024, 404)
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

    # Ensure zero Discord/webhook details leak into API JSON
    serialized = json.dumps(file_meta).lower()
    assert "discord" not in serialized
    assert "webhook" not in serialized

    # Verify round-robin rotation across all 4 webhooks: wh1 -> wh2 -> wh3 -> wh4 -> wh1
    used_webhooks = [wh_id for wh_id, _msg_id, _data in mock_discord.uploads]
    assert used_webhooks == ["wh1", "wh2", "wh3", "wh4", "wh1"]

    # Verify webhook_index + message_id persisted in SQLite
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

    # HEAD check
    head_res = await auth_client.head(f"/api/files/{upload_id}/content")
    assert head_res.status_code == 200
    assert head_res.headers["accept-ranges"] == "bytes"
    assert head_res.headers["content-length"] == "4500"

    # Full download check
    full_res = await auth_client.get(f"/api/files/{upload_id}/content?download=1")
    assert full_res.status_code == 200
    assert "attachment;" in full_res.headers["content-disposition"]
    assert full_res.content == payload

    # Multi-chunk HTTP Range request spanning chunk 0, 1, and 2 (bytes 900..2200 inclusive)
    range_res = await auth_client.get(
        f"/api/files/{upload_id}/content",
        headers={"Range": "bytes=900-2200"},
    )
    assert range_res.status_code == 206
    assert range_res.headers["content-range"] == "bytes 900-2200/4500"
    assert range_res.headers["content-length"] == str(2200 - 900 + 1)
    assert range_res.content == payload[900:2201]

    # Unsatisfiable range
    bad_range = await auth_client.get(
        f"/api/files/{upload_id}/content",
        headers={"Range": "bytes=5000-6000"},
    )
    assert bad_range.status_code == 416


@pytest.mark.asyncio
async def test_webhook_429_rotates_and_expired_url_auto_refreshes(
    auth_client: httpx.AsyncClient,
    test_app,
    mock_discord,
) -> None:
    _app, session_factory = test_app
    # Trigger 429 once on wh1 -> should cooldown wh1 and rotate across wh2, wh3, wh4
    mock_discord.rate_limit_once_webhook = "wh1"
    data = b"hello-world-chunked-content-" * 80  # 2240 bytes -> 3 chunks (1024, 1024, 192)

    upload_res = await auth_client.post(
        "/api/files/upload",
        files={"file": ("notes.txt", data, "text/plain")},
    )
    assert upload_res.status_code == 201
    file_id = upload_res.json()["id"]
    assert len(mock_discord.uploads) == 3
    assert [u[0] for u in mock_discord.uploads] == ["wh2", "wh3", "wh4"]

    # Mark chunk 0's CDN URL as expired (403 on mock CDN) AND clear chunk 1's url_expires_at
    # so both reactive refresh and proactive refresh via GET /messages/{id} are exercised.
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

    # Confirm DB chunk URL was updated to refreshed v2 URL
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

    # Duplicate folder name rejected
    dup = await auth_client.post(
        "/api/folders",
        json={"name": "Media", "parent_id": root_folder["id"]},
    )
    assert dup.status_code == 409

    # Prevent moving folder into its own subfolder
    bad_move = await auth_client.patch(
        f"/api/folders/{root_folder['id']}",
        json={"parent_id": sub_folder["id"]},
    )
    assert bad_move.status_code == 400

    # Upload a file inside sub_folder
    up = await auth_client.post(
        "/api/files/upload",
        data={"folder_id": sub_folder["id"]},
        files={"file": ("cover.png", b"\x89PNG\r\n\x1a\n" + b"x" * 1500, "image/png")},
    )
    assert up.status_code == 201
    file_id = up.json()["id"]

    # Breadcrumbs & listing
    listing = (
        await auth_client.get(f"/api/drive?folder_id={sub_folder['id']}")
    ).json()
    assert [b["name"] for b in listing["breadcrumbs"]] == [
        "My Drive",
        "Projects",
        "Media",
    ]
    assert len(listing["files"]) == 1

    # Search with folder path
    search_res = (
        await auth_client.get("/api/drive/search?q=cover")
    ).json()
    assert len(search_res["files"]) == 1
    assert search_res["files"][0]["folder_path"] == "My Drive / Projects / Media"

    # Stats
    stats = (await auth_client.get("/api/drive/stats")).json()
    assert stats["total_files"] == 1
    assert stats["total_folders"] == 2
    assert stats["total_bytes"] == 1508

    # Move file to root using explicit folder_id: null
    moved = await auth_client.patch(
        f"/api/files/{file_id}",
        json={"folder_id": None, "name": "hero-cover.png"},
    )
    assert moved.status_code == 200
    assert moved.json()["folder_id"] is None
    assert moved.json()["name"] == "hero-cover.png"

    # Move file back into sub_folder and delete root_folder -> cascades and cleans up Discord msgs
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
    # Zero-byte file via chunked init -> complete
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

    # Partial upload cancelled -> cleans up uploaded chunk on Discord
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
async def test_spa_static_serving_and_api_404(tmp_path) -> None:
    from app.config import Settings
    from app.main import create_app

    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>AeroDrive SPA</body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")

    spa_settings = Settings(
        discord_webhook_urls="",
        auth_password="pin",
        jwt_secret="secret-key-for-spa-test-with-32-bytes",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'spa.db').as_posix()}",
        static_dir=str(dist_dir),
    )
    spa_app = create_app(custom_settings=spa_settings)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=spa_app),
        base_url="http://testserver",
    ) as ac:
        health = await ac.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}

        home = await ac.get("/")
        assert home.status_code == 200
        assert "AeroDrive SPA" in home.text

        asset = await ac.get("/assets/app.js")
        assert asset.status_code == 200
        assert "console.log" in asset.text

        missing_api = await ac.get("/api/does-not-exist")
        assert missing_api.status_code == 404


@pytest.mark.asyncio
async def test_built_frontend_pwa_assets_served(tmp_path) -> None:
    from pathlib import Path
    from app.config import Settings
    from app.main import create_app

    built_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    assert (built_dist / "manifest.json").is_file()
    assert (built_dist / "service-worker.js").is_file()

    pwa_settings = Settings(
        discord_webhook_urls="",
        auth_password="pin",
        jwt_secret="secret-key-for-pwa-test-with-32-bytes",
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'pwa.db').as_posix()}",
        static_dir=str(built_dist),
    )
    pwa_app = create_app(custom_settings=pwa_settings)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=pwa_app),
        base_url="http://testserver",
    ) as ac:
        manifest_res = await ac.get("/manifest.json")
        assert manifest_res.status_code == 200
        manifest_json = manifest_res.json()
        assert manifest_json["name"] == "MyCloud"
        assert manifest_json["display"] == "standalone"

        sw_res = await ac.get("/service-worker.js")
        assert sw_res.status_code == 200
        assert "javascript" in sw_res.headers["content-type"].lower()

        icon_res = await ac.get("/icons/icon-192.png")
        assert icon_res.status_code == 200
        assert icon_res.headers["content-type"].startswith("image/png")

        index_res = await ac.get("/")
        assert index_res.status_code == 200
        assert 'rel="manifest"' in index_res.text
        assert "serviceWorker" in index_res.text

