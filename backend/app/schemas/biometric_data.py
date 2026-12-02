from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class BiometricDeletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation: str = Field(min_length=1, max_length=80)


class BiometricDeletionEventResponse(BaseModel):
    id: int
    action: Literal["ENROLLMENT_BIOMETRIC_DATA_DELETED"]
    enrollment_reference: int
    registration_reference: int
    officer_id: str
    officer_name: str
    affected_alert_count: int
    preserved_review_count: int
    created_at: datetime


class BiometricDeletionAlertArchiveResponse(BaseModel):
    alert_reference: int
    candidate_registration_reference: int
    status: str
    review_note: str | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    alert_created_at: datetime


class BiometricDeletionReviewArchiveResponse(BaseModel):
    alert_reference: int
    review_reference: int
    previous_status: str
    new_status: str
    note: str
    reviewer_id: str
    created_at: datetime


class BiometricDeletionEventDetailResponse(BiometricDeletionEventResponse):
    affected_alerts: list[BiometricDeletionAlertArchiveResponse]
    preserved_reviews: list[BiometricDeletionReviewArchiveResponse]
