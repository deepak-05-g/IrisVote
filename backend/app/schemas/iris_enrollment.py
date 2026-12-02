from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class IrisEnrollmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    registration_id: int
    eye_side: Literal["left", "right"]
    source: str
    dataset_name: str | None
    status: str
    quality: dict[str, float] | None
    algorithm_version: str
    failure_code: str | None
    created_at: datetime
