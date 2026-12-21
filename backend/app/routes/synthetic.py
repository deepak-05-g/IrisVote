"""Reproducible teaching fixtures. No upload, template, enrollment ID or database lookup."""
from base64 import b64encode
from typing import Literal

import cv2
import numpy as np
from fastapi import APIRouter

from app.auth import IntakeOfficer
from app.iris_engine.processing import decode_image, process_decoded_iris_image
from app.routes.biometric_work import biometric_work_slot

router = APIRouter(tags=["synthetic demonstration"])
Sample = Literal["A", "B", "poor"]


def generate(sample: Sample) -> np.ndarray:
    # The two angular/radial textures follow the original browser demonstration.
    y, x = np.mgrid[-160:160, -160:160]
    r, a = np.hypot(x, y), np.arctan2(y, x)
    if sample == "poor":
        return np.full(r.shape, 140, dtype=np.uint8)
    angular, radial, phase = (19, .55, 7) if sample == "A" else (33, .29, 17)
    texture = 105 + 24 * np.sin(a * angular) + 18 * np.sin(r * radial + a * phase)
    image = np.where(r < 34, 12, np.where(r <= 96, texture, 220)).astype(np.uint8)
    if sample == "B":
        cv2.circle(image, (204, 116), 8, 255, -1)  # controlled glare for mask demonstration
    return image


def _png(array):
    return cv2.imencode(".png", array)[1].tobytes()


def _uri(content):
    return "data:image/png;base64," + b64encode(content).decode("ascii")


def _circle(image, geometry, color, width):
    x, y, r = map(round, geometry)
    cv2.circle(image, (x, y), r, color, width, cv2.LINE_AA)


@router.get("/api/v1/synthetic-samples/{sample}")
def synthetic_sample(sample: Sample, _officer: IntakeOfficer) -> dict:
    with biometric_work_slot():
        source = _png(generate(sample))
        frames = [_uri(source)]

        def observe(gray, pupil, iris, normalized, magnitude, support):
            def add(image):
                frames.append(_uri(_png(image)))

            add(gray)
            outline = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
            _circle(outline, pupil, (255, 220, 10), 2)
            add(outline)
            _circle(outline, iris, (70, 255, 180), 2)
            add(outline)
            ring = np.zeros_like(gray)
            _circle(ring, iris, 255, -1)
            _circle(ring, pupil, 0, -1)
            add(cv2.bitwise_and(gray, gray, mask=ring))
            add(normalized)
            # Magnitude omits both phase signs. Aggregate support to a coarse heatmap.
            add(cv2.applyColorMap(cv2.normalize(magnitude, None, 0, 255, cv2.NORM_MINMAX,
                                                 dtype=cv2.CV_8U), cv2.COLORMAP_VIRIDIS))
            coverage = cv2.resize(support.astype(np.float32), (64, 16), interpolation=cv2.INTER_AREA)
            add(cv2.applyColorMap((coverage * 255).astype(np.uint8), cv2.COLORMAP_VIRIDIS))

        if sample != "poor":
            process_decoded_iris_image(decode_image(source), trace=observe)
        return {"sample": sample, "frames": frames}
