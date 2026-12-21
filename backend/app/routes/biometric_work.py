from collections.abc import Iterator
from contextlib import contextmanager
from threading import BoundedSemaphore

from fastapi import HTTPException

MAX_CONCURRENT_BIOMETRIC_REQUESTS = 2
_slots = BoundedSemaphore(MAX_CONCURRENT_BIOMETRIC_REQUESTS)


@contextmanager
def biometric_work_slot() -> Iterator[None]:
    if not _slots.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail="Iris processing is busy. Retry shortly.",
            headers={"Retry-After": "2"},
        )
    try:
        yield
    finally:
        _slots.release()
