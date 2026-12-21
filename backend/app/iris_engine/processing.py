from dataclasses import dataclass

import cv2
import numpy as np

from app.iris_engine.image_headers import JPEG_SIGNATURE, PNG_SIGNATURE, jpeg_dimensions, png_dimensions

ALGORITHM_VERSION = "opencv-hough-rubber-sheet-gabor-v1"
TEMPLATE_FORMAT_VERSION = 1
MIN_IMAGE_SIDE = 128
MAX_IMAGE_SIDE = 4096
MAX_IMAGE_PIXELS = 16_000_000
NORMALIZED_WIDTH = 256
NORMALIZED_HEIGHT = 64


class IrisProcessingError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ProcessedIris:
    algorithm_version: str
    template_format_version: int
    template: bytes
    mask: bytes
    width: int
    height: int
    quality: dict[str, float]


def _validate_dimensions(width: int, height: int) -> None:
    if (
        width < MIN_IMAGE_SIDE
        or height < MIN_IMAGE_SIDE
        or width > MAX_IMAGE_SIDE
        or height > MAX_IMAGE_SIDE
        or width * height > MAX_IMAGE_PIXELS
    ):
        raise IrisProcessingError(
            "INVALID_DIMENSIONS",
            "Image dimensions must be between 128 and 4096 pixels per side "
            "and contain at most 16 million pixels.",
        )


def decode_image(image_bytes: bytes | bytearray | memoryview) -> np.ndarray:
    if not image_bytes:
        raise IrisProcessingError("EMPTY_IMAGE", "The uploaded image is empty.")
    invalid_image = "The upload is not a readable PNG or JPEG image."
    with memoryview(image_bytes) as data:
        try:
            if data[:8] == PNG_SIGNATURE:
                dimensions = png_dimensions(data)
            elif data[:3] == JPEG_SIGNATURE:
                dimensions = jpeg_dimensions(data)
            else:
                raise ValueError
        except ValueError:
            raise IrisProcessingError("INVALID_IMAGE", invalid_image) from None
    _validate_dimensions(*dimensions)

    try:
        image = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    except cv2.error:
        raise IrisProcessingError("INVALID_IMAGE", invalid_image) from None
    if image is None:
        raise IrisProcessingError("INVALID_IMAGE", invalid_image)
    try:
        _validate_dimensions(image.shape[1], image.shape[0])
    except IrisProcessingError:
        image.fill(0)
        raise
    return image


def process_iris_image(image_bytes: bytes | bytearray | memoryview) -> ProcessedIris:
    gray = decode_image(image_bytes)
    try:
        return process_decoded_iris_image(gray)
    finally:
        gray.fill(0)


def _find_pupil(gray: np.ndarray) -> tuple[float, float, float]:
    height, width = gray.shape
    threshold = max(10, min(55, int(np.percentile(gray, 12))))
    _, dark = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY_INV)
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((3, 3), dtype=np.uint8))
    contours, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates: list[tuple[float, float, float, float]] = []
    image_area = width * height
    for contour in contours:
        area = cv2.contourArea(contour)
        perimeter = cv2.arcLength(contour, True)
        if perimeter <= 0 or area < image_area * 0.0004 or area > image_area * 0.06:
            continue
        circularity = 4 * np.pi * area / (perimeter * perimeter)
        (x, y), radius = cv2.minEnclosingCircle(contour)
        if circularity < 0.58 or radius < 5 or radius > min(width, height) * 0.16:
            continue
        if not (width * 0.2 < x < width * 0.8 and height * 0.2 < y < height * 0.8):
            continue
        candidates.append((circularity, float(x), float(y), float(radius)))
    if not candidates:
        raise IrisProcessingError("SEGMENTATION_FAILED", "Could not locate a clear, centered pupil.")
    _, x, y, radius = max(candidates, key=lambda candidate: candidate[0])
    return x, y, radius


def _find_iris(gray: np.ndarray, pupil: tuple[float, float, float]) -> tuple[float, float, float]:
    px, py, pupil_radius = pupil
    blurred = cv2.GaussianBlur(gray, (9, 9), 2)
    min_radius = max(int(pupil_radius * 1.8), int(min(gray.shape) * 0.08))
    max_radius = min(int(pupil_radius * 5.0), int(min(gray.shape) * 0.48))
    try:
        circles = cv2.HoughCircles(
            blurred,
            cv2.HOUGH_GRADIENT,
            dp=1.2,
            minDist=max(20, int(pupil_radius * 2)),
            param1=100,
            param2=28,
            minRadius=min_radius,
            maxRadius=max_radius,
        )
    except cv2.error:
        raise IrisProcessingError(
            "SEGMENTATION_FAILED", "Could not locate the outer iris boundary."
        ) from None
    if circles is None:
        raise IrisProcessingError("SEGMENTATION_FAILED", "Could not locate the outer iris boundary.")
    candidates = []
    for x, y, radius in circles[0]:
        center_offset = float(np.hypot(x - px, y - py))
        if center_offset <= radius * 0.18 and radius > pupil_radius * 1.7:
            candidates.append((center_offset / radius, float(x), float(y), float(radius)))
    if not candidates:
        raise IrisProcessingError("SEGMENTATION_FAILED", "Could not reliably align pupil and iris boundaries.")
    _, x, y, radius = min(candidates, key=lambda candidate: candidate[0])
    return x, y, radius


def _normalize(
    gray: np.ndarray,
    pupil: tuple[float, float, float],
    iris: tuple[float, float, float],
) -> np.ndarray:
    pupil_x, pupil_y, pupil_radius = pupil
    iris_x, iris_y, iris_radius = iris
    geometry = (*pupil, *iris)
    if (
        not np.isfinite(geometry).all()
        or pupil_radius <= 0
        or iris_radius <= pupil_radius
    ):
        raise IrisProcessingError("SEGMENTATION_FAILED", "Iris geometry is invalid.")
    angles = np.linspace(0, 2 * np.pi, NORMALIZED_WIDTH, endpoint=False, dtype=np.float32)
    radial = np.linspace(0, 1, NORMALIZED_HEIGHT, dtype=np.float32)[:, None]
    pupil_xs = pupil_x + pupil_radius * np.cos(angles)
    pupil_ys = pupil_y + pupil_radius * np.sin(angles)
    iris_xs = iris_x + iris_radius * np.cos(angles)
    iris_ys = iris_y + iris_radius * np.sin(angles)
    map_x = pupil_xs[None, :] + radial * (iris_xs - pupil_xs)[None, :]
    map_y = pupil_ys[None, :] + radial * (iris_ys - pupil_ys)[None, :]
    try:
        normalized = cv2.remap(
            gray,
            map_x.astype(np.float32),
            map_y.astype(np.float32),
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0,
        )
    except cv2.error:
        raise IrisProcessingError("SEGMENTATION_FAILED", "Iris normalization failed.") from None
    return normalized


def _erode_feature_support(valid: np.ndarray) -> np.ndarray:
    return cv2.erode(
        valid.astype(np.uint8),
        np.ones((1, 31), dtype=np.uint8),
        borderType=cv2.BORDER_REPLICATE,
    ).astype(bool)


def process_decoded_iris_image(gray: np.ndarray, *, trace=None) -> ProcessedIris:
    if not isinstance(gray, np.ndarray) or gray.dtype != np.uint8 or gray.ndim != 2:
        raise IrisProcessingError("INVALID_IMAGE", "Expected an 8-bit grayscale image.")
    _validate_dimensions(gray.shape[1], gray.shape[0])

    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    contrast = float(gray.std())
    if contrast < 12:
        raise IrisProcessingError("LOW_QUALITY", "The image has insufficient contrast for iris processing.")

    pupil = _find_pupil(gray)
    iris = _find_iris(gray, pupil)
    normalized = _normalize(gray, pupil, iris)

    # Saturated highlights and very dark samples are masked; eyelid segmentation is not claimed.
    valid = (normalized >= 10) & (normalized <= 245)
    feature_support = _erode_feature_support(valid)
    valid_fraction = float(feature_support.mean())
    if valid_fraction < 0.45:
        raise IrisProcessingError("LOW_VALID_AREA", "Too much of the normalized iris is occluded or out of frame.")

    even_kernel = cv2.getGaborKernel((31, 1), 4.0, 0, 8.0, 1.0, 0, ktype=cv2.CV_32F)
    odd_kernel = cv2.getGaborKernel((31, 1), 4.0, 0, 8.0, 1.0, np.pi / 2, ktype=cv2.CV_32F)
    source = normalized.astype(np.float32) / 255.0
    try:
        even = cv2.filter2D(source, cv2.CV_32F, even_kernel)
        odd = cv2.filter2D(source, cv2.CV_32F, odd_kernel)
    except cv2.error:
        raise IrisProcessingError(
            "FEATURE_EXTRACTION_FAILED", "Gabor feature extraction failed for this image."
        ) from None
    if trace is not None:
        # Only the closed synthetic generator supplies an observer. No packed data.
        trace(gray, pupil, iris, normalized, np.hypot(even, odd), feature_support)
    codes = np.stack((even >= 0, odd >= 0))
    masks = np.broadcast_to(feature_support, codes.shape).copy()
    if int(masks.sum()) < 2048:
        raise IrisProcessingError("FEATURE_EXTRACTION_FAILED", "Too few valid iris feature bits were available.")

    template = np.packbits(codes.reshape(-1), bitorder="big").tobytes()
    mask = np.packbits(masks.reshape(-1), bitorder="big").tobytes()
    iris_area_fraction = float(np.pi * iris[2] ** 2 / (gray.shape[0] * gray.shape[1]))
    quality = {
        "sharpness": round(sharpness, 3),
        "contrast": round(contrast, 3),
        "valid_iris_fraction": round(valid_fraction, 4),
        "iris_area_fraction": round(iris_area_fraction, 4),
    }
    return ProcessedIris(
        algorithm_version=ALGORITHM_VERSION,
        template_format_version=TEMPLATE_FORMAT_VERSION,
        template=template,
        mask=mask,
        width=NORMALIZED_WIDTH,
        height=NORMALIZED_HEIGHT,
        quality=quality,
    )
