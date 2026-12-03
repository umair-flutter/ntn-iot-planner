"""Auth, organisation, membership and invitation schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.security import MAX_PASSWORD_BYTES
from app.models import Role


def _password(v: str) -> str:
    if len(v) < 10:
        raise ValueError("use at least 10 characters")
    if len(v.encode()) > MAX_PASSWORD_BYTES:
        raise ValueError("use at most 72 bytes")
    return v


class RegisterIn(BaseModel):
    email: EmailStr
    name: str = Field(min_length=1, max_length=120)
    password: str
    organisation_name: str | None = Field(None, min_length=1, max_length=200)
    invitation_token: str | None = Field(None, max_length=200)

    _pw = field_validator("password")(_password)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


class MembershipOut(BaseModel):
    organisation_id: uuid.UUID
    organisation_name: str
    organisation_slug: str
    role: Role


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    name: str


class MeOut(UserOut):
    memberships: list[MembershipOut]


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth2 token type, not a secret
    expires_at: datetime
    user: MeOut


class UpdateMeIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    current_password: str | None = Field(None, max_length=200)
    new_password: str | None = None

    @field_validator("new_password")
    @classmethod
    def _pw(cls, v: str | None) -> str | None:
        return None if v is None else _password(v)


class OrgIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class OrgOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    role: Role
    created_at: datetime


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    name: str
    role: Role
    joined_at: datetime


class RoleIn(BaseModel):
    role: Role


class InvitationIn(BaseModel):
    email: EmailStr
    role: Role = Role.VIEWER


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: Role
    expires_at: datetime
    accepted_at: datetime | None
    created_at: datetime


class InvitationCreatedOut(InvitationOut):
    # The link is shown to the owner too, so an invitation works without email set up.
    accept_url: str
    email_sent: bool


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class InvitationPreviewOut(BaseModel):
    organisation_name: str
    email: str
    role: Role
    expired: bool
    accepted: bool
