from collections import defaultdict, deque
from collections.abc import Callable
from threading import Lock
from time import monotonic
import os
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.database.workflow_lock import lock_workflow
from app.models.officer import Officer
from app.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)


class LoginRateLimiter:
    MAX_TRACKED_CLIENTS = 10000

    def __init__(self) -> None:
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    @staticmethod
    def limits() -> tuple[int, int]:
        try:
            maximum = int(os.getenv("OFFICER_LOGIN_MAX_ATTEMPTS", "5"))
            window = int(os.getenv("OFFICER_LOGIN_WINDOW_SECONDS", "300"))
        except ValueError as error:
            raise RuntimeError("Officer login rate-limit settings must be integers.") from error
        if maximum < 1 or window < 1:
            raise RuntimeError("Officer login rate-limit settings must be positive.")
        return maximum, window

    def is_limited(self, key: str) -> bool:
        maximum, window = self.limits()
        now = monotonic()
        with self._lock:
            if key not in self._failures and len(self._failures) >= self.MAX_TRACKED_CLIENTS:
                self._purge_expired(now, window)
                if len(self._failures) >= self.MAX_TRACKED_CLIENTS:
                    return True
            failures = self._failures[key]
            while failures and now - failures[0] >= window:
                failures.popleft()
            if not failures:
                self._failures.pop(key, None)
                return False
            return len(failures) >= maximum

    def record_failure(self, key: str) -> None:
        _, window = self.limits()
        now = monotonic()
        with self._lock:
            if len(self._failures) >= self.MAX_TRACKED_CLIENTS:
                self._purge_expired(now, window)
            failures = self._failures[key]
            while failures and now - failures[0] >= window:
                failures.popleft()
            failures.append(now)

    def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()

    def _purge_expired(self, now: float, window: int) -> None:
        expired = [
            key
            for key, failures in self._failures.items()
            if not failures or now - failures[-1] >= window
        ]
        for key in expired:
            self._failures.pop(key, None)


login_rate_limiter = LoginRateLimiter()


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Officer authentication is required or the session has expired.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_officer(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(bearer_scheme)
    ],
    db: Session = Depends(get_db),
) -> Officer:
    if credentials is None:
        raise unauthorized()
    try:
        claims = decode_access_token(credentials.credentials)
    except RuntimeError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Officer authentication is not configured.",
        ) from None
    except jwt.InvalidTokenError:
        raise unauthorized() from None

    officer_id = claims.get("sub")
    token_version = claims.get("ver")
    if (
        claims.get("token_type") != "access"
        or not isinstance(officer_id, str)
        or not isinstance(token_version, int)
        or isinstance(token_version, bool)
    ):
        raise unauthorized()

    officer = db.get(Officer, officer_id)
    if (
        officer is None
        or not officer.is_active
        or officer.token_version != token_version
    ):
        raise unauthorized()
    return officer


CurrentOfficer = Annotated[Officer, Depends(get_current_officer)]


def lock_officer_write(db: Session, officer: Officer) -> None:
    version = officer.token_version
    lock_workflow(db)
    db.refresh(officer)
    if not officer.is_active or officer.token_version != version:
        raise unauthorized()


def require_roles(*roles: str) -> Callable[..., Officer]:
    def role_guard(
        officer: Annotated[Officer, Depends(get_current_officer)],
    ) -> Officer:
        if officer.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your officer role does not permit this action.",
            )
        return officer

    return role_guard


DashboardOfficer = Annotated[
    Officer, Depends(require_roles("ADMIN", "REVIEWER", "VIEWER"))
]
ReviewOfficer = Annotated[Officer, Depends(require_roles("ADMIN", "REVIEWER"))]
IntakeOfficer = ReviewOfficer
AdminOfficer = Annotated[Officer, Depends(require_roles("ADMIN"))]
