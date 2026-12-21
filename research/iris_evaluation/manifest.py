"""Keep subject identifiers and images inside the evaluation process."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
MAX_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True)
class Capture:
    subject: str
    eye: str
    split: str
    role: str
    data: bytes


def external(path: Path):
    path = path.resolve(strict=True)
    if path.is_relative_to(ROOT):
        raise ValueError("Place the manifest and data outside the checkout")
    raw = path.read_bytes()
    config = json.loads(raw)
    approval = config["approval"]
    required = ("authorization", "license", "retention", "restrictions", "preprocessing", "scope")
    if any(not isinstance(approval.get(k), str) or not approval[k].strip() for k in required):
        raise ValueError("Incomplete provenance")
    if approval.get("allow_v1_and_local_aggregates") is not True:
        raise ValueError("Processing and reporting approval required")
    version = config["version"]
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,3}", version):
        raise ValueError("Numeric dataset version required")
    root = (path.parent / config["root"]).resolve(strict=True)
    if not root.is_dir() or root.is_relative_to(ROOT):
        raise ValueError("External data root required")
    subjects, captures, digests, rows = {}, set(), set(), []
    digest = sha256(raw)
    for row in config["captures"]:
        subject, eye, split, role, capture = (row[k] for k in ("subject", "eye", "split", "role", "capture"))
        if not re.fullmatch(r"S-[0-9A-F]{8,32}", subject) or not re.fullmatch(r"C-[0-9A-F]{8,32}", capture):
            raise ValueError("Only project pseudonyms are accepted")
        if eye not in ("left", "right") or split not in ("calibration", "test") or role not in ("gallery", "probe"):
            raise ValueError("Invalid trial metadata")
        if subjects.setdefault(subject, split) != split:
            raise ValueError("Subject crosses partitions")
        source = (root / row["path"]).resolve(strict=True)
        if not source.is_relative_to(root) or source.is_relative_to(ROOT) or not source.is_file():
            raise ValueError("Invalid capture path")
        if source.suffix.lower() not in (".png", ".jpg", ".jpeg") or source.stat().st_size > MAX_BYTES:
            raise ValueError("Expected bounded PNG or JPEG captures")
        data = source.read_bytes()
        fingerprint = sha256(data).digest()
        if capture in captures or fingerprint in digests:
            raise ValueError("Capture reuse")
        captures.add(capture)
        digests.add(fingerprint)
        digest.update(fingerprint)
        rows.append(Capture(subject, eye, split, role, data))
    counts = {s: list(subjects.values()).count(s) for s in ("calibration", "test")}
    if counts["test"] < 5 or not all(any(r.split == "test" and r.role == role for r in rows)
                                     for role in ("gallery", "probe")):
        raise ValueError("Need at least five test subjects and gallery and probe captures")
    return rows, {"version": version, "digest": digest.hexdigest(), "subjects": counts,
                  "approval_digest": sha256(json.dumps(approval, sort_keys=True).encode()).hexdigest(),
                  "scope": "v1 processing and local aggregates only. External approval controls retention and release."}
