from __future__ import annotations

import os
import re
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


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
    cleaned = CONTROL_CHARS_RE.sub("", raw or "").strip()
    cleaned = cleaned.replace("\\", "/")
    cleaned = os.path.basename(cleaned).strip()
    cleaned = cleaned.lstrip(".") if cleaned in {".", ".."} else cleaned
    if not cleaned or cleaned in {".", ".."} or ".." in cleaned.split("/"):
        raise ValueError("Name cannot be empty or contain path traversal segments")
    if len(cleaned) > 255:
        raise ValueError("Name must be 255 characters or fewer")
    return cleaned


def normalize_email(raw: str) -> str:
    cleaned = (raw or "").strip().lower()
    if not EMAIL_RE.match(cleaned) or len(cleaned) > 255:
        raise ValueError("Please provide a valid email address")
    return cleaned


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    username: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=8, max_length=72)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v)

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        cleaned = CONTROL_CHARS_RE.sub("", v or "").strip()
        if len(cleaned) < 2:
            raise ValueError("Username must be at least 2 characters")
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if len(v.encode("utf-8")) > 72:
            raise ValueError("Password must be 72 bytes or fewer")
        return v


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return normalize_email(v)


class UserResponse(BaseModel):
    id: str
    email: str
    username: str
    role: str
    is_active: bool
    created_at: datetime


class AuthResponse(BaseModel):
    authenticated: bool
    access_token: Optional[str] = None
    expires_at: Optional[datetime] = None
    user: Optional[UserResponse] = None


class AuthConfigResponse(BaseModel):
    allow_registration: bool
    has_users: bool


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
    filename: str = Field(min_length=1, max_length=1024)
    mime_type: Optional[str] = Field(default="application/octet-stream", max_length=255)
    total_size: int = Field(ge=0)
    folder_id: Optional[str] = None

    @field_validator("filename")
    @classmethod
    def validate_filename(cls, v: str) -> str:
        cleaned = CONTROL_CHARS_RE.sub("", v or "").strip().replace("\\", "/")
        base = os.path.basename(cleaned).strip()
        if len(base) > 255:
            stem, ext = os.path.splitext(base)
            ext = ext[:32]
            base = f"{stem[: 255 - len(ext)]}{ext}"
        return sanitize_item_name(base)

    @field_validator("mime_type", mode="before")
    @classmethod
    def validate_mime_type(cls, v: Optional[str]) -> str:
        cleaned = (str(v) if v is not None else "").strip()
        if not cleaned:
            return "application/octet-stream"
        return cleaned[:255]

    @field_validator("folder_id", mode="before")
    @classmethod
    def validate_folder_id(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = str(v).strip()
        return cleaned or None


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
