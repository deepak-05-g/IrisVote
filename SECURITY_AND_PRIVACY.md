# Security and privacy boundaries

The intended environment is a private loopback workspace. Do not collect real voter data, enroll people for elections or share the service over a network. Use generated images for demonstrations. The software cannot establish ownership, consent or licensing from image pixels.

| Operation | VIEWER | REVIEWER | ADMIN |
| --- | --- | --- | --- |
| Aggregate dashboard, alert evidence, live review history and matching status | Yes | Yes | Yes |
| Registration, manual enrollment, generation and processing previews | No | Yes | Yes |
| Retry matching and record decisions | No | Yes | Yes |
| Manage officers, delete biometrics and inspect deletion archives | No | No | Yes |
| Controlled research import | No | No | Only when configured |

The API checks the active officer, token version and role on protected calls. Passwords use Argon2id. Signed expiring JWTs use an independent secret and issuer. Logout and relevant account changes revoke earlier sessions. The React client holds tokens in memory and drops the session on reload, expiry or 401. Browser reload alone does not revoke a copied token. Login failure throttling and biometric admission limits apply per process.

## Data lifecycle

- Registration accepts only a synthetic ID. Intake lists contain references and IDs. Fictional notes must contain no personal or sensitive information.
- Multipart requests are bounded to 12 MiB total and 10 MiB for a single PNG or JPEG. The parser limits fields and has a 15-second read deadline. Structural and dimension checks precede OpenCV decode. Sides must be 128–4,096 pixels with at most 16 million pixels.
- Temporary upload parts close after processing. The application clears mutable upload and grayscale buffers where possible. Python memory, browser state, temporary OS storage and backup media do not provide guaranteed physical erasure.
- Successful template and mask bytes are encrypted separately with Fernet. Original uploads are not retained as application files or database records. Enrollment responses omit raw content, ciphertext, paths, dataset identifiers and subject pseudonyms. Visualization frames come only from generated examples. No live template or stored mask is returned.
- Review and account writes use revisions. PostgreSQL serializes related workflow mutations. Superseded evidence remains available until deletion. Analytics downloads contain aggregate counts, trends and configuration metadata only.
- Admin deletion requires an explicit confirmation string. The transaction removes the enrollment, its comparisons and related alerts, reconciles affected surviving queries and preserves the registration. An admin-only archive retains decision notes and references without scores, codes, thresholds or masks. Deleting a live row does not erase an earlier backup.

## Protect configuration and backups

Keep local environment files, database exports, logs, private research inputs and keys outside version control. Use separate random values for database access, signing and template encryption. Preserve the corresponding key and database backup as a recoverable pair under separate access controls. A new random key cannot recover old ciphertext. Do not recreate a volume to fix a configuration error.

For planned key rotation, stop all writers and create a protected restorable backup. Retain the current key in the active configuration. Prepare and securely record a different Fernet key. From `backend` run `..\.venv\Scripts\python.exe -m app.cli rotate-iris-template-key` and provide the new key at the hidden prompts. The service decrypts, re-encrypts and verifies before committing. On success, update the local configuration to the new key before restarting. Verify readiness and access on an authorized test record. On error, reconcile the committed state with the correct key before allowing writes. Never publish either key.

## Remaining boundaries

No liveness detection, organizational isolation, distributed throttling, independent security certification or automated retention schedule is provided. Officers share one workspace. Archive retention and disposal, backup access and external research approvals require a responsible operator.
