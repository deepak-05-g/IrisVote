# IrisVote

IrisVote is an academic prototype using synthetic voter registrations and iris
image processing. Stage 3 enrolls left/right synthetic or authorized research iris
images. Stage 4 compares same-eye templates and raises provisional potential
duplicate alerts for human review. It does not implement liveness detection or
voting, and it never automatically rejects a registration.

## Technology

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, and shadcn/ui
- **Backend:** Python, FastAPI, SQLAlchemy, Alembic, OpenCV, and NumPy
- **Database:** PostgreSQL
- **Infrastructure:** Docker Compose

## Project structure

```text
frontend/          React and TypeScript application
backend/app/       FastAPI application modules
backend/            Python dependencies and migration configuration
docker-compose.yml PostgreSQL development service
```

## Frontend setup

```powershell
cd frontend
npm install
npm run dev
```

The development server is available at `http://localhost:5173` and binds to
loopback. Manrope and DM Mono are bundled locally with their license notices.
[Manrope license](frontend/public/fonts/Manrope-OFL.txt) · [DM Mono license](frontend/public/fonts/DM-Mono-OFL.txt)

## Backend setup

Use Python 3.11 or newer. Create a virtual environment and install the dependencies:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --no-access-log --reload
```

The API is available at `http://localhost:8000`.
Liveness is `GET http://localhost:8000/health/live`; readiness is
`GET http://localhost:8000/health/ready`. `GET /health` remains a compatibility
alias for liveness.

Apply database migrations from the `backend` directory:

```powershell
python -m alembic upgrade head
```

The registration endpoint is `POST /api/v1/registrations`. ADMIN and REVIEWER
accounts can submit a `synthetic_voter_id` in the `IV-XXXXXX` format. The API
populates the legacy name, date and address columns using fictional defaults,
leaves contact empty, and stores the new application with `PENDING_REVIEW`
status. Duplicate IDs return `409 Conflict`. Registration listings return
only the numeric reference and synthetic ID.

## Iris enrollment (Stage 3)

Set an encryption key before running the API. For a fresh database, generate one once in a trusted
local environment, keep it in your untracked `.env`, and back it up securely;
losing it makes stored templates unreadable:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set `IRIS_TEMPLATE_ENCRYPTION_KEY` to that value. The value is a Fernet
URL-safe base64 key; do not commit it or regenerate it automatically. If this
setting is missing or malformed, enrollment fails closed with HTTP 503. Run the
migration using the database setup commands above:

```powershell
python -m alembic upgrade head
```

Keep the configured key for an existing database. Open
`http://localhost:5173/iris-enrollment` as an ADMIN or REVIEWER after creating a
synthetic registration. Choose **Use generated demo image** or select a
synthetic PNG or JPEG. Each upload accepts one file up to 10 MiB, with 128–4096
pixels per side and at most 16 million pixels in total.
The UI previews the image, allows left/right eye selection, reports processing
status and shows non-sensitive quality indicators. Raw images are not retained
in application storage or the database. Multipart parsing may temporarily spool
an upload to the operating system's temporary directory; system temporary-file
retention and access controls still apply. Multiple attempts per eye are
allowed. A failed segmentation is recorded as `FAILED` without a template.

### Biometric storage protection (Stage 7)

The existing template format is retained to avoid rewriting existing
enrollments. The maintained `cryptography` Fernet implementation provides
authenticated encryption (AES-128-CBC with HMAC-SHA256). Each template and mask
encryption uses a fresh random 128-bit IV; Fernet embeds that IV and its
authentication tag in the stored token, so no separate nonce column is needed.
Authentication fails closed if the token is changed, truncated, or opened with
the wrong key. The key is read from `IRIS_TEMPLATE_ENCRYPTION_KEY`, never stored
in the database, and is not generated at application startup. There is no
plaintext-storage fallback.

Original uploaded images are not stored in the database, application files, or a
static web directory. The API ignores the supplied filename, checks the
declared format against the image signature, inspects the encoded image
structure and dimensions, decodes the content once with OpenCV, and verifies
the decoded dimensions. The API checks upload role and research mode before
reading multipart data. It accepts up to four text fields, depending on the
route, with 256 bytes per text field, a 12 MiB total body cap, and a 15-second
multipart read deadline. Up to two upload or retry requests can hold processing
slots per process. Competing requests receive HTTP 429 and a retry delay. The
matching stage bounds its gallery at 100 candidate templates and records
`GALLERY_LIMIT` when the scan would exceed it.

The multipart parser can temporarily spool to the operating system's temporary
directory. IrisVote closes the spool before processing, cleans up rejected
or interrupted uploads, clears the grayscale buffer and overwrites its
mutable in-memory upload buffer as best-effort measures. The host controls
temporary storage, backups, permissions and cleanup policy.

The matcher decrypts templates only in the backend operation. It uses mutable
buffers and overwrites them after comparisons as a best-effort reduction of
plaintext lifetime. Python, OpenCV, NumPy, and the operating system may make
internal copies; this is not a guarantee of secure memory erasure.

Administrators can remove one enrollment's biometric data from the officer
dashboard. The API requires ADMIN authorization and a confirmation string of
`DELETE <enrollment-id>`. This deletes the enrollment row, ciphertext, related
match results, and duplicate alerts without deleting the voter registration.
Associated alert decisions and review notes are copied into a restricted
deletion-audit archive without match scores, thresholds, or templates; the
officer identity and deletion timestamp are retained. Repeating the deletion
returns `404` and does not create another event. No uploaded image file needs
deletion because originals are not persistently stored.

Deletion removes records from the active PostgreSQL tables but cannot guarantee
physical erasure from PostgreSQL write-ahead logs, filesystem snapshots, or
backups. Define and enforce suitable backup retention and access controls before
using sensitive data. This prototype does not implement per-record encryption
keys or cryptographic erasure.

Use fictional details in the live investigation and archive notes. Keep
operational and audit records only for the approved prototype study period
under restricted access. This version retains the audit history and provides
administrator deletion for individual live enrollments. Automatic expiration
of audit records and deletion from backups are separate operational work.

#### Fernet key rotation

Rotation is an explicit offline operation; it never creates or overwrites a key
automatically. Back up the database and current key securely, stop every API
instance, and leave the old key configured as `IRIS_TEMPLATE_ENCRYPTION_KEY`.
Generate a new Fernet key using the command above, then from `backend` run:

```powershell
python -m app.cli rotate-iris-template-key
```

The command prompts for the new key twice without echoing it and re-encrypts all
stored templates and masks in one database transaction. Any invalid old
ciphertext, invalid new key, verification failure, or database error rolls back
the operation. The command does not change `.env`; only after it succeeds,
replace `IRIS_TEMPLATE_ENCRYPTION_KEY` manually with the new key and restart the
API. Verify existing enrollments can still be matched before retiring the old
backup. If anything fails, keep the old key configured and restore the
pre-rotation database backup if needed. Never run rotation without a verified,
protected backup.

Admin-only deletion audit APIs are `GET /api/v1/biometric-deletion-events` and
`GET /api/v1/biometric-deletion-events/{id}`. The deletion endpoint is
`DELETE /api/v1/iris-enrollments/{id}/biometric-data`.
The additive `20261202_0005` migration creates deletion-audit tables only; it
does not rewrite or re-encrypt existing enrollment rows.

### Research dataset access and import

The official University of Notre Dame CVRL data catalogue lists the **ND
Variable Iris Image Quality Release 2 (ND VII-Q R2)** as 4,466 near-infrared
images from 203 distinct eyes and links a license agreement:
https://cvrl.nd.edu/projects/data/

This dataset is **not unrestricted/openly redistributable**. The CVRL catalogue
requires license agreements for its datasets, institutional authorization for
execution of the agreement, and approval before download instructions are
provided. Review the current agreement and seek permission directly from CVRL.
No research dataset is downloaded or bundled with IrisVote. After obtaining
permission for the intended use, configure `IRISVOTE_RESEARCH_DATASET` with an
approved lowercase code such as `approved-fixtures` and restart the API. A blank
value disables imports. An ADMIN can use the **Approved research dataset**
source to import one image at a time. Assign pseudonyms in the form
`R-` followed by 16 upper-case hexadecimal characters, and keep any mapping and
dataset files outside the repository. The API stores the code and pseudonym
with the enrollment and excludes both from enrollment history and status
responses. The live metadata is removed with that enrollment during biometric
deletion.

### Processing method and limitations

`opencv-hough-rubber-sheet-gabor-v1` runs grayscale PNG/JPEG decode and dimension
checks; estimates the dark pupil from thresholded connected contours; estimates
the outer iris circle with OpenCV's gradient Hough-circle transform; maps the
annulus to a 64 × 256 polar strip (rubber-sheet normalization); masks extreme
dark/bright pixels; and encodes the signs of even/odd 1-D Gabor filter responses
as a packed binary template and validity mask. Template and mask bytes are
Fernet-encrypted at rest with `IRIS_TEMPLATE_ENCRYPTION_KEY`. Public API
responses never include either template or mask.

### V1 algorithm configuration and version compatibility

The algorithm identifier remains `opencv-hough-rubber-sheet-gabor-v1`. The
separate integer `template_format_version` is `1`; it identifies the packed
layout, not recognition quality. Format 1 contains two 64 x 256 Boolean bit
planes, flattened in plane/row/column order and packed most-significant-bit
first (`numpy.packbits(bitorder="big")`). The template and validity mask are
each 4,096 bytes. Enrollment, comparison-result, and alert rows record both
versions. Unsupported algorithm or format versions fail matching with
`INCOMPATIBLE_TEMPLATE`; they are not decoded as the current format.

The project requires Python 3.11 or newer. The regression run used Python
3.13.7, NumPy 2.2.6, and OpenCV 4.12.0; the pinned processing dependencies are
`numpy==2.2.6` and `opencv-python-headless==4.12.0.88`. The complete pinned
backend dependency list is in `backend/requirements.txt`.

| Stage | V1 configuration |
| --- | --- |
| Input | PNG/JPEG, 128-4096 pixels per side, at most 16 million pixels; dimensions are checked from headers and after decode. |
| Pupil | 12th-percentile grayscale threshold clamped to 10-55; 3 x 3 morphological opening; contour area 0.0004-0.06 of image area; circularity at least 0.58; enclosing radius 5 pixels to `int(0.16 x shorter image side)`; pupil center strictly within the central 20-80% of each axis. The most circular qualifying contour wins. |
| Outer boundary | 9 x 9 Gaussian blur, sigma 2; Hough gradient circles with `dp=1.2`, `param1=100`, `param2=28`, and `minDist=max(20, int(2 x pupil radius))`. Radius is constrained to `max(int(1.8 x pupil radius), int(0.08 x shorter side))` through `min(int(5 x pupil radius), int(0.48 x shorter side))`; center offset is at most 0.18 of candidate radius and candidate radius must exceed 1.7 pupil radii. The accepted candidate minimizes normalized center offset. |
| Normalization | 256 angular samples over `[0, 2*pi)` and 64 radial samples including both boundaries; OpenCV bilinear remapping with constant-zero border fill. |
| Validity mask | Normalized intensities 10-245; a 1 x 31 erosion uses `BORDER_REPLICATE` along the angular dimension. At least 45% support is required for processing; matching separately requires 2,048 overlapping valid bits. This is not eyelid/eyelash segmentation, and the erosion boundary is not circular. |
| Feature code | Two 31 x 1 Gabor filters (`sigma=4`, `theta=0`, `lambda=8`, `gamma=1`, phases 0 and pi/2, `CV_32F`); each response is encoded by its non-negative sign. |
| Comparison | Masked normalized Hamming distance; the candidate code and mask are rolled together from -8 to +8 angular columns. Lowest distance wins, then smallest absolute shift; iteration order makes a remaining signed tie deterministic. `IRIS_MATCH_THRESHOLD` defaults to 0.30 and accepts 0-0.5; it is provisional, not validated. |

Migration `20261206_0007` adds the format-version columns with default `1`
for existing records. It does not rewrite encrypted templates, scores,
thresholds, or review history. `algorithm_version` and the template-format
version must both be retained when exporting or interpreting comparison
evidence. Any future change to packed bits, phase ordering, mask semantics, or
score meaning requires a new compatible version and regression evidence; this
Stage 4 work does not change v1 feature generation or matching behavior.

This is a conventional prototype pipeline, not a validated biometric product.
The segmentation is circular and may fail on off-axis, occluded, visible-light,
or poor-quality images. The validity mask handles intensity outliers/reflection
samples only; eyelid/eyelash segmentation, liveness detection, and dataset-based
accuracy evaluation are not implemented. Processing success is not proof of
identity.

The enrollment APIs are:

- `GET /api/v1/registrations` — list minimal synthetic registration summaries.
- `POST /api/v1/registrations/{id}/iris-enrollments` — manual image upload.
- `POST /api/v1/research-datasets/import` — controlled single-image research import.
- `GET /api/v1/research-datasets/import-settings` — administrator-only configured dataset code.
- `GET /api/v1/registrations/{id}/iris-enrollments` — enrollment history.
- `GET /api/v1/iris-enrollments/{id}` — processing status.

## Iris matching and duplicate review (Stage 4)

After a successful enrollment, the service searches previously processed
templates from other registrations for the **same eye side**. It excludes every
template associated with the query registration. For registrations with
multiple templates for an eye, it compares all eligible templates and ranks
each candidate registration by its lowest observed distance. The binary
templates use masked normalized Hamming distance: differing valid code bits
divided by overlapping valid bits. The candidate code and mask are circularly
shifted together over ±8 angular columns to account for limited image
rotation. Lower distance means more similar; the score is not a probability or
proof of identity.

`IRIS_MATCH_THRESHOLD` configures the investigation cutoff as a distance from
0 to 0.5. The default `0.30` in `.env.example` is **provisional and unvalidated**,
not a scientifically established value. No suitably licensed dataset was
available for this implementation to evaluate genuine/impostor distributions
or false-match/false-non-match rates. Obtain dataset access and evaluate the
algorithm before changing the prototype into any operational use. The actual
distance, threshold, valid bit count, rotation shift, algorithm version, and
template-format version are stored for each template comparison. Only the best
qualifying template pair per candidate registration creates a unique alert
for a query enrollment.

Enrollment matching states include `ENROLLED` (waiting for matching or a
refresh), `MATCHED_REVIEW_REQUIRED`, `NO_POTENTIAL_MATCH`, and
`MATCHING_FAILED`. The database publishes matching outcomes on commit. A match failure does not undo a
successfully saved enrollment. Potential matches create `PENDING_REVIEW`
alerts; reviewers can set `UNDER_REVIEW`,
`CONFIRMED_POTENTIAL_DUPLICATE`, `DISMISSED` or `ESCALATED`. Review notes,
reviewer identity and timestamps are retained in an audit history. These
decisions never change, suspend or delete a registration.

Officer dashboard, matching and review endpoints require an individually
authenticated account and a short-lived access token. The legacy shared
`IRIS_REVIEWER_API_TOKEN` is no longer used.

The officer endpoints include:

- `POST /api/v1/auth/login`, `GET /api/v1/auth/me` and
  `POST /api/v1/auth/logout` — authenticate, inspect the current identity and
  revoke that officer's access tokens.
- `POST /api/v1/iris-enrollments/{id}/match` — administrator/reviewer matching
  retry.
- `GET /api/v1/iris-enrollments/{id}/matching-status` and
  `GET /api/v1/iris-enrollments/{id}/matches` — authenticated match status and
  ranked candidates.
- `GET /api/v1/officer-dashboard/summary`, `GET /api/v1/duplicate-alerts` and
  `GET /api/v1/duplicate-alerts/{id}` — authenticated dashboard and alert data.
- `PATCH /api/v1/duplicate-alerts/{id}/review` — administrator/reviewer
  decision and audit event.
- `/api/v1/officers` — administrator-only account administration.

Public enrollment responses omit matching status, failure details, candidate
counts and scores; these are restricted to the authorized reviewer endpoints.

On this development host (Windows 11 Home, Intel Core i5-13500HX, Python 3.13.7,
OpenCV 4.12.0), masked comparison of one already-processed template against 10
synthetic, algorithm-generated candidate templates took **0.007059 seconds**
for 10 comparisons in one run. This measures the NumPy comparison loop only;
it excludes image processing, decryption, database access and API overhead. It
is a small unit-level measurement, not a production-scale estimate. No
recognition accuracy or error-rate claims are made.

Registration and iris enrollment remain prototype endpoints. Do not expose the
app publicly or use real voter data; it is not security-certified for sensitive
biometric deployment.

## Officer investigation dashboard (Stage 5)

The `/duplicate-review` page now provides database-backed overview cards,
status-filtered alert listing, distance-based sorting, a side-by-side synthetic
registration comparison, enrollment/matching metadata and the review audit
history. Its counts come from `registrations`, `iris_enrollments` and
`duplicate_alerts`; an empty database produces zero counts and an empty state.
The “lowest distance first” sort uses the actual normalized Hamming distance;
lower means more similar for this unvalidated algorithm and is not a confidence
score.

The dashboard uses the individual officer authentication and role checks
described in Stage 6. Do not treat this prototype as secure for real election
operations.

Dashboard API endpoints require an authenticated officer; review mutations are
restricted to administrators and reviewers:

- `GET /api/v1/officer-dashboard/summary` — persisted registration, enrollment
  and per-status alert counts.
- `GET /api/v1/duplicate-alerts?status=PENDING_REVIEW&sort_by=newest` — persisted
  alerts, optional status filter and `newest` or `lowest_distance` sorting.
- `GET /api/v1/duplicate-alerts/{id}` — alert, two registration summaries,
  enrollment timestamps/statuses and review history.
- `PATCH /api/v1/duplicate-alerts/{id}/review` — review decision, note and
  a required `expected_revision` concurrency check and optional `expected_status`.

Stage 2 adds Alembic revision `20261206_0006`, followed by Stage 4 revision
`20261206_0007` for template-format metadata. Stop API workers before running
`python -m alembic upgrade head`, then restart the updated frontend and API
together. Both migrations preserve existing alerts, reviews, ciphertext and
keys. Revision `0006` marks any legacy interrupted `MATCHING` enrollment ready
for retry and adds the partial unique index that allows one current alert per
query and candidate registration while retaining superseded evidence as long
as related enrollments remain live. Revision `0007` assigns existing
enrollments, comparisons and alerts format version 1 without rewriting their
encrypted templates or historical review evidence. A downgrade of `0006` will
refuse to recreate the old unique constraint if a pair has more than one
evidence version.

Reviews and account changes return HTTP 409 for stale revisions. The browser
reloads changed evidence or the account list and leaves any resubmission to the
officer. Repeated deletes return 404, and repeated identical matching runs
reuse the current alert. The deletion audit preserves decisions and notes
without image data, templates, masks or comparison scores.

Review notes must contain at least 10 non-whitespace characters. Status
transitions are validated; the dashboard requires confirmation before changing
an alert's status, and stale updates return HTTP 409. Each accepted action
updates the alert and appends its reviewer, previous/new status, note and
timestamp in one transaction; the new status is the recorded review decision.
Dismissal retains the alert and its history.
Registration details are limited to synthetic ID, name, status and creation
time; date of birth, address, contact data, iris templates and image files are
not included in dashboard responses.

Stage 5 reuses the Stage 4 `duplicate_alerts` and `duplicate_alert_reviews`
schema. Stage 6 adds officer accounts and account-audit tables; the migration
also adds an optional officer foreign key to review history without rewriting
or deleting any existing review records.

## Officer authentication and access control (Stage 6)

Officer passwords are stored as Argon2id hashes. Login issues an HS256-signed
JWT with a configurable lifetime of 1–60 minutes (15 minutes by default).
Tokens are kept in frontend memory across in-app navigation and are lost when
the page is reloaded.
Logout and account role/status changes increment the officer's token version,
revoking previously issued tokens on their next request. There are no refresh
tokens or public self-registration endpoints.

Roles:

| Role | Dashboard and alert reads | Registration and enrollment | Matching retry and alert review | Research import | Account management and biometric deletion |
| --- | --- | --- | --- | --- | --- |
| `ADMIN` | Yes | Yes | Yes | Configured dataset only | Yes |
| `REVIEWER` | Yes | Yes | Yes | No | No |
| `VIEWER` | Read-only | No | No | No | No |

All role decisions are enforced by backend dependencies. Intake is one shared
local synthetic workspace for its authorized officers. Account creation,
role changes and activation/deactivation are recorded in an append-only
officer audit table. An administrator cannot change their own role or status,
and the backend prevents demoting or deactivating the last active
administrator. Account deactivation and role changes revoke that account's
existing access tokens.

### Configure and create the initial administrator

1. Copy `.env.example` to `.env` if needed. Do not overwrite an existing
   `.env`, and never commit it.
2. Generate `OFFICER_JWT_SECRET` locally (PowerShell):

   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```

   Put the generated value in the ignored local `.env`. The backend refuses
   to issue or accept tokens unless the secret contains at least 32 bytes.
3. Configure the local `DATABASE_URL` and PostgreSQL settings in `.env`.
   Before starting PostgreSQL, verify that the existing container's published
   port is bound to loopback. IrisVote's existing Stage 8 container is currently
   stopped and has a wildcard host binding; do not start it. The updated Compose
   port mapping does not change an existing container.
4. From `backend`, apply additive migrations:

   ```powershell
   python -m alembic upgrade head
   ```
5. From `backend`, create the first administrator using hidden password
   prompts. The command refuses to run once any officer account exists and
   never accepts a password as a command-line argument:

   ```powershell
   python -m app.cli create-admin
   ```
6. Start the API and frontend using the project's existing development
   commands from separate terminals:

   ```powershell
   Set-Location backend
   python -m uvicorn app.main:app --host 127.0.0.1 --no-access-log --reload
   ```

   ```powershell
   Set-Location frontend
   npm run dev
   ```

   Open `http://localhost:5173/duplicate-review` and sign in. The administrator
   can create reviewer and viewer accounts in the dashboard. Sign in as each
   role to verify its controls; the API independently returns HTTP 403 for
   disallowed operations. No password or access token is stored in browser
   local storage.

Run backend tests from `backend`:

```powershell
Set-Location backend
python -m pytest -q
```

Run frontend checks from `frontend`:

```powershell
Set-Location frontend
npm test
npm run build
npm run lint
```

Environment settings:

- `OFFICER_JWT_SECRET` — required random signing secret; keep it private.
- `OFFICER_ACCESS_TOKEN_MINUTES` — access-token lifetime, 1–60 minutes.
- `OFFICER_LOGIN_MAX_ATTEMPTS` — failed attempts before temporary throttling
  (default 5).
- `OFFICER_LOGIN_WINDOW_SECONDS` — rate-limit window (default 300 seconds).

Login throttling is in-process and keyed by the direct client address; it
resets on application restart and is not shared across multiple workers or
instances. A production deployment needs a shared rate-limit store, TLS,
managed secret rotation, trusted proxy configuration, monitoring, recovery
procedures and a security review. This academic prototype is not government-
grade or production-ready. Never use real voter, election or biometric data.

## Database setup

If `.env` does not already exist, copy `.env.example` to `.env` and set local
development values; do not overwrite an existing file. Set a generated
alphanumeric `POSTGRES_PASSWORD` in both `POSTGRES_PASSWORD` and `DATABASE_URL`.
Compose refuses to start PostgreSQL when the password is missing. A local
alphanumeric password can be generated with
`python -c "import secrets; print(secrets.token_hex(24))"` and entered only in
the ignored `.env`.

New containers publish PostgreSQL on `127.0.0.1:5433` (the container listens
on port `5432`) and include a `pg_isready` health check. `docker compose start`
does not update port bindings on an already-created container. Do not start an
older container until its port binding has been inspected. The inspected
`irisvote-postgres-1` has an empty `HostIp` binding, which exposes port `5433`
on all host interfaces; it remains stopped. Rebinding it requires an explicitly
planned container replacement while preserving and backing up its named volume.
That operation was not performed. Do not place credentials, voter information,
or biometric images in this repository. Stop PostgreSQL without removing its
container or volume:

```powershell
docker compose stop postgres
```

## Run the application

Run the frontend and backend in separate terminals. The frontend provides
synthetic registration, Stage 3 iris enrollment, the Stage 5 officer
investigation dashboard, Stage 6 authentication and Stage 7 biometric privacy
controls.
Polling verification remains a future stage.

## End-to-end workflow and release checks (Stage 8)

The supported prototype workflow is:

1. As ADMIN or REVIEWER, create a generated registration at `/register`. The API validates
   the synthetic voter ID and returns `409` if the unique ID already exists.
2. Select that application at `/iris-enrollment` and generate or select a synthetic
   iris image. Failed processing is recorded as a failed
   attempt without a template; uploaded images are not retained by IrisVote.
3. Successfully processed templates are encrypted at rest. The backend runs
   the existing same-eye 1:N matching workflow. Matching failures are reported
   separately from enrollment persistence and do not create new alerts.
4. An authenticated ADMIN, REVIEWER, or VIEWER can inspect authorized dashboard
   data according to role; only ADMIN and REVIEWER may retry matching or review
   alerts. A review decision and its audit event are committed together.
5. An ADMIN may delete one enrollment's biometric data after entering the
   required confirmation. The registration remains, while deletion and
   non-biometric review history remain in the restricted audit tables.

This sequence is exercised with synthetic records and generated test images.
Backend tests use an isolated in-memory SQLite database by default. The
optional PostgreSQL tests target two explicitly named, empty databases on a
disposable loopback PostgreSQL server. Create `irisvote_security_test_fresh`
and `irisvote_security_test_seeded` in that cluster and pass the first database's
URL via `IRISVOTE_POSTGRES_TEST_URL` using host `127.0.0.1` and an explicit test port.
The tests use synthetic seed records and ephemeral test keys, migrate both
databases and verify the API workflow. Use a disposable cluster for each run
and keep the application database and its volume out of this setup.

From `backend`, run the backend suite and Python compilation:

```powershell
python -m pytest -q
python -m compileall -q app tests
```

Check migration state and schema drift against the configured database:

```powershell
python -m alembic current
python -m alembic check
```

From `frontend`, run API error tests, production type-check/build, and lint:

```powershell
npm test
npm run build
npm run lint
```

### Built frontend and repeatable browser tests

For a private local preview, build from `frontend` with the default
same-origin API configuration, start FastAPI on `127.0.0.1:8000`, and run
`npm run preview`. Vite serves the built app and its deep links on loopback and
forwards `/api` to the local API. Registration search, filters, and page
positions are held in the current officer session's memory.

The automated Playwright suite uses an installed Chrome browser and a new,
empty PostgreSQL database named `irisvote_browser_test` in a disposable
loopback cluster. Use a separate database from the API and PostgreSQL
integration test databases. Set `IRISVOTE_BROWSER_TEST_URL` to its
`postgresql+psycopg` URL using `127.0.0.1` and an explicit test port. The
runner refuses an occupied database, applies and verifies migration
`20261206_0007`, seeds fictional fixtures, and stops its loopback server when
the suite exits. Playwright uses the installed Chrome channel by default.
Set `IRISVOTE_CHROME_EXECUTABLE` if Chrome is elsewhere. If Python is outside
the active environment, set `IRISVOTE_TEST_PYTHON` to the backend virtual
environment's interpreter.

From `frontend`, run `npm ci`, `npm run build`, then `npm run test:e2e`.
The suite leaves the dedicated test records in the disposable cluster. Use
another empty browser test database in a disposable cluster for the next run.
The application database, volume and configured keys are separate from this
test setup.

On a network interruption, reload the affected list or history to check what
was saved. The browser avoids automatically repeating writes. A review conflict
reloads evidence and keeps the draft for explicit reconsideration.

The backend and Alembic load the ignored repository-level `.env` through
`python-dotenv`. Vite reads its ignored `frontend/.env`; only put non-secret
frontend settings such as `VITE_API_URL` there. Copy `frontend/.env.example`
to `frontend/.env` only when the latter does not already exist. Both local
files are excluded from Git. This runbook assumes the PostgreSQL container
already exists. `start` does not replace its container or volume and does not
apply changed port bindings; inspect the current container before starting it.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy PostgreSQL connection for the API and Alembic. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Local PostgreSQL settings; set the password explicitly in the ignored `.env`. |
| `VITE_API_URL` | Explicit loopback API origin. Local Vite development defaults to `http://localhost:8000`. Production builds use same-origin paths when unset. |
| `IRIS_TEMPLATE_ENCRYPTION_KEY` | Required Fernet key for template encryption/decryption; see Stage 7 key handling and rotation instructions. |
| `IRIS_MATCH_THRESHOLD` | Provisional normalized-distance threshold from 0 to 0.5; not an accuracy claim. |
| `IRISVOTE_RESEARCH_DATASET` | Optional approved dataset code. Leave blank for synthetic-only demonstrations. |
| `OFFICER_JWT_SECRET` | Required random signing key for officer access tokens; never commit it. |
| `OFFICER_ACCESS_TOKEN_MINUTES` | JWT lifetime, 1–60 minutes. |
| `OFFICER_LOGIN_MAX_ATTEMPTS`, `OFFICER_LOGIN_WINDOW_SECONDS` | In-process login throttling configuration. |

This academic prototype is not certified, production-ready for elections, or
suitable for actual voter registration. Use only synthetic records and
appropriately licensed or consented research images. It does not provide
liveness detection, guarantee recognition accuracy, or prevent all operational
security risks. Keep the existing database volume; do not use volume-removal
commands for routine startup or shutdown.

## Prototype release hardening (Stage 9)

Stage 9 adds fail-fast configuration checks, explicit production-like CORS
configuration, API security headers, a total request-body limit, separate
liveness/readiness checks, safer local PostgreSQL port/password configuration,
and release-readiness tests. No matching algorithm, threshold, biometric key,
database schema, or stored record was changed.

### Environment and secrets

Copy `.env.example` only when `.env` does not already exist. The example is
intentionally incomplete: its password is blank and the JWT/encryption values
are placeholders. Set the database password before starting PostgreSQL, and
replace the JWT and encryption placeholders before starting the API. The
application never generates, prints, rotates, or replaces keys at startup.

Required backend settings:

| Variable | Development | Production-like (`IRISVOTE_ENV=production`) |
| --- | --- | --- |
| `DATABASE_URL` | Required PostgreSQL URL with a password. | Required; development placeholder passwords are rejected. |
| `OFFICER_JWT_SECRET` | Required generated secret of at least 32 bytes. | Same requirement; known example placeholders are rejected. |
| `IRIS_TEMPLATE_ENCRYPTION_KEY` | Required valid Fernet key; keep the existing key for existing ciphertext. | Same requirement; missing or invalid values stop startup. |
| `IRISVOTE_ENV` | Required; set to `development`. Use `test` only in isolated tests. | Set explicitly to `production` to enable strict origin and placeholder checks. |
| `CORS_ALLOWED_ORIGINS` | Defaults to the two local Vite origins; optional explicit comma-separated origins. | Required comma-separated HTTP(S) origins; wildcard origins are rejected. |
| `IRIS_MATCH_THRESHOLD` | Optional provisional value from `0` to `0.5`. | Same validation; this is not an accuracy claim. |
| `OFFICER_ACCESS_TOKEN_MINUTES` | Optional integer from `1` to `60`. | Same validation. |
| `OFFICER_LOGIN_MAX_ATTEMPTS`, `OFFICER_LOGIN_WINDOW_SECONDS` | Optional positive integers. | Same validation. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Local Compose database settings; password must be explicitly configured. | Do not use the development Compose database as an external or election database. |
| `VITE_API_URL` | Defaults to `http://localhost:8000` in Vite development mode. | An explicit value must use loopback. Without it, the frontend uses same-origin API paths. |

Generate a local database password with a URL-safe alphanumeric value, then put
the same value in the ignored `.env` file's `POSTGRES_PASSWORD` and
`DATABASE_URL`. Generate the JWT and Fernet keys using the Stage 6 and Stage 7
instructions above. Configure the browser-visible API origin in
`frontend/.env` when same-origin routing is not available. Never prefix a
secret with `VITE_`: Vite variables with that prefix are compiled into
browser-visible JavaScript. `.env` files, keys, database dumps, SQLite files,
common image formats, and encrypted template files are excluded by
`.gitignore`; verify `git status` before adding files.

`IRISVOTE_ENV=production` is a configuration-hardening mode for review and
controlled demonstrations, not a production deployment profile. FastAPI debug
mode is disabled. Configuration failures identify the variable or requirement
without including its value. Do not enable wildcard CORS. Any network-hosted
demonstration additionally requires HTTPS termination, restricted network
access, operator-managed secrets and backups, and a separate security review.
Security configuration is checked at API startup; omitting `IRISVOTE_ENV`
fails closed rather than silently selecting development mode.

The enrollment page holds a selected `File` and preview URL in component
memory only. It clears the selection after every upload attempt, and revokes
the preview URL when replaced or when the page unmounts. Browser-managed
buffers are not guaranteed to be erased from memory immediately.

### Local demonstration and health checks

The Compose file starts PostgreSQL only; there are no backend/frontend
container images or cloud deployment resources. Run FastAPI and Vite using the
development instructions above. Compose requires an explicit database password
and binds newly created PostgreSQL containers to loopback only. The official
PostgreSQL image runs the database process as its non-root `postgres` user.

The previously existing `irisvote-postgres-1` container was stopped before
Stage 9. Its named volume is `irisvote_postgres_data`. Stage 9 did not start,
replace, or remove that container, inspect or alter database rows, or remove
the volume. Its recorded `HostIp` is empty, which binds port `5433` on all host
interfaces. Do not start it. The updated loopback mapping applies to newly
created containers; Docker cannot change the old container's published port
by simply starting it. Rebinding requires a separately approved container
replacement plan that preserves and backs up the named volume.

Check API liveness and dependency readiness:

```powershell
Invoke-RestMethod http://localhost:8000/health/live
Invoke-RestMethod http://localhost:8000/health/ready
```

`/health/live` reports that the process is responding. `/health/ready` returns
success only when the configured database answers a lightweight query; it
returns a generic `503` when the dependency is unavailable. API responses
include security headers, and request bodies are capped at 12 MiB. Individual
iris image files are capped at 10 MiB. The API suppresses raw access-log paths
and queries and returns generic validation and unexpected error messages.
Keep external access logging, proxy logging and tracing free of request
content as well.

### Release checks

Run backend tests and compilation from `backend`; tests force an isolated
in-memory SQLite database regardless of inherited `DATABASE_URL` settings:

```powershell
python -m pytest -q
python -m compileall -q app tests
```

Run frontend tests, production build, and lint from `frontend`:

```powershell
npm test
npm run build
npm run lint
```

Validate Compose configuration after setting the local password:

```powershell
docker compose config --quiet
```

No migration is required for Stage 9. Continue using additive migrations only
when a schema change is justified; do not reset or recreate database volumes.

IrisVote remains an academic prototype. It is not certified for elections, is
not suitable for actual voter registration or election deployment, does not
guarantee biometric recognition accuracy, and does not replace official voter
verification or legal election procedures. Passing software checks is not
evidence of election readiness.
