import numpy as np
import pytest

from app.iris_engine.matching import (
    BITS_PER_TEMPLATE,
    IncompatibleTemplateError,
    compare_iris_templates,
)
from app.iris_engine.processing import NORMALIZED_HEIGHT, NORMALIZED_WIDTH, process_iris_image
from app.services.iris_matching import InvalidMatchingThreshold, get_matching_threshold
from tests.iris_fixtures import synthetic_iris_png


def _processed(variant: float = 0.0):
    return process_iris_image(synthetic_iris_png(variant))


def _roll_packed(data: bytes, shift: int) -> bytes:
    bits = np.unpackbits(np.frombuffer(data, dtype=np.uint8), bitorder="big")
    planes = bits[:BITS_PER_TEMPLATE].reshape(2, NORMALIZED_HEIGHT, NORMALIZED_WIDTH)
    rolled = np.roll(planes, shift, axis=2)
    return np.packbits(rolled.reshape(-1), bitorder="big").tobytes()


def test_identical_real_pipeline_templates_have_zero_masked_distance() -> None:
    processed = _processed()

    compared = compare_iris_templates(
        processed.template,
        processed.mask,
        processed.template,
        processed.mask,
        processed.width,
        processed.height,
    )

    assert compared.distance == 0
    assert compared.angular_shift == 0
    assert compared.valid_bits >= 2048


def test_distinct_synthetic_eye_templates_return_computed_distance() -> None:
    first = _processed()
    second = _processed(variant=1.1)

    compared = compare_iris_templates(
        first.template,
        first.mask,
        second.template,
        second.mask,
        first.width,
        first.height,
    )

    assert 0 < compared.distance <= 1
    assert compared.valid_bits >= 2048


def test_rotation_alignment_finds_cyclic_shift_for_extracted_template() -> None:
    processed = _processed()
    rotated_template = _roll_packed(processed.template, 3)
    rotated_mask = _roll_packed(processed.mask, 3)

    compared = compare_iris_templates(
        processed.template,
        processed.mask,
        rotated_template,
        rotated_mask,
        processed.width,
        processed.height,
    )

    assert compared.distance == 0
    assert abs(compared.angular_shift) == 3


def test_masked_bits_are_excluded_and_insufficient_overlap_fails() -> None:
    processed = _processed()
    mask_bits = np.unpackbits(np.frombuffer(processed.mask, dtype=np.uint8), bitorder="big")
    mask_bits[: 2 * NORMALIZED_WIDTH * 10] = 0
    partial_mask = np.packbits(mask_bits, bitorder="big").tobytes()
    compared = compare_iris_templates(
        processed.template,
        processed.mask,
        processed.template,
        partial_mask,
        processed.width,
        processed.height,
    )
    assert compared.distance == 0
    assert compared.valid_bits < int(np.unpackbits(np.frombuffer(processed.mask, dtype=np.uint8)).sum())

    no_valid_bits = bytes(len(processed.mask))
    with pytest.raises(IncompatibleTemplateError, match="Insufficient"):
        compare_iris_templates(
            processed.template,
            no_valid_bits,
            processed.template,
            no_valid_bits,
            processed.width,
            processed.height,
        )


def test_incompatible_template_dimensions_are_rejected() -> None:
    processed = _processed()
    with pytest.raises(IncompatibleTemplateError, match="dimensions"):
        compare_iris_templates(
            processed.template,
            processed.mask,
            processed.template,
            processed.mask,
            processed.width // 2,
            processed.height,
        )


def test_threshold_is_configurable_and_validated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IRIS_MATCH_THRESHOLD", "0.27")
    assert get_matching_threshold() == 0.27
    monkeypatch.setenv("IRIS_MATCH_THRESHOLD", "0.51")
    with pytest.raises(InvalidMatchingThreshold):
        get_matching_threshold()
    monkeypatch.setenv("IRIS_MATCH_THRESHOLD", "not-a-number")
    with pytest.raises(InvalidMatchingThreshold):
        get_matching_threshold()
