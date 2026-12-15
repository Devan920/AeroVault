from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import gzip
import json
import logging
import re
from typing import Any, Optional

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import FileChunk, FileRecord, Folder, ensure_utc
from app.services.webhook_pool import (
    WebhookNode,
    WebhookPool,
    _normalize_webhook_endpoint,
    _sanitize_response_snippet,
    extract_webhook_id,
)

logger = logging.getLogger("aerovault.backup")

ANCHOR_NAME_RE = re.compile(r"\|([0-9]{1,25})$")
FORBIDDEN_WEBHOOK_WORDS_RE = re.compile(r"(discord|clyde)", re.IGNORECASE)
SNAPSHOT_FILENAME = "aerovault_metadata.bin"


def _parse_iso_dt(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        return ensure_utc(raw) or datetime.now(timezone.utc)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
            return ensure_utc(parsed) or datetime.now(timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _parse_optional_iso_dt(raw: Any) -> Optional[datetime]:
    if not raw:
        return None
    if isinstance(raw, datetime):
        return ensure_utc(raw)
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
            return ensure_utc(parsed)
        except ValueError:
            return None
    return None


def _parse_anchor_id(webhook_name: str) -> Optional[str]:
    match = ANCHOR_NAME_RE.search((webhook_name or "").strip())
    return match.group(1) if match else None


def _build_anchored_name(existing_name: str, message_id: str) -> str:
    base = ANCHOR_NAME_RE.sub("", (existing_name or "").strip()).strip()
    base = FORBIDDEN_WEBHOOK_WORDS_RE.sub("", base).strip(" |-_")
    if not base:
        base = "AeroVault"
    suffix = f"|{message_id}"
    max_base_len = max(1, 80 - len(suffix))
    return f"{base[:max_base_len].rstrip()}{suffix}"


def _encode_snapshot(payload: dict[str, Any]) -> bytes:
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return gzip.compress(raw, compresslevel=6)


def _decode_snapshot(raw_bytes: bytes) -> Optional[dict[str, Any]]:
    if not raw_bytes:
        return None
    data = raw_bytes
    if raw_bytes.startswith(b"\x1f\x8b"):
        data = gzip.decompress(raw_bytes)
    parsed = json.loads(data.decode("utf-8"))
    if not isinstance(parsed, dict):
        return None
    if not isinstance(parsed.get("folders"), list) or not isinstance(parsed.get("files"), list):
        return None
    return parsed


def _order_folders_topologically(folders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order folders so parent folders are inserted before children."""
    by_id: dict[str, dict[str, Any]] = {}
    for item in folders:
        fid = str(item.get("id") or "").strip()
        if fid:
            by_id[fid] = dict(item, id=fid)

    ordered: list[dict[str, Any]] = []
    placed: set[str] = set()
    remaining = list(by_id.values())

    while remaining:
        progressed = False
        next_round: list[dict[str, Any]] = []
        for folder in remaining:
            parent_id = folder.get("parent_id")
            if parent_id is not None:
                parent_id = str(parent_id).strip() or None
            if parent_id not in by_id or parent_id == folder["id"]:
                folder["parent_id"] = None
                parent_id = None
            if parent_id is None or parent_id in placed:
                ordered.append(folder)
                placed.add(folder["id"])
                progressed = True
            else:
                next_round.append(folder)
        if not progressed:
            # Break unexpected cycles safely by detaching remaining nodes to root.
            for folder in next_round:
                folder["parent_id"] = None
                ordered.append(folder)
            break
        remaining = next_round

    return ordered


class MetadataBackupManager:
    """Automatic metadata snapshot backup & startup restore via Discord webhooks."""

    def __init__(
        self,
        *,
        pool: WebhookPool,
        dedicated_webhook_url: str = "",
        configured_message_id: str = "",
    ) -> None:
        self._pool = pool
        self._client: httpx.AsyncClient = pool.client
        self._sync_lock = asyncio.Lock()
        self._anchor_node: Optional[WebhookNode] = None
        self._anchor_message_id: Optional[str] = configured_message_id.strip() or None
        self._configured_message_id = bool(self._anchor_message_id)
        self._known_node_names: dict[str, str] = {}

        if dedicated_webhook_url.strip():
            base_url, query_params = _normalize_webhook_endpoint(dedicated_webhook_url)
            wh_id = extract_webhook_id(base_url)
            self._nodes: list[WebhookNode] = [
                WebhookNode(
                    index=0,
                    webhook_id=wh_id,
                    url=base_url,
                    query_params=query_params,
                )
            ]
        else:
            self._nodes = list(pool.nodes)

    @property
    def is_configured(self) -> bool:
        return len(self._nodes) > 0

    async def export_snapshot(self, db: AsyncSession) -> dict[str, Any]:
        folders = (
            await db.scalars(
                select(Folder).order_by(Folder.created_at.asc(), Folder.id.asc())
            )
        ).all()
        files = (
            await db.scalars(
                select(FileRecord)
                .where(FileRecord.status == "ready")
                .order_by(FileRecord.created_at.asc(), FileRecord.id.asc())
            )
        ).all()

        file_ids = [f.id for f in files]
        chunks_by_file: dict[str, list[FileChunk]] = {fid: [] for fid in file_ids}
        if file_ids:
            chunks = (
                await db.scalars(
                    select(FileChunk)
                    .where(FileChunk.file_id.in_(file_ids))
                    .order_by(FileChunk.file_id.asc(), FileChunk.chunk_index.asc())
                )
            ).all()
            for chunk in chunks:
                chunks_by_file.setdefault(chunk.file_id, []).append(chunk)

        return {
            "schema_version": 1,
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "folders": [
                {
                    "id": f.id,
                    "name": f.name,
                    "parent_id": f.parent_id,
                    "created_at": (ensure_utc(f.created_at) or datetime.now(timezone.utc)).isoformat(),
                    "updated_at": (ensure_utc(f.updated_at) or datetime.now(timezone.utc)).isoformat(),
                }
                for f in folders
            ],
            "files": [
                {
                    "id": rec.id,
                    "name": rec.name,
                    "mime_type": rec.mime_type,
                    "size": int(rec.size),
                    "folder_id": rec.folder_id,
                    "status": rec.status,
                    "chunk_size": int(rec.chunk_size),
                    "total_chunks": int(rec.total_chunks),
                    "created_at": (ensure_utc(rec.created_at) or datetime.now(timezone.utc)).isoformat(),
                    "updated_at": (ensure_utc(rec.updated_at) or datetime.now(timezone.utc)).isoformat(),
                    "chunks": [
                        {
                            "id": c.id,
                            "chunk_index": int(c.chunk_index),
                            "size": int(c.size),
                            "sha256": c.sha256,
                            "webhook_index": int(c.webhook_index),
                            "webhook_id": c.webhook_id,
                            "message_id": c.message_id,
                            "attachment_id": c.attachment_id,
                            "attachment_url": c.attachment_url,
                            "url_expires_at": (
                                ensure_utc(c.url_expires_at).isoformat()
                                if c.url_expires_at
                                else None
                            ),
                            "created_at": (
                                ensure_utc(c.created_at) or datetime.now(timezone.utc)
                            ).isoformat(),
                        }
                        for c in chunks_by_file.get(rec.id, [])
                    ],
                }
                for rec in files
            ],
        }

    async def _probe_node_anchor(self, node: WebhookNode) -> Optional[str]:
        try:
            response = await self._client.get(node.info_url())
        except httpx.RequestError:
            return None
        if response.status_code != 200:
            return None
        try:
            data = response.json()
        except ValueError:
            return None
        wh_name = str(data.get("name") or "")
        self._known_node_names[node.webhook_id] = wh_name
        return _parse_anchor_id(wh_name)

    async def _download_snapshot_from_node(
        self, node: WebhookNode, message_id: str
    ) -> Optional[dict[str, Any]]:
        for attempt in range(2):
            try:
                msg_res = await self._client.get(node.message_url(message_id))
            except httpx.RequestError:
                await asyncio.sleep(0.3 * (attempt + 1))
                continue

            if msg_res.status_code == 429:
                delay = WebhookPool._extract_retry_after(msg_res, default=1.0)
                await asyncio.sleep(min(delay, 3.0))
                continue

            if msg_res.status_code != 200:
                return None

            try:
                payload = msg_res.json()
            except ValueError:
                return None

            attachments = payload.get("attachments") or []
            if not attachments:
                return None

            att_url = str(attachments[0].get("url") or "").strip()
            if not att_url:
                return None

            try:
                dl_res = await self._client.get(att_url)
            except httpx.RequestError:
                return None
            if dl_res.status_code != 200:
                return None
            try:
                return _decode_snapshot(dl_res.content)
            except Exception as exc:
                logger.warning("snapshot_decode_failed reason=%s", type(exc).__name__)
                return None
        return None

    async def _locate_latest_snapshot(self) -> Optional[tuple[WebhookNode, str, dict[str, Any]]]:
        if not self._nodes:
            return None

        if self._anchor_message_id:
            candidates = await asyncio.gather(
                *[
                    self._download_snapshot_from_node(node, self._anchor_message_id)
                    for node in self._nodes
                ],
                return_exceptions=True,
            )
            for node, snap in zip(self._nodes, candidates):
                if isinstance(snap, dict):
                    return node, self._anchor_message_id, snap
            return None

        anchors = await asyncio.gather(
            *[self._probe_node_anchor(node) for node in self._nodes],
            return_exceptions=True,
        )
        valid_pairs = [
            (node, msg_id)
            for node, msg_id in zip(self._nodes, anchors)
            if isinstance(msg_id, str) and msg_id
        ]
        if not valid_pairs:
            return None

        best: Optional[tuple[WebhookNode, str, dict[str, Any]]] = None
        for node, msg_id in valid_pairs:
            snap = await self._download_snapshot_from_node(node, msg_id)
            if snap is None:
                continue
            if best is None or str(snap.get("exported_at") or "") > str(best[2].get("exported_at") or ""):
                best = (node, msg_id, snap)
        return best

    async def restore_if_empty(self, session_factory) -> dict[str, Any]:
        """Inspect current DB counts and restore from Discord snapshot when empty."""
        async with session_factory() as db:
            loaded_folders = int(await db.scalar(select(func.count(Folder.id))) or 0)
            loaded_files = int(
                await db.scalar(
                    select(func.count(FileRecord.id)).where(FileRecord.status == "ready")
                )
                or 0
            )

        if loaded_folders > 0 or loaded_files > 0 or not self._nodes:
            return {
                "loaded_files": loaded_files,
                "loaded_folders": loaded_folders,
                "restored_files": 0,
                "restored_folders": 0,
                "restored_chunks": 0,
                "restored": False,
            }

        found = await self._locate_latest_snapshot()
        if found is None:
            return {
                "loaded_files": 0,
                "loaded_folders": 0,
                "restored_files": 0,
                "restored_folders": 0,
                "restored_chunks": 0,
                "restored": False,
            }

        anchor_node, anchor_msg_id, snap = found
        self._anchor_node = anchor_node
        self._anchor_message_id = anchor_msg_id

        ordered_folders = _order_folders_topologically(snap.get("folders") or [])
        valid_folder_ids = {f["id"] for f in ordered_folders}
        pool_index_by_id = {n.webhook_id: n.index for n in self._pool.nodes}

        restored_folders = 0
        restored_files = 0
        restored_chunks = 0

        async with session_factory() as db:
            for item in ordered_folders:
                db.add(
                    Folder(
                        id=item["id"],
                        name=str(item.get("name") or "Folder")[:255],
                        parent_id=item.get("parent_id"),
                        created_at=_parse_iso_dt(item.get("created_at")),
                        updated_at=_parse_iso_dt(item.get("updated_at")),
                    )
                )
                restored_folders += 1

            await db.flush()

            for file_item in snap.get("files") or []:
                fid = str(file_item.get("id") or "").strip()
                if not fid:
                    continue
                folder_id = file_item.get("folder_id")
                if folder_id is not None:
                    folder_id = str(folder_id).strip() or None
                if folder_id not in valid_folder_ids:
                    folder_id = None

                raw_chunks = file_item.get("chunks") or []
                db.add(
                    FileRecord(
                        id=fid,
                        name=str(file_item.get("name") or "file")[:255],
                        mime_type=str(
                            file_item.get("mime_type") or "application/octet-stream"
                        )[:255],
                        size=max(0, int(file_item.get("size") or 0)),
                        folder_id=folder_id,
                        status="ready",
                        chunk_size=max(1, int(file_item.get("chunk_size") or 8388608)),
                        total_chunks=max(0, int(file_item.get("total_chunks") or len(raw_chunks))),
                        created_at=_parse_iso_dt(file_item.get("created_at")),
                        updated_at=_parse_iso_dt(file_item.get("updated_at")),
                    )
                )
                restored_files += 1

                for c_item in raw_chunks:
                    wh_id = str(c_item.get("webhook_id") or "")
                    wh_idx = pool_index_by_id.get(wh_id, int(c_item.get("webhook_index") or 0))
                    cid = str(c_item.get("id") or "").strip()
                    chunk_kwargs: dict[str, Any] = {
                        "file_id": fid,
                        "chunk_index": int(c_item.get("chunk_index") or 0),
                        "size": max(0, int(c_item.get("size") or 0)),
                        "sha256": c_item.get("sha256"),
                        "webhook_index": wh_idx,
                        "webhook_id": wh_id,
                        "message_id": str(c_item.get("message_id") or ""),
                        "attachment_id": c_item.get("attachment_id"),
                        "attachment_url": str(c_item.get("attachment_url") or ""),
                        "url_expires_at": _parse_optional_iso_dt(
                            c_item.get("url_expires_at")
                        ),
                        "created_at": _parse_iso_dt(c_item.get("created_at")),
                    }
                    if cid:
                        chunk_kwargs["id"] = cid
                    db.add(FileChunk(**chunk_kwargs))
                    restored_chunks += 1

            await db.commit()

        return {
            "loaded_files": loaded_files,
            "loaded_folders": loaded_folders,
            "restored_files": restored_files,
            "restored_folders": restored_folders,
            "restored_chunks": restored_chunks,
            "restored": True,
        }

    async def _anchor_webhook_name(self, node: WebhookNode, msg_id: str) -> None:
        if self._configured_message_id:
            return
        existing = self._known_node_names.get(node.webhook_id, "")
        if not existing:
            try:
                info_res = await self._client.get(node.info_url())
                if info_res.status_code == 200:
                    existing = str(info_res.json().get("name") or "")
            except Exception:
                existing = ""

        target_name = _build_anchored_name(existing, msg_id)
        try:
            patch_res = await self._client.patch(
                node.info_url(),
                json={"name": target_name},
            )
            if patch_res.status_code in (200, 204):
                self._known_node_names[node.webhook_id] = target_name
            else:
                logger.warning(
                    "metadata_anchor_update_failed node=%d status=%d response=%r",
                    node.index,
                    patch_res.status_code,
                    _sanitize_response_snippet(patch_res),
                )
        except httpx.RequestError as exc:
            logger.warning(
                "metadata_anchor_update_error node=%d error=%s",
                node.index,
                type(exc).__name__,
            )

    async def _patch_snapshot_message(
        self, node: WebhookNode, msg_id: str, compressed: bytes
    ) -> str:
        """Return 'ok', 'missing' (404), or 'error'."""
        for attempt in range(3):
            try:
                res = await self._client.patch(
                    node.message_url(msg_id),
                    data={"payload_json": json.dumps({"attachments": []})},
                    files={"files[0]": (SNAPSHOT_FILENAME, compressed, "application/octet-stream")},
                )
            except httpx.RequestError:
                await asyncio.sleep(0.35 * (attempt + 1))
                continue

            if res.status_code in (200, 201):
                return "ok"
            if res.status_code == 404:
                return "missing"
            if res.status_code == 429:
                delay = WebhookPool._extract_retry_after(res, default=1.0)
                await asyncio.sleep(min(delay, 4.0))
                continue
            if res.status_code >= 500:
                await asyncio.sleep(0.4 * (attempt + 1))
                continue
            logger.warning(
                "metadata_backup_patch_failed node=%d status=%d response=%r",
                node.index,
                res.status_code,
                _sanitize_response_snippet(res),
            )
            return "error"
        return "error"

    async def _post_snapshot_message(
        self, node: WebhookNode, compressed: bytes
    ) -> Optional[str]:
        for attempt in range(3):
            try:
                res = await self._client.post(
                    node.upload_url(),
                    data={
                        "payload_json": json.dumps(
                            {"content": "AeroVault metadata backup snapshot — do not delete"}
                        )
                    },
                    files={"files[0]": (SNAPSHOT_FILENAME, compressed, "application/octet-stream")},
                )
            except httpx.RequestError:
                await asyncio.sleep(0.35 * (attempt + 1))
                continue

            if res.status_code == 429:
                delay = WebhookPool._extract_retry_after(res, default=1.0)
                await asyncio.sleep(min(delay, 4.0))
                continue
            if res.status_code >= 500:
                await asyncio.sleep(0.4 * (attempt + 1))
                continue
            if res.status_code in (200, 201):
                try:
                    msg_id = str(res.json().get("id") or "").strip()
                    return msg_id or None
                except ValueError:
                    return None

            logger.warning(
                "metadata_backup_post_failed node=%d status=%d response=%r",
                node.index,
                res.status_code,
                _sanitize_response_snippet(res),
            )
            return None
        return None

    async def sync_now(self, session_factory) -> bool:
        """Export current metadata snapshot and push it to Discord."""
        if not self._nodes:
            return False

        async with self._sync_lock:
            async with session_factory() as db:
                snapshot = await self.export_snapshot(db)
            compressed = _encode_snapshot(snapshot)

            if self._anchor_node and self._anchor_message_id:
                outcome = await self._patch_snapshot_message(
                    self._anchor_node, self._anchor_message_id, compressed
                )
                if outcome == "ok":
                    return True
                if outcome == "missing":
                    self._anchor_message_id = None
                    self._anchor_node = None

            # Discover existing anchor once before creating a new message
            if not self._anchor_message_id:
                existing = await self._locate_latest_snapshot()
                if existing is not None:
                    node, msg_id, _snap = existing
                    self._anchor_node = node
                    self._anchor_message_id = msg_id
                    outcome = await self._patch_snapshot_message(node, msg_id, compressed)
                    if outcome == "ok":
                        return True
                    self._anchor_message_id = None
                    self._anchor_node = None

            # Try candidate nodes to post a fresh anchor message
            for node in self._nodes:
                if self._anchor_message_id and not self._anchor_node:
                    outcome = await self._patch_snapshot_message(
                        node, self._anchor_message_id, compressed
                    )
                    if outcome == "ok":
                        self._anchor_node = node
                        return True
                    continue

                new_msg_id = await self._post_snapshot_message(node, compressed)
                if new_msg_id:
                    self._anchor_node = node
                    self._anchor_message_id = new_msg_id
                    await self._anchor_webhook_name(node, new_msg_id)
                    logger.info(
                        "metadata_backup_created node=%d files=%d folders=%d bytes=%d",
                        node.index,
                        len(snapshot["files"]),
                        len(snapshot["folders"]),
                        len(compressed),
                    )
                    return True
            return False

    async def sync_best_effort(self, session_factory, timeout: float = 10.0) -> bool:
        """Run metadata backup with a bounded timeout so user actions never hang."""
        if not self._nodes:
            return False
        try:
            return await asyncio.wait_for(self.sync_now(session_factory), timeout=timeout)
        except asyncio.TimeoutError:
            logger.warning("metadata_backup_timeout")
            return False
        except Exception as exc:
            logger.warning("metadata_backup_error error=%s", type(exc).__name__)
            return False


async def sync_app_metadata_backup(app: Any) -> bool:
    """Safely trigger metadata backup snapshot for an active FastAPI app state."""
    manager = getattr(getattr(app, "state", None), "metadata_backup", None)
    session_factory = getattr(getattr(app, "state", None), "session_factory", None)
    if manager is None or session_factory is None:
        return False
    return await manager.sync_best_effort(session_factory)

