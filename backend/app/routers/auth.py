from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.auth import (
    clear_auth_cookie,
    create_access_token,
    decode_access_token,
    extract_token_from_request,
    get_client_ip,
    login_rate_limiter,
    set_auth_cookie,
    verify_password,
)
from app.config import Settings, get_settings
from app.schemas import AuthSessionResponse, LoginRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=AuthSessionResponse)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    client_ip = get_client_ip(request)
    login_rate_limiter.check(client_ip)

    if not verify_password(body.password, settings.auth_password):
        login_rate_limiter.record_failure(client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect password or PIN",
        )

    login_rate_limiter.reset(client_ip)
    token, expires_at = create_access_token(settings)
    set_auth_cookie(response, request, token, settings)
    return AuthSessionResponse(
        authenticated=True,
        access_token=token,
        expires_at=expires_at,
    )


@router.post("/logout", response_model=AuthSessionResponse)
async def logout(response: Response) -> AuthSessionResponse:
    clear_auth_cookie(response)
    return AuthSessionResponse(authenticated=False)


@router.get("/session", response_model=AuthSessionResponse)
async def get_session(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> AuthSessionResponse:
    token, _ = extract_token_from_request(request)
    if not token:
        return AuthSessionResponse(authenticated=False)
    try:
        decode_access_token(token, settings)
        return AuthSessionResponse(authenticated=True)
    except HTTPException:
        return AuthSessionResponse(authenticated=False)
