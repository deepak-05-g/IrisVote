from hashlib import sha256
import cv2
import numpy as np

from .manifest import Capture


def corpus(seed: int, size: int):
    """One mated probe per enrolled subject plus independent nonmated probes."""
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[-160:160, -160:160]
    digest = sha256()
    rows = []
    for i in range(size + max(2, size // 4)):
        frequencies = rng.integers(8, 48, size=4)
        phases = rng.uniform(-np.pi, np.pi, size=4)
        for role in (("gallery", "probe") if i < size else ("probe",)):
            probe = role == "probe"
            dx, dy = (rng.integers(-5, 6, size=2) if probe else (0, 0))
            r = np.hypot(x - dx, y - dy)
            angle = np.arctan2(y - dy, x - dx) + (rng.uniform(-0.12, 0.12) if probe else 0)
            radius = rng.integers(31, 38) if probe else 34
            texture = sum(13 * np.sin(angle * f + p + j * r * .13)
                          for j, (f, p) in enumerate(zip(frequencies, phases)))
            gray = np.where(r < radius, 12, np.where(r <= 96, 110 + texture, 220)).astype(np.uint8)
            if probe:
                cv2.circle(gray, (204, 120), 6, 255, -1)
                gray = cv2.GaussianBlur(gray, (3, 3), 0.6)
            data = cv2.imencode(".png", gray)[1].tobytes()
            digest.update(data)
            rows.append(Capture(str(i), "left", "test", role, data))
    return rows, {"version": "synthetic-v1", "digest": digest.hexdigest(), "seed": seed,
                  "subjects": {"test": len(rows)-size, "calibration": 0}}
