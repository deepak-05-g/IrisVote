from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ReviewStatus = Literal[
    "PENDING_REVIEW",
    "UNDER_REVIEW",
    "CONFIRMED_POTENTIAL_DUPLICATE",
    "DISMISSED",
    "ESCALATED",
]

AlertSort = Literal["newest", "lowest_distance"]


class OfficerDashboardSummary(BaseModel):
    total_registrations: int
    total_iris_enrollments: int
    total_duplicate_alerts: int
    pending_review_alerts: int
    under_review_alerts: int
    dismissed_alerts: int
    escalated_alerts: int
    confirmed_potential_duplicate_alerts: int


class MatchingStatusResponse(BaseModel):
    enrollment_id: int
    matching_status: str
    matching_failure_code: str | None
    comparison_count: int
    potential_match_count: int
    algorithm_version: str
    template_format_version: int


class RankedCandidateResponse(BaseModel):
    candidate_registration_id: int
    candidate_enrollment_id: int
    candidate_voter_id: str
    candidate_name: str
    registration_status: str
    score: float
    threshold: float
    valid_bits: int
    angular_shift: int
    eye_side: Literal["left", "right"]
    potential_match: bool
    algorithm_version: str
    template_format_version: int


class MatchRunResponse(MatchingStatusResponse):
    ranked_candidates: list[RankedCandidateResponse]


class RankedCandidatesResponse(BaseModel):
    results: list[RankedCandidateResponse]


class PublicRegistrationRecord(BaseModel):
    id: int
    synthetic_voter_id: str
    full_name: str
    status: str
    created_at: datetime


class IrisEnrollmentRecord(BaseModel):
    id: int
    eye_side: Literal["left", "right"]
    processing_status: str
    matching_status: str
    algorithm_version: str
    template_format_version: int
    created_at: datetime


class DuplicateAlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    revision: int
    superseded_at: datetime | None
    enrollment_id: int
    candidate_registration_id: int
    candidate_enrollment_id: int
    query_registration: PublicRegistrationRecord
    candidate_registration: PublicRegistrationRecord
    score: float
    threshold: float
    valid_bits: int
    angular_shift: int
    eye_side: Literal["left", "right"]
    status: ReviewStatus
    algorithm_version: str
    template_format_version: int
    review_note: str | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    created_at: datetime


class DuplicateAlertReviewEvent(BaseModel):
    id: int
    previous_status: str
    new_status: ReviewStatus
    decision: ReviewStatus
    note: str
    reviewer_id: str
    reviewer_name: str | None = None
    created_at: datetime


class DuplicateAlertDetail(DuplicateAlertResponse):
    query_enrollment: IrisEnrollmentRecord
    candidate_enrollment: IrisEnrollmentRecord
    review_history: list[DuplicateAlertReviewEvent]


class DuplicateAlertReviewRequest(BaseModel):
    expected_revision: int = Field(ge=1, strict=True)
    status: ReviewStatus
    expected_status: ReviewStatus | None = None
    note: str = Field(min_length=10, max_length=2000)

    @field_validator("note")
    @classmethod
    def strip_note(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 10:
            raise ValueError("Review note must contain at least 10 non-whitespace characters")
        return normalized
