from dataclasses import dataclass

import numpy as np

from app.iris_engine.processing import NORMALIZED_HEIGHT, NORMALIZED_WIDTH

PHASE_PLANES = 2
BITS_PER_TEMPLATE = PHASE_PLANES * NORMALIZED_HEIGHT * NORMALIZED_WIDTH
MIN_VALID_BITS = 2048
MAX_ROTATION_SHIFT = 8


class IncompatibleTemplateError(ValueError):
    pass


@dataclass(frozen=True)
class IrisComparison:
    distance: float
    valid_bits: int
    angular_shift: int


def _unpack_template(template: bytes, mask: bytes, width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    if width != NORMALIZED_WIDTH or height != NORMALIZED_HEIGHT:
        raise IncompatibleTemplateError("Unsupported iris template dimensions")
    expected_bytes = (BITS_PER_TEMPLATE + 7) // 8
    if len(template) != expected_bytes or len(mask) != expected_bytes:
        raise IncompatibleTemplateError("Unsupported iris template encoding")
    codes = np.unpackbits(np.frombuffer(template, dtype=np.uint8), bitorder="big")
    valid = np.unpackbits(np.frombuffer(mask, dtype=np.uint8), bitorder="big")
    return (
        codes[:BITS_PER_TEMPLATE].reshape(PHASE_PLANES, height, width).astype(bool),
        valid[:BITS_PER_TEMPLATE].reshape(PHASE_PLANES, height, width).astype(bool),
    )


def compare_iris_templates(
    query_template: bytes,
    query_mask: bytes,
    candidate_template: bytes,
    candidate_mask: bytes,
    width: int,
    height: int,
) -> IrisComparison:
    query_codes, query_valid = _unpack_template(query_template, query_mask, width, height)
    candidate_codes, candidate_valid = _unpack_template(candidate_template, candidate_mask, width, height)

    best: IrisComparison | None = None
    for shift in range(-MAX_ROTATION_SHIFT, MAX_ROTATION_SHIFT + 1):
        aligned_codes = np.roll(candidate_codes, shift, axis=2)
        aligned_valid = np.roll(candidate_valid, shift, axis=2)
        common = query_valid & aligned_valid
        valid_bits = int(common.sum())
        if valid_bits < MIN_VALID_BITS:
            continue
        differing_bits = int(np.count_nonzero((query_codes != aligned_codes) & common))
        distance = differing_bits / valid_bits
        comparison = IrisComparison(distance, valid_bits, shift)
        if best is None or (comparison.distance, abs(shift)) < (best.distance, abs(best.angular_shift)):
            best = comparison
    if best is None:
        raise IncompatibleTemplateError("Insufficient overlapping valid iris features")
    return best
