from __future__ import annotations

import asyncio
import math
import mimetypes
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.config import Settings, get_settings
from app.database import get_db
from app.models import FileChunk, FileRecord, User, utcnow
from app.schemas import (
    ChunkUploadResponse,
    FileResponse,
    FileUpdate,
    UploadInitRequest,
    UploadInitResponse,
    sanitize_item_name,
)
from app.services.storage import (
    ensure_folder_exists,
    file_to_schema,
    get_owned_file,
    parse_http_range,
    resolve_content_headers,
    schedule_remote_cleanup,
    stream_reassembled_chunks,
)
from app.services.webhook_pool import UpstreamStorageError, WebhookConfigurationError

router = APIRouter(
    prefix="/api/files",
    tags=["files"],
)


def _guess_mime_type(filename: str, provided: Optional[str]) -> str:
    cleaned = (provided or "").strip()
    if cleaned and cleaned != "application/octet-stream":
        return cleaned
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or cleaned or "application/octet-stream"


@router.post("/uploads/init", response_model=UploadInitResponse, status_code=status.HTTP_201_CREATED)
async def init_chunked_upload(
    body: UploadInitRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UploadInitResponse:
    pool = request.app.state.webhook_pool
    if not pool.is_configured and body.total_size > 0:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Storage nodes are not configured. Set DISCORD_WEBHOOKS in your environment.",
        )

    if body.total_size > settings.max_upload_file_bytes:
        raise HTTPException(
            status_code=413,
            detail="File exceeds maximum permitted upload size",
        )

    await ensure_folder_exists(db, body.folder_id, current_user.id)

    chunk_size = max(1024, settings.chunk_size_bytes)
    total_chunks = math.ceil(body.total_size / chunk_size) if body.total_size > 0 else 0
    mime_type = _guess_mime_type(body.filename, body.mime_type)

    record = FileRecord(
        name=body.filename,
        mime_type=mime_type,
        size=body.total_size,
        folder_id=body.folder_id,
        owner_id=current_user.id,
        status="uploading",
        chunk_size=chunk_size,
        total_chunks=total_chunks,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)

    return UploadInitResponse(
        upload_id=record.id,
        chunk_size=chunk_size,
        total_chunks=total_chunks,
        status=record.status,
    )


async def _read_chunk_payload(request: Request, max_bytes: int) -> bytes:
    """Read raw binary chunk stream directly without disk-spilling multipart files, with multipart fallback."""
    content_type = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in content_type:
        form = await request.form()
        upload = form.get("chunk")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Missing chunk payload",
            )
        data = await upload.read()
        await upload.close()
        return data

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail="Chunk payload exceeds negotiated chunk size",
                )
        except ValueError:
            pass

    buf = bytearray()
    async for part in request.stream():
        if not part:
            continue
        if len(buf) + len(part) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail="Chunk payload exceeds negotiated chunk size",
            )
        buf.extend(part)
    return bytes(buf)


@router.put("/uploads/{upload_id}/chunks/{chunk_index}", response_model=ChunkUploadResponse)
async def upload_file_chunk(
    upload_id: str,
    chunk_index: int,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChunkUploadResponse:
    record = await get_owned_file(
        db, upload_id, current_user.id, required_status="uploading"
    )
    file_id = record.id
    total_chunks = int(record.total_chunks)
    max_chunk_size = int(record.chunk_size)

    if chunk_index < 0 or chunk_index >= total_chunks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chunk index out of range",
        )

    data = await _read_chunk_payload(request, max_chunk_size)
    if len(data) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Empty chunk payload is not allowed",
        )
    if len(data) > max_chunk_size:
        raise HTTPException(
            status_code=413,
            detail="Chunk payload exceeds negotiated chunk size",
        )

    existing = await db.scalar(
        select(FileChunk).where(
            FileChunk.file_id == file_id,
            FileChunk.chunk_index == chunk_index,
        )
    )
    if existing is not None:
        uploaded_count = int(
            await db.scalar(
                select(func.count(FileChunk.id)).where(FileChunk.file_id == file_id)
            )
            or 0
        )
        bytes_stored = int(
            await db.scalar(
                select(func.coalesce(func.sum(FileChunk.size), 0)).where(
                    FileChunk.file_id == file_id
                )
            )
            or 0
        )
        return ChunkUploadResponse(
            upload_id=file_id,
            chunk_index=chunk_index,
            uploaded_chunks=uploaded_count,
            total_chunks=total_chunks,
            bytes_stored=bytes_stored,
        )

    # Release read snapshot before concurrent network I/O.
    await db.rollback()

    pool = request.app.state.webhook_pool
    try:
        uploaded = await pool.upload_chunk(
            data, f"{file_id[:8]}_part_{chunk_index:05d}.bin"
        )
    except WebhookConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except UpstreamStorageError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    db_chunk = FileChunk(
        file_id=file_id,
        chunk_index=chunk_index,
        size=uploaded.size,
        sha256=uploaded.sha256,
        webhook_index=uploaded.webhook_index,
        webhook_id=uploaded.webhook_id,
        message_id=uploaded.message_id,
        attachment_id=uploaded.attachment_id,
        attachment_url=uploaded.attachment_url,
        url_expires_at=uploaded.url_expires_at,
    )
    db.add(db_chunk)
    await db.commit()

    uploaded_count = int(
        await db.scalar(
            select(func.count(FileChunk.id)).where(FileChunk.file_id == file_id)
        )
        or 0
    )
    bytes_stored = int(
        await db.scalar(
            select(func.coalesce(func.sum(FileChunk.size), 0)).where(
                FileChunk.file_id == file_id
            )
        )
        or 0
    )

    return ChunkUploadResponse(
        upload_id=file_id,
        chunk_index=chunk_index,
        uploaded_chunks=uploaded_count,
        total_chunks=total_chunks,
        bytes_stored=bytes_stored,
    )


@router.post("/uploads/{upload_id}/complete", response_model=FileResponse)
async def complete_chunked_upload(
    upload_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    record = await get_owned_file(
        db, upload_id, current_user.id, required_status=None
    )

    if record.status == "ready":
        return file_to_schema(record)

    chunk_count = int(
        await db.scalar(
            select(func.count(FileChunk.id)).where(FileChunk.file_id == record.id)
        )
        or 0
    )
    bytes_stored = int(
        await db.scalar(
            select(func.coalesce(func.sum(FileChunk.size), 0)).where(
                FileChunk.file_id == record.id
            )
        )
        or 0
    )

    if chunk_count != record.total_chunks or bytes_stored != record.size:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Upload incomplete: received {chunk_count}/{record.total_chunks} chunks "
                f"({bytes_stored}/{record.size} bytes)"
            ),
        )

    record.status = "ready"
    record.updated_at = utcnow()
    await db.commit()
    await db.refresh(record)
    return file_to_schema(record)


@router.delete("/uploads/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_chunked_upload(
    upload_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    record = await db.scalar(
        select(FileRecord).where(
            FileRecord.id == upload_id, FileRecord.owner_id == current_user.id
        )
    )
    if record is None:
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    rows = (
        await db.execute(
            select(
                FileChunk.webhook_id, FileChunk.message_id, FileChunk.webhook_index
            ).where(FileChunk.file_id == record.id)
        )
    ).all()
    targets = [(row.webhook_id, row.message_id, row.webhook_index) for row in rows]

    await db.delete(record)
    await db.commit()
    schedule_remote_cleanup(request.app.state.webhook_pool, targets)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/upload", response_model=FileResponse, status_code=status.HTTP_201_CREATED)
async def upload_single_file(
    request: Request,
    file: UploadFile = File(...),
    folder_id: Optional[str] = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Single-request multipart upload endpoint that slices 8 MiB chunks on the server."""
    clean_folder_id = folder_id.strip() if folder_id and folder_id.strip() else None
    await ensure_folder_exists(db, clean_folder_id, current_user.id)

    try:
        filename = sanitize_item_name(file.filename or "untitled")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    mime_type = _guess_mime_type(filename, file.content_type)
    chunk_size = max(1024, settings.chunk_size_bytes)

    record = FileRecord(
        name=filename,
        mime_type=mime_type,
        size=0,
        folder_id=clean_folder_id,
        owner_id=current_user.id,
        status="uploading",
        chunk_size=chunk_size,
        total_chunks=0,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)

    pool = request.app.state.webhook_pool
    uploaded_targets: list[tuple[str, str, int]] = []
    chunk_index = 0
    total_size = 0
    semaphore = asyncio.Semaphore(4)
    in_flight: list[asyncio.Task] = []

    async def _upload_slice(idx: int, slice_bytes: bytes):
        async with semaphore:
            uploaded = await pool.upload_chunk(
                slice_bytes, f"{record.id[:8]}_part_{idx:05d}.bin"
            )
            return idx, uploaded

    try:
        while True:
            buf = bytearray()
            while len(buf) < chunk_size:
                piece = await file.read(chunk_size - len(buf))
                if not piece:
                    break
                buf.extend(piece)

            if not buf:
                break

            if not pool.is_configured:
                raise WebhookConfigurationError(
                    "Storage nodes are not configured. Set DISCORD_WEBHOOKS in your environment."
                )

            data = bytes(buf)
            total_size += len(data)
            if total_size > settings.max_upload_file_bytes:
                raise HTTPException(
                    status_code=413,
                    detail="File exceeds maximum permitted upload size",
                )

            in_flight.append(asyncio.create_task(_upload_slice(chunk_index, data)))
            chunk_index += 1

            # Bound queued in-memory chunks to keep peak memory usage flat.
            if len(in_flight) >= 4:
                done_task = in_flight.pop(0)
                idx, uploaded = await done_task
                uploaded_targets.append(
                    (uploaded.webhook_id, uploaded.message_id, uploaded.webhook_index)
                )
                db.add(
                    FileChunk(
                        file_id=record.id,
                        chunk_index=idx,
                        size=uploaded.size,
                        sha256=uploaded.sha256,
                        webhook_index=uploaded.webhook_index,
                        webhook_id=uploaded.webhook_id,
                        message_id=uploaded.message_id,
                        attachment_id=uploaded.attachment_id,
                        attachment_url=uploaded.attachment_url,
                        url_expires_at=uploaded.url_expires_at,
                    )
                )

        if in_flight:
            results = await asyncio.gather(*in_flight)
            for idx, uploaded in results:
                uploaded_targets.append(
                    (uploaded.webhook_id, uploaded.message_id, uploaded.webhook_index)
                )
                db.add(
                    FileChunk(
                        file_id=record.id,
                        chunk_index=idx,
                        size=uploaded.size,
                        sha256=uploaded.sha256,
                        webhook_index=uploaded.webhook_index,
                        webhook_id=uploaded.webhook_id,
                        message_id=uploaded.message_id,
                        attachment_id=uploaded.attachment_id,
                        attachment_url=uploaded.attachment_url,
                        url_expires_at=uploaded.url_expires_at,
                    )
                )

        record.size = total_size
        record.total_chunks = chunk_index
        record.status = "ready"
        record.updated_at = utcnow()
        await db.commit()
        await db.refresh(record)
        return file_to_schema(record)
    except HTTPException:
        for t in in_flight:
            t.cancel()
        if in_flight:
            await asyncio.gather(*in_flight, return_exceptions=True)
        await db.delete(record)
        await db.commit()
        schedule_remote_cleanup(pool, uploaded_targets)
        raise
    except WebhookConfigurationError as exc:
        for t in in_flight:
            t.cancel()
        if in_flight:
            await asyncio.gather(*in_flight, return_exceptions=True)
        await db.delete(record)
        await db.commit()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except UpstreamStorageError as exc:
        for t in in_flight:
            t.cancel()
        if in_flight:
            await asyncio.gather(*in_flight, return_exceptions=True)
        await db.delete(record)
        await db.commit()
        schedule_remote_cleanup(pool, uploaded_targets)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except Exception:
        for t in in_flight:
            t.cancel()
        if in_flight:
            await asyncio.gather(*in_flight, return_exceptions=True)
        await db.delete(record)
        await db.commit()
        schedule_remote_cleanup(pool, uploaded_targets)
        raise


@router.get("/{file_id}", response_model=FileResponse)
async def get_file_metadata(
    file_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    record = await get_owned_file(db, file_id, current_user.id)
    return file_to_schema(record)


@router.patch("/{file_id}", response_model=FileResponse)
async def update_file(
    file_id: str,
    body: FileUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    record = await get_owned_file(db, file_id, current_user.id)

    if body.name is not None:
        record.name = body.name

    if "folder_id" in body.model_fields_set:
        await ensure_folder_exists(db, body.folder_id, current_user.id)
        record.folder_id = body.folder_id

    record.updated_at = utcnow()
    await db.commit()
    await db.refresh(record)
    return file_to_schema(record)


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file(
    file_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    record = await get_owned_file(db, file_id, current_user.id, required_status=None)

    rows = (
        await db.execute(
            select(
                FileChunk.webhook_id, FileChunk.message_id, FileChunk.webhook_index
            ).where(FileChunk.file_id == record.id)
        )
    ).all()
    targets = [(row.webhook_id, row.message_id, row.webhook_index) for row in rows]

    await db.delete(record)
    await db.commit()
    schedule_remote_cleanup(request.app.state.webhook_pool, targets)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.api_route("/{file_id}/content", methods=["GET", "HEAD"])
async def stream_file_content(
    file_id: str,
    request: Request,
    download: bool = Query(default=False),
    range_header: Optional[str] = Header(default=None, alias="Range"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    record = await get_owned_file(db, file_id, current_user.id)

    chunks = list(
        (
            await db.scalars(
                select(FileChunk)
                .where(FileChunk.file_id == record.id)
                .order_by(FileChunk.chunk_index.asc())
            )
        ).all()
    )

    total_size = int(record.size)
    safe_mime, content_headers = resolve_content_headers(
        record.name, record.mime_type, as_attachment=download
    )
    base_headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "private, max-age=300",
        **content_headers,
    }

    if total_size == 0:
        if range_header:
            raise HTTPException(
                status_code=416,
                detail="Requested range not satisfiable",
                headers={"Content-Range": "bytes */0"},
            )
        headers = {**base_headers, "Content-Length": "0"}
        if request.method == "HEAD":
            return Response(status_code=200, headers=headers, media_type=safe_mime)
        return StreamingResponse(iter([b""]), status_code=200, headers=headers, media_type=safe_mime)

    if len(chunks) != record.total_chunks:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Stored file metadata is incomplete",
        )

    if range_header:
        start, end = parse_http_range(range_header, total_size)
        status_code = status.HTTP_206_PARTIAL_CONTENT
        content_length = (end - start) + 1
        headers = {
            **base_headers,
            "Content-Range": f"bytes {start}-{end}/{total_size}",
            "Content-Length": str(content_length),
        }
    else:
        start, end = 0, total_size - 1
        status_code = status.HTTP_200_OK
        headers = {
            **base_headers,
            "Content-Length": str(total_size),
        }

    if request.method == "HEAD":
        return Response(status_code=status_code, headers=headers, media_type=safe_mime)

    generator = stream_reassembled_chunks(
        pool=request.app.state.webhook_pool,
        session_factory=request.app.state.session_factory,
        chunks=chunks,
        start=start,
        end=end,
    )
    return StreamingResponse(
        generator,
        status_code=status_code,
        headers=headers,
        media_type=safe_mime,
    )
