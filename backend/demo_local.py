"""Private synthetic walkthrough only. Everything created here is disposable."""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
import secrets
import socket
import tempfile
import threading
import time
import webbrowser

import uvicorn
from cryptography.fernet import Fernet

from app.web import mount_ui


def build_ui(frontend: Path):
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise SystemExit("Install Node.js 22.18 or newer, including npm.")
    marker = frontend / "node_modules" / ".irisvote-lock"
    digest = hashlib.sha256((frontend / "package-lock.json").read_bytes()).hexdigest()
    env = {**os.environ, "VITE_API_URL": " ", "NODE_ENV": "production"}
    if not marker.exists() or marker.read_text() != digest:
        subprocess.run([npm, "ci", "--include=dev", "--no-audit", "--no-fund"],
                       env=env, cwd=frontend, check=True)
        marker.write_text(digest)
    subprocess.run([npm, "run", "build"], env=env, cwd=frontend, check=True)


def main():
    dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    build_ui(dist.parent)
    if not (dist / "index.html").is_file():
        raise SystemExit("Missing frontend/dist. Run npm ci and npm run build in frontend.")
    with tempfile.TemporaryDirectory(prefix="irisvote-demo-") as scratch:
        os.environ.update(
            PYTHON_DOTENV_DISABLED="1",
            IRISVOTE_ENV="test",
            DATABASE_URL="sqlite+pysqlite:///" + (Path(scratch) / "synthetic.db").as_posix(),
            OFFICER_JWT_SECRET=secrets.token_urlsafe(48),
            IRIS_TEMPLATE_ENCRYPTION_KEY=Fernet.generate_key().decode(),
            IRIS_MATCH_THRESHOLD="0.30",
            OFFICER_ACCESS_TOKEN_MINUTES="15",
            OFFICER_LOGIN_MAX_ATTEMPTS="5",
            OFFICER_LOGIN_WINDOW_SECONDS="300",
            IRISVOTE_RESEARCH_DATASET="",
            CORS_ALLOWED_ORIGINS="http://127.0.0.1",
        )
        from app.main import app
        from app.database.base import Base
        from app.database.session import engine, SessionLocal
        from app.models.officer import Officer
        from app.security import hash_password
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
        app.state.disposable = True
        mount_ui(app, dist)

        try:
            Base.metadata.create_all(engine)
            credentials = {role: secrets.token_hex(8) for role in ("reviewer", "viewer", "admin")}
            with SessionLocal.begin() as db:
                for role, password in credentials.items():
                    db.add(Officer(username=role, full_name=f"Demo {role.title()}",
                                   password_hash=hash_password(password), role=role.upper(), is_active=True))
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                url = f"http://127.0.0.1:{sock.getsockname()[1]}"
                server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))

                def announce():
                    while not server.started:
                        time.sleep(0.1)
                    print(f"\nIrisVote | Fictional data only\n{url}")
                    for name, secret in credentials.items():
                        print(f"Temporary login | {name} | {secret}")
                    print("Choose Launch Demo and sign in as reviewer. Ctrl+C ends this session.", flush=True)
                    if os.environ.get("IRIS_DEMO_NO_BROWSER") != "1":
                        webbrowser.open(url)
                    elif os.getenv("IRIS_DEMO_TEST_STDIN") == "1":
                        sys.stdin.readline()
                        server.should_exit = True
                threading.Thread(target=announce, daemon=True).start()
                server.run(sockets=[sock])
        except KeyboardInterrupt:
            pass
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
