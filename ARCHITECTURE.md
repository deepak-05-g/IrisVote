# Architecture

IrisVote separates intake, matching and human review. It uses one shared local workspace per database. Records are fictional. The system cannot cast votes or change registration eligibility.

```mermaid
flowchart TD
    UI[React officer workspace] -->|Bearer token| API[FastAPI routes and role checks]
    API -->|Validated upload| EN[Enrollment service]
    EN --> CV[OpenCV and NumPy v1]
    CV -->|Packed features| EN
    EN -->|Fernet ciphertext| DB[(PostgreSQL or disposable SQLite)]
    EN --> MATCH[Same-eye comparison service]
    MATCH <--> DB
    API --> REVIEW[Evidence and review transactions]
    REVIEW <--> DB
    API --> READ[Aggregate and audit queries]
    READ --> DB
    API --> GEN[Generated teaching samples]
    GEN --> CV
    CLI[Separate evaluation CLI] --> CV
    CLI --> FILE[Local aggregate reports]
```

## Components

- `frontend/src` uses React, TypeScript and Vite. Typed API functions share authorization and redacted error handling. Local fonts, Lucide icons, the existing shadcn-style button primitive, Tailwind tooling and responsive CSS provide a consistent interface. The session provider holds the token, cursor positions and generated demonstration state in memory. Read requests use abort signals and view keys. Submission guards prevent repeated in-flight clicks.
- `backend/app/routes` validates input and enforces authentication. Authorization precedes multipart parsing. Two process-local slots bound upload, preview generation and retry work. A failed sign-in participates in a per-client throttle.
- `backend/app/iris_engine` implements decoding, localization, normalization, encoding and comparison without database dependencies. Only the synthetic sample generator supplies a visualization observer. The observer sees intermediate arrays before bit packing.
- `backend/app/services` coordinates template encryption, matching, retry and deletion. SQLAlchemy manages transactions. Alembic upgrades PostgreSQL while the isolated Windows launcher creates a temporary SQLite schema from the same ORM metadata.
- `research/iris_evaluation` loads only the pure image-processing and comparison modules from the application. No account, template key, HTTP service or database connection is needed.

## Consistency and recovery

Intake commits an enrollment before the matching run. A failure during the second step leaves a known enrollment reference. Check its status and retry that reference to avoid generating another attempt. New results and alert versions are published in a matching transaction. An unchanged rerun reuses the current alert. Changed evidence supersedes it. Review mutations require the revision inspected by the officer and append history in the same transaction.

PostgreSQL uses a shared or exclusive transaction-scoped advisory lock around related reads and writes. File-backed SQLite reserves a writer with `BEGIN IMMEDIATE` for the demo. Account and review versions protect stale clients. The demo does not establish production-scale concurrency.

## Execution boundaries

| Mode | Process and storage | Lifecycle |
| --- | --- | --- |
| Guided demonstration | Built SPA and API on one random loopback port, temporary SQLite and temporary keys | New on every launcher invocation |
| Development | Vite, FastAPI, Docker Compose PostgreSQL on loopback | Stable volume and externally maintained key |
| Evaluation | Python CLI, synthetic or approved external captures | In-memory processing, aggregate files in a new directory |

[Startup and configuration](INSTALLATION.md) · [Database relationships](DATABASE_SCHEMA.md) · [Privacy controls](SECURITY_AND_PRIVACY.md)
