from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import IntakeOfficer, lock_officer_write
from app.database.session import get_db
from app.models.registration import Registration
from app.schemas.registration import RegistrationCreate, RegistrationResponse, RegistrationSummary

router = APIRouter(prefix="/api/v1/registrations", tags=["registrations"])


def _is_synthetic_voter_id_conflict(error: IntegrityError) -> bool:
    constraint_name = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
    if constraint_name == "registrations_synthetic_voter_id_key":
        return True
    return "UNIQUE constraint failed: registrations.synthetic_voter_id" in str(error.orig)


@router.get("", response_model=list[RegistrationSummary])
def list_registrations(
    _officer: IntakeOfficer,
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=200),
    before_id: int | None = Query(default=None, ge=1, le=2147483647),
    search: str = Query(default="", max_length=9, pattern=r"^[a-zA-Z0-9-]*$"),
) -> list[Registration]:
    query = db.query(Registration)
    if search:
        query = query.filter(Registration.synthetic_voter_id.contains(search.upper()))
    if before_id is not None:
        query = query.filter(Registration.id < before_id)
    return query.order_by(Registration.id.desc()).limit(limit).all()


@router.post("", response_model=RegistrationResponse, status_code=status.HTTP_201_CREATED)
def create_registration(
    payload: RegistrationCreate, _officer: IntakeOfficer, db: Session = Depends(get_db)
) -> Registration:
    try:
        lock_officer_write(db, _officer)
        existing = db.query(Registration).filter_by(synthetic_voter_id=payload.synthetic_voter_id).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Synthetic voter ID is already registered",
            )

        registration = Registration(
            synthetic_voter_id=payload.synthetic_voter_id,
            full_name=f"Synthetic {payload.synthetic_voter_id}",
            date_of_birth=date(1990, 1, 1),
            address="Fictional demonstration address",
            status="PENDING_REVIEW",
        )
        db.add(registration)
        db.flush()
        db.refresh(registration)
        db.expunge(registration)
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if _is_synthetic_voter_id_conflict(error):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Synthetic voter ID is already registered",
            ) from None
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registration could not be saved",
        ) from None
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Registration could not be saved",
        ) from None
    return registration
