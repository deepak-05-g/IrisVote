import json
from pathlib import Path
import subprocess
import sys

import pytest

from research.iris_evaluation.manifest import Capture, ROOT, external
from research.iris_evaluation.metrics import pair_metrics
from research.iris_evaluation.synthetic import corpus

sys.path.insert(0, str(ROOT / "backend"))
from research.iris_evaluation.protocol import evaluate


def test_exact_cutoff_and_crossing():
    result = pair_metrics([.1, .4], [.3, .5], .3)
    assert result["fmr"]["rate"] == result["fnmr"]["rate"] == .5
    assert result["eer_interpolated"] == .5
    assert pair_metrics([.1], [.4], .3)["eer_interpolated"] == 0
    assert pair_metrics([.2], [.2], .2)["eer_interpolated"] == .5
    empty = pair_metrics([], [.3], .3)
    assert empty["fnmr"]["rate"] is None and empty["eer_interpolated"] is None


def test_failures_and_one_to_many():
    data = corpus(22, 2)[0][0].data
    rows = [
        Capture("a", "left", "test", "gallery", data), Capture("a", "left", "test", "gallery", data),
        Capture("a", "left", "test", "probe", b"bad"), Capture("b", "left", "test", "probe", data),
        Capture("c", "right", "test", "probe", data), Capture("z", "right", "calibration", "gallery", data),
    ]
    result, _ = evaluate(rows, .3, 10)
    assert result["failure_codes"] == {"INVALID_IMAGE": 1}
    assert result["fnmr"]["n"] == 0 and result["fnir_rank1"]["rate"] == 1
    assert result["fmr"]["n"] == 2 and result["fpir"]["rate"] == .5
    assert result["unscored_pairs"] == {"acquisition": 2}
    assert result["unscored_searches"] == 2


def make_config(tmp_path: Path):
    rows, _ = corpus(77, 5)
    config = {"version": "1.1", "root": ".", "approval": {
        "authorization": "synthetic fixture", "scope": "test", "license": "test", "retention": "one test",
        "preprocessing": "v1", "restrictions": "internal", "allow_v1_and_local_aggregates": True,
    }, "captures": []}
    for i, row in enumerate(rows):
        name = f"sample-{i}.png"
        (tmp_path / name).write_bytes(row.data)
        config["captures"].append({"subject": f"S-{int(row.subject):08X}", "capture": f"C-{i:08X}",
                                   "role": row.role, "eye": row.eye, "split": "test", "path": name})
    return config


@pytest.mark.parametrize("invalid", ["approval", "split", "capture", "eye", "bytes", "path"])
def test_manifest_is_strict(tmp_path, invalid):
    cfg = make_config(tmp_path)
    rows = cfg["captures"]
    if invalid == "approval":
        cfg["approval"]["retention"] = ""
    elif invalid == "split":
        rows[0]["split"] = "calibration"
    elif invalid == "capture":
        rows[1]["capture"] = rows[0]["capture"]
    elif invalid == "eye":
        rows[0]["eye"] = ""
    elif invalid == "bytes":
        rows[1]["path"] = rows[0]["path"]
    else:
        rows[0]["path"] = str(ROOT / "README.md")
    path = tmp_path / "test.json"
    path.write_text(json.dumps(cfg))
    with pytest.raises(ValueError):
        external(path)


def test_offline_cli_sanitizes_and_reproduces(tmp_path):
    manifest = tmp_path / "test.json"
    manifest.write_text(json.dumps(make_config(tmp_path)))
    args = [sys.executable, "-m", "research.iris_evaluation", "--manifest", str(manifest)]
    assert subprocess.run(args + ["--out", str(tmp_path / "denied")], cwd=ROOT, capture_output=True).returncode
    for folder in ("one", "two"):
        out = tmp_path / folder
        subprocess.run(args + ["--authorized", "--out", str(out)], cwd=ROOT, check=True)
        assert {p.name for p in out.iterdir()} == {"report.md", "metrics.json", "timing_ms.json", "reproducibility.json"}
        for file in out.iterdir():
            text = file.read_text(encoding="utf-8")
            assert not any(s in text for s in ["S-000000", ".png", "C-000000", "synthetic fixture", str(tmp_path)])
    for name in ("metrics.json", "reproducibility.json"):
        assert (tmp_path / "one" / name).read_bytes() == (tmp_path / "two" / name).read_bytes()


def test_seed_controls_pair_counts_and_reproduction():
    rows, source = corpus(42, 5)
    metrics, _ = evaluate(rows, .3, 42)
    other, repeated = corpus(42, 5)
    assert source == repeated and metrics == evaluate(other, .3, 42)[0]
    assert metrics["planned_pairs"] == {"impostor": 30, "genuine": 5}
