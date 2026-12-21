from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

OfficerRole = Literal["ADMIN", "REVIEWER", "VIEWER"]


class OfficerLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=120, pattern=r"^[a-z0-9][a-z0-9._@+-]*$")
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().casefold() if isinstance(value, str) else value


class OfficerCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=120)
    username: str = Field(min_length=3, max_length=120, pattern=r"^[a-z0-9][a-z0-9._@+-]*$")
    password: str = Field(min_length=12, max_length=128)
    role: OfficerRole

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Officer name must not be blank.")
        return value

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        return value.strip().casefold() if isinstance(value, str) else value

    @field_validator("password")
    @classmethod
    def reject_blank_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Password must not be blank.")
        return value


class OfficerUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: OfficerRole | None = None
    is_active: bool | None = None
    expected_revision: int = Field(ge=0, strict=True)


class OfficerResponse(BaseModel):
    id: str
    full_name: str
    username: str
    role: OfficerRole
    is_active: bool
    created_at: datetime
    updated_at: datetime
    revision: int


class OfficerTokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
    officer: OfficerResponse


class OfficerAuditEventResponse(BaseModel):
    id: int
    actor_officer_id: str | None
    target_officer_id: str
    action: Literal[
        "BOOTSTRAP_ADMIN_CREATED",
        "OFFICER_CREATED",
        "ROLE_CHANGED",
        "ACTIVATED",
        "DEACTIVATED",
    ]
    previous_role: OfficerRole | None
    new_role: OfficerRole | None
    previous_is_active: bool | None
    new_is_active: bool | None
    created_at: datetime
