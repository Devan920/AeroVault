from __future__ import annotations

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
from app.models import FileChunk, FileRecord, utcnow
from app.schemas import (
    ChunkUploadResponse,
    FileResponse,
    FileUpdate,
    UploadInitRequest,
    UploadInitResponse,
    sanitize_item_name,
)
from app.services.storage import (
    build_content_disposition,
    ensure_folder_exists,
    file_to_schema,
    parse_http_range,
    schedule_remote_cleanup,
    stream_reassembled_chunks,
)
from app.services.webhook_pool import UpstreamStorageError, WebhookConfigurationError

router = APIRouter(
    prefix="/api/files",
    tags=["files"],
    dependencies=[Depends(get_current_user)],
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

    await ensure_folder_exists(db, body.folder_id)

    chunk_size = max(1024, settings.chunk_size_bytes)
    total_chunks = math.ceil(body.total_size / chunk_size) if body.total_size > 0 else 0
    mime_type = _guess_mime_type(body.filename, body.mime_type)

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

    return UploadInitResponse(
        upload_id=record.id,
        chunk_size=chunk_size,
        total_chunks=total_chunks,
        status=record.status,
    )


@router.put("/uploads/{upload_id}/chunks/{chunk_index}", response_model=ChunkUploadResponse)
async def upload_file_chunk(
    upload_id: str,
    chunk_index: int,
    request: Request,
    chunk: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
) -> ChunkUploadResponse:
    record = await db.get(FileRecord, upload_id)
    if record is None or record.status != "uploading":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active upload session not found",
        )

    if chunk_index < 0 or chunk_index >= record.total_chunks:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Chunk index out of range",
        )

    data = await chunk.read()
    if len(data) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Empty chunk payload is not allowed",
        )
    if len(data) > record.chunk_size:
        raise HTTPException(
            status_code=413,
            detail="Chunk payload exceeds negotiated chunk size",
        )

    existing = await db.scalar(
        select(FileChunk).where(
            FileChunk.file_id == record.id,
            FileChunk.chunk_index == chunk_index,
        )
    )
    if existing is not None:
        uploaded_count = int(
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
        return ChunkUploadResponse(
            upload_id=record.id,
            chunk_index=chunk_index,
            uploaded_chunks=uploaded_count,
            total_chunks=record.total_chunks,
            bytes_stored=bytes_stored,
        )

    pool = request.app.state.webhook_pool
    try:
        uploaded = await pool.upload_chunk(
            data, f"{record.id[:8]}_part_{chunk_index:05d}.bin"
        )
    except WebhookConfigurationError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except UpstreamStorageError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    db_chunk = FileChunk(
        file_id=record.id,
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

    return ChunkUploadResponse(
        upload_id=record.id,
        chunk_index=chunk_index,
        uploaded_chunks=uploaded_count,
        total_chunks=record.total_chunks,
        bytes_stored=bytes_stored,
    )


@router.post("/uploads/{upload_id}/complete", response_model=FileResponse)
async def complete_chunked_upload(
    upload_id: str,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    record = await db.get(FileRecord, upload_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Upload session not found")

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

    filename = sanitize_item_name(file.filename or "untitled")
    mime_type = _guess_mime_type(filename, file.content_type)
    chunk_size = max(1024, settings.chunk_size_bytes)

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

            uploaded = await pool.upload_chunk(
                data, f"{record.id[:8]}_part_{chunk_index:05d}.bin"
            )
            uploaded_targets.append(
                (uploaded.webhook_id, uploaded.message_id, uploaded.webhook_index)
            )

            db.add(
                FileChunk(
                    file_id=record.id,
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
            )
            chunk_index += 1

        record.size = total_size
        record.total_chunks = chunk_index
        record.status = "ready"
        record.updated_at = utcnow()
        await db.commit()
        await db.refresh(record)
        return file_to_schema(record)
    except HTTPException:
        await db.delete(record)
        await db.commit()
        schedule_remote_cleanup(pool, uploaded_targets)
        raise
    except WebhookConfigurationError as exc:
        await db.delete(record)
        await db.commit()
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except UpstreamStorageError as exc:
        await db.delete(record)
        await db.commit()
        schedule_remote_cleanup(pool, uploaded_targets)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except Exception:
        await db.delete(record)
        await db.commit()
        schedule_remote_cleanup(pool, uploaded_targets)
        raise


@router.get("/{file_id}", response_model=FileResponse)
async def get_file_metadata(
    file_id: str,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    record = await db.get(FileRecord, file_id)
    if record is None or record.status != "ready":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")
    return file_to_schema(record)


@router.patch("/{file_id}", response_model=FileResponse)
async def update_file(
    file_id: str,
    body: FileUpdate,
    db: AsyncSession = Depends(get_db),
) -> FileResponse:
    record = await db.get(FileRecord, file_id)
    if record is None or record.status != "ready":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

    if body.name is not None:
        record.name = body.name

    if "folder_id" in body.model_fields_set:
        await ensure_folder_exists(db, body.folder_id)
        record.folder_id = body.folder_id

    record.updated_at = utcnow()
    await db.commit()
    await db.refresh(record)
    return file_to_schema(record)


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_file(
    file_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    record = await db.get(FileRecord, file_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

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
    db: AsyncSession = Depends(get_db),
):
    record = await db.get(FileRecord, file_id)
    if record is None or record.status != "ready":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found")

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
    disposition = build_content_disposition(record.name, as_attachment=download)
    base_headers = {
        "Accept-Ranges": "bytes",
        "Content-Disposition": disposition,
        "Cache-Control": "private, max-age=300",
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
            return Response(status_code=200, headers=headers, media_type=record.mime_type)
        return StreamingResponse(iter([b""]), status_code=200, headers=headers, media_type=record.mime_type)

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
        return Response(status_code=status_code, headers=headers, media_type=record.mime_type)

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
        media_type=record.mime_type,
    )
