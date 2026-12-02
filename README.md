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

Set an encryption key before running the API. Generate one locally, keep it in
your untracked `.env`, and back it up securely; losing it makes stored templates
unreadable:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set `IRIS_TEMPLATE_ENCRYPTION_KEY` to that value. Do not commit the key. Run the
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

Duplicate alert, ranked candidate and review endpoints require
`Authorization: Bearer <token>`. Configure `IRIS_REVIEWER_API_TOKEN` on the
backend and `IRIS_REVIEWER_ID` for the audit actor. Generate a local token with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Enter the token in the review page; it remains in page memory only. This is a
single shared prototype reviewer credential, not account-based identity or
role management. The reviewer endpoints are:

- `POST /api/v1/iris-enrollments/{id}/match` — authorized manual retry and
  ranked candidate results.
- `GET /api/v1/iris-enrollments/{id}/matching-status` — authorized match status.
- `GET /api/v1/iris-enrollments/{id}/matches` — authorized ranked candidates.
- `GET /api/v1/duplicate-alerts` and `GET /api/v1/duplicate-alerts/{id}` —
  authorized alert queue and details.
- `PATCH /api/v1/duplicate-alerts/{id}/review` — authorized review decision
  and audit event.

Public enrollment responses omit matching status, failure details, candidate
counts and scores; these are restricted to the authorized reviewer endpoints.

On this development host (Windows 11 Home, Intel Core i5-13500HX, Python 3.13.7,
OpenCV 4.12.0), masked comparison of one already-processed template against 10
synthetic, algorithm-generated candidate templates took **0.007059 seconds**
for 10 comparisons in one run. This measures the NumPy comparison loop only;
it excludes image processing, decryption, database access and API overhead. It
is a small unit-level measurement, not a production-scale estimate. No
recognition accuracy or error-rate claims are made.

The application still has no full user authentication, distinct reviewer
accounts, or production authorization system. Stage 4 matching and Stage 5
dashboard/review endpoints use the configured shared bearer token. Enrollment
and registration flows remain prototype endpoints. Do not expose the app
publicly or use real voter data; it is not security-certified for sensitive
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

The dashboard uses the same development-only shared bearer token described
above. It is not officer authentication or role-based authorization; production
deployment requires a proper identity provider, officer/admin roles, secure
session management and operational security review. Do not treat this prototype
as secure for real election operations.

Dashboard API endpoints (all require the configured reviewer bearer token):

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
schema. No additional database migration is required.

## Database setup

Copy `.env.example` to `.env` and set a local development password. Start
PostgreSQL with:

```powershell
docker compose up -d postgres
```

The database is configured for local development on host port `5433` (the
PostgreSQL container still listens on its internal port `5432`). Do not place
production credentials, real voter information, or biometric images in this
repository.

## Run the application

Run the frontend and backend in separate terminals. The frontend provides
synthetic registration, Stage 3 iris enrollment and the Stage 5 officer
investigation dashboard.
Polling verification remains a future stage.
