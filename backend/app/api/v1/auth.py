"""Sign-up, sign-in, token refresh (rotating, httpOnly cookie), sign-out, profile."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Cookie, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.api.auth_deps import CurrentUser
from app.api.deps import CacheDep, SessionDep, SettingsDep
from app.core.config import Settings
from app.core.ratelimit import client_ip, enforce
from app.core.security import DUMMY_HASH, hash_password, sha256_hex, verify_password
from app.models import Invitation, Membership, User
from app.schemas.auth import LoginIn, MeOut, RegisterIn, TokenOut, UpdateMeIn
from app.services import auth as svc

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE = "ntn_refresh"


def _set_cookie(response: Response, settings: Settings, token: str) -> None:
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.refresh_token_days * 86400,
        httponly=True,
        secure=settings.is_production,
        samesite="strict",
        path=f"{settings.api_prefix}/auth",
    )


def _clear_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(COOKIE, path=f"{settings.api_prefix}/auth")


async def _limit(request: Request, cache: CacheDep, settings: Settings, what: str) -> None:
    await enforce(cache, f"auth:{what}:{client_ip(request)}", settings.auth_rate_per_minute)


@router.post("/register", response_model=TokenOut, status_code=status.HTTP_201_CREATED)
async def register(
    body: RegisterIn,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    cache: CacheDep,
) -> TokenOut:
    """Create an account. Without an invitation this also creates an organisation with you
    as its owner; with one, you join the inviting organisation."""
    await _limit(request, cache, settings, "register")
    email = body.email.lower()
    invitation = None
    if body.invitation_token:
        invitation = await session.scalar(
            select(Invitation).where(Invitation.token_hash == sha256_hex(body.invitation_token))
        )
        if (
            invitation is None
            or invitation.accepted_at is not None
            or invitation.expires_at <= datetime.now(UTC)
            or invitation.email != email
        ):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "invitation is not valid")
    elif not settings.allow_registration:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "registration is by invitation only")

    if await session.scalar(select(User.id).where(User.email == email)):
        # Same message shape as other failures would leak existence anyway via 409;
        # registration is rate-limited, which bounds enumeration.
        raise HTTPException(status.HTTP_409_CONFLICT, "an account with this email exists")

    user = User(email=email, name=body.name, password_hash=hash_password(body.password))
    session.add(user)
    await session.flush()
    if invitation is not None:
        session.add(
            Membership(
                user_id=user.id, organisation_id=invitation.organisation_id, role=invitation.role
            )
        )
        invitation.accepted_at = datetime.now(UTC)
    else:
        await svc.create_organisation(
            session, body.organisation_name or f"{body.name}'s team", user
        )
    await session.commit()
    out, refresh = await svc.issue_tokens(session, settings, user)
    _set_cookie(response, settings, refresh)
    return out


@router.post("/login", response_model=TokenOut)
async def login(
    body: LoginIn,
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    cache: CacheDep,
) -> TokenOut:
    await _limit(request, cache, settings, "login")
    email = body.email.lower()
    await enforce(cache, f"auth:login-email:{sha256_hex(email)}", settings.auth_rate_per_minute)
    user = await session.scalar(select(User).where(User.email == email))
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not ok or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "email or password is wrong")
    out, refresh = await svc.issue_tokens(session, settings, user)
    _set_cookie(response, settings, refresh)
    return out


@router.post("/refresh", response_model=TokenOut)
async def refresh(
    request: Request,
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    cache: CacheDep,
    ntn_refresh: str | None = Cookie(default=None),
) -> TokenOut | Response:
    """Exchange the refresh cookie for a new access token. The cookie is rotated."""
    await enforce(cache, f"auth:refresh:{client_ip(request)}", settings.auth_rate_per_minute * 6)
    if not ntn_refresh:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not signed in")
    try:
        out, new = await svc.rotate_refresh(session, settings, ntn_refresh)
    except svc.AuthError as e:
        failed = JSONResponse({"detail": str(e)}, status_code=status.HTTP_401_UNAUTHORIZED)
        _clear_cookie(failed, settings)
        return failed
    _set_cookie(response, settings, new)
    return out


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    session: SessionDep,
    settings: SettingsDep,
    ntn_refresh: str | None = Cookie(default=None),
) -> Response:
    if ntn_refresh:
        await svc.revoke_token(session, ntn_refresh)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_cookie(response, settings)
    return response


@router.get("/me", response_model=MeOut)
async def get_me(user: CurrentUser, session: SessionDep) -> MeOut:
    return await svc.me(session, user)


@router.patch("/me", response_model=MeOut)
async def update_me(body: UpdateMeIn, user: CurrentUser, session: SessionDep) -> MeOut:
    if body.name is not None:
        user.name = body.name
    if body.new_password is not None:
        if not body.current_password or not verify_password(
            body.current_password, user.password_hash
        ):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "current password is wrong")
        user.password_hash = hash_password(body.new_password)
        # Changing the password signs out every other session.
        await svc.revoke_all_for_user(session, user.id)
    await session.commit()
    return await svc.me(session, user)
