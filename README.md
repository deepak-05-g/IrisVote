# IrisVote

**Iris-based biometric identification and duplicate voter registration detection**

Two records can carry different identifiers yet warrant a closer look. IrisVote helps an officer investigate this possibility by comparing a new iris sample against earlier same-eye enrollments. The officer sees the evidence and records a decision. Every registration remains intact.

This final-year engineering project is an **academic prototype**. Use fictional records and synthetic images. Controlled research requires separate authorization. The application has no voting, polling or automatic rejection functionality. Real-world recognition accuracy is unvalidated.

![Overview with four fictional registrations, three successful enrollments and one alert](docs/screenshots/overview.png)

## Run it on Windows

Install 64-bit Python 3.13 and Node.js 22.18 with npm. In PowerShell, run

```powershell
git clone https://github.com/deepak-05-g/IrisVote.git
Set-Location IrisVote
.\Start-Demo.bat
```

The launcher installs dependencies, builds the UI, opens a loopback address and prints temporary logins. No Docker or existing application credentials are required. Choose **Launch Demo** and use the **reviewer** login from that window. Press Ctrl+C there to stop. Restart the batch file for a fresh workspace.

| Trial | What to inspect in a fresh session |
| --- | --- |
| Sample A | A successful enrollment with no earlier left-eye candidates |
| Sample B | A different texture and no qualifying match against A |
| Repeat A | An alert linking the third fictional registration to the first |
| Low contrast | A failed quality check and no template |
| Investigation | Side-by-side evidence, an officer note and an audit entry |
| Viewer | Read-only access and a real API denial when checking intake permission |

The walkthrough submits generated PNGs through the enrollment route. Results depend on the gallery and configuration. See the [demonstration guide](DEMO_GUIDE.md) for a manual walkthrough and [installation](INSTALLATION.md) for PostgreSQL development.

## How it works

```mermaid
flowchart LR
  A[Fictional ID] --> B[Enroll one eye]
  B --> C{Usable image?}
  C -->|No| D[Failed attempt]
  C -->|Yes| E[Encrypt template and mask]
  E --> F[Same-eye search]
  F -->|Within threshold| G[Potential duplicate]
  F -->|No qualifying record| H[Record result]
  G --> I[Officer review]
  I --> J[Decision history]
```

React and TypeScript provide the officer workspace. FastAPI handles authorization and bounded uploads. OpenCV and NumPy locate the iris, unwrap its texture and compare masked phase codes. SQLAlchemy and Alembic manage PostgreSQL records. The launcher uses temporary SQLite.

![Synthetic processing stages and the result of a repeated sample](docs/screenshots/pipeline.png)

The [investigation screen](docs/screenshots/investigation.png) preserves evidence and checks review revisions. The [mobile overview](docs/screenshots/overview-390.png) shows the same totals as desktop. Administrators can manage officers and remove a biometric enrollment while preserving restricted, score-free review history.

## Evidence and reproducibility

The [testing report](TESTING_REPORT.md) covers Windows startup, PostgreSQL migrations, browser flows, role checks and offline experiments. After running the demo, choose a new output directory for each trial.

```powershell
.\.demo-env\Scripts\python.exe -m research.iris_evaluation --seed 42 --subjects 12 --out reports\trial-42
```

The [offline evaluator](research/iris_evaluation/README.md) reports failure counts, distributions, threshold behavior, search errors and timings. Synthetic trials demonstrate implementation behavior only. A low distance cannot establish identity or fraud.

## Technical guide

| Question | Read |
| --- | --- |
| How are workspaces, transactions and data separated? | [Architecture](ARCHITECTURE.md) · [Schema](DATABASE_SCHEMA.md) |
| How does the client interact with the server? | [API](API_DOCUMENTATION.md) |
| How are codes generated and compared? | [Algorithm](ALGORITHM_EXPLANATION.md) |
| Who can see or delete data? | [Security and privacy](SECURITY_AND_PRIVACY.md) |
| What is complete and what remains? | [Release files](CHANGESET.md) · [Checklist](PROJECT_COMPLETION_CHECKLIST.md) · [Future work](FUTURE_ENHANCEMENTS.md) · [Historical plan](PROJECT_COMPLETION_PLAN.md) |
