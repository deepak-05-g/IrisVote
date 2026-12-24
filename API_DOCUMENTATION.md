# HTTP API

The development API is at `http://127.0.0.1:8000`. The demo uses its printed loopback URL. Inspect `/openapi.json` for the generated schema. Routes below use the `/api/v1` prefix except for health probes. Send JSON unless the operation specifies multipart. Use `Authorization: Bearer <access_token>` for protected routes. Never put tokens in URLs or committed examples.

| Method and route | Access | Contract |
| --- | --- | --- |
| `GET /health`, `/health/live`, `/health/ready` | Public | Process health or database readiness. An unready database returns 503. |
| `POST /auth/login` | Public | `username` and `password`. Returns bearer token, expiration and officer identity. |
| `GET /auth/me`, `POST /auth/logout` | Any officer | Identity or account-wide token revocation. Logout returns 204. |
| `GET /workspace/overview` | Any officer | Live counts, processing and failure groups, comparisons, 14 UTC days, current alerts, version and capacity. Viewers receive no recent intake rows. |
| `GET /workspace/reviews` | Any officer | Descending live review events, optionally `before_id` and `limit` up to 100. |
| `GET /registrations` | Reviewer, admin | References and synthetic IDs. Search with `search` and page using `before_id` and `limit`. |
| `POST /registrations` | Reviewer, admin | Only `synthetic_voter_id` is accepted. Successful creation returns 201 and the numeric reference. Duplicate ID returns 409. |
| `GET /synthetic-samples/{sample}` | Reviewer, admin | `A`, `B` or `poor`. Generated PNG data URLs only. No upload input or stored-record lookup. |
| `POST /registrations/{id}/iris-enrollments` | Reviewer, admin | Multipart `file` and `eye_side` of `left` or `right`. Processing triggers matching. |
| `GET /registrations/{id}/iris-enrollments`, `GET /iris-enrollments/{id}` | Reviewer, admin | Enrollment history or a single minimized processing record. |
| `GET /iris-enrollments/{id}/matching-status`, `GET /iris-enrollments/{id}/matches` | Any officer | Actual status and counts, or ranked candidate results. |
| `POST /iris-enrollments/{id}/match` | Reviewer, admin | Recompute for a saved enrollment. Check status on the returned object. |
| `GET /officer-dashboard/summary` | Any officer | Registration and enrollment totals and current alert counts by state. |
| `GET /duplicate-alerts` | Any officer | `status`, `eye`, `current_only`, `search`, `sort_by`, `before_id` and `limit`. Sort by `newest` or `lowest_distance`. Prefix a number with `A-` for an exact alert or `E-` for an enrollment. |
| `GET /duplicate-alerts/{id}` | Any officer | Two records, evidence and history. Use `history_limit` and `history_before_id`. |
| `PATCH /duplicate-alerts/{id}/review` | Reviewer, admin | Decision, required revision, optional expected status and 10–2,000 character note. |
| `GET /officers`, `POST /officers`, `PATCH /officers/{id}` | Admin | List or create accounts. Updates require `expected_revision` plus role or active state. |
| `GET /officers/audit-events` | Admin | Account change events. |
| `GET /research-datasets/import-settings`, `POST /research-datasets/import` | Admin | Read the enabled dataset code. Multipart import adds `registration_id`, `dataset_name` and `subject_reference` of form `R-` plus 16 uppercase hex digits. Disabled by default. |
| `DELETE /iris-enrollments/{id}/biometric-data` | Admin | JSON `confirmation` must equal `DELETE ` followed by the enrollment number. Removes live biometric evidence. |
| `GET /biometric-deletion-events`, `GET /biometric-deletion-events/{id}` | Admin | Restricted event list and archive detail. |

## Example review

After reading the current detail, submit its inspected revision and status with the intended action. This example assumes an unchanged first revision.

```json
{
  "expected_revision": 1,
  "expected_status": "PENDING_REVIEW",
  "status": "UNDER_REVIEW",
  "note": "Repeated synthetic sample. Check both references."
}
```

Pending alerts may move to under review, dismissed or escalated. Under-review and escalated alerts can be referred with `CONFIRMED_POTENTIAL_DUPLICATE`, dismissed or moved between those two working states. Dismissal and referral close the decision path. Same-status notes still advance the revision.

## Recovery

401 requires a new login. A 403 indicates a role or configuration gate. Re-read a 409 conflict and have the officer check any draft. A 413 concerns size and a 415 concerns type. For 422 processing errors or 503 matching errors, check `detail.enrollment` before repeating an upload. A saved failed attempt and an invalid request are different outcomes. A 429 indicates throttling or exhausted work slots. After a lost connection, inspect history before retrying.
