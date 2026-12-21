from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

VoterId = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^IV-[A-Z0-9]{6}$")]


class RegistrationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    synthetic_voter_id: VoterId


class RegistrationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    synthetic_voter_id: str
    status: str
    created_at: datetime


class RegistrationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    synthetic_voter_id: str
