# Offline biometric evaluation

Run from the repository root using an environment with `backend/requirements.txt` installed. No web server, DB connection, encryption key, officer account or network data source is used.

```powershell
.\.venv\Scripts\python.exe -m research.iris_evaluation --seed 42 --subjects 12 --threshold 0.30 --out reports\baseline-42
.\.venv\Scripts\python.exe -m pytest research/tests -q
```

Use a new directory per run. The synthetic generator creates seeded left-eye patterns with separate gallery and probe captures plus nonmated probes. Probe transformations include translation, rotation, pupil variation, glare and blur. This is simulation evidence. It provides no estimate for a real population.

## Protocol

- Only `test` captures are scored. Optional `calibration` subjects must be disjoint and remain excluded. Pick the threshold before testing. The threshold table is descriptive and does not update application settings.
- Compare each probe against all same-side gallery captures. Genuine pairs use the same subject and eye. Impostor pairs use different subjects. Pairwise FMR counts qualifying impostor scores divided by scored impostor pairs. FNMR counts genuine scores above the cutoff divided by scored genuine pairs. Equal scores at the cutoff qualify.
- Processing failures and insufficient overlap are reported separately and excluded from pair denominators. Histograms share 20 equal-width bins from zero through one. Empirical EER interpolates the first crossing of FMR and FNMR across unique scored distances. A missing class yields a null result.
- Search reduces each subject to its lowest distance and breaks ties by gallery order. Rank-one FNIR counts failed mated searches, including a missing correct candidate, over all mated probes. FPIR counts nonmated searches with any qualifying candidate over all nonmated probes. Mate availability uses the planned same-side gallery even when extraction fails. A search without scores returns no candidate.
- Rates with fewer than 30 observations are marked low count. Percentile intervals use 500 seeded draws of probe subjects as clusters, conditional on the fixed gallery. With fewer than five contributing probe subjects an interval is unavailable. A zero-width interval from few error-free trials does not prove zero risk.

## Authorized external data

Keep the input manifest, data root and results outside the checkout. Confirm permission for the intended task, v1 preprocessing, local aggregate reporting and retention first. The operator must verify authorization. The CLI checks metadata consistency but cannot verify permission. Use only project pseudonyms and do not enter personal details in metadata.

```powershell
.\.venv\Scripts\python.exe -m research.iris_evaluation --manifest D:\approved\protocol.json --authorized --threshold 0.30 --out D:\approved-results\run-01
```

The JSON fragment below illustrates the structure. It deliberately lacks a complete corpus or authorization. Supply a numeric version string, paths under the external root, unique capture IDs, explicit eye and trial role, and at least five test subjects with gallery and probe captures. Use `S-` and `C-` followed by 8–32 uppercase hexadecimal digits.

```json
{
  "version": "1.0",
  "root": "captures",
  "approval": {
    "authorization": "",
    "license": "",
    "retention": "",
    "restrictions": "",
    "preprocessing": "",
    "scope": "",
    "allow_v1_and_local_aggregates": false
  },
  "captures": [
    {"subject":"S-00000001","eye":"left","split":"test","capture":"C-00000001","role":"gallery","path":"one.png"},
    {"subject":"S-00000001","eye":"left","split":"test","capture":"C-00000002","role":"probe","path":"two.png"}
  ]
}
```

Duplicate identifiers or byte-identical files, split leakage, missing fields, out-of-root paths and unsupported inputs are refused. This check cannot detect all re-encoded duplicates. The evaluator holds captures and templates in memory. Limit runs to an approved size appropriate for the local machine and check that aggregate bins may be reported under the approval.

## Outputs

`report.md` summarizes the run. `metrics.json` holds aggregate distributions, counts, rates, intervals and thresholds. `timing_ms.json` separates input or generation, decode, extraction and comparison time. `reproducibility.json` records versioning, digest, seed, protocol, dependencies and hardware. Approval details stay external and are linked by digest. Do not redistribute restricted reports. No images, codes, masks, individual scores, input paths or subject identifiers are exported.
