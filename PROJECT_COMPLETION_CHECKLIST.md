# IrisVote completion checklist

Based on main at 4461fe0. Scope is a local academic prototype with fictional records, human investigation and separate evaluation.

- [x] Compare both trees including ignored build dependencies, account for local changes and preserve the original repository history.
- [x] Inspect routes, models, seven migrations, configuration, engine, clients and existing tests against the completion plan.
- [x] Merge demo intake, two fixtures, immediate match status and navigation. Keep guarded requests, pagination and conflict recovery.
- [x] Add isolated demo startup and restart, fresh builds, schema-aware readiness and encoded database URL handling.
- [x] Generate synthetic-only stage previews and test them against the existing v1 pipeline.
- [x] Add authorized overview, trends, search, processing metrics and review history.
- [x] Deliver responsive navigation, login, records, investigations, analytics, audit, settings and officer management.
- [x] Exercise six guided scenarios through real API calls.
- [x] Add offline synthetic and external-manifest evaluation, denominators, reports and regression tests.
- [x] Verify on disposable PostgreSQL and SQLite, run browser and client tests, inspect responsive layouts.
- [x] Update documentation, include synthetic screenshots and test evidence, verify clean checkout.
- [x] Inspect staged content, verify remote and publish without rewriting history.

The [release file index](CHANGESET.md) lists the preserved baseline work, additions and modifications. The [testing report](TESTING_REPORT.md) records the 206 passing cases, environment, evidence limits and remaining warning. The evaluated corpus and screenshots are synthetic. External datasets, independent validation and any upgrade of the existing database remain outside the release run.

## Audit findings

The demo contained the same backend, migrations, tests and plan plus a disposable launcher, generated samples and focused UI changes. Its launcher assumed ignored build output and a permanent dependency marker. The original tree had substantial uncommitted security, v1 compatibility and test work, preserved separately. The landing page advertised out-of-scope polling. The original registration form changed its ID after success. Enrollment hid match status. Investigation lacked cross-page search. Aggregate processing outcomes, time series, guided experiments and a separate evaluation CLI were missing. The SQL probe accepted stale schemas and Alembic configuration interpolated percent-encoded URLs. Authentication, encrypted storage, review revisions and deletion archives should be reused. Never run tests against existing databases or use real voter records.
