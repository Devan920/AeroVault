from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db
from app.models import FileRecord, Folder, User
from app.schemas import (
    DriveListingResponse,
    DriveSearchResponse,
    DriveStatsResponse,
    SortField,
    SortOrder,
    detect_preview_kind,
)
from app.services.storage import (
    build_breadcrumbs,
    build_folder_path_map,
    ensure_folder_exists,
    file_to_schema,
    folder_to_schema,
    get_folder_item_counts,
)

router = APIRouter(
    prefix="/api/drive",
    tags=["drive"],
)


def _apply_sort(model, sort_by: SortField, sort_order: SortOrder):
    direction = desc if sort_order == "desc" else asc
    if sort_by == "size" and hasattr(model, "size"):
        return direction(model.size)
    if sort_by == "created_at":
        return direction(model.created_at)
    if sort_by == "updated_at":
        return direction(model.updated_at)
    return direction(func.lower(model.name))


@router.get("", response_model=DriveListingResponse)
async def list_drive(
    folder_id: Optional[str] = Query(default=None),
    view: Literal["browse", "recent", "media"] = Query(default="browse"),
    sort_by: SortField = Query(default="name"),
    sort_order: SortOrder = Query(default="asc"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DriveListingResponse:
    if view == "recent":
        files = (
            await db.scalars(
                select(FileRecord)
                .where(
                    FileRecord.owner_id == current_user.id,
                    FileRecord.status == "ready",
                )
                .order_by(desc(FileRecord.updated_at))
                .limit(60)
            )
        ).all()
        path_map = await build_folder_path_map(db, current_user.id)
        return DriveListingResponse(
            current_folder=None,
            breadcrumbs=[{"id": None, "name": "Recent"}],
            folders=[],
            files=[file_to_schema(f, folder_path=path_map.get(f.folder_id, "My Drive")) for f in files],
        )

    if view == "media":
        files = (
            await db.scalars(
                select(FileRecord)
                .where(
                    FileRecord.owner_id == current_user.id,
                    FileRecord.status == "ready",
                    or_(
                        FileRecord.mime_type.ilike("image/%"),
                        FileRecord.mime_type.ilike("video/%"),
                        FileRecord.mime_type.ilike("audio/%"),
                    ),
                )
                .order_by(_apply_sort(FileRecord, sort_by, sort_order))
            )
        ).all()
        path_map = await build_folder_path_map(db, current_user.id)
        return DriveListingResponse(
            current_folder=None,
            breadcrumbs=[{"id": None, "name": "Media"}],
            folders=[],
            files=[file_to_schema(f, folder_path=path_map.get(f.folder_id, "My Drive")) for f in files],
        )

    current_folder = await ensure_folder_exists(db, folder_id, current_user.id)
    breadcrumbs = await build_breadcrumbs(db, folder_id, current_user.id)

    folder_sort = _apply_sort(
        Folder, "name" if sort_by == "size" else sort_by, sort_order
    )
    folders = (
        await db.scalars(
            select(Folder)
            .where(
                Folder.owner_id == current_user.id,
                Folder.parent_id.is_(None)
                if folder_id is None
                else Folder.parent_id == folder_id,
            )
            .order_by(folder_sort)
        )
    ).all()

    counts = await get_folder_item_counts(db, [f.id for f in folders], current_user.id)

    files = (
        await db.scalars(
            select(FileRecord)
            .where(
                FileRecord.owner_id == current_user.id,
                FileRecord.status == "ready",
                FileRecord.folder_id.is_(None)
                if folder_id is None
                else FileRecord.folder_id == folder_id,
            )
            .order_by(_apply_sort(FileRecord, sort_by, sort_order))
        )
    ).all()

    current_folder_schema = (
        folder_to_schema(
            current_folder,
            item_count=len(folders) + len(files),
        )
        if current_folder is not None
        else None
    )

    return DriveListingResponse(
        current_folder=current_folder_schema,
        breadcrumbs=breadcrumbs,
        folders=[folder_to_schema(f, item_count=counts.get(f.id, 0)) for f in folders],
        files=[file_to_schema(f) for f in files],
    )


@router.get("/search", response_model=DriveSearchResponse)
async def search_drive(
    q: str = Query(default="", max_length=200),
    category: Literal["all", "image", "video", "audio", "document"] = Query(default="all"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DriveSearchResponse:
    term = q.strip()
    path_map = await build_folder_path_map(db, current_user.id)

    folders: list[Folder] = []
    if category == "all" and term:
        folders = list(
            (
                await db.scalars(
                    select(Folder)
                    .where(
                        Folder.owner_id == current_user.id,
                        Folder.name.ilike(f"%{term}%"),
                    )
                    .order_by(asc(func.lower(Folder.name)))
                    .limit(40)
                )
            ).all()
        )

    file_stmt = select(FileRecord).where(
        FileRecord.owner_id == current_user.id,
        FileRecord.status == "ready",
    )
    if term:
        file_stmt = file_stmt.where(FileRecord.name.ilike(f"%{term}%"))

    files = list(
        (
            await db.scalars(
                file_stmt.order_by(desc(FileRecord.updated_at)).limit(120)
            )
        ).all()
    )

    if category != "all":
        filtered_files = []
        for f in files:
            kind = detect_preview_kind(f.mime_type, f.name)
            if category == "document" and kind in {"pdf", "text"}:
                filtered_files.append(f)
            elif kind == category:
                filtered_files.append(f)
        files = filtered_files

    counts = await get_folder_item_counts(db, [f.id for f in folders], current_user.id)
    return DriveSearchResponse(
        query=term,
        folders=[
            folder_to_schema(
                f,
                item_count=counts.get(f.id, 0),
                folder_path=path_map.get(f.parent_id, "My Drive"),
            )
            for f in folders
        ],
        files=[
            file_to_schema(f, folder_path=path_map.get(f.folder_id, "My Drive"))
            for f in files
        ],
    )


@router.get("/stats", response_model=DriveStatsResponse)
async def drive_stats(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DriveStatsResponse:
    total_folders = int(
        await db.scalar(
            select(func.count(Folder.id)).where(Folder.owner_id == current_user.id)
        )
        or 0
    )
    files = (
        await db.scalars(
            select(FileRecord).where(
                FileRecord.owner_id == current_user.id,
                FileRecord.status == "ready",
            )
        )
    ).all()

    breakdown: dict[str, int] = {
        "image": 0,
        "video": 0,
        "audio": 0,
        "document": 0,
        "other": 0,
    }
    total_bytes = 0
    for f in files:
        total_bytes += int(f.size)
        kind = detect_preview_kind(f.mime_type, f.name)
        if kind in {"image", "video", "audio"}:
            breakdown[kind] += int(f.size)
        elif kind in {"pdf", "text"}:
            breakdown["document"] += int(f.size)
        else:
            breakdown["other"] += int(f.size)

    return DriveStatsResponse(
        total_files=len(files),
        total_folders=total_folders,
        total_bytes=total_bytes,
        category_breakdown=breakdown,
    )
