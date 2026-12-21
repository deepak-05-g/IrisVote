import os
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.workflow_lock import lock_workflow
from app.iris_engine.matching import IncompatibleTemplateError, compare_iris_templates
from app.iris_engine.processing import ALGORITHM_VERSION, TEMPLATE_FORMAT_VERSION
from app.models.iris_enrollment import IrisEnrollment
from app.models.iris_match import DuplicateAlert, IrisMatchResult
from app.models.registration import Registration
from app.services.iris_enrollments import (
    EncryptionNotConfigured,
    decrypt_enrollment_template,
    wipe_plaintext_buffer,
)

MAX_MATCH_CANDIDATES = 100


class MatchingFailure(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.comparison_count = 0


class InvalidMatchingThreshold(ValueError):
    pass


@dataclass(frozen=True)
class MatchingOutcome:
    status: str
    comparison_count: int
    potential_match_count: int


def get_matching_threshold() -> float:
    raw_threshold = os.getenv("IRIS_MATCH_THRESHOLD", "0.30")
    try:
        threshold = float(raw_threshold)
    except ValueError:
        raise InvalidMatchingThreshold("IRIS_MATCH_THRESHOLD must be a number") from None
    if not 0 <= threshold <= 0.5:
        raise InvalidMatchingThreshold("IRIS_MATCH_THRESHOLD must be between 0 and 0.5")
    return threshold


def _decrypt_template(enrollment: IrisEnrollment) -> tuple[bytearray, bytearray]:
    if (
        enrollment.algorithm_version != ALGORITHM_VERSION
        or enrollment.template_format_version != TEMPLATE_FORMAT_VERSION
    ):
        raise MatchingFailure(
            "INCOMPATIBLE_TEMPLATE",
            "Stored iris templates use an unsupported algorithm or format.",
        )
    try:
        return decrypt_enrollment_template(enrollment)
    except EncryptionNotConfigured:
        raise MatchingFailure(
            "ENCRYPTION_NOT_CONFIGURED",
            "Iris template decryption is not configured on this server.",
        ) from None
    except ValueError:
        raise MatchingFailure("INVALID_TEMPLATE", "A stored iris template could not be read.") from None


def run_1n_matching(db: Session, enrollment_id: int) -> MatchingOutcome:
    """Stage one complete result set. The caller commits it with the API outcome."""
    lock_workflow(db)
    enrollment = db.get(IrisEnrollment, enrollment_id, populate_existing=True)
    if enrollment is None:
        raise LookupError("Iris enrollment was not found")
    if enrollment.status != "PROCESSED":
        raise MatchingFailure("ENROLLMENT_NOT_PROCESSED", "Only processed iris enrollments can be matched.")

    try:
        threshold = get_matching_threshold()
        return _match(db, enrollment, threshold)
    except (MatchingFailure, InvalidMatchingThreshold) as error:
        enrollment.matching_status = "MATCHING_FAILED"
        enrollment.matching_failure_code = (
            error.code if isinstance(error, MatchingFailure) else "INVALID_THRESHOLD"
        )
        enrollment.failed_comparison_count = error.comparison_count if isinstance(error, MatchingFailure) else 0
        db.flush()
        return MatchingOutcome("MATCHING_FAILED", enrollment.failed_comparison_count, 0)


def _match(db: Session, enrollment: IrisEnrollment, threshold: float) -> MatchingOutcome:
    query_buffers: tuple[bytearray, bytearray] | None = None
    comparisons = []
    try:
        query_buffers = _decrypt_template(enrollment)
        query_template, query_mask = query_buffers
        candidates = db.scalars(
            select(IrisEnrollment)
            .where(
                IrisEnrollment.status == "PROCESSED",
                IrisEnrollment.registration_id != enrollment.registration_id,
                IrisEnrollment.eye_side == enrollment.eye_side,
                IrisEnrollment.id != enrollment.id,
            )
            .order_by(IrisEnrollment.id)
            .limit(MAX_MATCH_CANDIDATES + 1)
        ).all()
        if len(candidates) > MAX_MATCH_CANDIDATES:
            raise MatchingFailure(
                "GALLERY_LIMIT",
                "The local research gallery exceeds the matching limit.",
            )

        existing_results = {
            row.candidate_enrollment_id: row
            for row in db.scalars(select(IrisMatchResult).where(
                IrisMatchResult.query_enrollment_id == enrollment.id
            ))
        }
        per_registration: dict[int, tuple[IrisEnrollment, float, int, int]] = {}
        for candidate in candidates:
            if (
                candidate.template_width != enrollment.template_width
                or candidate.template_height != enrollment.template_height
            ):
                raise MatchingFailure(
                    "INCOMPATIBLE_TEMPLATE", "Stored iris templates use incompatible dimensions."
                )
            candidate_template, candidate_mask = _decrypt_template(candidate)
            try:
                try:
                    comparison = compare_iris_templates(
                        query_template,
                        query_mask,
                        candidate_template,
                        candidate_mask,
                        enrollment.template_width or 0,
                        enrollment.template_height or 0,
                    )
                except IncompatibleTemplateError:
                    raise MatchingFailure(
                        "INCOMPATIBLE_TEMPLATE", "A stored iris template could not be compared."
                    ) from None
            finally:
                wipe_plaintext_buffer(candidate_template)
                wipe_plaintext_buffer(candidate_mask)

            comparisons.append((candidate.id, comparison))

            best = per_registration.get(candidate.registration_id)
            candidate_score = (
                candidate,
                comparison.distance,
                comparison.valid_bits,
                comparison.angular_shift,
            )
            if best is None or comparison.distance < best[1]:
                per_registration[candidate.registration_id] = candidate_score


        for candidate_id, comparison in comparisons:
            result = existing_results.get(candidate_id)
            if result is None:
                result = IrisMatchResult(query_enrollment_id=enrollment.id, candidate_enrollment_id=candidate_id)
                db.add(result)
            result.normalized_hamming_distance = comparison.distance
            result.threshold = threshold
            result.valid_bits = comparison.valid_bits
            result.angular_shift = comparison.angular_shift
            result.potential_match = comparison.distance <= threshold
            result.algorithm_version = ALGORITHM_VERSION
            result.template_format_version = TEMPLATE_FORMAT_VERSION

        qualifying = {key: row for key, row in per_registration.items() if row[1] <= threshold}
        active_alerts = db.scalars(select(DuplicateAlert).where(
            DuplicateAlert.enrollment_id == enrollment.id,
            DuplicateAlert.superseded_at.is_(None),
        )).all()
        for alert in active_alerts:
            best = qualifying.get(alert.candidate_registration_id)
            if best is not None and (
                alert.candidate_enrollment_id, alert.score, alert.threshold,
                alert.valid_bits, alert.angular_shift, alert.algorithm_version,
                alert.template_format_version,
            ) == (
                best[0].id, best[1], threshold, best[2], best[3],
                ALGORITHM_VERSION, TEMPLATE_FORMAT_VERSION,
            ):
                del qualifying[alert.candidate_registration_id]
            else:
                alert.superseded_at = datetime.now(timezone.utc)
                alert.revision += 1
        # Release the old active-pair index entries before publishing replacements.
        db.flush()
        for registration_id, (candidate, distance, bits, shift) in qualifying.items():
            db.add(DuplicateAlert(
                enrollment_id=enrollment.id,
                candidate_registration_id=registration_id,
                candidate_enrollment_id=candidate.id,
                score=distance,
                threshold=threshold,
                valid_bits=bits,
                angular_shift=shift,
                eye_side=enrollment.eye_side,
                status="PENDING_REVIEW",
                algorithm_version=ALGORITHM_VERSION,
                template_format_version=TEMPLATE_FORMAT_VERSION,
            ))

        for candidate_id in existing_results.keys() - {candidate.id for candidate in candidates}:
            db.delete(existing_results[candidate_id])
        potential_count = sum(row[1] <= threshold for row in per_registration.values())
        enrollment.matching_status = "MATCHED_REVIEW_REQUIRED" if potential_count else "NO_POTENTIAL_MATCH"
        enrollment.matching_failure_code = None
        enrollment.failed_comparison_count = None
        db.flush()
        return MatchingOutcome(enrollment.matching_status, len(candidates), potential_count)
    except MatchingFailure as error:
        error.comparison_count = len(comparisons)
        raise
    finally:
        if query_buffers is not None:
            wipe_plaintext_buffer(query_buffers[0])
            wipe_plaintext_buffer(query_buffers[1])


def ranked_candidate_results(db: Session, enrollment_id: int) -> list[dict]:
    query = db.get(IrisEnrollment, enrollment_id)
    if query is None:
        raise LookupError("Iris enrollment was not found")
    if query.matching_status not in {"MATCHED_REVIEW_REQUIRED", "NO_POTENTIAL_MATCH"}:
        return []
    rows = db.scalars(
        select(IrisMatchResult)
        .where(IrisMatchResult.query_enrollment_id == enrollment_id)
        .order_by(IrisMatchResult.normalized_hamming_distance, IrisMatchResult.id)
    ).all()
    ranked: dict[int, tuple[IrisMatchResult, IrisEnrollment, Registration]] = {}
    for row in rows:
        candidate = db.get(IrisEnrollment, row.candidate_enrollment_id)
        if candidate is None:
            continue
        registration = db.get(Registration, candidate.registration_id)
        if registration is None:
            continue
        current = ranked.get(registration.id)
        if current is None or row.normalized_hamming_distance < current[0].normalized_hamming_distance:
            ranked[registration.id] = (row, candidate, registration)

    result = []
    for row, candidate, registration in ranked.values():
        result.append(
            {
                "candidate_registration_id": registration.id,
                "candidate_enrollment_id": candidate.id,
                "candidate_voter_id": registration.synthetic_voter_id,
                "candidate_name": registration.full_name,
                "registration_status": registration.status,
                "score": row.normalized_hamming_distance,
                "threshold": row.threshold,
                "valid_bits": row.valid_bits,
                "angular_shift": row.angular_shift,
                "eye_side": candidate.eye_side,
                "potential_match": row.potential_match,
                "algorithm_version": row.algorithm_version,
                "template_format_version": row.template_format_version,
            }
        )
    return sorted(result, key=lambda item: (item["score"], item["candidate_registration_id"]))
