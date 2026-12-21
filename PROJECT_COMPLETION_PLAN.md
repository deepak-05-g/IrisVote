# IrisVote project completion plan

**Audit date** 6 December 2026 · **Baseline** `main` at `4461fe0`

IrisVote already supports the core academic demonstration. A fictional registration can receive an encrypted iris enrollment, generate a potential duplicate alert, and reach an officer for human review. An administrator can remove the enrollment and its live match data while preserving the registration and the restricted review archive. The main completion work is to tighten access and data collection, make matching and review consistent under retries and concurrent changes, and verify the browser workflow. Biometric performance evaluation belongs in a separate, offline research module.

Preserve the React layout, typography, styling, navigation and implemented workflows. Retain React, TypeScript, FastAPI, OpenCV, NumPy, PostgreSQL, SQLAlchemy, Alembic, JWT, Fernet and Docker Compose. Use additive schema changes when needed, keep the existing records, database volume and working encryption key, and run demonstrations on loopback using fictional records and generated images. Human review is the endpoint of the workflow. Polling verification, voting, live capture, real voter collection and automated registration decisions are outside the project objective.

## Security and privacy implementation status

**6 December 2026 · Stage 1 implemented.** The intake permissions, resource limits, privacy controls and local workflow below supersede the corresponding baseline findings. The feature inventory and audit measurements farther down record the starting point.

| Control | Implementation and evidence |
| --- | --- |
| Intake and investigation access | ADMIN and REVIEWER can use registration and manual enrollment within the shared local synthetic workspace. VIEWER retains read-only investigation access. Research import and settings require ADMIN, with import disabled until an approved dataset code is configured. Backend tests cover anonymous requests, denied roles, allowed actions, token revocation and research-mode gating. The browser uses the same role matrix and clears its in-memory session on reload, expiry or HTTP 401. |
| Data minimization | Registration accepts only the synthetic ID and generates the required legacy fields. The picker returns references and synthetic IDs. Enrollment responses omit the original image, templates, masks, filenames and research provenance. Imports require a configured dataset code and a fixed-format project pseudonym. The browser can generate registration IDs and a synthetic iris image locally. |
| Upload and matching limits | The API authorizes the multipart routes before parsing, accepts one file, caps the file at 10 MiB and the body at 12 MiB, limits multipart fields by route and caps each field at 256 bytes. The multipart deadline is 15 seconds. PNG/JPEG structural and dimension checks precede a single OpenCV decode, with decoded dimensions checked again. Two per-process slots cover uploads and matching retries, and each matching run allows up to 100 candidate templates. Excess gallery size yields an explicit matching failure while preserving the enrollment. |
| Error redaction and dependencies | API validation omits submitted values and field names, application errors use fixed messages, SQLAlchemy hides parameters and Uvicorn raw access logging is suppressed. The vulnerable pins identified in the delivery audit were replaced across the API, multipart parser, JWT, cryptography, dotenv and test runner. `pip-audit` and `npm audit` reported no known findings for the resolved test environment at verification time. |
| Original images and deletion | Generated PNG/JPEG tests verified one decode, closure and removal of temporary spools on success, rejection and streamed size overflow, and clearance of the decoded grayscale buffer. Admin deletion tests verified removal of the live enrollment, ciphertext, comparisons, alerts and research references, with the registration and restricted audit history preserved. A second delete leaves the audit record count intact. Ordinary page loads served the original fonts locally. |

### Verification after implementation

| Check | Initial audit | Security phase |
| --- | --- | --- |
| Backend automated cases | 93 passed | **119 passed** including two cases on disposable PostgreSQL 16.16 databases. The fresh migration and seeded `0003` upgrade both reached head with no reported schema drift. |
| Frontend automated cases | 7 passed | **11 passed**. Lint and the TypeScript/Vite production build also passed. |
| Browser | Pending | The built frontend passed a loopback Chrome smoke test with anonymous and viewer gates, reviewer registration and generated enrollment, duplicate review, approved administrator import and deletion, reload sign-out, and local font delivery. The browser used its own disposable PostgreSQL database and only synthetic fixtures. |
| Dependencies and Compose | Compose configuration passed | `pip check`, `pip-audit`, `npm audit` and `docker compose config --quiet` passed. Docker runtime was unavailable. Existing credentials, database records, volumes and database encryption keys were preserved. |

The backend suite emitted deprecation warnings for the Starlette HTTPX test adapter and Alembic's path separator configuration. Synthetic workflow and deletion checks completed successfully.

### Added automated coverage

- Intake and deletion-audit route matrices for anonymous callers and VIEWER, successful ADMIN/REVIEWER intake, research-mode and dataset checks, and registration data minimization.
- Pre-decode size rejection, accepted synthetic PNG/JPEG with one decode, truncated images, form and file-count limits, streamed body caps, read deadline, slot recovery, responsiveness during a blocked decode and an explicit gallery-limit outcome.
- Sanitized validation, decoder errors and access logs, temporary spool cleanup, and research enrollment deletion with limited archive contents.
- Fresh and seeded disposable PostgreSQL upgrades with schema drift checks, encrypted template compatibility with the existing schema, authorized synthetic workflow and audit preservation. These two cases run when `IRISVOTE_POSTGRES_TEST_URL` points to the dedicated empty test databases described in the README.
- Client checks for loopback API configuration, bearer headers, protected routes, removal of local filenames from upload payloads and role-denial handling.

### Remaining work and operating limits

- The intake role grants access to the shared local workspace. Individual record ownership and multi-tenant isolation are outside this prototype.
- Upload and login limits are process-local. File validation checks structure and bounds. It cannot determine the origin of an iris image. Use generated images for demonstrations and follow the approved research protocol for controlled imports.
- The existing retry/review evidence lifecycle, cross-transaction races and surviving matching-state reconciliation remain in Stage 2. The existing deletion archive retains authorized review text. Scheduled retention, physical erasure and backup policy remain operational work.
- The synthetic fixtures verify processing and workflow behavior. The separate evaluator, authorized dataset evaluation and threshold calibration remain pending.

### Files changed in this phase

- Root · `.env.example`, `README.md`, `PROJECT_COMPLETION_PLAN.md`.
- Backend · `backend/requirements.txt`, `backend/app/{auth,config,main}.py`, `backend/app/database/session.py`, `backend/app/iris_engine/{image_headers,processing}.py`, `backend/app/routes/{biometric_work,duplicate_detection,iris_enrollments,registrations}.py`, `backend/app/schemas/{iris_enrollment,registration}.py`, `backend/app/services/{iris_enrollments,iris_matching}.py`.
- Backend tests · `backend/tests/{conftest,test_biometric_data_security,test_iris_enrollments,test_iris_matching_workflow,test_officer_dashboard,test_postgres_privacy_workflow,test_privacy_boundary,test_registrations,test_release_readiness,test_workflow_integration}.py`.
- Frontend · `frontend/vite.config.ts`, `frontend/src/{App.css,App.tsx,main.tsx}`, `frontend/src/components/{LocalLink,OfficerAccess}.tsx`, `frontend/src/components/ui/button.tsx`, `frontend/src/pages/{DuplicateReview,IrisEnrollment,Register}.tsx`, `frontend/src/lib/{api,api.test,config,syntheticIris}.ts`.
- Bundled fonts · `frontend/src/assets/fonts/{dm-mono-latin-400-normal.woff2,dm-mono-latin-500-normal.woff2,manrope-latin-wght-normal.woff2}` and `frontend/public/fonts/{DM-Mono-OFL.txt,Manrope-OFL.txt}`.

## Stage 2 implementation status

**6 December 2026 · Data integrity and review consistency implemented.**

| Problem | Resolution |
| --- | --- |
| Same-status decisions could overwrite each other | Review PATCH requires the revision the officer inspected. A committed change advances the revision and appends one history row in the same transaction. Stale or superseded reviews return 409. The dashboard reloads evidence and never resubmits the draft automatically. |
| Matching retries rewrote evidence and committed an in-progress state | PostgreSQL uses a transaction-scoped advisory lock across matching, review, deletion and account mutations. Matching publishes a completed set in one transaction. Identical evidence reuses the current alert. Changed or disqualified evidence supersedes it, preserving the earlier thresholds and decisions. Failed domain scans expose their completed comparison count with no current ranked list. Database errors roll back the attempted publication. |
| Repeated or outdated administrative operations could change newer state | Officer PATCH requires an account revision. Mutations recheck session revocation after obtaining the write lock. Unique usernames and synthetic IDs prevent duplicate creation. Deletion remains a single transaction and a repeat returns 404, preserving the original audit event. |
| Deletion could race with publication or leave misleading matching status | Deletion removes current and superseded comparison artifacts for the deleted enrollment. Surviving affected queries return to the enrolled state for retry. Review decisions and notes survive in the restricted deletion archive, which excludes scores, thresholds, codes, masks and originals. The same enrollment reference cannot be restored by retry. Biometric operations leave registration status independent. |

### Migration and retention

Apply `20261206_0006` with `python -m alembic upgrade head` after stopping old API workers and before restarting the updated API and frontend. It adds alert revisions, the superseded timestamp, and a nullable failed-comparison count. A partial unique index replaces the older pair-wide uniqueness constraint. Existing evidence and audit rows are preserved and existing alerts start at revision 1. The migration resets interrupted legacy `MATCHING` states. The downgrade refuses to restore the old constraint if historical versions would violate it. Deployment to the existing database remains an operator action.

Historical alert versions retain the minimum comparison values needed to understand their prior decisions while the related enrollments remain live. A biometric deletion removes those values along with the related ciphertext and retains the existing restricted, score-free archive. Use fictional review notes and keep the established record and backup retention rules. Stage 2 adds no biometric payload storage or new recognition capability.

### Added and expanded tests

- PostgreSQL races with separate requests and sessions cover duplicate registration, same-status review, simultaneous re-matching, deletion versus review and matching, and account updates with the same revision.
- Generated fixtures cover retry history, duplicate submissions, archive minimization, deleted identifier reuse, partial comparison counts, and failed commits for review, matching and deletion.
- The seeded upgrade checks legacy ciphertext, alert evidence, review history and recovery of an interrupted matching state. The fresh database also runs the migration and schema drift check.
- Frontend tests verify submission of both revision values, conflict responses, evidence reload without mutation replay and a disappeared alert. Stage 1 access and privacy cases remain in the full suite.

### Stage 2 verification

| Check | Stage 1 | Stage 2 |
| --- | --- | --- |
| Backend | 119 passed | **125 passed** with the two disposable PostgreSQL 16.16 scenarios enabled. |
| Frontend | 11 passed | **14 passed**. Frontend lint and production build passed. |
| PostgreSQL migrations | Fresh and seeded schemas reached Stage 1 head | Both reached `20261206_0006` and passed schema drift checks. Offline upgrade SQL rendered successfully. |
| Browser | Loopback Chrome smoke passed | Loopback Chrome smoke passed through role gates, synthetic registration and enrollment, review, authorized import and deletion. Browser conflict handling was additionally covered by the frontend tests and concurrent API tests. |

All verification used disposable databases, generated images and fictional accounts. The existing database, volumes and keys were preserved.

### Stage 2 files

- Root · `README.md`, `PROJECT_COMPLETION_PLAN.md`.
- Backend · `backend/alembic/versions/20261206_0006_review_evidence.py`, `backend/app/auth.py`, `backend/app/database/workflow_lock.py`, `backend/app/models/{iris_enrollment,iris_match}.py`, `backend/app/routes/{authentication,biometric_data,duplicate_detection,iris_enrollments,officers,registrations}.py`, `backend/app/schemas/{duplicate_detection,officer}.py`, `backend/app/services/{biometric_deletion,iris_enrollments,iris_matching}.py`.
- Tests · `backend/tests/{test_biometric_data_security,test_iris_matching_workflow,test_officer_authentication,test_officer_dashboard,test_postgres_privacy_workflow,test_review_consistency,test_workflow_integration}.py`.
- Frontend · `frontend/src/components/OfficerManagement.tsx`, `frontend/src/pages/DuplicateReview.tsx`, `frontend/src/lib/{api,api.test}.ts`.

### Remaining limitations and next stage

- PostgreSQL serializes related writes across the shared prototype workspace. SQLite covers functional behavior only. The two-request admission limit and bounded gallery still apply, and this implementation has not been load-tested for larger workloads.
- Uploading the same image again remains a distinct enrollment attempt. Stable request receipts for uploads and transport-failure recovery beyond this stage are open. The registration and account uniqueness contracts return a conflict for a duplicate create rather than replaying the original response.
- Old review rows can only retain the evidence present when the migration runs. Earlier values overwritten before Stage 2 cannot be reconstructed. Scheduled retention and physical erasure from backups remain separate operational work.
- **Next development stage** Stage 3, browser workflow reliability, including broader stale-request coverage, paging and repeatable local browser testing.

## Stage 3 implementation status

**6 December 2026 · Browser workflow reliability.**

| Problem | Resolution |
| --- | --- |
| Requests could finish after a newer filter, page, selection or session | Read requests are keyed to their current view and use abort signals. Navigation, sign-out, or a changed query prevents late responses from rendering. Forms use a synchronous in-flight guard, including against two submits before React renders the disabled state. |
| The registration picker was unbounded and queue/history controls could skip or duplicate entries after inserts | Registration search, enrollment history, investigation queue, review history, and both administrator audit lists use bounded cursor pages. The queue uses the selected sort with an ID tie-breaker. A removed queue anchor offers a first-page reload. Filter and paging preferences persist in the current officer session's memory. |
| Loading and transport failures could be mistaken for an empty feed or a safe resubmit | Workspaces distinguish pending, empty, and error states. The API client renders fixed browser-safe guidance for 401, 403, 409, 413, 422, 429 and server failures. Interrupted reads can be reloaded. Matching can be inspected without triggering another run, and a saved enrollment remains visible when matching fails. |
| Conflicts could leave old details or cause accidental repeated decisions | Review conflicts reload current evidence and preserve the unsent draft. A deleted alert clears its detail. Retry and deletion invalidate affected dashboard views. No mutation is automatically replayed. Logging and persistence tests use disposable browser sessions. |
| Built deep links and mobile controls needed repeatable verification | Loopback Vite preview proxies API requests to the local FastAPI server. Navigation moves keyboard focus to the new page heading, existing controls remain labelled, and dashboard inputs constrain their width on small screens. |

### Added tests and local requirements

- Backend registration paging under a concurrent insert, including search and viewer authorization. The existing fresh and seeded PostgreSQL integration scenarios continue to check Stage 2 migrations and write consistency.
- Frontend tests for fixed HTTP error messages, redaction, cursor and abort forwarding, and the existing revision conflict behavior.
- Chrome tests use an isolated migrated database and generated fixtures. They cover authorization and keyboard login/logout, synthetic registration including validation/duplicate errors, generated enrollment and JPEG preview replacement, potential duplicate review, a real concurrent revision conflict, matching status and retry, pagination/filter restoration, rapid navigation, expired session, invalid/oversized image selection, admin deletion, interruption recovery and three viewport widths.

Stage 3 requires no new migration. The existing `20261206_0006` migration is still required. The repeatable browser suite uses Playwright Core, installed Chrome, the frontend production build, and an explicitly named empty PostgreSQL database on loopback. The test harness generates ephemeral secrets. Setup and command details are in the [README](README.md).

### Verification in the resumed environment

- **Backend:** **126 passed, 0 skipped**, including both fresh and seeded PostgreSQL workflow/migration cases. Five Alembic path-separator deprecation warnings were emitted.
- **Frontend:** **23 passed**; TypeScript/Vite production build and lint passed.
- **Playwright:** **11 passed, 0 failed**, using the built frontend, installed Chrome, and only generated/synthetic fixtures. Coverage included protected route access, registration/enrollment, matching and review conflicts, paging, delayed requests, expiry, failure recovery, deletion, and desktop/tablet/phone layouts.
- **PostgreSQL and migrations:** A separate `postgres:16-alpine` container used loopback port `55432` and tmpfs storage, with no persistent volume. The `irisvote_security_test_fresh`, `irisvote_security_test_seeded`, and `irisvote_browser_test` databases each reported `20261206_0006`. The fresh and seeded databases were migrated by the backend integration tests; the browser database was migrated by the browser fixture server.
- **Docker and isolation:** Docker Engine 29.5.3 was reachable. Existing IrisVote, dsa-quest, and other listed containers/volumes were inspected and left untouched. Compose inspection confirmed the existing `irisvote-postgres-1`; the test database was not connected to its port 5433 or `irisvote_postgres_data` volume. After verification, the temporary test container was removed, port 55432 was closed, and the temporary environment file and process-local test URLs were absent.
- **Stage 3 verification is complete** for the documented automated matrix. This did not test physical devices, other browser engines, assistive-technology conformance, or production-scale PostgreSQL load.

### Stage 3 files

- Root · `README.md`, `PROJECT_COMPLETION_PLAN.md`.
- Backend · `backend/app/routes/{biometric_data,duplicate_detection,iris_enrollments,officers,registrations}.py`, `backend/tests/{browser_server,test_browser_pagination}.py`.
- Frontend · `frontend/{package.json,package-lock.json,vite.config.ts}`, `frontend/e2e/browser.mjs`, `frontend/src/{App.css,App.tsx}`, `frontend/src/components/{BiometricDataDeletion,OfficerAccess,OfficerManagement,PageControls}.tsx`, `frontend/src/lib/{api,api.test,workflow}.ts`, `frontend/src/pages/{DuplicateReview,IrisEnrollment,Register}.tsx`.

### Remaining limitations and next stage

- Aborting a browser request prevents its response from changing the interface. A write that reached the server may still commit. Read the current record or history before repeating a write after a lost response.
- Cursor pages reflect the current authorized data, so concurrent status changes can move records between filters. Filters and page positions reset on sign-out or full reload. The test matrix covers desktop Chrome with desktop, tablet and phone viewport sizes. Physical devices, other browser engines and assistive technology audits remain unverified.
- **Next development stage:** Stage 4, iris-engine regression coverage and algorithm versioning. Keep generated fixtures, and do not infer real-world biometric performance from these workflow tests.

## Audit scope and verification

Reviewed the tracked frontend and backend, including entry points, pages, components, styles, API calls, validation, tests and fixtures, plus ORM models, services, migrations, runtime configuration, Compose, dependency manifests and the README. This audit produced this plan as its only repository deliverable. Executable checks used disposable copies, test-only environment values and generated data.

| Check | Result and limits |
| --- | --- |
| Backend suite | **93 passed** with Python 3.13.7, FastAPI 0.118.0, Starlette 0.48.0, OpenCV 4.12.0 and NumPy 2.2.6. The suite creates the schema from ORM metadata in memory using SQLite. One Starlette/AnyIO deprecation warning appeared. Python compilation and `pip check` passed. |
| Frontend suite and build | **7 passed** across two Vitest files using Node 22.18.0. Lint and the TypeScript/Vite production build passed. The tests cover an SSR notice and mocked API responses. Browser interactions and live frontend-to-API transport still need a dedicated run. |
| Synthetic iris engine | Four supplemental checks passed. They asserted known pupil and iris geometry, nonconcentric polar sampling, both Gabor phase signs against an independent calculation at selected interior samples, and exact masked matching arithmetic. See the fixture details below. |
| Alembic | One linear chain: `20261107_0001 → 20261202_0002 → 20261202_0003 → 20261202_0004 → 20261202_0005`. The PostgreSQL offline upgrade SQL rendered successfully. An empty PostgreSQL 16.16 database upgraded to head. A second database populated at `0003` upgraded to head and preserved fictional registrations, byte-identical Fernet tokens and the legacy review with a nullable officer reference. `alembic check` reported no new upgrade operations on either database. |
| API, roles and persistence | FastAPI TestClient used the real session dependency and the migrated PostgreSQL schema. Verified readiness, JWT login and identity for all three roles, required dashboard authentication, viewer read-only access, duplicate synthetic ID handling, generated PNG enrollment, an exact-image alert, review and stale-status conflict, token revocation on logout, administrator deletion, archive retrieval and decryption of the surviving enrollment. Both registrations retained their original status. This was a sequential in-process API smoke test. |
| Compose and existing environment | `docker compose config --quiet` passed with a disposable configuration password. The Docker engine was unavailable, so the PostgreSQL checks used portable binaries in a disposable cluster bound to `127.0.0.1`, which was shut down after the checks. The existing database and container were not opened. Their migration state and current port bindings remain unverified. The README records an older wildcard binding, and the current Compose file specifies a loopback binding for newly created containers. |

### What the synthetic fixtures established

| Module | Evidence |
| --- | --- |
| Segmentation | The generated 320 × 320 PNG has an iris centered at (160, 160), with intended pupil and outer radii of 34 and 96 pixels. Detected centers were within 3 pixels per axis. The pupil and outer radius met 3- and 5-pixel tolerances respectively. The suite also exercises missing pupil, low contrast, unreadable input and JPEG. |
| Normalization | A separate artificial gradient with prescribed nonconcentric circles produced a 64 × 256 strip. Angular orientation and radial interpolation agreed with expected pixel values at the inner, middle and outer rows and all four cardinal angles within interpolation tolerance. |
| Feature encoding | Reprocessing the same PNG produced identical packed code and mask. Each is 4,096 bytes for two 64 × 256 bit planes. Both mask planes agreed, their mean agreed with the reported valid fraction, and sampled interior signs agreed with independently computed even and odd Gabor responses. Existing cases cover reflection masking and feature extraction failure. |
| Matching | The existing tests exercise identical templates, a different synthetic texture, packed-template rotation, masked bits and incompatible inputs. An independent packed fixture shifted the candidate by +8 columns and recovered −8. It returned exactly 40 differing bits out of 2,048 common valid bits, ignored differences outside the mask, and rejected 2,047 common valid bits. These are fixture assertions with known answers. |

The generated fixtures establish software behavior. The audit produced no biometric recognition accuracy, error rates, operating threshold or latency estimates. The configured `0.30` distance threshold remains provisional. An exact replay producing distance zero demonstrates repeatability for that input. The repository's synthetic texture variants and packed-code rotations also serve as fixture cases.

## Functionality inventory

| Area | Implemented | Partial or missing |
| --- | --- | --- |
| Landing and registration | Prototype notice, navigation, fictional registration form, unique synthetic IDs, persisted `PENDING_REVIEW` status and duplicate-ID response. [Landing](frontend/src/App.tsx) · [Form](frontend/src/pages/Register.tsx) · [API](backend/app/routes/registrations.py) | The UI requests identifying-shaped fields and the server accepts arbitrary values with the right format. A synthetic-by-default workflow, access-scoped picker and aligned date/text validation are missing. Polling is a disabled placeholder outside the objective. |
| Enrollment and research import | Left/right PNG or JPEG, manual and single-image research source, object-URL preview, persistence of failed processing attempts, quality/history, saved-enrollment recovery on matching failure and encrypted template/mask. [Page](frontend/src/pages/IrisEnrollment.tsx) · [Routes](backend/app/routes/iris_enrollments.py) · [Service](backend/app/services/iris_enrollments.py) | Provenance is caller-supplied metadata with no authorization enforcement. The upload and reads lack role or per-record scope. Request cancellation and stale preview/history handling are incomplete. |
| Iris processing | Grayscale decode, dark pupil contour, Hough outer boundary, rubber-sheet resampling, intensity-based validity mask, quadrature Gabor code and quality indicators. [Engine](backend/app/iris_engine/processing.py) | Circular geometry, border handling and occlusion robustness need controlled fixtures. No eyelid/eyelash segmentation, liveness assessment, or independently validated quality operating point. |
| Matching and review | Same-eye 1:N scan across other registrations, ±8-column masked comparison, best candidate per registration, persisted pair results and alerts, role-gated retry, queue, statuses, audit history and side-by-side synthetic records. [Matcher](backend/app/iris_engine/matching.py) · [Service](backend/app/services/iris_matching.py) · [Routes](backend/app/routes/duplicate_detection.py) · [Dashboard](frontend/src/pages/DuplicateReview.tsx) | Matching/review evidence can diverge after reruns. Concurrent retry, deletion and review lifecycle rules need definition. Retry requires a typed enrollment ID; the UI only renders counts even though the API supplies authorized ranked results. |
| Officer access | Argon2id passwords, HS256 JWTs with expiry, DB-checked token version and active role, memory-only client token, bootstrap CLI, role/status management and audit history. [Auth](backend/app/auth.py) · [Token handling](backend/app/security.py) · [Accounts API](backend/app/routes/officers.py) · [Accounts UI](frontend/src/components/OfficerManagement.tsx) | In-process throttling and concurrent revocation need hardening. Password reset/account recovery and failure visibility beyond generic messages are missing. The read-only dashboard role currently receives full alert/detail payloads and review text. |
| Privacy and operations | Fernet ciphertext at rest, protected deletion/audit APIs, offline rotation command, generic API errors, startup validation, health endpoints, CORS, request caps and loopback Compose configuration. [Deletion](backend/app/services/biometric_deletion.py) · [Privacy UI](frontend/src/components/BiometricDataDeletion.tsx) · [Startup](backend/app/main.py) · [Compose](docker-compose.yml) | No retention policy enforced by the app. Audit notes and dataset references can retain identifying text. Readiness checks connectivity only. The frontend uses remote fonts, and its production same-origin fallback needs a local routing setup. Compose manages PostgreSQL only. |
| Research and repeatable release | Generated iris and API fixtures are already present, with development instructions and a five-revision migration chain. [Backend tests](backend/tests) · [Frontend API tests](frontend/src/lib/api.test.ts) · [Migrations](backend/alembic/versions) | Missing a separate evaluator, subject-disjoint protocols, benchmark reporting, committed PostgreSQL integration coverage and a real browser test. Dataset import feeds the demonstration workflow and cannot substitute for an evaluation protocol. |

## Prioritized findings

Priority reflects impact on a private, synthetic-only demonstration. Findings below are from source review unless tied to an executed check.

| Priority | Finding | Effect and source |
| --- | --- | --- |
| P0 | Registration and enrollment trust boundary | Registration list/create, manual upload, research import, enrollment history and enrollment status have no auth guard. The list returns synthetic IDs and names, and enrollment responses reveal operational metadata by numeric ID. Research provenance labels are self-declared. Names, addresses, dates and optional contact values may be real despite the synthetic ID pattern. CORS is a browser-origin control. Scope these operations and move the default demo to generated fictional data. [Registration routes](backend/app/routes/registrations.py) · [Enrollment routes](backend/app/routes/iris_enrollments.py) |
| P0 | Upload processing and dependency exposure | The asynchronous upload handler performs two image decodes and invokes synchronous OpenCV, SQLAlchemy and matching on the event-loop thread. Dimensions are checked after the first decode. Body byte limits do not by themselves bound decoded pixels, CPU time or concurrent work. The resolved `python-multipart==0.0.20` and `starlette==0.48.0` are in affected ranges of upstream parser availability advisories. Coordinate the FastAPI/Starlette upgrade because FastAPI 0.118.0 requires Starlette below 0.49. Audit the full resolved dependency tree when implementing this stage. [Upload path](backend/app/routes/iris_enrollments.py) · [Decoder](backend/app/iris_engine/processing.py) · [Multipart advisory](https://github.com/Kludex/python-multipart/security/advisories/GHSA-mj87-hwqh-73pj) · [Starlette advisory](https://github.com/Kludex/starlette/security/advisories/GHSA-82w8-qh3p-5jfq) |
| P0 | Retry changes evidence attached to existing reviews | A rerun updates qualifying alerts in place, including the candidate enrollment, score and threshold, even after review. If an existing candidate no longer qualifies, the live alert can remain while matching reports no potential match. The current `expected_status` precondition cannot detect changes to evidence or another same-status review note. [Matching service](backend/app/services/iris_matching.py) · [Review route](backend/app/routes/duplicate_detection.py) |
| P1 | Matching and deletion can disagree | Matching commits `MATCHING` before doing the work and has no claim or lease. Overlapping attempts can race to create rows and publish status, and interruption can leave `MATCHING` indefinitely. Deletion removes results and alerts but does not reconcile the matching state of surviving query enrollments. Removing a candidate can leave a surviving enrollment reporting review required with zero potential matches. One bad or low-overlap candidate currently aborts the whole scan. [Matching service](backend/app/services/iris_matching.py) · [Deletion service](backend/app/services/biometric_deletion.py) |
| P1 | Long scans and ambiguous write outcomes | Candidate templates are loaded together, compared serially, and existing result writes use per-pair lookups. Persisting all comparisons and using unbounded list responses grows work and retention with the dataset. Registration, enrollment, review and deletion also have post-commit work that may fail after state was saved. A retry can then duplicate an attempt or confuse the operator. [Matching service](backend/app/services/iris_matching.py) · [Enrollment service](backend/app/services/iris_enrollments.py) · [Registration route](backend/app/routes/registrations.py) · [Review route](backend/app/routes/duplicate_detection.py) |
| P1 | Login concurrency and audit minimization | Login throttling checks and records failures separately around password verification. Its per-process, direct-client-address scope limits the guarantee under concurrent load or restart. Recheck authorization consistently at sensitive writes and test revocation using separate PostgreSQL sessions. Audit archives preserve free-text notes and record references. Fernet protects ciphertext integrity, but separate encrypted template and mask values are not bound to a record or field by this storage format. The offline rotation command depends on quiescing application writers. [Auth](backend/app/auth.py) · [Login/logout](backend/app/routes/authentication.py) · [Deletion](backend/app/services/biometric_deletion.py) · [Encrypted storage](backend/app/services/iris_enrollments.py) |
| P1 | Frontend can show stale or misleading state | File preview callbacks have no selection identity. A late decode can replace a newer file selection or leave a pending object URL unrevoked on unmount. Changing the registration while uploading can append an enrollment to the wrong visible history, and a late history load can overwrite it. A registration-list failure also falls through to the empty prompt without rendering its error. Dashboard treats `MATCHING_FAILED` in a retry HTTP 200 response as a green success message. List pagination and selected details can go stale as entries change. [Enrollment page](frontend/src/pages/IrisEnrollment.tsx) · [Dashboard](frontend/src/pages/DuplicateReview.tsx) · [Retry route](backend/app/routes/duplicate_detection.py) |
| P2 | Frontend and API contracts differ | `parseApiResponse` rejects invalid JSON but casts any other successful JSON to the expected type. Registration contact number can be null in the API, while TypeScript models it as an optional string. The form compares birth date at local midnight with the current instant, so today's date can pass the UI when the server rejects it. Backend text minimums run before trimming, and the review note's message promises non-whitespace characters while the validator only trims the ends before counting. [API client](frontend/src/lib/api.ts) · [Registration page](frontend/src/pages/Register.tsx) · [Registration schema](backend/app/schemas/registration.py) · [Review schema](backend/app/schemas/duplicate_detection.py) |
| P2 | Local/private operation and schema configuration | `/health/ready` can return success with a reachable database that lacks the expected schema. An offline Alembic run with a percent-encoded disposable PostgreSQL password failed during ConfigParser interpolation before connecting. The frontend imports Google Fonts on page load. Its production default requires same-origin `/api` routing and a SPA fallback for deep links, while the checked-in Compose file starts only PostgreSQL. [Readiness](backend/app/main.py) · [Alembic configuration](backend/alembic/env.py) · [Frontend CSS](frontend/src/App.css) · [Frontend API config](frontend/src/lib/config.ts) |
| P2 | Engine assumptions can bias scores | The polar strip is periodic around the angular axis, while v1 mask erosion replicates borders and Gabor filtering uses OpenCV's default reflected borders. These operations treat the angular seam differently from the matcher's circular shifts. The chosen outer circle is checked for relative offset and radius but has no explicit annulus containment/frame coverage check. Sharpness is reported without a quality gate. Validate these properties with labeled fixtures before considering an algorithm version change. [Processing](backend/app/iris_engine/processing.py) · [Matching](backend/app/iris_engine/matching.py) |

## Development stages

### Stage 1 · P0 · Preserve a repeatable local baseline and close the privacy boundary

**Affected files**

`README.md`, `.env.example`, `docker-compose.yml`, `backend/requirements.txt`, `backend/app/config.py`, `backend/app/main.py`, `backend/app/middleware.py`, `backend/app/auth.py`, `backend/app/routes/{registrations,iris_enrollments,authentication}.py`, `backend/app/schemas/{registration,iris_enrollment}.py`, `backend/app/services/iris_enrollments.py`, `frontend/src/{pages/Register.tsx,pages/IrisEnrollment.tsx,lib/api.ts,App.css}`, existing readiness/access tests and a new disposable PostgreSQL test setup.

**Expected output**

A loopback-only demonstration using generated registrations and generated iris images by default. Define a narrow local operator identity for registration and enrollment that preserves the existing screens and workflows, then enforce the corresponding permission on API reads/writes. Keep protected officer functions under the existing role model. Require an explicit authorized research mode for the existing import function and accept only controlled, pseudonymous provenance. Minimize registration fields, responses and logs. Preserve existing columns and records, and populate required legacy fields with fictional defaults for the generated demo workflow. Define aggregate-only research artifact handling and a retention policy for operational metadata and audit notes. Preserve the fonts with approved local assets where licensing permits and preserve the layout.

Upgrade to a compatible patched FastAPI/Starlette/multipart set after reviewing the resolved dependency tree. Validate bounded image metadata before one OpenCV decode and enforce pixel limits again after decode. Keep synchronous decode and database work outside the event loop and place explicit bounds on concurrent uploads and comparisons. Authorize and reject unsupported content types before expensive parsing or processing where possible.

**Acceptance criteria**

- The route access matrix covers unsigned requests and each permitted role, with enrollment access scoped to the authorized record or workflow. Demo registration, left/right enrollment and authorized import remain reachable through the existing screens.
- A fresh demo uses generated fictional records. Sensitive values, uploaded image bytes, template bytes, tokens and research subject references are absent from ordinary responses, logs and exported demo artifacts. Tests cover both ordinary requests and safe failure responses.
- Ingress tests demonstrate accepted generated PNG/JPEG, defined file/total-body/field-count/pixel caps, stable errors, prompt scratch cleanup and responsive health checks while bounded synthetic processing runs. The resolved dependency set passes current advisory review and regression checks.
- The loopback port mapping is verified before any existing container is started. Fresh and upgraded disposable PostgreSQL schemas pass Alembic and the API smoke. No existing volume, key or record is modified by this stage's verification.

### Stage 2 · P0/P1 · Make matching, review and deletion consistent

**Affected files**

`backend/app/services/{iris_matching,iris_enrollments,biometric_deletion}.py`, `backend/app/routes/{duplicate_detection,iris_enrollments,biometric_data}.py`, `backend/app/models/{iris_enrollment,iris_match,biometric_audit}.py`, `backend/app/schemas/{duplicate_detection,iris_enrollment}.py`, `backend/alembic/versions/` if new columns or indexes are required, and PostgreSQL integration tests.

**Expected output**

A matching state and evidence contract covering each run, its outcome, comparison counts and unreadable or uncomparable candidates. Use a single-owner claim per enrollment with explicit recovery from interruption. Publish live results and alerts atomically. Preserve reviewed evidence and its audit history. A new run can supersede the current evidence while the past decision remains attributable to its original pair and threshold. Add a review revision precondition that changes when relevant evidence or a review changes, including same-status edits. Define what deletion invalidates and how surviving enrollment state is recalculated or marked for refresh. Use stable ordering, bounded candidate work and an explicit limit or paging contract for read results. Make saved outcomes distinguishable from pre-commit failures and safe for network retries.

**Acceptance criteria**

- PostgreSQL tests with separate sessions cover simultaneous retries, review versus retry, deletion versus matching, interruption and reattempt, and overlapping role/status changes. There is one authoritative run outcome, with no duplicate live artifacts or orphaned audit rows.
- A rerun with new evidence or a changed threshold cannot silently edit previously reviewed evidence. A stale review returns a conflict with no audit event. A fresh review appends exactly one event. All registration statuses remain independent of biometric outcomes.
- Deletion reconciles affected live results and surviving matching status. The restricted archive retains the required history without live scores, codes or masks, and repeated deletion creates no additional archive. Existing data remains readable with the existing key. A reviewed query with missing or invalid comparison material has a distinct incomplete/failure state with auditable counts.
- New migrations are additive, fresh and seeded upgrade checks pass, and query/work counts are exercised with a generated gallery that exceeds one page. Any retained comparison history has a documented purpose and retention policy.

### Stage 3 · P1 · Make the existing browser workflow reliable

**Affected files**

`frontend/src/pages/{Register,IrisEnrollment,DuplicateReview}.tsx`, `frontend/src/components/{OfficerManagement,BiometricDataDeletion}.tsx`, `frontend/src/lib/{api,config}.ts`, `frontend/src/main.tsx`, `frontend/vite.config.ts`, `frontend/src/App.tsx`, corresponding backend schemas and a browser integration suite.

**Expected output**

The current screens with predictable loading, error, empty, saved and retry states. Abort or ignore stale requests by selection and session. Close pending object URLs on replacement/unmount, capture form context when submitting, and keep a saved result attached to its registration. Align date-only rules, trimmed validation and structured API responses. Present a failed retry and its actionable status to the authorized officer. Refresh or invalidate details after review, retry or deletion. Page the queue and audit lists with stable ordering. Define one documented local serving path for a built frontend and the API, including deep links.

**Acceptance criteria**

- Browser tests cover create/duplicate/invalid registration, PNG/JPEG preview cleanup, fast file and registration switching, enrollment success and saved-but-unmatched, login expiry/revocation, role views, stale review recovery, paging, matching retry and deletion archive.
- Late responses from an old registration or officer session cannot populate current UI state. Correct processing and matching statuses are visible after a refresh, with HTTP/Pydantic errors rendered safely. The audit history and failed matching state are reachable without leaving the existing navigation.
- A built frontend passes the same synthetic workflow over loopback, including direct navigation to the three existing pages. The palette, typography, layouts and keyboard navigation remain recognizable, and the landing action uses one keyboard-focusable interactive element.

### Stage 4 · P2 · Add iris-engine regression coverage and version any algorithm changes

**Affected files**

`backend/app/iris_engine/{processing,matching}.py`, `backend/tests/{iris_fixtures,test_iris_processing,test_iris_matching,test_iris_matching_workflow}.py`, `backend/app/services/iris_matching.py`, `README.md`.

**Expected output**

A deterministic v1 regression set before exploring alternatives. Use labeled circles and annuli for geometry, periodic textures at the seam, decentered and clipped circles, pupil dilation, blur, glare, eyelashes/eyelid-like occlusions and controlled angular shifts. Distinguish geometric failures, mask area and insufficient comparison overlap. If investigation supports a fix that changes packed bits or score semantics, give it a new algorithm version and document comparator compatibility. Existing encrypted v1 templates retain their v1 comparator and reading path.

**Acceptance criteria**

- Reference assertions cover localization and normalization tolerances, both phase planes, mask support across the seam, deterministic ties, signed shift limits, expected masked distances and explicit failures. Generated image-space rotations are tested separately from packed-code shifts.
- Proposed changes have versioned fixture evidence and an offline comparison against v1. The API reports incompatible versions explicitly and preserves existing ciphertext. Threshold changes require a separate evaluation decision.

### Stage 4 implementation and verification

**Status: Complete.** The existing algorithm identifier and v1 numerical
behavior remain unchanged. `TEMPLATE_FORMAT_VERSION = 1` separately identifies
the packed two-plane, 64 x 256 Boolean layout (4,096 bytes each for template
and mask, most-significant-bit-first). Enrollment, comparison-result and
alert records persist both version identifiers, and API/client response types
expose the version metadata without exposing template or mask data. Matching
rejects an unsupported stored algorithm or format with
`INCOMPATIBLE_TEMPLATE` before decoding or publishing new comparisons and
alerts.

Alembic revision `20261206_0007` adds non-null format-version columns to
enrollments, comparison results and alerts with server default `1`. It is
additive and does not rewrite ciphertext or review evidence. The seeded
PostgreSQL upgrade verified byte-identical legacy ciphertext, version 1 on
legacy records and preservation of historical alert values and review notes.
An operator must run `python -m alembic upgrade head` before deploying this
schema-dependent application version; no existing application database was
migrated during this verification.

Regression tests use only generated images, hand-built arrays and fictional
database records. They cover byte-deterministic pipeline output, type/shape/
packing and distinct phase planes, known circle geometry and normalization
samples, pupil dilation, decentering, controlled blur, near-edge/clipped
circles, glare and eyelid/eyelash-like occlusions, image-space rotation versus
packed shifts, mask erosion at the angular boundary, malformed
arrays/geometry/packed lengths, exact overlap
floor and masked distances, stable shift ties and limits, invalid thresholds,
and fail-closed handling of an unsupported stored format. PostgreSQL tests
also verify the migration defaults and preserve legacy encrypted and review
evidence.

| Verification | Stage 3 baseline | Stage 4 result |
| --- | ---: | ---: |
| Backend | 126 passed, 0 skipped | **152 passed, 0 skipped**, including both disposable PostgreSQL migration/workflow cases |
| Frontend | 23 passed | **23 passed** |
| Playwright | 11 passed | **11 passed, 0 failed or skipped**, using the built frontend and synthetic fixtures |
| Frontend lint/build | Passed | **Lint and production build passed** |
| Focused iris regression | Not reported | **52 passed** |
| PostgreSQL/Alembic | Revision `20261206_0006` | PostgreSQL 16 fresh, seeded and browser databases all reached `20261206_0007`; `alembic check` passed |
| Docker/isolation | Temporary database cleanup verified | Docker Engine reachable; Compose configuration passed; only the temporary loopback/tmpfs PostgreSQL container was stopped and removed. Existing containers were unchanged and the temporary port was closed. |

The five Alembic path-separator deprecation warnings recorded at Stage 3 were
resolved by explicitly setting `path_separator = os` in `backend/alembic.ini`.
The full Stage 4 backend run emitted no warnings.

**Stage 4 files changed:** `README.md`, `PROJECT_COMPLETION_PLAN.md`,
`backend/alembic.ini`,
`backend/alembic/versions/20261206_0007_iris_template_format.py`,
`backend/app/iris_engine/processing.py`,
`backend/app/models/{iris_enrollment,iris_match}.py`,
`backend/app/routes/{duplicate_detection,iris_enrollments}.py`,
`backend/app/schemas/{duplicate_detection,iris_enrollment}.py`,
`backend/app/services/{iris_enrollments,iris_matching}.py`,
`backend/tests/{browser_server,iris_fixtures,test_iris_matching,test_iris_matching_workflow,test_iris_processing,test_officer_dashboard,test_postgres_privacy_workflow}.py`,
`frontend/src/lib/{api,api.test}.ts`, `frontend/e2e/browser.mjs`, and
`frontend/src/pages/DuplicateReview.tsx`.

The implementation remains a circular-boundary prototype with intensity
outlier masking, not a validated recognition system. It does not implement
eyelid/eyelash segmentation or liveness detection. The `0.30` matching
threshold remains provisional; synthetic regression results do not establish
real-world recognition accuracy. Only v1 is supported, and incompatible
versions intentionally fail closed. No real iris or voter data was collected.

**Recommended next stage: Stage 5, the separate offline evaluator.** Keep it
outside the application/database and use fixed-seed synthetic data first.
Any authorized dataset study needs documented permission, subject-disjoint
protocols and explicit error denominators before reporting empirical metrics
or changing the provisional threshold.

### Stage 5 · P2 · Build the separate biometric evaluator

**Affected files**

Proposed `research/iris_evaluation/{README.md,__main__.py,synthetic.py,manifest.py,protocol.py,metrics.py,report.py}` and `research/tests/`. The evaluator may call the existing pure iris-engine functions. Its entry point, data adapters, metrics and outputs live outside the web app.

**Expected output**

A local CLI that runs without a web server, application database, application encryption key or officer token. It accepts a generated corpus with a seed or an explicitly authorized, externally stored dataset with a pseudonymous manifest. Outputs are an aggregate report, a machine-readable metrics file and a reproducibility manifest. This work can start once the baseline algorithm and comparison rules are pinned.

**Acceptance criteria**

- A fixed-seed run has reproducible manifests, pair counts, failure reason counts and aggregate metrics. Synthetic outputs are labeled as fixture or simulation evidence. Unit tests verify metrics against hand-computed examples, with low-count or absent denominators shown explicitly.
- The evaluator refuses manifests that mix subjects across calibration and test, reuse captures across gallery/probe within a trial, or lack required eye-side and provenance metadata. The output directory contains no images, templates, subject-level scores or direct/pseudonymous subject identifiers by default.
- The evaluator cannot write to the application's database. An authorized dataset run records approval scope, protocol, version, counts, denominators, uncertainty, and restrictions before any empirical claim is made.

### Stage 6 · P2 · Verify the completed private demonstration

**Affected files**

`README.md`, `.env.example`, `frontend/.env.example`, `docker-compose.yml`, `backend/alembic/env.py`, `backend/app/main.py`, the committed test setup and the approved local serving configuration.

**Expected output**

A fresh-environment runbook and acceptance record covering isolated SQLite tests, real PostgreSQL migration and concurrency checks, frontend unit/build/lint, browser flow, synthetic iris fixtures and evaluator smoke. Make readiness verify the expected Alembic revision and pass encoded database URLs through migration configuration safely. Document the existing-key and volume preservation procedure, backup handling and evidence retention.

**Acceptance criteria**

- A clean local setup reaches readiness at the expected migration revision and runs the workflow from fictional registration to review and deletion through the browser. Seeded disposable upgrades verify existing-schema compatibility. A reachable database on an earlier revision returns a generic not-ready response, and a disposable URL with a percent-encoded password supports online and offline Alembic commands.
- The demonstration starts only on loopback, does not require third-party page requests during normal use, and preserves human review and the prototype notice. A release artifact names which evidence was measured and which checks are still pending.

## Missing test cases

| Area | Cases to add |
| --- | --- |
| PostgreSQL and migrations | Commit fresh and seeded prior-revision upgrade checks. Reflect named unique/check/FK constraints and verify FK actions, ciphertext preservation and index use where relevant. Exercise existing-schema readiness, password-encoded URLs, concurrent duplicate creation and explicit audit preservation across revisions. |
| Authorization and privacy | Full route and role matrix including registration, scoped enrollment/history and research-mode gating. Verify stale-token handling under concurrent role changes, bounded login verification, and privacy-safe response/log fields for errors and audit exports. Cover maintenance isolation with test keys only. |
| Ingress and failure recovery | File-byte and decoded-size boundaries, format mismatch, route-level streamed size handling, expected multipart structure, aborted upload cleanup, simultaneous normal uploads, lost response after a commit, repeat upload idempotency and saved-but-unmatched recovery. |
| Matching and state transitions | Duplicate retry races, stable ties, threshold change after a decision, replacing or deleting a best candidate, all candidates unavailable vs a partial scan, stale `MATCHING`, same-status concurrent review notes, and rollback while preserving prior published results. |
| Vision | Both radii and centers with tolerances, nonconcentric remap coordinates, bit order/phase sign and mask support, seam/shifts outside search, near-border and elliptical inputs, varied JPEG quality, and representative controlled blur, illumination, artifacts and occlusion. Promote the supplemental coordinate and bit arithmetic checks into the suite. |
| Client and browser | Typed success/error payload validation, null contact values, same-day input, failure vs empty lists, file selection/preview lifecycle, selection/session race handling, upload 422/503 with and without a saved result, stable paging, reviewer/viewer/admin controls, direct links and same-origin build integration. |
| Evaluation | Hand-calculated metric denominators with failures and empty strata, subject-disjoint splits, deterministic pair selection, gallery size/rank handling, fixed-threshold report generation and output sanitization. |

## Biometric research protocol

1. **Start with generated data.** Assign generated subjects independent texture seeds, with a separate identity per eye. Generate repeated captures from a fixed texture under controlled changes in pupil dilation, image-space rotation, center, scale, blur, glare, compression and occlusion. Keep labels for pupil/iris geometry and invalid regions. Use exact repeats and hand-built masks for engineering checks. Use generated variants to validate protocol and quantify behavior under explicitly defined simulations.
2. **Keep authorized data outside the demo.** A dataset adapter reads a manifest with pseudonymous subject ID, eye side, capture ID, session/sensor if supplied, and a path under an approved external root. Record the license version, institutional authorization, intended task, permissible preprocessing, reporting restrictions and retention/deletion scope. ND VII-Q R2 is a candidate for review, subject to written scope confirmation. The posted agreement uses face-recognition wording in the access clause and restricts modification and redistribution. Confirm intended iris experiments and any proposed transformations with CVRL before acquiring data. No dataset was acquired for this audit. [Notre Dame CVRL catalogue](https://cvrl.nd.edu/projects/data/) · [ND VII-Q R2 release agreement](https://cvrl.nd.edu/media/django-summernote/2022-06-20/1dd3e083-b3dd-4b2a-a4b4-b5a7b1dfedc9.pdf)
3. **Define the trial protocol in advance.** Split by subject so both eyes and every capture stay in the same partition. Use development/calibration subjects to select any threshold and lock it before the held-out test. Within held-out subjects use separate gallery and probe captures, preferably from separate sessions where the dataset permits. Use same-eye genuine comparisons from different captures and same-side impostor comparisons from different subjects. For 1:N, use both mated and nonmated probes, document gallery sizes and templates per registration, and reproduce the application's same-eye reduction to each candidate registration's best distance. Keep separate protocols for repeated-capture and cross-session comparisons.
4. **Report coverage and error denominators.** Record segmentation error and valid-mask overlap when ground truth exists, failure to acquire a usable template, failure to enroll, no-comparison counts and reason codes. Define pairwise FMR as qualifying impostor comparisons divided by scored impostor comparisons, and FNMR as nonqualifying genuine comparisons divided by scored genuine comparisons. Alongside those conditional rates, report acquisition and comparison coverage and the declared end-to-end treatment of failures. For 1:N, report the fraction of nonmated searches yielding any qualifying candidate (FPIR), and the fraction of mated searches failing to return the correct candidate within the specified rank and threshold (FNIR). Document how failed enrollment/probe attempts enter the end-to-end denominator. Report gallery size, candidate multiplicity, ROC/DET where counts support it, uncertainty with subject-level resampling and low-count strata. Use the NIST report as a terminology reference for 1:N metrics. [NIST IREX IX Part One](https://doi.org/10.6028/NIST.IR.8207)
5. **Capture reproducibility and limit exports.** Record the code revision, algorithm version, dependency versions, random seed, manifest digest, dataset version, split rules, pair counts, evaluation thresholds and hardware when timing is measured. Report stage timings separately for decode, feature extraction, comparison and I/O. Publish aggregate tables/plots only within the approved scope, with no small identifiable strata, raw biometric data or per-subject results. Until an authorized evaluation has run, leave real-data error rates and threshold recommendations unreported.

Completion requires a private, reproducible synthetic workflow and a separately runnable evaluation harness with clear evidence labels. Any measured recognition result belongs to the specified dataset, protocol and algorithm version.
