import cv2
import numpy as np


def synthetic_iris_pixels(
    pupil_center: tuple[int, int] = (160, 160),
    iris_center: tuple[int, int] | None = None,
    pupil_radius: int = 34,
    iris_radius: int = 96,
    variant: float = 0.0,
) -> np.ndarray:
    if iris_center is None:
        iris_center = pupil_center
    height, width = 320, 320
    y, x = np.indices((height, width))
    pupil_distance = np.sqrt(
        (x - pupil_center[0]) ** 2 + (y - pupil_center[1]) ** 2
    )
    iris_distance = np.sqrt(
        (x - iris_center[0]) ** 2 + (y - iris_center[1]) ** 2
    )
    angle = np.arctan2(y - iris_center[1], x - iris_center[0])
    image = np.full((height, width), 220, dtype=np.uint8)
    iris_region = (pupil_distance >= pupil_radius) & (iris_distance <= iris_radius)
    texture = (
        105
        + 24 * np.sin(angle * 19 + variant)
        + 18 * np.sin(iris_distance * 0.55 + angle * 7 + variant)
    )
    image[iris_region] = np.clip(texture[iris_region], 30, 180).astype(np.uint8)
    image[pupil_distance < pupil_radius] = 12
    return image


def synthetic_iris_png(variant: float = 0.0) -> bytes:
    image = synthetic_iris_pixels(variant=variant)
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
