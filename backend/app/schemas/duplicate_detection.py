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


class MatchingStatusResponse(BaseModel):
    enrollment_id: int
    matching_status: str
    matching_failure_code: str | None
    comparison_count: int
    potential_match_count: int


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


class MatchRunResponse(MatchingStatusResponse):
    ranked_candidates: list[RankedCandidateResponse]


class RankedCandidatesResponse(BaseModel):
    results: list[RankedCandidateResponse]


class PublicRegistrationRecord(BaseModel):
    id: int
    synthetic_voter_id: str
    full_name: str
    status: str


class DuplicateAlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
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
    review_note: str | None
    reviewed_by: str | None
    reviewed_at: datetime | None
    created_at: datetime


class DuplicateAlertReviewEvent(BaseModel):
    id: int
    previous_status: str
    new_status: ReviewStatus
    note: str
    reviewer_id: str
    created_at: datetime


class DuplicateAlertDetail(DuplicateAlertResponse):
    review_history: list[DuplicateAlertReviewEvent]


class DuplicateAlertReviewRequest(BaseModel):
    status: ReviewStatus
    note: str = Field(min_length=1, max_length=2000)

    @field_validator("note")
    @classmethod
    def strip_note(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Review note must not be blank")
        return normalized
