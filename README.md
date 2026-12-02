# IrisVote

IrisVote is an academic prototype using synthetic voter registrations and iris
image processing. Stage 3 enrolls left/right research or consented test iris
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

The development server is available at `http://localhost:5173`.

## Backend setup

Create a virtual environment and install the dependencies:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API is available at `http://localhost:8000`.
The health endpoint is `GET http://localhost:8000/health`.

Apply database migrations from the `backend` directory:

```powershell
$env:DATABASE_URL="postgresql+psycopg://irisvote:change_this_for_local_development@localhost:5433/irisvote"
python -m alembic upgrade head
```

The registration endpoint is `POST /api/v1/registrations`. It accepts synthetic
IDs in the `IV-XXXXXX` format and stores new applications with
`PENDING_REVIEW` status. Duplicate synthetic IDs return `409 Conflict`.

## Iris enrollment (Stage 3)

Set an encryption key before running the API. Generate one once in a trusted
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

Open `http://localhost:5173/iris-enrollment` after starting the frontend and
backend. Create a synthetic registration first. Upload a clear, centered PNG or
JPEG research/consented iris image (10 MB maximum; 128–4096 pixels per side and
at most 16 megapixels total).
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
declared format against the image signature, decodes the content with OpenCV,
and enforces the upload-size and dimension limits above. FastAPI may temporarily
spool a multipart upload to the operating system's temporary directory; IrisVote
closes that upload when reading finishes, clears the validation and processing
grayscale buffers, and overwrites its mutable in-memory upload buffer as
best-effort measures. The host's temporary storage, backups, permissions, and
cleanup policy remain outside application control.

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
permission, import one image at a time through the UI's “Licensed research
dataset” source; the image and subject reference are not distributed by this
project. Keep data in a controlled location outside the repository. The import
endpoint stores the dataset name and supplied subject reference as metadata, not
the image itself.

### Processing method and limitations

`opencv-hough-rubber-sheet-gabor-v1` runs grayscale PNG/JPEG decode and dimension
checks; estimates the dark pupil from thresholded connected contours; estimates
the outer iris circle with OpenCV's gradient Hough-circle transform; maps the
annulus to a 64 × 256 polar strip (rubber-sheet normalization); masks extreme
dark/bright pixels; and encodes the signs of even/odd 1-D Gabor filter responses
as a packed binary template and validity mask. Template and mask bytes are
Fernet-encrypted at rest with `IRIS_TEMPLATE_ENCRYPTION_KEY`. Public API
responses never include either template or mask.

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
distance, threshold, valid bit count, rotation shift and algorithm version are
stored for each template comparison. Only the best qualifying template pair
per candidate registration creates a unique alert for a query enrollment.

Enrollment matching states include `MATCHING`, `MATCHED_REVIEW_REQUIRED`,
`NO_POTENTIAL_MATCH` and `MATCHING_FAILED`. A match failure does not undo a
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
  optional `expected_status` concurrency check (sent by the dashboard).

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
Tokens are kept in frontend memory only and are lost when the page is reloaded.
Logout and account role/status changes increment the officer's token version,
revoking previously issued tokens on their next request. There are no refresh
tokens or public self-registration endpoints.

Roles:

| Role | Dashboard and alert reads | Matching retry and alert review | Officer account management |
| --- | --- | --- | --- |
| `ADMIN` | Yes | Yes | Yes |
| `REVIEWER` | Yes | Yes | No |
| `VIEWER` | Read-only | No | No |

All role decisions are enforced by backend dependencies. Account creation,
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
3. Configure the local `DATABASE_URL` and PostgreSQL development settings in
   `.env`, then start the already-created database container:

   ```powershell
   docker compose start postgres
   ```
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
   python -m uvicorn app.main:app --reload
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
development values; do not overwrite an existing file. Start the existing
PostgreSQL container with:

```powershell
docker compose start postgres
```

The database is configured for local development on host port `5433` (the
PostgreSQL container still listens on its internal port `5432`). Do not place
production credentials, real voter information, or biometric images in this
repository. Stop PostgreSQL without removing its container or volume:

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

1. Create a registration with fictional data at `/register`. The API validates
   the synthetic voter ID and returns `409` if the unique ID already exists.
2. Select that application at `/iris-enrollment` and upload a licensed research
   or consented synthetic test image. Failed processing is recorded as a failed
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
Backend tests use an isolated in-memory SQLite database and do not connect to
the application PostgreSQL database.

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

The backend and Alembic load the ignored repository-level `.env` through
`python-dotenv`. Vite reads its ignored `frontend/.env`; only put non-secret
frontend settings such as `VITE_API_URL` there. Both files are excluded from
Git. This runbook assumes the PostgreSQL container already exists; `start`
starts it without replacing the container or its named volume.

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | SQLAlchemy PostgreSQL connection for the API and Alembic. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Local PostgreSQL container settings; replace the example password locally. |
| `VITE_API_URL` | Frontend API origin; defaults to `http://localhost:8000`. |
| `IRIS_TEMPLATE_ENCRYPTION_KEY` | Required Fernet key for template encryption/decryption; see Stage 7 key handling and rotation instructions. |
| `IRIS_MATCH_THRESHOLD` | Provisional normalized-distance threshold from 0 to 0.5; not an accuracy claim. |
| `OFFICER_JWT_SECRET` | Required random signing key for officer access tokens; never commit it. |
| `OFFICER_ACCESS_TOKEN_MINUTES` | JWT lifetime, 1–60 minutes. |
| `OFFICER_LOGIN_MAX_ATTEMPTS`, `OFFICER_LOGIN_WINDOW_SECONDS` | In-process login throttling configuration. |

This academic prototype is not certified, production-ready for elections, or
suitable for actual voter registration. Use only synthetic records and
appropriately licensed or consented research images. It does not provide
liveness detection, guarantee recognition accuracy, or prevent all operational
security risks. Keep the existing database volume; do not use volume-removal
commands for routine startup or shutdown.
