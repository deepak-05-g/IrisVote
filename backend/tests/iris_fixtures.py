import cv2
import numpy as np


def synthetic_iris_png(variant: float = 0.0) -> bytes:
    height, width = 320, 320
    y, x = np.indices((height, width))
    radius = np.sqrt((x - 160) ** 2 + (y - 160) ** 2)
    angle = np.arctan2(y - 160, x - 160)
    image = np.full((height, width), 220, dtype=np.uint8)
    iris_region = (radius >= 34) & (radius <= 96)
    texture = 105 + 24 * np.sin(angle * 19 + variant) + 18 * np.sin(radius * 0.55 + angle * 7 + variant)
    image[iris_region] = np.clip(texture[iris_region], 30, 180).astype(np.uint8)
    image[radius < 34] = 12
    success, encoded = cv2.imencode(".png", image)
    assert success
    return encoded.tobytes()


def pupil_missing_png() -> bytes:
    height, width = 320, 320
    row = np.linspace(35, 205, height, dtype=np.uint8)[:, None]
    image = np.repeat(row, width, axis=1)
    success, encoded = cv2.imencode(".png", image)
    assert success
    return encoded.tobytes()
