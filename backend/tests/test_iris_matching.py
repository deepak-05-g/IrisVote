import numpy as np
import pytest

from app.iris_engine.matching import (
    BITS_PER_TEMPLATE,
    MAX_ROTATION_SHIFT,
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


def _pack_planes(planes: np.ndarray) -> bytes:
    return np.packbits(planes.reshape(-1), bitorder="big").tobytes()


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


@pytest.mark.parametrize("candidate_shift", [-MAX_ROTATION_SHIFT, MAX_ROTATION_SHIFT])
def test_signed_rotation_search_boundaries_are_inclusive(candidate_shift: int) -> None:
    rng = np.random.default_rng(20261206)
    codes = rng.integers(0, 2, size=(2, NORMALIZED_HEIGHT, NORMALIZED_WIDTH), dtype=np.uint8).astype(bool)
    template = _pack_planes(codes)
    mask = bytes([255]) * (BITS_PER_TEMPLATE // 8)

    compared = compare_iris_templates(
        template,
        mask,
        _roll_packed(template, candidate_shift),
        _roll_packed(mask, candidate_shift),
        NORMALIZED_WIDTH,
        NORMALIZED_HEIGHT,
    )

    assert compared.distance == 0
    assert compared.angular_shift == -candidate_shift
    assert abs(compared.angular_shift) == MAX_ROTATION_SHIFT


def test_rotation_outside_v1_search_is_not_reported_as_aligned() -> None:
    codes = np.zeros((2, NORMALIZED_HEIGHT, NORMALIZED_WIDTH), dtype=bool)
    codes[:, :, NORMALIZED_WIDTH // 2 :] = True
    template = _pack_planes(codes)
    mask = bytes([255]) * (BITS_PER_TEMPLATE // 8)

    compared = compare_iris_templates(
        template,
        mask,
        _roll_packed(template, MAX_ROTATION_SHIFT + 1),
        mask,
        NORMALIZED_WIDTH,
        NORMALIZED_HEIGHT,
    )

    assert compared.angular_shift == -MAX_ROTATION_SHIFT
    assert compared.distance == 1 / 128


def test_equal_best_signed_shifts_have_a_stable_negative_tie_break() -> None:
    query = np.zeros((2, NORMALIZED_HEIGHT, NORMALIZED_WIDTH), dtype=bool)
    candidate = np.zeros_like(query)
    query[0, 0, 0] = True
    candidate[0, 0, 1] = True
    candidate[0, 0, -1] = True
    mask = bytes([255]) * (BITS_PER_TEMPLATE // 8)

    compared = compare_iris_templates(
        _pack_planes(query),
        mask,
        _pack_planes(candidate),
        mask,
        NORMALIZED_WIDTH,
        NORMALIZED_HEIGHT,
    )

    assert compared.angular_shift == -1
    assert compared.valid_bits == BITS_PER_TEMPLATE
    assert compared.distance == 1 / BITS_PER_TEMPLATE


def test_masked_distance_uses_exact_2048_bit_floor_and_ignores_invalid_codes() -> None:
    query = np.zeros((2, NORMALIZED_HEIGHT, NORMALIZED_WIDTH), dtype=bool)
    candidate = np.zeros_like(query)
    valid = np.zeros_like(query)
    valid.reshape(-1)[:2048] = True
    candidate.reshape(-1)[:40] = True
    candidate.reshape(-1)[2048:] = True
    packed_mask = _pack_planes(valid)

    compared = compare_iris_templates(
        _pack_planes(query),
        packed_mask,
        _pack_planes(candidate),
        packed_mask,
        NORMALIZED_WIDTH,
        NORMALIZED_HEIGHT,
    )

    assert compared.valid_bits == 2048
    assert compared.distance == 40 / 2048

    valid.reshape(-1)[2047] = False
    with pytest.raises(IncompatibleTemplateError, match="Insufficient"):
        compare_iris_templates(
            _pack_planes(query),
            _pack_planes(valid),
            _pack_planes(candidate),
            _pack_planes(valid),
            NORMALIZED_WIDTH,
            NORMALIZED_HEIGHT,
        )


@pytest.mark.parametrize(
    ("template", "mask"),
    [
        pytest.param(bytes(4095), bytes(4096), id="short-template"),
        pytest.param(bytes(4096), bytes(4095), id="short-mask"),
    ],
)
def test_malformed_packed_lengths_are_rejected(template: bytes, mask: bytes) -> None:
    with pytest.raises(IncompatibleTemplateError, match="encoding"):
        compare_iris_templates(
            template,
            bytes(4096),
            bytes(4096),
            mask,
            NORMALIZED_WIDTH,
            NORMALIZED_HEIGHT,
        )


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
    for invalid in ("nan", "inf", "-0.01"):
        monkeypatch.setenv("IRIS_MATCH_THRESHOLD", invalid)
        with pytest.raises(InvalidMatchingThreshold):
            get_matching_threshold()
