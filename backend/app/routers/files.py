from __future__ import annotations

import asyncio
import logging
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
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.database import get_db
from app.models import FileChunk, FileRecord, utcnow
from app.schemas import (
    ChunkUploadResponse,
    FileResponse,
    FileUpdate,
    UploadInitRequest,
    UploadInitResponse,
    sanitize_item_name,
)
from app.services.metadata_backup import sync_app_metadata_backup
from app.services.storage import (
    ensure_folder_exists,
    file_to_schema,
    get_file_or_404,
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
logger = logging.getLogger("aerovault.files")
MAX_DISCORD_CHUNK_BYTES = 8 * 1024 * 1024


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
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> UploadInitResponse:
    pool = request.app.state.webhook_pool
    if not pool.is_configured and body.total_size > 0:
        logger.error("upload_failed stage=init reason=webhooks_unconfigured")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Storage nodes are not configured. Set DISCORD_WEBHOOKS in your environment.",
        )

    if body.total_size > settings.max_upload_file_bytes:
        logger.error("upload_failed stage=init reason=file_too_large size=%d", body.total_size)
        raise HTTPException(
            status_code=413,
            detail="File exceeds maximum permitted upload size",
        )

    await ensure_folder_exists(db, body.folder_id)

    chunk_size = min(max(1024, settings.chunk_size_bytes), MAX_DISCORD_CHUNK_BYTES)
    total_chunks = math.ceil(body.total_size / chunk_size) if body.total_size > 0 else 0
    mime_type = _guess_mime_type(body.filename, body.mime_type)
    concurrency = 1 if pool.node_count <= 1 else min(2, pool.node_count)

    record = FileRecord(
        name=body.filename,
        mime_type=mime_type,
        size=body.total_size,
        folder_id=body.folder_id,
        status="uploading",
        chunk_size=chunk_size,
        total_chunks=total_chunks,
    )
    db.add(record)
    await db.commit()
    await db.refresh(record)

    logger.info(
        "upload_start upload_id=%s filename=%s size=%d chunk_size=%d total_chunks=%d endpoints=%d concurrency=%d",
        record.id,
        record.name,
        body.total_size,
        chunk_size,
        total_chunks,
        pool.node_count,
        concurrency,
    )

    return UploadInitResponse(
        upload_id=record.id,
        chunk_size=chunk_size,
        total_chunks=total_chunks,
        status=record.status,
        concurrency=concurrency,
    )


async def _read_chunk_payload(request: Request, max_bytes: int) -> bytes:
    """Read raw binary chunk stream directly without disk-spilling multipart files, with multipart fallback."""
    content_type = (request.headers.get("content-type") or "").lower()
    if "multipart/form-data" in content_type:
        form = await request.form()
        upload = form.get("chunk") or form.get("file")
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
    data = bytes(buf)
    buf.clear()
    return data


@router.put("/uploads/{upload_id}/chunks/{chunk_index}", response_model=ChunkUploadResponse)
async def upload_file_chunk(
    upload_id: str,
    chunk_index: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> ChunkUploadResponse:
    record = await get_file_or_404(db, upload_id, required_status="uploading")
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
        uploaded = await pool.upload_chunk(data, f"chunk_{chunk_index}.bin")
    except WebhookConfigurationError as exc:
        logger.error("upload_failed upload_id=%s stage=chunk chunk_index=%d error=%s", file_id, chunk_index, type(exc).__name__)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except UpstreamStorageError as exc:
        logger.error("upload_failed upload_id=%s stage=chunk chunk_index=%d error=%s", file_id, chunk_index, exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    finally:
        del data

    logger.info(
        "chunk_sent upload_id=%s chunk_index=%d/%d size=%d node=%d",
        file_id,
        chunk_index + 1,
        total_chunks,
        uploaded.size,
        uploaded.webhook_index,
    )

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
    try:
        db.add(db_chunk)
        try:
            await db.commit()
            logger.info("db_saved upload_id=%s stage=chunk chunk_index=%d", file_id, chunk_index)
        except IntegrityError:
            await db.rollback()
            schedule_remote_cleanup(
                pool,
                [(uploaded.webhook_id, uploaded.message_id, uploaded.webhook_index)],
            )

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
    except HTTPException:
        raise
    except Exception as exc:
        await db.rollback()
        logger.exception(
            "Upload failed saving chunk metadata upload_id=%s chunk_index=%d",
            file_id,
            chunk_index,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to save chunk metadata: {type(exc).__name__}",
        ) from exc

    if uploaded_count == total_chunks:
        logger.info(
            "all_chunks_done upload_id=%s uploaded_chunks=%d/%d bytes_stored=%d",
            file_id,
            uploaded_count,
            total_chunks,
            bytes_stored,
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
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    try:
        record = await get_file_or_404(db, upload_id, required_status=None)

        if record.status == "ready":
            logger.info("returning_200 upload_id=%s already_ready=true", record.id)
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

        logger.info(
            "all_chunks_done upload_id=%s received_chunks=%d/%d bytes_stored=%d/%d",
            record.id,
            chunk_count,
            record.total_chunks,
            bytes_stored,
            record.size,
        )

        if chunk_count != record.total_chunks or bytes_stored != record.size:
            logger.error(
                "upload_failed upload_id=%s stage=complete received_chunks=%d/%d bytes=%d/%d",
                record.id,
                chunk_count,
                record.total_chunks,
                bytes_stored,
                record.size,
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Upload incomplete: received {chunk_count}/{record.total_chunks} chunks "
                    f"({bytes_stored}/{record.size} bytes)"
                ),
            )

        logger.info(
            "sqlite_commit_start upload_id=%s filename=%s size=%d",
            record.id,
            record.name,
            record.size,
        )
        record.status = "ready"
        record.updated_at = utcnow()
        await db.commit()
        await db.refresh(record)
        logger.info(
            "sqlite_commit_done upload_id=%s status=%s total_chunks=%d",
            record.id,
            record.status,
            record.total_chunks,
        )

        await sync_app_metadata_backup(request.app)

        response_model = file_to_schema(record)
        logger.info(
            "returning_200 upload_id=%s filename=%s size=%d",
            record.id,
            response_model.name,
            response_model.size,
        )
        return response_model
    except HTTPException:
        raise
    except Exception as exc:
        await db.rollback()
        logger.exception("Upload failed during finalization upload_id=%s", upload_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Upload finalization failed: {type(exc).__name__}",
        ) from exc


@router.delete("/uploads/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_chunked_upload(
    upload_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    record = await db.get(FileRecord, upload_id)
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
    await sync_app_metadata_backup(request.app)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/upload", response_model=FileResponse, status_code=status.HTTP_201_CREATED)
async def upload_single_file(
    request: Request,
    file: UploadFile = File(...),
    folder_id: Optional[str] = Form(default=None),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Single-request multipart upload endpoint that slices 8 MiB chunks on the server."""
    clean_folder_id = folder_id.strip() if folder_id and folder_id.strip() else None
    await ensure_folder_exists(db, clean_folder_id)

    try:
        filename = sanitize_item_name(file.filename or "untitled")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    mime_type = _guess_mime_type(filename, file.content_type)
    chunk_size = min(max(1024, settings.chunk_size_bytes), MAX_DISCORD_CHUNK_BYTES)

    record = FileRecord(
        name=filename,
        mime_type=mime_type,
        size=0,
        folder_id=clean_folder_id,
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
    max_in_flight = 1 if pool.node_count <= 1 else min(2, pool.node_count)
    semaphore = asyncio.Semaphore(max_in_flight)
    in_flight: list[asyncio.Task] = []

    logger.info(
        "upload_start upload_id=%s mode=single_request filename=%s chunk_size=%d concurrency=%d",
        record.id,
        record.name,
        chunk_size,
        max_in_flight,
    )

    async def _upload_slice(idx: int, slice_bytes: bytes):
        async with semaphore:
            uploaded = await pool.upload_chunk(slice_bytes, f"chunk_{idx}.bin")
            logger.info(
                "chunk_sent upload_id=%s chunk_index=%d size=%d node=%d",
                record.id,
                idx,
                uploaded.size,
                uploaded.webhook_index,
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
            buf.clear()
            total_size += len(data)
            if total_size > settings.max_upload_file_bytes:
                raise HTTPException(
                    status_code=413,
                    detail="File exceeds maximum permitted upload size",
                )

            in_flight.append(asyncio.create_task(_upload_slice(chunk_index, data)))
            del data
            chunk_index += 1

            if len(in_flight) >= max_in_flight:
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

        logger.info(
            "all_chunks_done upload_id=%s mode=single_request total_chunks=%d size=%d",
            record.id,
            chunk_index,
            total_size,
        )
        logger.info("sqlite_commit_start upload_id=%s mode=single_request filename=%s", record.id, record.name)
        record.size = total_size
        record.total_chunks = chunk_index
        record.status = "ready"
        record.updated_at = utcnow()
        await db.commit()
        await db.refresh(record)
        logger.info(
            "sqlite_commit_done upload_id=%s mode=single_request total_chunks=%d size=%d",
            record.id,
            record.total_chunks,
            record.size,
        )
        await sync_app_metadata_backup(request.app)
        response_model = file_to_schema(record)
        logger.info(
            "returning_200 upload_id=%s mode=single_request filename=%s size=%d",
            record.id,
            response_model.name,
            response_model.size,
        )
        return response_model
    except HTTPException as exc:
        logger.error("upload_failed upload_id=%s stage=single_request status=%d detail=%s", record.id, exc.status_code, exc.detail)
        for t in in_flight:
            t.cancel()
        if in_flight:
            await asyncio.gather(*in_flight, return_exceptions=True)
        await db.delete(record)
        await db.commit()
        schedule_remote_cleanup(pool, uploaded_targets)
        raise
    except WebhookConfigurationError as exc:
        logger.error("upload_failed upload_id=%s stage=single_request error=%s", record.id, type(exc).__name__)
        for t in in_flight:
            t.cancel()
        if in_flight:
            await asyncio.gather(*in_flight, return_exceptions=True)
        await db.delete(record)
        await db.commit()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except UpstreamStorageError as exc:
        logger.error("upload_failed upload_id=%s stage=single_request error=%s", record.id, exc)
        for t in in_flight:
            t.cancel()
        if in_flight:
            await asyncio.gather(*in_flight, return_exceptions=True)
        await db.delete(record)
        await db.commit()
        schedule_remote_cleanup(pool, uploaded_targets)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Upload failed during single-request upload upload_id=%s", record.id)
        for t in in_flight:
            t.cancel()
        if in_flight:
            await asyncio.gather(*in_flight, return_exceptions=True)
        await db.rollback()
        try:
            await db.delete(record)
            await db.commit()
        except Exception:
            await db.rollback()
        schedule_remote_cleanup(pool, uploaded_targets)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Upload failed: {type(exc).__name__}",
        ) from exc
    finally:
        await file.close()


@router.get("/{file_id}", response_model=FileResponse)
async def get_file_metadata(
    file_id: str,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    record = await get_file_or_404(db, file_id)
    return file_to_schema(record)


@router.patch("/{file_id}", response_model=FileResponse)
async def update_file(
    file_id: str,
    body: FileUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    record = await get_file_or_404(db, file_id)

    if body.name is not None:
        record.name = body.name

    if "folder_id" in body.model_fields_set:
        await ensure_folder_exists(db, body.folder_id)
        record.folder_id = body.folder_id

    record.updated_at = utcnow()
    await db.commit()
    await db.refresh(record)
    await sync_app_metadata_backup(request.app)
    return file_to_schema(record)


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file(
    file_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    record = await get_file_or_404(db, file_id, required_status=None)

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
    await sync_app_metadata_backup(request.app)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.api_route("/{file_id}/content", methods=["GET", "HEAD"])
async def stream_file_content(
    file_id: str,
    request: Request,
    download: bool = Query(default=False),
    range_header: Optional[str] = Header(default=None, alias="Range"),
    db: AsyncSession = Depends(get_db),
):
    record = await get_file_or_404(db, file_id)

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
