from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_REGISTRATION_ID = 2_147_483_647


class IrisUploadFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    eye_side: Literal["left", "right"]


class ResearchImportFields(IrisUploadFields):
    registration_id: int = Field(ge=1, le=MAX_REGISTRATION_ID)
    dataset_name: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,63}$")
    subject_reference: str = Field(pattern=r"^R-[A-F0-9]{16}$")


class ResearchImportSettings(BaseModel):
    dataset_name: str | None


class IrisEnrollmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    registration_id: int
    eye_side: Literal["left", "right"]
    source: str
    status: str
    quality: dict[str, float] | None
    algorithm_version: str
    template_format_version: int
    failure_code: str | None
    created_at: datetime
