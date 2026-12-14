from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


def detect_preview_kind(mime_type: str, filename: str = "") -> str:
    mime = (mime_type or "").lower().split(";")[0].strip()
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""

    if mime.startswith("image/") or ext in {"png", "jpg", "jpeg", "gif", "webp", "svg", "avif", "bmp"}:
        return "image"
    if mime.startswith("video/") or ext in {"mp4", "webm", "mov", "m4v", "mkv", "ogv"}:
        return "video"
    if mime.startswith("audio/") or ext in {"mp3", "wav", "ogg", "flac", "aac", "m4a", "opus"}:
        return "audio"
    if mime == "application/pdf" or ext == "pdf":
        return "pdf"
    if (
        mime.startswith("text/")
        or mime in {"application/json", "application/xml", "application/javascript"}
        or ext in {"txt", "md", "json", "csv", "log", "py", "js", "ts", "jsx", "tsx", "css", "html", "yml", "yaml"}
    ):
        return "text"
    return "none"


def sanitize_item_name(raw: str) -> str:
    cleaned = raw.strip().replace("/", "_").replace("\\", "_")
    if not cleaned or cleaned in {".", ".."}:
        raise ValueError("Name cannot be empty or a relative path segment")
    if len(cleaned) > 255:
        raise ValueError("Name must be 255 characters or fewer")
    return cleaned


class LoginRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class AuthSessionResponse(BaseModel):
    authenticated: bool
    access_token: Optional[str] = None
    expires_at: Optional[datetime] = None


class FolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    parent_id: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        return sanitize_item_name(v)


class FolderUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    parent_id: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return sanitize_item_name(v)


class FolderResponse(BaseModel):
    id: str
    name: str
    parent_id: Optional[str]
    created_at: datetime
    updated_at: datetime
    item_count: int = 0
    folder_path: Optional[str] = None


class BreadcrumbItem(BaseModel):
    id: Optional[str]
    name: str


class FileUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    folder_id: Optional[str] = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return sanitize_item_name(v)


class FileResponse(BaseModel):
    id: str
    name: str
    mime_type: str
    size: int
    folder_id: Optional[str]
    status: str
    total_chunks: int
    preview_kind: str
    created_at: datetime
    updated_at: datetime
    folder_path: Optional[str] = None


class UploadInitRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    mime_type: str = Field(default="application/octet-stream", max_length=255)
    total_size: int = Field(ge=0)
    folder_id: Optional[str] = None

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, v: str) -> str:
        return sanitize_item_name(v)


class UploadInitResponse(BaseModel):
    upload_id: str
    chunk_size: int
    total_chunks: int
    status: str


class ChunkUploadResponse(BaseModel):
    upload_id: str
    chunk_index: int
    uploaded_chunks: int
    total_chunks: int
    bytes_stored: int


class DriveListingResponse(BaseModel):
    current_folder: Optional[FolderResponse]
    breadcrumbs: List[BreadcrumbItem]
    folders: List[FolderResponse]
    files: List[FileResponse]


class DriveSearchResponse(BaseModel):
    query: str
    folders: List[FolderResponse]
    files: List[FileResponse]


class DriveStatsResponse(BaseModel):
    total_files: int
    total_folders: int
    total_bytes: int
    category_breakdown: dict[str, int]


SortField = Literal["name", "size", "updated_at", "created_at"]
SortOrder = Literal["asc", "desc"]
