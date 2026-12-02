import cv2
import numpy as np
import pytest

from app.iris_engine import processing
from app.iris_engine.processing import IrisProcessingError, decode_image, process_iris_image
from tests.iris_fixtures import pupil_missing_png, synthetic_iris_png


def test_synthetic_iris_runs_segmentation_normalization_and_feature_encoding() -> None:
    result = process_iris_image(synthetic_iris_png())

    assert result.width == 256
    assert result.height == 64
    assert len(result.template) == 4096
    assert len(result.mask) == 4096
    assert 0.45 <= result.quality["valid_iris_fraction"] <= 1


def test_jpeg_iris_image_is_supported() -> None:
    gray = cv2.imdecode(np.frombuffer(synthetic_iris_png(), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    success, encoded = cv2.imencode(".jpg", gray)
    assert success

    result = process_iris_image(encoded.tobytes())

    assert len(result.template) == 4096


@pytest.mark.parametrize(
    ("image_bytes", "code"),
    [
        (b"", "EMPTY_IMAGE"),
        (b"not an image", "INVALID_IMAGE"),
    ],
)
def test_rejects_empty_and_corrupted_images(image_bytes: bytes, code: str) -> None:
    with pytest.raises(IrisProcessingError) as error:
        decode_image(image_bytes)
    assert error.value.code == code


def test_rejects_image_below_minimum_dimensions() -> None:
    success, encoded = cv2.imencode(".png", np.zeros((64, 64), dtype=np.uint8))
    assert success

    with pytest.raises(IrisProcessingError, match="dimensions") as error:
        decode_image(encoded.tobytes())
    assert error.value.code == "INVALID_DIMENSIONS"


def test_decoded_image_buffer_is_cleared_after_processing_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decoded = np.full((128, 128), 127, dtype=np.uint8)
    monkeypatch.setattr(processing, "decode_image", lambda _image_bytes: decoded)

    with pytest.raises(IrisProcessingError, match="insufficient contrast"):
        process_iris_image(b"synthetic-image")

    assert not np.any(decoded)


def test_segmentation_failure_is_explicit() -> None:
    with pytest.raises(IrisProcessingError) as error:
        process_iris_image(pupil_missing_png())
    assert error.value.code == "SEGMENTATION_FAILED"


def test_reflection_pixels_are_excluded_by_the_validity_mask() -> None:
    encoded_image = synthetic_iris_png()
    clean = process_iris_image(encoded_image)
    image = cv2.imdecode(np.frombuffer(encoded_image, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    cv2.circle(image, (204, 160), 8, 255, -1)
    success, encoded = cv2.imencode(".png", image)
    assert success
    with_reflection = process_iris_image(encoded.tobytes())

    assert with_reflection.quality["valid_iris_fraction"] < clean.quality["valid_iris_fraction"]


def test_gabor_feature_extraction_failure_is_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_filter(*_args, **_kwargs):
        raise cv2.error("synthetic filter failure")

    monkeypatch.setattr(processing.cv2, "filter2D", fail_filter)
    with pytest.raises(IrisProcessingError) as error:
        process_iris_image(synthetic_iris_png())
    assert error.value.code == "FEATURE_EXTRACTION_FAILED"
