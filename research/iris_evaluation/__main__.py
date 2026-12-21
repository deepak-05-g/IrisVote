"""Run from the repository root with python -m research.iris_evaluation."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter

import cv2
import numpy as np

from .manifest import ROOT, external
from .synthetic import corpus

sys.path.insert(0, str(ROOT / "backend"))
from app.iris_engine.processing import ALGORITHM_VERSION, TEMPLATE_FORMAT_VERSION
from .protocol import evaluate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--subjects", type=int, default=12, help="synthetic gallery size")
    parser.add_argument("--threshold", type=float, default=.30)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--authorized", action="store_true")
    parser.add_argument("--out", type=Path, required=True, help="new directory")
    args = parser.parse_args()
    if not 0 <= args.threshold <= .5 or not 2 <= args.subjects <= 100 or not 0 <= args.seed < 2**32:
        parser.error("Expected 2–100 subjects, unsigned 32-bit seed and threshold in [0, .5]")
    if args.manifest and (not args.authorized or args.out.resolve().is_relative_to(ROOT)):
        parser.error("External runs need --authorized and an output directory outside the checkout")
    if args.out.exists():
        parser.error("Choose a new output directory")
    cv2.setNumThreads(1)
    start = perf_counter()
    try:
        rows, dataset = external(args.manifest) if args.manifest else corpus(args.seed, args.subjects)
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        parser.error("Invalid dataset, split, provenance or capture. Check the external manifest locally.")
    input_ms = (perf_counter() - start) * 1000
    metrics, timing = evaluate(rows, args.threshold, args.seed)
    timing["input_or_generation"] = input_ms
    try:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                                           stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        revision = None
    evidence = ("Authorized external experiment • restricted aggregate analysis" if args.manifest
                else "Synthetic simulation evidence only • no real-world accuracy inference")
    protocol = {
        "evidence": evidence, "dataset": dataset, "revision": revision, "algorithm": ALGORITHM_VERSION,
        "format": TEMPLATE_FORMAT_VERSION, "seed": args.seed, "threshold": args.threshold,
        "trial": "held-out test only, same eye side, all gallery pairs, minimum per subject, rank 1, gallery order ties",
        "python": platform.python_version(), "opencv": cv2.__version__, "numpy": np.__version__,
        "machine": platform.machine(), "processor": platform.processor(), "threads": 1,
    }
    lines = ["# IrisVote evaluation", "", evidence, "", f"Locked threshold {args.threshold:.4f}",
             f"Processed {metrics['processed']} of {metrics['images']} test captures.",
             f"Gallery of {metrics['gallery_captures']} captures and {metrics['probes']} probes.", "",
             "| Measure | Errors | Denominator | Rate |", "|---|---:|---:|---:|"]
    for key in ("fmr", "fnmr", "fpir", "fnir_rank1"):
        value = metrics[key]
        label = "unavailable" if not value["n"] else f"{value['rate']:.4f}"
        lines.append(f"| {key.upper()} | {value['errors']} | {value['n']} | {label} |")
    lines.extend(["", f"Interpolated EER {metrics['eer_interpolated'] if metrics['eer_interpolated'] is not None else 'unavailable'}.",
                  f"Total comparison time {timing.get('comparison', 0):.3f} ms. Timing varies by run.",
                  "Pairwise rates exclude failures. Searches without scores return no candidate.",
                  "Treat denominators below 30 as low counts. See metrics.json for score bins, threshold analysis,",
                  "failures and fixed-gallery probe-subject intervals. No calibration or threshold recommendation.",
                  "", "| Threshold | FMR | FNMR |", "|---:|---:|---:|"])
    for row in metrics["thresholds"]:
        lines.append(f"| {row['threshold']} | {row['fmr']} | {row['fnmr']} |")
    args.out.mkdir(parents=True)
    for name, value in (("metrics", metrics), ("reproducibility", protocol), ("timing_ms", timing)):
        (args.out / (name + ".json")).write_text(json.dumps(value, indent=2, allow_nan=False), encoding="utf-8")
    (args.out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(evidence)


if __name__ == "__main__":
    main()
