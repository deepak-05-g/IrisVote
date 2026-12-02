import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.routes.iris_enrollments import router as iris_enrollments_router
from app.routes.duplicate_detection import router as duplicate_detection_router
from app.routes.authentication import router as authentication_router
from app.routes.biometric_data import router as biometric_data_router
from app.routes.officers import router as officers_router
from app.routes.registrations import router as registrations_router

app = FastAPI(title="IrisVote API", version="0.1.0")
logger = logging.getLogger(__name__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["DELETE", "GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "IrisVote API"}


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    _request: Request,
    error: RequestValidationError,
) -> JSONResponse:
    errors = [
        {
            "loc": list(issue.get("loc", ())),
            "msg": issue.get("msg", "Invalid request value."),
            "type": issue.get("type", "value_error"),
        }
        for issue in error.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.exception_handler(SQLAlchemyError)
async def database_error_handler(
    _request: Request,
    _error: SQLAlchemyError,
) -> JSONResponse:
    logger.error("A database request failed; internal database details were withheld.")
    return JSONResponse(
        status_code=503,
        content={"detail": "A database operation could not be completed. Please retry."},
    )


app.include_router(registrations_router)
app.include_router(iris_enrollments_router)
app.include_router(duplicate_detection_router)
app.include_router(authentication_router)
app.include_router(biometric_data_router)
app.include_router(officers_router)
