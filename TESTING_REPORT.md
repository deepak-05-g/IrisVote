# IrisVote verification report

**24 December 2026** · Windows · Python 3.13 · Node.js 22.18 · Chrome via Playwright · PostgreSQL 16 Alpine · SQLite

The combined `Test-Project.ps1` run passed in a separate checkout at `ad113dd`. The checkout began without the ignored build, dependencies or demo environment. The batch launcher installed packages, built the app and served a new disposable SQLite workspace. The release script used a separate PostgreSQL container with temporary memory-backed data, a generated password including an encoded character and three dedicated databases. Cleanup stopped the test container. No existing application schema, key or database volume was migrated or reset.

| Check | Observed outcome |
| --- | --- |
| Backend unit and API suite | 157 passed, no skipped cases. Includes two PostgreSQL migration and concurrent workflow cases. |
| Offline evaluation tests | 10 passed, including exact metric checks, denied manifests and generated external fixtures. |
| React client tests | 27 passed across three files. |
| Existing Playwright suite | 11 passed, covering PostgreSQL-backed workflows, stale requests, conflicts, role restrictions, retry, deletion and three viewport widths. |
| Windows launcher walkthrough | 1 passed, covering six scenarios, aggregate export, actual role denial and desktop/tablet/mobile navigation. |
| Build and static checks | TypeScript project build, Vite production build, Oxlint, pip check and Compose configuration passed. |
| PostgreSQL | Fresh install and seeded 0003 upgrade reached 0007. Prior schema returned 503, offline SQL rendered, schema drift checks passed and old ciphertext remained readable. |

**206 automated tests passed** across the four suites. The backend emitted one Starlette deprecation warning about the HTTPX TestClient adapter. No warnings were suppressed for the combined run.

## Reproduce

In a fresh Windows checkout install Python 3.13, Node 22.18 with npm, Chrome and Docker Desktop with Linux containers. Run `.\Start-Demo.bat` once and stop it with Ctrl+C. Then run `.\Test-Project.ps1` at the root. The script prefers `.venv` if present, otherwise `.demo-env`. It installs no software system-wide. Use a working npm dependency tree or start from a clean clone.

For a quick check without Docker, run `..\.demo-env\Scripts\python.exe -m pytest -q` from `backend`. Without the dedicated test URL, the two PostgreSQL scenarios skip. From `frontend` run `npm.cmd test`, `npm.cmd run lint`, `npm.cmd run build` and `node --test e2e/demo.mjs`. The isolated browser database suite requires the release script or appropriately prepared empty PostgreSQL test databases.

## Browser inspection

Reviewed synthetic captures of the landing page, sign-in, overview, registration, enrollment, both processing samples, review and comparison, records, analytics, history, administration, status and walkthrough. Chrome checks covered 1440, 1360, 768 and 390 pixel widths across the two suites. The launcher test suppressed external browser opening and drove the printed URL directly. The normal desktop browser handoff was not separately checked. Selected real application captures are linked from the [README](README.md), [demo](DEMO_GUIDE.md) and [algorithm](ALGORITHM_EXPLANATION.md).

Issues corrected during verification included a React key collision that left controls covered after navigation, serialization of nonempty overview rows, SQLite timestamp interpretation and the PostgreSQL image's transient bootstrap process. All original test cases were retained.

## Synthetic evaluation only

Seed 42, 12 gallery captures, 15 probes, threshold 0.30. Two local runs produced byte-identical `metrics.json` files. In the later run all 27 images processed. There were 180 scored pairs and no comparison failures.

| Metric | Observation |
| --- | --- |
| Conditional FMR | 1 qualifying impostor pair out of 168 |
| Conditional FNMR | 0 nonqualifying genuine pairs out of 12 |
| FPIR | 0 false identifications in 3 nonmated searches |
| Rank-one FNIR | 0 misses in 12 mated searches |
| Interpolated EER | 0 on these synthetic scores at their empirical crossing |
| Measured comparison time | 581.9 ms total, 3.23 ms per scored pair on this run |

The empirical crossing uses a sweep. Its value need not equal the errors at the fixed application cutoff. The small sample and shared gallery prevent generalization. Timings are environment-specific. No real subjects, private datasets, deployment performance study, independent security assessment or election validation were included.
