"""Token issuing and rotation, user and organisation helpers."""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.core.security import create_access_token, new_token, sha256_hex
from app.models import Membership, Organisation, RefreshToken, Role, User
from app.schemas.auth import MembershipOut, MeOut, TokenOut


class AuthError(Exception):
    pass


async def me(session: AsyncSession, user: User) -> MeOut:
    rows = (
        await session.execute(
            select(Membership)
            .options(selectinload(Membership.organisation))
            .where(Membership.user_id == user.id)
            .order_by(Membership.created_at)
        )
    ).scalars()
    return MeOut(
        id=user.id,
        email=user.email,
        name=user.name,
        memberships=[
            MembershipOut(
                organisation_id=m.organisation_id,
                organisation_name=m.organisation.name,
                organisation_slug=m.organisation.slug,
                role=m.role,
            )
            for m in rows
        ],
    )


async def issue_tokens(
    session: AsyncSession,
    settings: Settings,
    user: User,
    family_id: uuid.UUID | None = None,
) -> tuple[TokenOut, str]:
    """New access token plus a new refresh token (returned separately for the cookie)."""
    refresh = new_token()
    session.add(
        RefreshToken(
            user_id=user.id,
            family_id=family_id or uuid.uuid4(),
            token_hash=sha256_hex(refresh),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_days),
        )
    )
    await session.commit()
    access, exp = create_access_token(settings, user.id)
    return TokenOut(access_token=access, expires_at=exp, user=await me(session, user)), refresh


async def rotate_refresh(
    session: AsyncSession, settings: Settings, token: str
) -> tuple[TokenOut, str]:
    row = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(token))
    )
    now = datetime.now(UTC)
    if row is None or row.expires_at <= now:
        raise AuthError("invalid refresh token")
    if row.revoked_at is not None:
        # Reuse of a rotated token: someone else may hold this family. Revoke all of it.
        await revoke_family(session, row.family_id)
        raise AuthError("refresh token reused; please sign in again")
    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        raise AuthError("invalid refresh token")
    row.revoked_at = now
    return await issue_tokens(session, settings, user, family_id=row.family_id)


async def revoke_family(session: AsyncSession, family_id: uuid.UUID) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    await session.commit()


async def revoke_token(session: AsyncSession, token: str) -> None:
    row = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(token))
    )
    if row is not None:
        await revoke_family(session, row.family_id)


async def revoke_all_for_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def _slug_base(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (s or "org")[:48]


async def create_organisation(session: AsyncSession, name: str, owner: User) -> Organisation:
    base = _slug_base(name)
    slug = base
    while await session.scalar(select(Organisation.id).where(Organisation.slug == slug)):
        slug = f"{base}-{secrets.token_hex(3)}"
    org = Organisation(name=name, slug=slug)
    session.add(org)
    await session.flush()
    session.add(Membership(user_id=owner.id, organisation_id=org.id, role=Role.OWNER))
    return org
