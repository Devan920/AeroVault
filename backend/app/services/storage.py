from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Optional
from urllib.parse import quote

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import FileChunk, FileRecord, Folder, ensure_utc
from app.schemas import BreadcrumbItem, FileResponse, FolderResponse, detect_preview_kind
from app.services.webhook_pool import WebhookPool

logger = logging.getLogger(__name__)

DANGEROUS_INLINE_TEXT_EXTS = {
    "html",
    "htm",
    "xhtml",
    "shtml",
    "mhtml",
    "svg",
    "xml",
    "js",
    "mjs",
}
DANGEROUS_INLINE_BINARY_EXTS = {
    "svgz",
    "exe",
    "dll",
    "bat",
    "cmd",
    "sh",
    "ps1",
    "msi",
    "apk",
    "php",
    "jsp",
    "asp",
    "aspx",
}


def file_to_schema(
    record: FileRecord,
    folder_path: Optional[str] = None,
) -> FileResponse:
    return FileResponse(
        id=record.id,
        name=record.name,
        mime_type=record.mime_type,
        size=int(record.size),
        folder_id=record.folder_id,
        status=record.status,
        total_chunks=int(record.total_chunks),
        preview_kind=detect_preview_kind(record.mime_type, record.name),
        created_at=ensure_utc(record.created_at) or record.created_at,
        updated_at=ensure_utc(record.updated_at) or record.updated_at,
        folder_path=folder_path,
    )


def folder_to_schema(
    folder: Folder,
    item_count: int = 0,
    folder_path: Optional[str] = None,
) -> FolderResponse:
    return FolderResponse(
        id=folder.id,
        name=folder.name,
        parent_id=folder.parent_id,
        created_at=ensure_utc(folder.created_at) or folder.created_at,
        updated_at=ensure_utc(folder.updated_at) or folder.updated_at,
        item_count=item_count,
        folder_path=folder_path,
    )


async def ensure_folder_exists(
    db: AsyncSession, folder_id: Optional[str], owner_id: str
) -> Optional[Folder]:
    if folder_id is None:
        return None
    folder = await db.scalar(
        select(Folder).where(Folder.id == folder_id, Folder.owner_id == owner_id)
    )
    if folder is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Target folder not found",
        )
    return folder


async def get_owned_folder(db: AsyncSession, folder_id: str, owner_id: str) -> Folder:
    folder = await db.scalar(
        select(Folder).where(Folder.id == folder_id, Folder.owner_id == owner_id)
    )
    if folder is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Folder not found",
        )
    return folder


async def get_owned_file(
    db: AsyncSession,
    file_id: str,
    owner_id: str,
    *,
    required_status: Optional[str] = "ready",
) -> FileRecord:
    stmt = select(FileRecord).where(
        FileRecord.id == file_id, FileRecord.owner_id == owner_id
    )
    if required_status is not None:
        stmt = stmt.where(FileRecord.status == required_status)
    record = await db.scalar(stmt)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found",
        )
    return record


async def check_duplicate_folder_name(
    db: AsyncSession,
    name: str,
    parent_id: Optional[str],
    owner_id: str,
    exclude_folder_id: Optional[str] = None,
) -> None:
    stmt = select(Folder.id).where(
        Folder.owner_id == owner_id,
        Folder.name == name,
        Folder.parent_id.is_(None) if parent_id is None else Folder.parent_id == parent_id,
    )
    if exclude_folder_id is not None:
        stmt = stmt.where(Folder.id != exclude_folder_id)
    existing = await db.scalar(stmt)
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A folder named '{name}' already exists here",
        )


async def is_descendant_folder(
    db: AsyncSession,
    potential_descendant_id: Optional[str],
    ancestor_id: str,
    owner_id: str,
) -> bool:
    current_id = potential_descendant_id
    visited: set[str] = set()
    while current_id is not None:
        if current_id == ancestor_id:
            return True
        if current_id in visited:
            break
        visited.add(current_id)
        current_id = await db.scalar(
            select(Folder.parent_id).where(
                Folder.id == current_id, Folder.owner_id == owner_id
            )
        )
    return False


async def build_breadcrumbs(
    db: AsyncSession, folder_id: Optional[str], owner_id: str
) -> list[BreadcrumbItem]:
    trail: list[BreadcrumbItem] = []
    current_id = folder_id
    visited: set[str] = set()
    while current_id is not None:
        if current_id in visited:
            break
        visited.add(current_id)
        folder = await db.scalar(
            select(Folder).where(Folder.id == current_id, Folder.owner_id == owner_id)
        )
        if folder is None:
            break
        trail.append(BreadcrumbItem(id=folder.id, name=folder.name))
        current_id = folder.parent_id

    trail.reverse()
    return [BreadcrumbItem(id=None, name="My Drive"), *trail]


async def build_folder_path_map(
    db: AsyncSession, owner_id: str
) -> dict[Optional[str], str]:
    rows = (
        await db.execute(
            select(Folder.id, Folder.name, Folder.parent_id).where(
                Folder.owner_id == owner_id
            )
        )
    ).all()
    by_id = {row.id: (row.name, row.parent_id) for row in rows}
    cache: dict[Optional[str], str] = {None: "My Drive"}

    def resolve(fid: Optional[str]) -> str:
        if fid in cache:
            return cache[fid]
        parts: list[str] = []
        curr = fid
        seen: set[str] = set()
        while curr is not None and curr in by_id and curr not in seen:
            seen.add(curr)
            name, parent = by_id[curr]
            parts.append(name)
            curr = parent
        parts.reverse()
        path = "My Drive" + (" / " + " / ".join(parts) if parts else "")
        cache[fid] = path
        return path

    for folder_id in by_id:
        resolve(folder_id)
    return cache


async def get_folder_item_counts(
    db: AsyncSession, folder_ids: list[str], owner_id: str
) -> dict[str, int]:
    if not folder_ids:
        return {}

    counts: dict[str, int] = {fid: 0 for fid in folder_ids}
    child_rows = (
        await db.execute(
            select(Folder.parent_id, func.count(Folder.id))
            .where(Folder.owner_id == owner_id, Folder.parent_id.in_(folder_ids))
            .group_by(Folder.parent_id)
        )
    ).all()
    for parent_id, count in child_rows:
        if parent_id:
            counts[parent_id] = counts.get(parent_id, 0) + int(count)

    file_rows = (
        await db.execute(
            select(FileRecord.folder_id, func.count(FileRecord.id))
            .where(
                FileRecord.owner_id == owner_id,
                FileRecord.folder_id.in_(folder_ids),
                FileRecord.status == "ready",
            )
            .group_by(FileRecord.folder_id)
        )
    ).all()
    for folder_id, count in file_rows:
        if folder_id:
            counts[folder_id] = counts.get(folder_id, 0) + int(count)

    return counts


async def collect_folder_tree_chunks(
    db: AsyncSession, root_folder_id: str, owner_id: str
) -> list[tuple[str, str, int]]:
    """Collect all (webhook_id, message_id, webhook_index) tuples under an owned folder subtree."""
    folder_ids: list[str] = []
    queue: deque[str] = deque([root_folder_id])
    seen: set[str] = set()

    while queue:
        fid = queue.popleft()
        if fid in seen:
            continue
        seen.add(fid)
        folder_ids.append(fid)
        children = (
            await db.scalars(
                select(Folder.id).where(
                    Folder.parent_id == fid, Folder.owner_id == owner_id
                )
            )
        ).all()
        for child_id in children:
            queue.append(child_id)

    if not folder_ids:
        return []

    rows = (
        await db.execute(
            select(FileChunk.webhook_id, FileChunk.message_id, FileChunk.webhook_index)
            .join(FileRecord, FileChunk.file_id == FileRecord.id)
            .where(
                FileRecord.owner_id == owner_id,
                FileRecord.folder_id.in_(folder_ids),
            )
        )
    ).all()
    return [(row.webhook_id, row.message_id, row.webhook_index) for row in rows]


async def cleanup_remote_chunks(
    pool: WebhookPool,
    targets: list[tuple[str, str, int]],
) -> None:
    if not targets:
        return
    semaphore = asyncio.Semaphore(3)

    async def _delete_one(webhook_id: str, message_id: str, webhook_index: int) -> None:
        async with semaphore:
            await pool.delete_message(
                webhook_id, message_id, webhook_index=webhook_index
            )

    await asyncio.gather(
        *(_delete_one(wh_id, msg_id, wh_idx) for wh_id, msg_id, wh_idx in targets),
        return_exceptions=True,
    )


def schedule_remote_cleanup(
    pool: WebhookPool, targets: list[tuple[str, str, int]]
) -> None:
    if not targets:
        return
    task = asyncio.create_task(cleanup_remote_chunks(pool, targets))
    task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)


def parse_http_range(range_header: str, total_size: int) -> tuple[int, int]:
    """Parse an HTTP Range header (`bytes=...`) into inclusive (start, end)."""
    if total_size <= 0:
        raise HTTPException(
            status_code=416,
            detail="Requested range not satisfiable",
            headers={"Content-Range": "bytes */0"},
        )

    value = range_header.strip()
    if not value.startswith("bytes="):
        raise HTTPException(
            status_code=416,
            detail="Unsupported range unit",
            headers={"Content-Range": f"bytes */{total_size}"},
        )

    spec = value[6:].split(",", 1)[0].strip()
    if "-" not in spec:
        raise HTTPException(
            status_code=416,
            detail="Invalid range format",
            headers={"Content-Range": f"bytes */{total_size}"},
        )

    start_str, end_str = spec.split("-", 1)
    try:
        if start_str == "":
            suffix_len = int(end_str)
            if suffix_len <= 0:
                raise ValueError("Non-positive suffix length")
            start = max(0, total_size - suffix_len)
            end = total_size - 1
        elif end_str == "":
            start = int(start_str)
            end = total_size - 1
        else:
            start = int(start_str)
            end = min(int(end_str), total_size - 1)
    except ValueError as exc:
        raise HTTPException(
            status_code=416,
            detail="Invalid range boundaries",
            headers={"Content-Range": f"bytes */{total_size}"},
        ) from exc

    if start < 0 or start > end or start >= total_size:
        raise HTTPException(
            status_code=416,
            detail="Requested range not satisfiable",
            headers={"Content-Range": f"bytes */{total_size}"},
        )

    return start, end


def build_content_disposition(filename: str, as_attachment: bool) -> str:
    disposition = "attachment" if as_attachment else "inline"
    ascii_fallback = filename.encode("ascii", "ignore").decode("ascii").replace('"', "_") or "file"
    utf8_encoded = quote(filename, safe="")
    return f"{disposition}; filename=\"{ascii_fallback}\"; filename*=UTF-8''{utf8_encoded}"


def resolve_content_headers(
    filename: str, mime_type: str, as_attachment: bool
) -> tuple[str, dict[str, str]]:
    """Sanitize inline content-type and disposition against active script/HTML execution."""
    if as_attachment:
        return mime_type, {
            "Content-Disposition": build_content_disposition(filename, True),
        }

    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    lower_mime = (mime_type or "").lower().split(";")[0].strip()

    is_dangerous_text = ext in DANGEROUS_INLINE_TEXT_EXTS or lower_mime in {
        "text/html",
        "application/xhtml+xml",
        "image/svg+xml",
        "application/javascript",
        "text/javascript",
    }
    is_dangerous_binary = ext in DANGEROUS_INLINE_BINARY_EXTS

    if is_dangerous_text:
        stem = filename.rsplit(".", 1)[0] if "." in filename else filename
        safe_inline_name = f"{stem}.txt" if stem else "preview.txt"
        return "text/plain; charset=utf-8", {
            "Content-Disposition": build_content_disposition(safe_inline_name, False),
            "Content-Security-Policy": "sandbox; default-src 'none'",
        }

    if is_dangerous_binary:
        stem = filename.rsplit(".", 1)[0] if "." in filename else filename
        safe_inline_name = stem or "file"
        return "application/octet-stream", {
            "Content-Disposition": build_content_disposition(safe_inline_name, True),
            "Content-Security-Policy": "sandbox; default-src 'none'",
        }

    return mime_type, {
        "Content-Disposition": build_content_disposition(filename, False),
    }


async def stream_reassembled_chunks(
    *,
    pool: WebhookPool,
    session_factory,
    chunks: list[FileChunk],
    start: int,
    end: int,
) -> AsyncIterator[bytes]:
    """Stream requested byte window [start, end] across ordered chunks."""
    if not chunks or start > end:
        return

    refreshed_updates: list[tuple[str, str, Optional[datetime]]] = []
    offset = 0

    for chunk in chunks:
        chunk_start = offset
        chunk_end = offset + chunk.size - 1
        offset += chunk.size

        if chunk_end < start:
            continue
        if chunk_start > end:
            break

        local_start = max(0, start - chunk_start)
        local_end = min(chunk.size - 1, end - chunk_start)

        def _capture_refresh(
            fresh_url: str,
            fresh_exp: Optional[datetime],
            cid: str = chunk.id,
        ) -> None:
            refreshed_updates.append((cid, fresh_url, fresh_exp))

        async for part in pool.stream_chunk_range(
            url=chunk.attachment_url,
            url_expires_at=chunk.url_expires_at,
            webhook_id=chunk.webhook_id,
            webhook_index=chunk.webhook_index,
            message_id=chunk.message_id,
            chunk_size=chunk.size,
            local_start=local_start,
            local_end=local_end,
            on_url_refreshed=_capture_refresh,
        ):
            yield part

    if refreshed_updates:
        try:
            async with session_factory() as db:
                for chunk_id, fresh_url, fresh_exp in refreshed_updates:
                    row = await db.get(FileChunk, chunk_id)
                    if row is not None:
                        row.attachment_url = fresh_url
                        row.url_expires_at = fresh_exp
                await db.commit()
        except Exception as exc:
            logger.debug("Could not persist refreshed chunk URLs: %s", exc)
