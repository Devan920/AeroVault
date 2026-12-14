from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import (
    clear_auth_cookie,
    create_access_token,
    get_current_user,
    hash_password,
    limiter,
    set_auth_cookie,
    user_to_schema,
    verify_password,
)
from app.config import Settings, get_settings
from app.database import get_db
from app.models import FileRecord, Folder, User
from app.schemas import (
    AuthConfigResponse,
    AuthResponse,
    LoginRequest,
    RegisterRequest,
    UserResponse,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/config", response_model=AuthConfigResponse)
async def auth_config(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthConfigResponse:
    user_count = int(await db.scalar(select(func.count(User.id))) or 0)
    return AuthConfigResponse(
        allow_registration=bool(settings.allow_registration),
        has_users=user_count > 0,
    )


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("5/minute")
async def register(
    request: Request,
    response: Response,
    body: RegisterRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    if not settings.allow_registration:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Registration is currently disabled",
        )

    existing = await db.scalar(select(User.id).where(User.email == body.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    existing_count = int(await db.scalar(select(func.count(User.id))) or 0)
    role = "admin" if existing_count == 0 else "user"

    user = User(
        email=body.email,
        username=body.username,
        password_hash=hash_password(body.password),
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.flush()

    # Claim any legacy unowned folders/files created before multi-user migration.
    if role == "admin":
        await db.execute(
            update(Folder).where(Folder.owner_id.is_(None)).values(owner_id=user.id)
        )
        await db.execute(
            update(FileRecord).where(FileRecord.owner_id.is_(None)).values(owner_id=user.id)
        )

    await db.commit()
    await db.refresh(user)

    token, expires_at = create_access_token(user, settings)
    set_auth_cookie(response, request, token, settings)
    return AuthResponse(
        authenticated=True,
        access_token=token,
        expires_at=expires_at,
        user=user_to_schema(user),
    )


@router.post("/login", response_model=AuthResponse)
@limiter.limit("10/minute")
async def login(
    request: Request,
    response: Response,
    body: LoginRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    user = await db.scalar(select(User).where(User.email == body.email))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated",
        )

    token, expires_at = create_access_token(user, settings)
    set_auth_cookie(response, request, token, settings)
    return AuthResponse(
        authenticated=True,
        access_token=token,
        expires_at=expires_at,
        user=user_to_schema(user),
    )


@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return user_to_schema(current_user)


@router.post("/logout", response_model=AuthResponse)
async def logout(response: Response) -> AuthResponse:
    clear_auth_cookie(response)
    return AuthResponse(authenticated=False)
