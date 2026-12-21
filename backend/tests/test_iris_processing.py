import cv2
import numpy as np
import pytest

from app.iris_engine import processing
from app.iris_engine.matching import compare_iris_templates
from app.iris_engine.processing import (
    ALGORITHM_VERSION,
    NORMALIZED_HEIGHT,
    NORMALIZED_WIDTH,
    TEMPLATE_FORMAT_VERSION,
    IrisProcessingError,
    decode_image,
    process_decoded_iris_image,
    process_iris_image,
)
from tests.iris_fixtures import pupil_missing_png, synthetic_iris_pixels, synthetic_iris_png


def _encode_png(image: np.ndarray) -> bytes:
    success, encoded = cv2.imencode(".png", image)
    assert success
    return encoded.tobytes()


def test_synthetic_iris_runs_segmentation_normalization_and_feature_encoding() -> None:
    result = process_iris_image(synthetic_iris_png())

    assert result.algorithm_version == ALGORITHM_VERSION
    assert result.template_format_version == TEMPLATE_FORMAT_VERSION
    assert result.width == 256
    assert result.height == 64
    assert type(result.template) is bytes
    assert type(result.mask) is bytes
    assert len(result.template) == 4096
    assert len(result.mask) == 4096
    assert 0.45 <= result.quality["valid_iris_fraction"] <= 1


def test_synthetic_pipeline_is_byte_deterministic_and_has_two_fixed_bit_planes() -> None:
    encoded = synthetic_iris_png()
    first = process_iris_image(encoded)
    second = process_iris_image(encoded)

    assert first == second
    assert first.width == NORMALIZED_WIDTH == 256
    assert first.height == NORMALIZED_HEIGHT == 64
    assert len(first.template) * 8 == 2 * first.width * first.height
    assert len(first.mask) == len(first.template)
    unpacked = np.unpackbits(np.frombuffer(first.template, dtype=np.uint8), bitorder="big")
    valid = np.unpackbits(np.frombuffer(first.mask, dtype=np.uint8), bitorder="big")
    assert unpacked.dtype == np.uint8 and unpacked.shape == (2 * 64 * 256,)
    phase_planes = unpacked.reshape(2, 64, 256)
    assert phase_planes.shape == (2, NORMALIZED_HEIGHT, NORMALIZED_WIDTH)
    assert np.any(phase_planes[0] != phase_planes[1])
    assert valid.dtype == np.uint8 and valid.shape == unpacked.shape
    assert set(np.unique(unpacked)).issubset({0, 1})
    assert set(np.unique(valid)).issubset({0, 1})
    assert np.isfinite(list(first.quality.values())).all()


def test_known_synthetic_geometry_is_localized_within_v1_tolerances() -> None:
    gray = synthetic_iris_pixels()

    pupil = processing._find_pupil(gray)
    iris = processing._find_iris(gray, pupil)

    assert np.allclose(pupil[:2], (160, 160), atol=3)
    assert abs(pupil[2] - 34) <= 3
    assert np.allclose(iris[:2], (160, 160), atol=3)
    assert abs(iris[2] - 96) <= 5


def test_normalization_has_fixed_shape_and_preserves_known_cardinal_samples() -> None:
    y, x = np.indices((320, 320))
    gray = ((x + y) // 2).astype(np.uint8)
    pupil = (150.0, 155.0, 15.0)
    iris = (156.0, 157.0, 60.0)

    normalized = processing._normalize(gray, pupil, iris)

    assert normalized.shape == (NORMALIZED_HEIGHT, NORMALIZED_WIDTH)
    assert normalized.dtype == np.uint8
    for row in (0, NORMALIZED_HEIGHT // 2, NORMALIZED_HEIGHT - 1):
        radial = row / (NORMALIZED_HEIGHT - 1)
        for column in (0, 64, 128, 192):
            angle = 2 * np.pi * column / NORMALIZED_WIDTH
            pupil_x = pupil[0] + pupil[2] * np.cos(angle)
            pupil_y = pupil[1] + pupil[2] * np.sin(angle)
            iris_x = iris[0] + iris[2] * np.cos(angle)
            iris_y = iris[1] + iris[2] * np.sin(angle)
            expected_x = pupil_x + radial * (iris_x - pupil_x)
            expected_y = pupil_y + radial * (iris_y - pupil_y)
            expected = (expected_x + expected_y) / 2
            assert abs(float(normalized[row, column]) - expected) <= 1.5


def test_dilated_pupil_and_decentered_annulus_are_handled_deterministically() -> None:
    gray = synthetic_iris_pixels(
        pupil_center=(154, 162),
        iris_center=(160, 160),
        pupil_radius=42,
    )

    pupil = processing._find_pupil(gray)
    iris = processing._find_iris(gray, pupil)
    result = process_decoded_iris_image(gray)

    assert np.allclose(pupil[:2], (154, 162), atol=2)
    assert abs(pupil[2] - 42) <= 3
    assert np.allclose(iris[:2], (160, 160), atol=3)
    assert abs(iris[2] - 96) <= 5
    assert result.template_format_version == TEMPLATE_FORMAT_VERSION


def test_mild_synthetic_blur_reduces_sharpness_and_keeps_fixed_output_shape() -> None:
    image = synthetic_iris_pixels()
    blurred = cv2.GaussianBlur(image, (9, 9), 2)

    clean_result = process_decoded_iris_image(image)
    blurred_result = process_decoded_iris_image(blurred)

    assert blurred_result.quality["sharpness"] < clean_result.quality["sharpness"]
    assert len(blurred_result.template) == len(blurred_result.mask) == 4096
    assert blurred_result.width == NORMALIZED_WIDTH
    assert blurred_result.height == NORMALIZED_HEIGHT


def test_near_edge_annulus_is_bounded_and_clipped_pupil_fails_explicitly() -> None:
    near_edge = _encode_png(
        synthetic_iris_pixels(pupil_center=(70, 160), iris_center=(70, 160))
    )
    result = process_iris_image(near_edge)
    assert result.quality["valid_iris_fraction"] >= 0.45

    clipped = _encode_png(
        synthetic_iris_pixels(pupil_center=(60, 160), iris_center=(60, 160))
    )
    with pytest.raises(IrisProcessingError) as error:
        process_iris_image(clipped)
    assert error.value.code == "SEGMENTATION_FAILED"


@pytest.mark.parametrize("occlusion", ["glare", "eyelid", "eyelashes"])
def test_synthetic_occlusions_reduce_valid_support_without_claiming_segmentation(
    occlusion: str,
) -> None:
    clean = process_iris_image(synthetic_iris_png())
    image = synthetic_iris_pixels()
    if occlusion == "glare":
        cv2.circle(image, (205, 160), 10, 255, -1)
    elif occlusion == "eyelid":
        cv2.ellipse(image, (160, 110), (100, 15), 0, 0, 360, 255, -1)
    else:
        for x in range(110, 211, 20):
            cv2.line(image, (x, 95), (x + 18, 125), 0, 2)

    occluded = process_iris_image(_encode_png(image))

    assert occluded.quality["valid_iris_fraction"] < clean.quality["valid_iris_fraction"]


def test_v1_feature_mask_uses_replicated_not_circular_angular_boundary() -> None:
    valid = np.ones((NORMALIZED_HEIGHT, NORMALIZED_WIDTH), dtype=bool)
    valid[:, 0] = False

    support = processing._erode_feature_support(valid)

    assert support.shape == valid.shape
    assert support.dtype == np.bool_
    assert not support[:, 0].any()
    assert support[:, -1].all()


def test_image_space_rotation_is_not_a_packed_code_rotation() -> None:
    image = synthetic_iris_pixels()
    matrix = cv2.getRotationMatrix2D((160, 160), 8, 1)
    rotated = cv2.warpAffine(
        image, matrix, (320, 320), flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT, borderValue=220,
    )
    original_template = process_iris_image(synthetic_iris_png())
    rotated_template = process_iris_image(_encode_png(rotated))

    compared = compare_iris_templates(
        original_template.template,
        original_template.mask,
        rotated_template.template,
        rotated_template.mask,
        NORMALIZED_WIDTH,
        NORMALIZED_HEIGHT,
    )

    assert abs(compared.angular_shift) <= 8
    assert compared.distance < 0.15


@pytest.mark.parametrize(
    ("geometry", "code"),
    [
        (((float("nan"), 160, 34), (160, 160, 96)), "SEGMENTATION_FAILED"),
        (((160, 160, 0), (160, 160, 96)), "SEGMENTATION_FAILED"),
        (((160, 160, 34), (160, 160, 34)), "SEGMENTATION_FAILED"),
    ],
)
def test_nonfinite_or_invalid_normalization_geometry_fails_closed(geometry, code) -> None:
    gray = np.zeros((320, 320), dtype=np.uint8)

    with pytest.raises(IrisProcessingError) as error:
        processing._normalize(gray, *geometry)

    assert error.value.code == code


@pytest.mark.parametrize(
    ("gray", "code"),
    [
        (np.zeros((128, 128, 3), dtype=np.uint8), "INVALID_IMAGE"),
        (np.full((128, 128), np.nan, dtype=np.float32), "INVALID_IMAGE"),
        (np.zeros((127, 128), dtype=np.uint8), "INVALID_DIMENSIONS"),
        (np.zeros((0, 128), dtype=np.uint8), "INVALID_DIMENSIONS"),
    ],
)
def test_decoded_processing_rejects_malformed_arrays_with_stable_errors(
    gray: np.ndarray,
    code: str,
) -> None:
    with pytest.raises(IrisProcessingError) as error:
        process_decoded_iris_image(gray)
    assert error.value.code == code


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
