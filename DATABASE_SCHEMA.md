# Database schema

The durable schema is defined in `backend/alembic/versions` and mapped by `backend/app/models`. The checked PostgreSQL head is `20261206_0007`. SQLite demonstration and unit-test schemas come directly from ORM metadata.

```mermaid
erDiagram
    registrations ||--o{ iris_enrollments : has
    iris_enrollments ||--o{ iris_match_results : query
    iris_enrollments ||--o{ iris_match_results : candidate
    iris_enrollments ||--o{ duplicate_alerts : query
    iris_enrollments ||--o{ duplicate_alerts : best_candidate
    registrations ||--o{ duplicate_alerts : candidate
    duplicate_alerts ||--o{ duplicate_alert_reviews : receives
    officers o|--o{ duplicate_alert_reviews : reviews
    officers ||--o{ officer_audit_events : target
    officers o|--o{ officer_audit_events : actor
    biometric_deletion_events ||--o{ biometric_deletion_alert_archive : preserves
    biometric_deletion_events ||--o{ biometric_deletion_review_archive : preserves
```

| Tables | Data and invariants |
| --- | --- |
| `registrations` | Numeric reference and unique `IV-` plus six uppercase alphanumeric characters. The new intake path generates fictional legacy fields. Biometrics never control registration status. |
| `iris_enrollments` | Registration FK, eye, source, processing and matching states, failure codes, quality and version metadata. Successful rows have encrypted template and mask. No raw image column. |
| `iris_match_results` | Query and candidate enrollment references, distance, threshold, valid bits, shift, qualification and comparator metadata. Ranked results reduce to the best enrollment per candidate registration. |
| `duplicate_alerts` | Best qualifying pair, comparison values, timestamps, revision and latest decision. A partial unique index permits one active alert for a query and candidate registration while preserving superseded versions. |
| `duplicate_alert_reviews` | Previous and new states, note, reviewer reference and creation time. Legacy reviewer text can survive without a linked officer. |
| `officers` and `officer_audit_events` | Officer UUID, login name, Argon2id hash, active flag, role and token version. Events track bootstrap, creation, role and activation changes. |
| `biometric_deletion_events` and both archive tables | Independent references to the deleted enrollment, affected alerts and historical reviews. Archive rows refer to their deletion event. Restricted notes and reviewer references survive without biometric payloads or comparison values. |

## Upgrade path

Revisions 0001–0005 introduce registration, enrollment, matching, officer identity and protection. Revision 0006 adds evidence revisions, supersession and failed comparison counts. Revision 0007 adds packed format version 1 to enrollments, match results and alerts with a legacy default. No re-encoding is required. The readiness probe checks the PostgreSQL migration head and returns a generic 503 for an older schema.

Stop workers and protect the database and its matching key before applying migrations. Use the [installation guide](INSTALLATION.md). The tests cover fresh and seeded upgrades and verify unchanged legacy ciphertext. They never run migrations on the user's existing database.
