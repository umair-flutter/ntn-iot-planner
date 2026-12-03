"""Authentication and organisation-scoping dependencies."""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.deps import SessionDep, SettingsDep
from app.core.security import TokenError, decode_access_token
from app.models import Membership, Organisation, Role, User

bearer = HTTPBearer(auto_error=False, description="Access token from /auth/login")


async def current_user(
    session: SessionDep,
    settings: SettingsDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if creds is None:
        raise unauthorized
    try:
        claims = decode_access_token(settings, creds.credentials)
    except TokenError as e:
        raise unauthorized from e
    user = await session.get(User, claims.user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


CurrentUser = Annotated[User, Depends(current_user)]


@dataclass(frozen=True)
class OrgAccess:
    user: User
    organisation: Organisation
    role: Role

    @property
    def org_id(self) -> uuid.UUID:
        return self.organisation.id


def require_role(minimum: Role) -> Callable[..., Awaitable[OrgAccess]]:
    async def dep(org_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> OrgAccess:
        m = await session.scalar(
            Membership.__table__.select()
            .with_only_columns(Membership.role)
            .where(Membership.user_id == user.id, Membership.organisation_id == org_id)
        )
        # Not a member: 404, so organisation ids cannot be probed.
        if m is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "organisation not found")
        role = Role(m)
        if role.rank < minimum.rank:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"this needs the {minimum.value} role or higher"
            )
        org = await session.get(Organisation, org_id)
        assert org is not None
        return OrgAccess(user=user, organisation=org, role=role)

    return dep


OrgViewer = Annotated[OrgAccess, Depends(require_role(Role.VIEWER))]
OrgEngineer = Annotated[OrgAccess, Depends(require_role(Role.ENGINEER))]
OrgOwner = Annotated[OrgAccess, Depends(require_role(Role.OWNER))]


SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Reads that still need a user: they call an external service on the caller's behalf.
PROTECTED_READS = ("/celestrak/search",)


async def reference_writer(
    request: Request,
    session: SessionDep,
    settings: SettingsDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    """Router dependency for shared reference data: reads are public (the planner needs
    them without an account); writes need a signed-in user, limited to ADMIN_EMAILS when
    that is set."""
    if request.method in SAFE_METHODS and not request.url.path.endswith(PROTECTED_READS):
        return
    user = await current_user(session, settings, creds)
    admins = settings.admin_email_set
    if admins and user.email.lower() not in admins:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "only administrators may change shared reference data"
        )
