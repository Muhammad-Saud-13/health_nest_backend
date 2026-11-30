# 09 — Backend API Test Cases

These are API-level acceptance criteria derived from `Test Cases Design.txt`.
Mobile UI, BLE permissions/connection, and presentation-only assertions are
excluded. `Trace` identifies source coverage: `SOURCE` is present in the
source test design; `NEW` is added for backend contract coverage.

## TC01 — Authentication and account management

| Test ID | API-level acceptance criterion | Level | Trace | Phase |
|---|---|---|---|---|
| TC01-01 | Valid employee credentials return 2xx, a JWT response, and the expected `User` shape. | integration | SOURCE | FYP-1 |
| TC01-02 | Valid HR credentials authenticate and return role `HR`. | integration | SOURCE | FYP-1 |
| TC01-03 | Wrong password returns `401 AUTH_INVALID_CREDENTIALS` and no usable token. | integration | SOURCE | FYP-1 |
| TC01-04 | Correct credentials for an inactive account return `401 AUTH_ACCOUNT_INACTIVE` and no usable token; incorrect credentials still return `AUTH_INVALID_CREDENTIALS`. | integration | SOURCE | FYP-1 |
| TC01-05 | Employee calling a test-only route protected by `require_hr` receives `403 AUTH_FORBIDDEN`. | integration | SOURCE | FYP-1 |
| TC01-06 | Logout returns `204`; subsequent use of the invalidated token returns `401`. | integration | SOURCE | FYP-1 |
| TC01-07 | Proposed HR employee creation stores a hashed password and returns no password. | integration | SOURCE | FYP-2 |
| TC01-08 | Duplicate email returns `409 USER_EMAIL_EXISTS` and creates no account. | integration | SOURCE | FYP-2 |
| TC01-09 | Edit/deactivate/delete persist; deactivated users cannot log in. | integration | SOURCE | FYP-2 |
| TC01-10 | A deactivated user's previously issued token returns `401` on protected access. | integration | NEW | FYP-1 |

## TC02 — Organization management

| Test ID | API-level acceptance criterion | Level | Trace | Phase |
|---|---|---|---|---|
| TC02-01 | Department creation stores a valid department. | integration | SOURCE | FYP-2 |
| TC02-02 | Department edit/delete persist and return the updated/list result. | integration | SOURCE | FYP-2 |
| TC02-03 | Duplicate/empty department name returns validation/conflict and persists nothing. | integration | SOURCE | FYP-2 |
| TC02-04 | Employee creation stores the selected department relationship. | integration | SOURCE | FYP-2 |
| TC02-05 | Plant and shift-type APIs store names, times, and overnight flag. | integration | SOURCE | FYP-2 |
| TC02-06 | Shift assignment stores employee, shift type, and date. | integration | SOURCE | FYP-2 |
| TC02-07 | Duplicate shift assignment creates no second row. | integration | SOURCE | FYP-2 |
| TC02-08 | Device registration stores a unique identifier and label. | integration | SOURCE | FYP-2 |
| TC02-09 | Duplicate device identifier returns a conflict and creates no duplicate. | integration | SOURCE | FYP-2 |

## TC04 — Data acquisition and transmission

| Test ID | API-level acceptance criterion | Level | Trace | Phase |
|---|---|---|---|---|
| TC04-02 | Ingestion associates packets with the JWT user, ignoring any untrusted client user field. | integration | SOURCE | FYP-1 |
| TC04-03 | Valid sensor batch returns accepted/duplicate/rejected counts. | integration | SOURCE | FYP-1 |
| TC04-04 | Delayed/offline batch sync persists all valid packets. | integration | SOURCE | FYP-1 |
| TC04-05 | Retried batch is idempotent and reports duplicates without duplicate rows. | integration | SOURCE | FYP-1 |
| TC04-06 | Complete data produces a persisted 60-second processing window. | integration | SOURCE | FYP-1 |
| TC04-07 | Batches arriving out of capture-time order are persisted and windowed in capture-time order. | integration | NEW | FYP-1 |
| TC04-08 | An owned closed-session batch within grace is accepted, but creates no new alert. | integration | NEW | FYP-1 |
| TC04-09 | A batch beyond the grace period returns `409 SESSION_NOT_ACCEPTING_DATA`. | integration | NEW | FYP-1 |
| TC04-10 | A batch over the configured size returns `413 INGEST_BATCH_TOO_LARGE` before packet parsing. | integration | NEW | FYP-1 |
| TC04-11 | A future-timestamp packet is rejected in `rejected[].code` without failing valid siblings. | integration | NEW | FYP-1 |
| TC04-12 | Another user's session ID returns `404 SESSION_NOT_FOUND`. | integration | NEW | FYP-1 |
| TC04-13 | The bootstrap endpoint creates an `AUTO` session from the first valid packet when its capture time matches an unused roster assignment; response includes `session_id`. | integration | NEW | FYP-1 |
| TC04-14 | Bootstrap with no matching roster or an assignment that already has a session returns `409 SESSION_REQUIRED` without persisting the batch. | integration | NEW | FYP-1 |
| TC04-15 | Bootstrap while a session is active associates the batch with that session and returns its `session_id`. | integration | NEW | FYP-1 |

## TC05 — Feature extraction and classification

| Test ID | API/internal acceptance criterion | Level | Trace | Phase |
|---|---|---|---|---|
| TC05-01 | A valid PPG window produces peaks and RR intervals using shared conditioning. | unit | SOURCE | FYP-1 |
| TC05-02 | Known RR intervals produce expected mean heart rate and RMSSD within tolerance. | unit | SOURCE | FYP-1 |
| TC05-03 | Known accelerometer samples produce expected SMA. | unit | SOURCE | FYP-1 |
| TC05-04 | First approximately five minutes establish the shift temperature baseline and later windows compute `TEMP_delta`. | integration | SOURCE | FYP-1 |
| TC05-05 | A complete feature vector returns `CALM`/`STRESSED` and stressed probability. | integration | SOURCE | FYP-1 |
| TC05-06 | Classification persists features, timestamps, label, probability, calibration state, and model version. | integration | SOURCE | FYP-1 |
| TC05-07 | Fewer than the configured sample threshold produces an explicit skipped/insufficient state, not a successful classification. | unit | NEW | FYP-1 |
| TC05-08 | Peak/RR failure produces an internal processing state and does not fail ingestion. | integration | NEW | FYP-1 |
| TC05-09 | Artifact metadata matches feature order and the model is loaded once at startup. | integration | NEW | FYP-1 |
| TC05-10 | LOSO reports accuracy, macro F1, and confusion matrix without subject leakage. | unit | NEW | FYP-1 |
| TC05-11 | Re-processing the same window creates no duplicate classification. | integration | NEW | FYP-1 |
| TC05-12 | An empty first-five-minute baseline uses valid readings in the fixed next five minutes only after that interval elapses. | integration | NEW | FYP-1 |
| TC05-13 | An empty fallback interval remains pending until delayed captured-time data arrives, then waiting complete windows are processed. | integration | NEW | FYP-1 |
| TC05-14 | Feature-extraction quality failure is recorded on the processing window and does not fail ingestion. | integration | NEW | FYP-1 |
| TC05-15 | A delayed primary-interval reading supersedes a fallback baseline and refreshes prepared windows. | integration | NEW | FYP-1 |

## TC06 — SpO2 monitoring

| Test ID | API-level acceptance criterion | Level | Trace | Phase |
|---|---|---|---|---|
| TC06-01 | SpO2 93 creates a persisted `SPO2_LOW` alert. | integration | SOURCE | FYP-1 |
| TC06-02 | SpO2 97 creates no low-SpO2 alert. | integration | SOURCE | FYP-1 |
| TC06-03 | Low SpO2 alerts while ML label is `CALM` and leaves ML state unchanged. | integration | SOURCE | FYP-1 |
| TC06-04 | SpO2 history returns the caller's recent values. | integration | SOURCE | FYP-1 |
| TC06-05 | Proposed dashboard data includes SpO2 and low-SpO2 indicator for HR. | integration | SOURCE | FYP-2 |

## API side of TC07 — Employee mobile features

| Test ID | API-level acceptance criterion | Level | Trace | Phase |
|---|---|---|---|---|
| TC07-01 | Latest classification returns the current `CALM`/`STRESSED` label. | integration | SOURCE | FYP-1 |
| TC07-02 | Latest classification exposes the most recent heart-rate result. | integration | SOURCE | FYP-1 |
| TC07-03 | Latest response includes `label` and `stress_prob` in the range 0.0–1.0; the 0.85 display threshold remains app-side. | integration | SOURCE | FYP-1 |
| TC07-04 | API returns label/probability data at or below 0.85 without asserting an app display condition. | integration | SOURCE | FYP-1 |
| TC07-07 | 24-hour history returns only the caller's newest-first classifications. | integration | SOURCE | FYP-1 |

## API side of TC08 — Self reports

| Test ID | API-level acceptance criterion | Level | Trace | Phase |
|---|---|---|---|---|
| TC08-01 | Only one `SHIFT_START` self report is accepted per session. | integration | SOURCE | FYP-1 |
| TC08-02 | Multiple `ON_DEMAND` self reports are accepted for an eligible owned session. | integration | SOURCE | FYP-1 |
| TC08-03 | Complete self report returns 2xx and the created record with server ID/timestamp. | integration | SOURCE | FYP-1 |
| TC08-04 | Missing/out-of-range answers return validation errors and create no record. | integration | SOURCE | FYP-1 |
| TC08-05 | Stored report retains user, session, integer codes, kind, and timestamp. | integration | SOURCE | FYP-1 |
| TC08-06 | Configured divergence creates a `DIVERGENCE` alert without changing classification. | integration | SOURCE | FYP-2 |

## TC09 — Alerts and early warning

| Test ID | API-level acceptance criterion | Level | Trace | Phase |
|---|---|---|---|---|
| TC09-01 | Continuous `STRESSED` labels for configured duration create one open alert. | integration | SOURCE | FYP-1 |
| TC09-02 | Stress shorter than configured duration creates no sustained-stress alert. | integration | SOURCE | FYP-1 |
| TC09-03 | Proposed dashboard alert API returns authorized at-risk employees. | integration | SOURCE | FYP-2 |
| TC09-04 | Alert persists type, employee/session, timestamp, status, and handler fields. | integration | SOURCE | FYP-1 |
| TC09-05A | Employee dismissal is presentation-only; there is no employee acknowledgement API or backend state change, and the alert remains `OPEN`. | integration | NEW | FYP-1 |
| TC09-05B | Authorized HR/safety-officer handling changes status and records `handled_by`. | integration | SOURCE | FYP-2 |
| TC09-06 | HR dismissal changes status to `DISMISSED` and persists `handled_by`. | integration | SOURCE | FYP-2 |
| TC09-07 | Repeated stressed windows do not create a second open `STRESS_SUSTAINED`; cooldown behavior is enforced. | integration | NEW | FYP-1 |

## API side of TC10 — Dashboard analytics

| Test ID | API-level acceptance criterion | Level | Trace | Phase |
|---|---|---|---|---|
| TC10-01 | Employee-list API returns authorized employees with current state. | integration | SOURCE | FYP-2 |
| TC10-02 | Department analytics return aggregated average stress. | integration | SOURCE | FYP-2 |
| TC10-03 | Analytics identify the highest-stress department. | integration | SOURCE | FYP-2 |
| TC10-04 | Department comparison data is returned. | integration | SOURCE | FYP-2 |
| TC10-05 | Trend API returns daily/weekly time-series data. | integration | SOURCE | FYP-2 |
| TC10-06 | Employee detail returns authorized profile, history, and 24-hour data. | integration | SOURCE | FYP-2 |
| TC10-07 | Analytics filter by department, plant, shift, and date range. | integration | SOURCE | FYP-2 |
| TC10-08 | No-match filter returns a valid empty result. | integration | SOURCE | FYP-2 |
| TC10-09 | Heatmap API returns weekly shift-versus-department aggregates. | integration | SOURCE | FYP-2 |
| TC10-10 | Team-wellbeing API returns the seven-day aggregate trend. | integration | SOURCE | FYP-2 |
| TC10-11 | Comparison API returns ML prediction and self report side by side. | integration | SOURCE | FYP-2 |

## TC11 — Reporting

| Test ID | API-level acceptance criterion | Level | Trace | Phase |
|---|---|---|---|---|
| TC11-01 | Authorized HR weekly report request returns a PDF with required sections. | integration | SOURCE | FYP-2 |
| TC11-02 | No-data report request returns a safe empty/no-report response and no invalid PDF. | integration | SOURCE | FYP-2 |

## TC12 — Data management and authorization

| Test ID | API-level acceptance criterion | Level | Trace | Phase |
|---|---|---|---|---|
| TC12-01 | Successful flows create user, organization, ingestion, classification, alert, and self-report records in PostgreSQL. | integration | SOURCE | FYP-1 |
| TC12-02 | Employee history request returns only that employee's records. | integration | SOURCE | FYP-1 |
| TC12-03 | Proposed dashboard history filter returns only matching department/date records. | integration | SOURCE | FYP-2 |
| TC12-04 | A client-supplied `user_id` query parameter is ignored and returns only caller data; another user's `session_id` returns `404 SESSION_NOT_FOUND`. | integration | SOURCE | FYP-1 |
| TC12-05 | SQL-injection-style values in IDs, filters, and search fields are rejected/safely parameterized and do not alter query scope. | integration | NEW | FYP-1 |
| TC12-06 | Logs contain no passwords, bearer tokens, or sensitive raw sensor payloads. | integration | NEW | FYP-1 |

## Additional contract, readiness, and performance tests

| Test ID | API-level acceptance criterion | Level | Trace | Phase |
|---|---|---|---|---|
| TC13-01 | Starting a second active session returns `409 SESSION_ALREADY_ACTIVE`. | integration | NEW | FYP-1 |
| TC13-02 | Ending an already closed session is idempotent and returns the existing record without changing `ended_at`. | integration | NEW | FYP-1 |
| TC13-03 | `GET /api/v1/health` requires no authentication and returns `200 {"status":"ok"}`. | integration | NEW | FYP-1 |
| TC13-04 | Seed script creates one HR user, several employees, departments, one plant, and shift types. | integration | NEW | FYP-1 |
| TC13-05 | Complete-window classification meets NFR-1.1 within 5 seconds. | integration | NEW | FYP-1 |
| TC13-06 | At least 95% of normal API requests meet NFR-1.3's 2-second target. | integration | NEW | FYP-1 |
| TC13-07 | 50 simulated employees can stream concurrently within one organization. | integration | NEW | FYP-1 |
| TC13-08 | Assigned sessions lazily become `AUTO_CLOSED` at the roster end time, with `ended_at` equal to that scheduled time. | integration | NEW | FYP-1 |
| TC13-09 | An unassigned manual session lazily becomes `AUTO_CLOSED` after the configured duration (default eight hours). | integration | NEW | FYP-1 |
| TC13-10 | Manual end before the scheduled deadline sets `CLOSED` and server-time `ended_at`; if the deadline has passed, auto-close runs first and is returned unchanged. | integration | NEW | FYP-1 |
| TC13-11 | A roster assignment can have only one session, including closed sessions; unassigned manual sessions remain allowed. | integration | NEW | FYP-1 |
| TC13-12 | Manual start with no matching assignment returns `409 SHIFT_TYPE_SELECTION_REQUIRED`; retry with a valid plant `shift_type_id` creates an unassigned manual session. | integration | NEW | FYP-1 |
| TC13-13 | Manual start with multiple overlapping assignments returns `409 SHIFT_TYPE_SELECTION_REQUIRED`; retry with a selected type links the corresponding assignment. | integration | NEW | FYP-1 |
| TC13-14 | `GET /api/v1/me/shift-types` returns the authenticated employee's plant shift types ordered by name and ID. | integration | NEW | FYP-1 |

## Error-handling tests

| Test ID | Scenario | Expected result | Level | Trace | Phase |
|---|---|---|---|---|---|
| ERR-01 | Malformed JSON | `400 VALIDATION_JSON_INVALID`, standard body, details array. | integration | NEW | FYP-1 |
| ERR-02 | Missing bearer token | `401 AUTH_TOKEN_MISSING` and `WWW-Authenticate: Bearer`. | integration | NEW | FYP-1 |
| ERR-03 | Expired/revoked token | Stable 401 auth code and no protected data. | integration | NEW | FYP-1 |
| ERR-04 | Employee calls HR endpoint | `403 AUTH_FORBIDDEN`. | integration | NEW | FYP-1 |
| ERR-05 | Missing/unowned session | `404 SESSION_NOT_FOUND`. | integration | NEW | FYP-1 |
| ERR-06 | Closed session beyond grace | `409 SESSION_NOT_ACCEPTING_DATA`. | integration | NEW | FYP-1 |
| ERR-07 | Unsupported route method | `405 METHOD_NOT_ALLOWED`. | integration | NEW | FYP-1 |
| ERR-08 | The sixth failed login for the same email/client-IP pair within 15 minutes returns `429 RATE_LIMITED` and `Retry-After`; the first five return authentication errors. | integration | NEW | FYP-1 |
| ERR-09 | Oversized request body | Middleware returns 413 before JSON parsing. | integration | NEW | FYP-1 |
| ERR-10 | Mixed valid/invalid sensor batch | 2xx with accepted count and per-item `PACKET_*` codes. | integration | NEW | FYP-1 |
| ERR-11 | Duplicate sensor batch | 2xx existing result with result flags, never an error code. | integration | NEW | FYP-1 |
| ERR-12 | Insufficient ML window | Ingestion succeeds; internal window state is logged/stored. | integration | NEW | FYP-1 |
| ERR-13 | Unexpected exception | `500 INTERNAL_ERROR`, request ID, no stack trace/SQL. | integration | NEW | FYP-1 |
| ERR-14 | Temporary dependency failure | `503`, `Retry-After` when known, safe message. | integration | NEW | FYP-1 |
| ERR-15 | First-batch bootstrap has no eligible unused roster assignment | `409 SESSION_REQUIRED`; no session or batch is created. | integration | NEW | FYP-1 |

## FYP-1 end-to-end acceptance

| Test ID | Acceptance flow | Level | Trace | Phase |
|---|---|---|---|---|
| E2E-01 | Login with seeded employee → start shift → replay simulator batches → poll latest classification → state is available; stressed replay also creates the sustained-stress alert. | e2e | NEW | FYP-1 |

This is the primary FYP-1 acceptance test for the demonstrable vertical slice.

## Test strategy

- Run integration tests against real PostgreSQL/Supabase-compatible PostgreSQL,
  not SQLite. Partial unique indexes, `timestamptz`, and PostgreSQL constraint
  behavior are part of the contract.
- Use per-test database isolation and fixtures for users, sessions, alerts,
  batches, and sensor packets. Roll back or truncate deterministically.
- Use a synthetic PPG generator with known beat intervals for peak/RR/RMSSD
  tests and controlled accelerometer/temperature values for the other features.
- Keep a small WESAD excerpt for representative label/window and LOSO tests;
  do not use random overlapping splits.
- Use a deterministic classifier stub for API and simulator tests; run the
  trained artifact tests separately with pinned metadata.
- Measure NFR timing with warm services and record p95, not only mean latency.

**Sources:** `Test Cases Design.txt`; `05_API_CONTRACT.md`;
`08_ERROR_HANDLING.md`; `04_DB_SCHEMA.md`; `07_ML_SPEC.md`;
`Requirements_v2.docx`.

