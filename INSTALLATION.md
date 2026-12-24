# Installation and operation

The verified Windows configuration uses 64-bit CPython 3.13, Node 22.18 with npm and PowerShell. Run from the repository root. The first installation downloads dependencies. Normal UI assets load locally.

## Disposable demonstration

Double-click `Start-Demo.bat` or run `.\Start-Demo.bat`. The launcher creates `.demo-env`, checks pinned Python requirements, runs `npm ci` when the lockfile marker is absent or changed, and builds the frontend each time. It ignores development database settings and serves the API and built assets together on a random `127.0.0.1` port. Copy the printed URL if the browser does not open. Keep the terminal private.

Choose **Launch Demo** and sign in as `reviewer` with the password shown in the terminal. Follow [the guide](DEMO_GUIDE.md). Stop with Ctrl+C. Reload signs out without clearing the database. A forced process kill can leave a temporary directory behind.

If setup fails, run `py -0p`, `node --version` and `npm.cmd --version`. Check network access to the Python and npm registries. For incomplete JavaScript packages, run `npm.cmd ci` in `frontend` with the app stopped. This rebuilds the generated dependency directory.

## Full development environment

Use Docker Desktop with Linux containers for PostgreSQL. The API and Vite run on the host. Compose binds PostgreSQL to loopback port 5433. Preserve the original project name, `postgres_data` volume, `.env` and Fernet key when upgrading. Stop old API workers and make a protected backup before migrations.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

For a **new empty installation only**, create a local ignored configuration using exclusive creation. This prints no credentials. If a database already exists, recover its matching configuration instead.

```powershell
@"
from pathlib import Path
import secrets
from cryptography.fernet import Fernet
password = secrets.token_urlsafe(32)
settings = Path(".env.example").read_text()
settings = settings.replace("POSTGRES_PASSWORD=", "POSTGRES_PASSWORD=" + password)
settings = settings.replace("irisvote:@", "irisvote:" + password + "@")
settings = settings.replace("replace_with_a_generated_fernet_key", Fernet.generate_key().decode())
settings = settings.replace("replace_with_a_generated_random_secret", secrets.token_urlsafe(48))
with open(".env", "x", encoding="utf-8") as file:
    file.write(settings)
"@ | .\.venv\Scripts\python.exe -
```

Inspect `docker compose ps -a` first. For a new database use `docker compose up -d --wait postgres`. For an existing stopped database use `docker compose start postgres` and wait for health. Confirm the port and volume belong to the intended workspace. Never remove volumes as a troubleshooting step.

```powershell
docker compose config --quiet
Set-Location backend
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe -m alembic check
# Only when there are no officers
..\.venv\Scripts\python.exe -m app.cli create-admin
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open a second PowerShell window at the root.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health/live
Invoke-RestMethod http://127.0.0.1:8000/health/ready
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open `http://127.0.0.1:5173` and use **Officer login**. Use `npm.cmd run build` and `npm.cmd run preview` for a built-client check with the API running. Stop each host process with Ctrl+C. Persistent data remains in the named volume.

## Configuration reference

| Setting | Behavior |
| --- | --- |
| `DATABASE_URL` | PostgreSQL SQLAlchemy URL with `postgresql+psycopg`. Percent-encode reserved characters in the URL password. Use the original plain password in `POSTGRES_PASSWORD`. |
| `IRIS_TEMPLATE_ENCRYPTION_KEY` | Stable Fernet key corresponding to stored records. Follow the [rotation procedure](SECURITY_AND_PRIVACY.md). |
| `OFFICER_JWT_SECRET` | Independent signing secret of at least 32 bytes. |
| `OFFICER_ACCESS_TOKEN_MINUTES` | Default 15. Range 1–60. |
| `OFFICER_LOGIN_MAX_ATTEMPTS`, `OFFICER_LOGIN_WINDOW_SECONDS` | Defaults of five failures and 300 seconds. |
| `IRIS_MATCH_THRESHOLD` | Inclusive distance cutoff in [0, 0.5]. Default 0.30. |
| `IRISVOTE_RESEARCH_DATASET` | Empty disables controlled import. Configure a lowercase dataset code only under authorization. |
| `IRISVOTE_ENV`, `CORS_ALLOWED_ORIGINS` | Use development on loopback. Default development clients use 5173. If overriding, list explicit origins. |
| `VITE_API_URL` | Optional loopback API origin in `frontend/.env`. Leave unset for same-origin builds. Never put a secret in a Vite variable. |

A 503 readiness response indicates a missing/unreachable database or wrong migration revision. Confirm the intended URL, volume and Alembic head before changing anything. A matching failure can follow a successful enrollment. Inspect the reference and **Check matching status** before submitting another image.
