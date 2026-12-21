from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

import cv2
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import inspect, text
from app.database.base import Base
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_cors_origins, validate_runtime_configuration
from app.database.session import get_db
from app.middleware import MAX_REQUEST_BODY_BYTES, RequestBodyLimitMiddleware
from app.routes.iris_enrollments import router as iris_enrollments_router
from app.routes.duplicate_detection import router as duplicate_detection_router
from app.routes.authentication import router as authentication_router
from app.routes.biometric_data import router as biometric_data_router
from app.routes.officers import router as officers_router
from app.routes.synthetic import router as synthetic_router
from app.routes.workspace import router as workspace_router
from app.routes.registrations import router as registrations_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    validate_runtime_configuration()
    # Access records and parser diagnostics can contain raw request metadata.
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("python_multipart.multipart").disabled = True
    cv2.setNumThreads(1)
    yield


app = FastAPI(
    title="IrisVote API",
    version="0.1.0",
    debug=False,
    lifespan=lifespan,
)
app.add_middleware(
    RequestBodyLimitMiddleware,
    max_body_bytes=MAX_REQUEST_BODY_BYTES,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_methods=["DELETE", "GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.middleware("http")
async def add_security_headers(_request: Request, call_next):
    try:
        response = await call_next(_request)
    except Exception:
        logger.error(
            "An unexpected API error occurred; internal details were withheld."
        )
        response = JSONResponse(
            status_code=500,
            content={"detail": "An unexpected server error occurred. Please retry."},
        )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(), microphone=(), geolocation=()",
    )
    response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.get("/health")
@app.get("/health/live")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "IrisVote API"}


def _probe_database(db: Session) -> None:
    if db.get_bind().dialect.name == "sqlite":
        # Isolated SQLite fixtures are created directly from ORM metadata.
        if not set(Base.metadata.tables).issubset(inspect(db.connection()).get_table_names()):
            raise SQLAlchemyError("Incomplete fixture schema")
    elif db.execute(text("SELECT version_num FROM alembic_version")).scalars().all() != ["20261206_0007"]:
        raise SQLAlchemyError("Migration required")


@app.get("/health/ready", response_model=None)
def readiness_check(
    db: Session = Depends(get_db),
) -> dict[str, object] | JSONResponse:
    try:
        _probe_database(db)
    except SQLAlchemyError:
        db.rollback()
        logger.warning("Readiness probe failed; database details were withheld.")
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "dependency": "database",
            },
        )
    return {
        "status": "ready",
        "dependencies": {"database": "ok"},
    }


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    _request: Request,
    _error: RequestValidationError,
) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"detail": [{
            "loc": ["request"],
            "msg": "One or more request fields are invalid.",
            "type": "value_error",
        }]},
    )


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(
    _request: Request,
    _error: SQLAlchemyError,
) -> JSONResponse:
    logger.error(
        "A database request failed; internal database details were withheld."
    )
    return JSONResponse(
        status_code=503,
        content={"detail": "A database operation could not be completed. Please retry."},
    )


app.include_router(synthetic_router)
app.include_router(workspace_router)
app.include_router(registrations_router)
app.include_router(iris_enrollments_router)
app.include_router(duplicate_detection_router)
app.include_router(authentication_router)
app.include_router(biometric_data_router)
app.include_router(officers_router)
