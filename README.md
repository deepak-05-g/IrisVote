# IrisVote

IrisVote is an academic prototype using synthetic voter registrations and iris
image preprocessing. Stage 3 enrolls left/right research or consented test iris
images. It does not implement iris matching, liveness detection, voting, or
automatic rejection.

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
samples only; eyelid/eyelash segmentation, liveness detection, accuracy
evaluation, and duplicate matching are not implemented. Processing success is
not proof of identity. No performance or recognition accuracy claims are made.

The enrollment APIs are:

- `GET /api/v1/registrations` — list minimal synthetic registration summaries.
- `POST /api/v1/registrations/{id}/iris-enrollments` — manual image upload.
- `POST /api/v1/research-datasets/import` — controlled single-image research import.
- `GET /api/v1/registrations/{id}/iris-enrollments` — enrollment history.
- `GET /api/v1/iris-enrollments/{id}` — processing status.

The application currently has no user authentication or authorization layer
and is intended for local synthetic/authorized research testing only. Do not
expose it to a public network or use real voter data. In addition, the
application is not independently security-certified; encryption-key handling
and access controls must be strengthened before any deployment with sensitive
biometric data.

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
synthetic registration and Stage 3 iris enrollment. Duplicate matching and
review are future stages.
