"""Organisations, members (roles) and invitations."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.auth_deps import CurrentUser, OrgOwner, OrgViewer
from app.api.deps import CacheDep, SessionDep, SettingsDep
from app.core.ratelimit import client_ip, enforce
from app.core.security import new_token, sha256_hex
from app.models import Invitation, Membership, Organisation, Role, User
from app.schemas.auth import (
    InvitationCreatedOut,
    InvitationIn,
    InvitationOut,
    InvitationPreviewOut,
    MemberOut,
    OrgIn,
    OrgOut,
    RoleIn,
    TokenIn,
)
from app.services import auth as svc
from app.services.email import send_email

router = APIRouter(prefix="/orgs", tags=["organisations"])
invitations = APIRouter(prefix="/invitations", tags=["organisations"])


def _org_out(org: Organisation, role: Role) -> OrgOut:
    return OrgOut(id=org.id, name=org.name, slug=org.slug, role=role, created_at=org.created_at)


@router.get("", response_model=list[OrgOut])
async def my_orgs(user: CurrentUser, session: SessionDep) -> list[OrgOut]:
    rows = (
        await session.execute(
            select(Membership)
            .options(selectinload(Membership.organisation))
            .where(Membership.user_id == user.id)
            .order_by(Membership.created_at)
        )
    ).scalars()
    return [_org_out(m.organisation, m.role) for m in rows]


@router.post("", response_model=OrgOut, status_code=status.HTTP_201_CREATED)
async def create_org(body: OrgIn, user: CurrentUser, session: SessionDep) -> OrgOut:
    org = await svc.create_organisation(session, body.name, user)
    await session.commit()
    await session.refresh(org)
    return _org_out(org, Role.OWNER)


@router.get("/{org_id}", response_model=OrgOut)
async def get_org(access: OrgViewer) -> OrgOut:
    return _org_out(access.organisation, access.role)


@router.patch("/{org_id}", response_model=OrgOut)
async def rename_org(body: OrgIn, access: OrgOwner, session: SessionDep) -> OrgOut:
    access.organisation.name = body.name
    await session.commit()
    await session.refresh(access.organisation)
    return _org_out(access.organisation, access.role)


@router.delete("/{org_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_org(access: OrgOwner, session: SessionDep) -> Response:
    """Deletes the organisation and everything in it (devices, readings, alerts)."""
    await session.delete(access.organisation)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- members ----------


@router.get("/{org_id}/members", response_model=list[MemberOut])
async def members(access: OrgViewer, session: SessionDep) -> list[MemberOut]:
    rows = (
        await session.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.organisation_id == access.org_id)
            .order_by(User.name)
        )
    ).all()
    return [
        MemberOut(user_id=u.id, email=u.email, name=u.name, role=m.role, joined_at=m.created_at)
        for m, u in rows
    ]


async def _membership(session: SessionDep, org_id: uuid.UUID, user_id: uuid.UUID) -> Membership:
    m = await session.scalar(
        select(Membership).where(
            Membership.organisation_id == org_id, Membership.user_id == user_id
        )
    )
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "member not found")
    return m


async def _owner_count(session: SessionDep, org_id: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(Membership)
            .where(Membership.organisation_id == org_id, Membership.role == Role.OWNER)
        )
        or 0
    )


@router.patch("/{org_id}/members/{user_id}", response_model=MemberOut)
async def change_role(
    user_id: uuid.UUID, body: RoleIn, access: OrgOwner, session: SessionDep
) -> MemberOut:
    m = await _membership(session, access.org_id, user_id)
    demoting_owner = m.role == Role.OWNER and body.role != Role.OWNER
    if demoting_owner and await _owner_count(session, access.org_id) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "an organisation needs an owner")
    m.role = body.role
    await session.commit()
    u = await session.get(User, user_id)
    assert u is not None
    return MemberOut(user_id=u.id, email=u.email, name=u.name, role=m.role, joined_at=m.created_at)


@router.delete("/{org_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(user_id: uuid.UUID, access: OrgViewer, session: SessionDep) -> Response:
    """Owners can remove anyone; everyone can remove themselves (leave)."""
    if user_id != access.user.id and access.role != Role.OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "only owners can remove members")
    m = await _membership(session, access.org_id, user_id)
    if m.role == Role.OWNER and await _owner_count(session, access.org_id) <= 1:
        raise HTTPException(status.HTTP_409_CONFLICT, "an organisation needs an owner")
    await session.delete(m)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- invitations ----------


def _inv_out(i: Invitation) -> InvitationOut:
    return InvitationOut(
        id=i.id,
        email=i.email,
        role=i.role,
        expires_at=i.expires_at,
        accepted_at=i.accepted_at,
        created_at=i.created_at,
    )


@router.get("/{org_id}/invitations", response_model=list[InvitationOut])
async def list_invitations(access: OrgOwner, session: SessionDep) -> list[InvitationOut]:
    rows = (
        await session.execute(
            select(Invitation)
            .where(Invitation.organisation_id == access.org_id)
            .order_by(Invitation.created_at.desc())
        )
    ).scalars()
    return [_inv_out(i) for i in rows]


@router.post(
    "/{org_id}/invitations",
    response_model=InvitationCreatedOut,
    status_code=status.HTTP_201_CREATED,
)
async def invite(
    body: InvitationIn,
    access: OrgOwner,
    session: SessionDep,
    settings: SettingsDep,
    cache: CacheDep,
) -> InvitationCreatedOut:
    await enforce(cache, f"invite:{access.user.id}", 30)
    email = body.email.lower()
    already = await session.scalar(
        select(Membership.id)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organisation_id == access.org_id, User.email == email)
    )
    if already:
        raise HTTPException(status.HTTP_409_CONFLICT, "already a member")
    token = new_token()
    inv = Invitation(
        organisation_id=access.org_id,
        email=email,
        role=body.role,
        token_hash=sha256_hex(token),
        expires_at=datetime.now(UTC) + timedelta(days=settings.invitation_days),
        invited_by_id=access.user.id,
    )
    session.add(inv)
    await session.commit()
    await session.refresh(inv)
    url = f"{settings.public_base_url.rstrip('/')}/invite#token={token}"
    sent = await send_email(
        settings,
        [email],
        f"You are invited to {access.organisation.name} on NTN IoT Planner",
        f"{access.user.name} invited you to join {access.organisation.name} as "
        f"{body.role.value}.\n\nAccept the invitation (valid {settings.invitation_days} "
        f"days):\n{url}\n\nIf you did not expect this, ignore this email.\n",
    )
    return InvitationCreatedOut(**_inv_out(inv).model_dump(), accept_url=url, email_sent=sent)


@router.delete("/{org_id}/invitations/{inv_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(inv_id: uuid.UUID, access: OrgOwner, session: SessionDep) -> Response:
    inv = await session.get(Invitation, inv_id)
    if inv is None or inv.organisation_id != access.org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "invitation not found")
    await session.delete(inv)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


async def _by_token(session: SessionDep, token: str) -> Invitation:
    inv = await session.scalar(
        select(Invitation)
        .options(selectinload(Invitation.organisation))
        .where(Invitation.token_hash == sha256_hex(token))
    )
    if inv is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "invitation not found")
    return inv


@invitations.post("/preview", response_model=InvitationPreviewOut)
async def preview(
    body: TokenIn, request: Request, session: SessionDep, cache: CacheDep, settings: SettingsDep
) -> InvitationPreviewOut:
    await enforce(cache, f"inv-preview:{client_ip(request)}", settings.auth_rate_per_minute)
    inv = await _by_token(session, body.token)
    return InvitationPreviewOut(
        organisation_name=inv.organisation.name,
        email=inv.email,
        role=inv.role,
        expired=inv.expires_at <= datetime.now(UTC),
        accepted=inv.accepted_at is not None,
    )


@invitations.post("/accept", response_model=OrgOut)
async def accept(body: TokenIn, user: CurrentUser, session: SessionDep) -> OrgOut:
    inv = await _by_token(session, body.token)
    if inv.accepted_at is not None or inv.expires_at <= datetime.now(UTC):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invitation is no longer valid")
    if inv.email != user.email:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "this invitation is for a different email address"
        )
    existing = await session.scalar(
        select(Membership).where(
            Membership.organisation_id == inv.organisation_id, Membership.user_id == user.id
        )
    )
    if existing is None:
        session.add(Membership(user_id=user.id, organisation_id=inv.organisation_id, role=inv.role))
    inv.accepted_at = datetime.now(UTC)
    await session.commit()
    return _org_out(inv.organisation, existing.role if existing else inv.role)
