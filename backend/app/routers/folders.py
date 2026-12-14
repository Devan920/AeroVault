from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.database import get_db
from app.models import Folder, User, utcnow
from app.schemas import FolderCreate, FolderResponse, FolderUpdate
from app.services.storage import (
    check_duplicate_folder_name,
    collect_folder_tree_chunks,
    ensure_folder_exists,
    folder_to_schema,
    get_folder_item_counts,
    get_owned_folder,
    is_descendant_folder,
    schedule_remote_cleanup,
)

router = APIRouter(
    prefix="/api/folders",
    tags=["folders"],
)


@router.post("", response_model=FolderResponse, status_code=status.HTTP_201_CREATED)
async def create_folder(
    body: FolderCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FolderResponse:
    await ensure_folder_exists(db, body.parent_id, current_user.id)
    await check_duplicate_folder_name(db, body.name, body.parent_id, current_user.id)

    folder = Folder(
        name=body.name,
        parent_id=body.parent_id,
        owner_id=current_user.id,
    )
    db.add(folder)
    await db.commit()
    await db.refresh(folder)
    return folder_to_schema(folder, item_count=0)


@router.patch("/{folder_id}", response_model=FolderResponse)
async def update_folder(
    folder_id: str,
    body: FolderUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> FolderResponse:
    folder = await get_owned_folder(db, folder_id, current_user.id)

    target_name = body.name if body.name is not None else folder.name
    target_parent_id = (
        body.parent_id if "parent_id" in body.model_fields_set else folder.parent_id
    )

    if target_parent_id == folder.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot move a folder into itself",
        )

    if target_parent_id is not None:
        await ensure_folder_exists(db, target_parent_id, current_user.id)
        if await is_descendant_folder(db, target_parent_id, folder.id, current_user.id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot move a folder into one of its subfolders",
            )

    if target_name != folder.name or target_parent_id != folder.parent_id:
        await check_duplicate_folder_name(
            db,
            target_name,
            target_parent_id,
            current_user.id,
            exclude_folder_id=folder.id,
        )

    folder.name = target_name
    folder.parent_id = target_parent_id
    folder.updated_at = utcnow()
    await db.commit()
    await db.refresh(folder)

    counts = await get_folder_item_counts(db, [folder.id], current_user.id)
    return folder_to_schema(folder, item_count=counts.get(folder.id, 0))


@router.delete("/{folder_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_folder(
    folder_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    folder = await get_owned_folder(db, folder_id, current_user.id)

    chunks_to_delete = await collect_folder_tree_chunks(db, folder.id, current_user.id)
    await db.delete(folder)
    await db.commit()

    schedule_remote_cleanup(request.app.state.webhook_pool, chunks_to_delete)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
