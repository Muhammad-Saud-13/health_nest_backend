# 06 — Backend Decisions Log

Status values:

- **LOCKED** — confirmed and must be preserved.
- **ASSUMPTION** — recommended working answer; requires confirmation before
  becoming final.
- **OPEN** — unresolved. Every source OPEN item below has a recommended answer
  marked ASSUMPTION so it is not decided silently.

| ID | Decision | Reason | Status |
|---|---|---|---|
| D-01 | FastAPI, not Flask | `00_SOURCE_PRIORITY.md` resolves the framework conflict in favor of FastAPI. | LOCKED |
| D-02 | Single organization; no tenant IDs | The initial implementation targets one organization for FYP scope. | LOCKED |
| D-03 | Two ML classes: `CALM` and `STRESSED` | The current FYP-1 contract and ML scope define two classes. | LOCKED |
| D-04 | SpO2 is separate and rule-based; low means `< 95%` | SpO2 is never an ML input and is evaluated independently. | LOCKED |
| D-05 | JWT bearer authentication issued by this backend | The app sends `Authorization: Bearer <token>` and does not connect to Supabase. | LOCKED |
| D-06 | Mobile app polls; no push, vibration, WebSocket, or SSE | The app contract explicitly removes push and vibration behavior. | LOCKED |
| D-07 | Backend windows are 60 seconds with a 30-second step | The app's five-minute mock window is mock-only; the backend follows the ML/app contract. | LOCKED |
| D-08 | Ingestion returns per-item partial success | Invalid packets are rejected individually; one bad packet must not fail the whole batch. | LOCKED |
| D-09 | Sensor and self-report writes are idempotent | Offline retries, duplicates, and delayed uploads are expected. | LOCKED |
| D-10 | Authenticated user is derived from the JWT | Client-supplied user identity must not control ownership or authorization. | LOCKED |
| D-11 | Original capture timestamps are preserved | Processing and history depend on event time, not upload/receipt time. | LOCKED |
| D-12 | Two FYP-1 ingestion tables are added: `ingestion_batches` and `sensor_packets` | The source report says eleven tables, but reliable delayed/idempotent ingestion requires short-term persistence. | ASSUMPTION |
| D-13 | Valid packets are persisted short-term; windows are built from persisted data; raw packets expire | In-memory buffering loses data on restart or across workers and cannot safely assemble late/out-of-order uploads. | ASSUMPTION |
| D-14 | FYP-1 window processing runs inline after ingestion if NFR-1.1 is met | Inline processing gives the earliest end-to-end demo path; move to a background worker only if the five-second limit is missed. | ASSUMPTION |
| D-15 | Use `/api/v1` as the prefix for all routes; deployment hostname is environment-configured | The backend owns the versioned API path and the app configures its base URL. | LOCKED |
| D-16 | `POST /api/v1/auth/logout` returns `204 No Content` | Simple logout response and no response body are sufficient for the app. | LOCKED |
| D-17 | `POST /api/v1/me/shift-sessions/{session_id}/end` is the end-session method | A single write method is simpler for the FYP-1 mobile client. | LOCKED |
| D-18 | Employee alert dismissal is local UI state only; no employee acknowledgement endpoint or backend write exists. Authorized HR/safety-officer acknowledgement or dismissal is a separate FYP-2 dashboard operation. | The employee's passive display action must not create an operational handling record; HR/safety-officer handling is recorded server-side. | LOCKED |
| D-19 | Forgot-password returns `200` with a generic message | Prevents email enumeration; FYP-1 may implement this as a stub. | LOCKED |
| D-20 | FYP-1 employee mobile auth uses one JWT with a configurable hard expiry defaulting to eight hours; no refresh token or separate idle expiry | Keeps mobile authentication simple; token expiry applies regardless of activity. FYP-2 may add access/refresh tokens for HR/safety-officer users while retaining the eight-hour employee token. | LOCKED |
| D-21 | Login rate limiting returns `429 RATE_LIMITED` with `Retry-After` | Protects the authentication endpoint from repeated attempts and gives the client a retry interval. | LOCKED |
| D-22 | Add unauthenticated `GET /api/v1/health`, returning `200 {"status":"ok"}` | Provides a deployment/readiness probe without exposing protected data. | LOCKED |
| D-23 | Sensor/check-in grace period is 24 hours after session closure | Supports late offline uploads while preventing indefinite writes to old sessions. | LOCKED |
| D-24 | Closed-session late data is stored/classified but cannot create new alerts | Prevents historical replay from creating current operational alerts. | LOCKED |
| D-25 | Missing or unowned session returns `SESSION_NOT_FOUND` (404); beyond grace returns `SESSION_NOT_ACCEPTING_DATA` (409) | Separates resource ownership/not-found from a known session that no longer accepts writes. | LOCKED |
| D-26 | Each queued offline item is one POST with its own UUID `batch_id` | Prevents ambiguity when retrying individual queue items. | LOCKED |
| D-27 | Maximum sensor request is 50 packets and 1 MiB body | Matches the app sync cycle while bounding request size. | LOCKED |
| D-28 | Classification history is newest first, defaults to `limit=100`, maximum `limit=500`, and uses an optional opaque cursor with an `items`/`next_cursor` response envelope | Keeps five-second polling lightweight while permitting bounded history reads. | LOCKED |
| D-29 | Latest classification is scoped to the caller's active session; no active session returns `200 null` | Prevents stale prior-session state from appearing as current state. | LOCKED |
| D-30 | Classification responses include additive `model_version`; mobile alert responses do not include an employee acknowledgement field | Model observability is useful to backend/app integration; employee display dismissal is not persisted. | LOCKED |
| D-31 | Employee alert dismissal is local only and leaves the server alert `OPEN`; authorized HR/safety-officer handling records the handler and final status | Separates passive employee presentation from operational handling. | LOCKED |
| D-32 | Employees may write sensor/check-in data for their own `ACTIVE`, `CLOSED`, or `AUTO_CLOSED` session during the 24-hour grace period | Supports offline uploads after shift closure while preserving caller ownership. | LOCKED |
| D-33 | Sensor fallback deduplication is `(user_id, session_id, captured_at)` until a client packet ID exists | The current packet has no per-packet identifier; timestamps are the available fallback. | LOCKED |
| D-34 | PPG samples use a fixed 100 Hz time base beginning at packet timestamp | The packet has no per-sample time base; this is the documented ML assumption. | LOCKED |
| D-35 | Reject packet timestamps more than five minutes in the future; accept late timestamps within the 24-hour session grace period | Provides a bounded clock-skew policy while supporting delayed uploads. | LOCKED |
| D-36 | FYP-1 uses one accelerometer triple per packet; FYP-2 real-band ingestion may use arrays | The current app shape has one triple, while the vendor stream may have a separate accelerometer rate. | LOCKED |
| D-37 | Baseline temperature uses the first approximately five minutes; windows before readiness have `is_calibrating=true` | Matches FR-5.5 and the app contract. | LOCKED |
| D-38 | Sustained stress is measured in capture time; the configurable FYP-1 demo duration is two minutes; do not create a duplicate while an alert of the same session/type is open | Capture-time evaluation is stable under delayed uploads; two minutes is selected for the demo so an alert can be observed without waiting through an extended replay. | LOCKED |
| D-39 | SpO2 alert threshold remains `< 95.0` and evaluation is independent of the ML model | These two parts are explicitly required by the backend scope. | LOCKED |
| D-40 | Store timestamps in UTC; derive roster dates using `Asia/Karachi`; lazily auto-close assigned sessions at scheduled shift end and unassigned manual sessions after configurable `MANUAL_SESSION_DURATION_HOURS` (default 8) | Follows roster end times while giving manually started, unassigned sessions a bounded duration without requiring a background scheduler. | ASSUMPTION |
| D-41 | Enforce one active session per user with a partial unique index | Prevents race-condition duplicates at the database boundary. | LOCKED |
| D-42 | Enforce one open alert per `(session_id, type)` with a partial unique index | Implements alert deduplication and cooldown at the database boundary. | LOCKED |
| D-43 | Enforce one `SHIFT_START` check-in per session with a partial unique index; an idempotent retry returns the existing record; check-ins are not edited | Makes queued retries safe and preserves submitted history. | LOCKED |
| D-44 | Enforce one classification per `(session_id, window_start)` | Prevents duplicate processing results from retries or multiple workers. | LOCKED |
| D-45 | Enforce unique email, employee code, device UUID, batch/user key, and sensor fallback key | Supports identity, device, batch, and packet deduplication. | LOCKED |
| D-46 | Use `users.token_version` for logout invalidation; no `revoked_tokens` table in FYP-1 | Token version invalidates all of the user's previously issued tokens without per-token revocation records. | LOCKED |
| D-47 | Employee display dismissal is not persisted; HR/safety-officer acknowledgement/dismissal uses `handled_by` and status | Prevents a local display action from masquerading as operational handling. | LOCKED |
| D-48 | Add `classifications.model_version` | Allows stub and trained artifacts to be distinguished in stored results. | LOCKED |
| D-49 | FYP-1 seed creates one HR user, a few employees, departments, one plant, and shift types | Replaces FYP-1 organization-management APIs while preserving the schema for FYP-2. | LOCKED |
| D-50 | The proposed dashboard routes remain PROPOSED and FYP-2 | Source documents define capabilities but not final paths, fields, or pagination. | LOCKED |
| D-51 | Use seconds-based peak spacing: 0.4 seconds converted with `ceil(0.4 * sample_rate)` | The guide's training `distance=40` at 64 Hz (0.625 seconds) conflicts with its live 0.4-second rule; shared training/live behavior must be rate-based. | ASSUMPTION |
| D-52 | Use shared PPG conditioning: detrend, approximately 0.5–4 Hz bandpass, tuned prominence, RR rejection around 300–2000 ms, and a minimum valid-beat count | Training and live prediction must produce comparable features; exact values require tuning. | ASSUMPTION |
| D-53 | Training temperature baseline is the first five minutes of each subject recording, independent of labels | Aligns training `TEMP_delta` with the live shift baseline. | LOCKED |
| D-54 | Classifier interface is `predict(features) -> (label, probability)` for both stub and Random Forest | Keeps simulator behavior and trained inference behind one service contract. | LOCKED |
| D-55 | Use `class_weight="balanced"` and report accuracy, macro F1, and confusion matrix under LOSO | Makes class imbalance visible and avoids relying on accuracy alone. | ASSUMPTION |
| D-56 | Use joblib plus `model_meta.json`, load once at startup, and persist `model_version` | Prevents per-request model loading and makes feature/class/version compatibility inspectable. | ASSUMPTION |
| D-57 | Require at least 90% expected samples; store explicit skipped/failed-window outcomes instead of fabricated classifications | Protects feature validity when delayed or incomplete data cannot form a reliable window. | ASSUMPTION |
| D-58 | FR-9.1 sustained-stress alerting uses the `STRESSED` label; probability `0.85` is display-only and is the default app notice threshold, triggered only when exceeded | Separates operational sustained-state alerts from the mobile elevated-stress display threshold. | LOCKED |
| D-59 | Treat SpO2 `0`/`null` as unavailable; accept and persist values 1.0–100.0; each valid value below 95.0 independently triggers the low-SpO2 rule, deduplicated to one open alert per session/type | Provides a precise ingestion and history contract while excluding unavailable values from alerts and stored readings. | LOCKED |
| D-60 | FYP-1 does not apply a separate inactivity timeout; the eight-hour JWT expiry is absolute | Avoids an additional idle-session policy in the employee mobile flow; `last_activity_at` remains unused and may support a future policy. | LOCKED |
| D-61 | Use SQLAlchemy 2.0 with psycopg3 | Provides the current typed ORM/database access baseline for FastAPI and PostgreSQL. | ASSUMPTION |
| D-62 | Use a Supabase direct or session-pooler PostgreSQL connection according to deployment workload | Preserves PostgreSQL compatibility while allowing connection management appropriate to the deployment. | ASSUMPTION |
| D-63 | Use Argon2id for password hashing | Argon2id hash/verify was verified in the project Python environment; bcrypt's installed Passlib integration failed compatibility testing. | ASSUMPTION |
| D-64 | Read seed credentials from environment variables and never commit them | Prevents demo credentials from becoming source-controlled secrets. | ASSUMPTION |
| D-65 | Use `Asia/Karachi` as the organization timezone | Matches the deployment context used for shift-date derivation. | LOCKED |
| D-66 | Allow `http://localhost:50925` for local development; configure production dashboard/mobile origins separately | Browser clients require explicit origins; the production origin list is not defined yet. | ASSUMPTION |
| D-67 | Confirm and pin the supported Python version before implementation | Runtime version affects dependency compatibility and deployment reproducibility. | ASSUMPTION |
| D-68 | Store the model artifact under a repository-configured path supplied by application settings | Keeps deployment location configurable while preserving one startup-loaded artifact; the final path is not yet defined. | ASSUMPTION |
| D-69 | Configure JWT signing with an environment-supplied `JWT_SECRET_KEY` of at least 32 characters and HS256 | Avoids an unsafe committed/default signing key; auth requests fail with `INTERNAL_CONFIGURATION_ERROR` if the setting is absent. | ASSUMPTION |
| D-70 | Inactive account with a correct password returns `401 AUTH_ACCOUNT_INACTIVE` and `This account is inactive.`; wrong credentials remain `AUTH_INVALID_CREDENTIALS` | Distinguishes a legitimately authenticated inactive account without exposing account status to a caller with an incorrect password. | LOCKED |
| D-71 | Configure the in-memory login limiter through `LOGIN_RATE_LIMIT_ATTEMPTS` and `LOGIN_RATE_LIMIT_WINDOW_SECONDS` (defaults 5 and 900) per email/client-IP pair | Accepted for the current single-process/demo scope; the counter resets on restart and is not shared across workers, so production multi-worker deployment needs a shared store. | LOCKED |
| D-72 | Configure `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` through the environment; default to 480 minutes for FYP-1 | Allows deployment-specific token lifetime while keeping the agreed eight-hour employee mobile default. | LOCKED |
| D-73 | When a bootstrap batch arrives with an active session, associate it with that session and return its `session_id`. Otherwise, create an `AUTO` session only if the first valid packet's capture time is covered by exactly one unused roster assignment; set `started_at` to that capture time. With no unique eligible assignment, return `409 SESSION_REQUIRED` without processing the batch. Use `POST /api/v1/me/sensor-data` for bootstrap and the existing session-scoped route thereafter. | Enables roster-aware first-packet startup while keeping later/offline writes tied to an explicit session ID. | ASSUMPTION |
| D-74 | A roster assignment may have at most one session, regardless of session status; enforce this in PostgreSQL. A manual session may have a null `assignment_id`. | Prevents a used assignment from silently creating another monitoring record while retaining an explicit manual-start fallback. | ASSUMPTION |
| D-75 | Manual end is online-only, first applies lazy auto-close, and is idempotent for closed sessions. Manual start with a single matching unused assignment links it automatically; when no assignment matches, a selected `shift_type_id` starts an unassigned manual session. | Makes manual unassigned sessions compatible with the required shift type and preserves exact scheduled `ended_at` values. | ASSUMPTION |
| D-76 | If manual start finds zero or multiple matching unused roster assignments and no `shift_type_id` was supplied, return `409 SHIFT_TYPE_SELECTION_REQUIRED`. The app then requests `GET /api/v1/me/shift-types`, shows all types for the employee's plant, and retries with the selected type. If the selected type identifies one of multiple matching assignments, link that assignment; otherwise create an unassigned manual session. | Lets a worker resolve missing/overlapping roster matches rather than showing the conflict as an error or silently choosing a shift. | ASSUMPTION |
| D-77 | Keep raw sensor packets for 48 hours after server receipt; reject packet capture timestamps older than 48 hours at ingestion. | The retention period bounds short-term storage and prevents accepting data that would already be outside its raw-packet lifetime. | ASSUMPTION |
| D-78 | Anchor live windows to `shift_sessions.started_at`: 60-second windows, advancing every 30 seconds. A window is data-complete with at least 90% of expected PPG samples and at least one accelerometer and temperature observation; use the configured PPG sample rate. | Gives stable per-session boundaries for out-of-order uploads. The app supplies one accelerometer triple and temperature value per packet without fixed live sample rates, so their expected counts cannot be inferred. | LOCKED |
| D-79 | Persist one internal processing-window record per `(session_id, window_start)` with sample counts, calibration state, processing status, and a safe failure code. | Keeps incomplete and failed processing outcomes distinct from successful classification rows and makes retries/recovery idempotent. | LOCKED |
| D-80 | Initial feature-extractor defaults are a second-order 0.5–4 Hz Butterworth bandpass, 0.5 standard-deviation peak prominence after normalization, 0.4-second minimum peak spacing, 0.3–2.0-second RR bounds, at least three valid RR intervals, and a 300-second temperature baseline. | Makes the pure FYP-1 extractor testable while keeping thresholds explicit and configurable; validate against representative WESAD and live-band data before treating them as tuned values. | ASSUMPTION |
| D-81 | Use valid temperature observations from `[shift start, +5m)` for the baseline. If that interval is empty, wait until `[+5m, +10m)` has elapsed and use its valid observations with status `FALLBACK`. If both intervals are empty, keep the baseline `PENDING` and skip feature extraction; delayed observations can complete it. A late primary-interval observation takes precedence over a previously selected fallback. | Applies the app owner's approved fallback while ensuring a still-open interval is not mistaken for an empty one and delayed uploads can recover calibration. | LOCKED | 
| D-82 | `baseline_window_count` is the number of valid temperature observations included in the selected baseline average. | Makes the existing session-response count reflect the observations actually used to calculate the baseline. | LOCKED |
| D-83 | Use the calibrated SVM pipeline (`StandardScaler` + `SVC(class_weight="balanced", probability=True, random_state=42)`) packaged as `app/ml/artifacts/healthnest_model_v1.joblib` and `app/ml/artifacts/model_v1_meta.json` (`model_version="v1"`, `ML_CLASSIFIER_MODE=artifact`) as the default FYP-1 classifier, while keeping `StubClassifier` available via `ML_CLASSIFIER_MODE=stub`. | Delivers `0.905` mean LOSO subject accuracy and `0.897` macro F1 with calibrated probabilities in `[0.0, 1.0]` while preserving the `predict(features) -> (label, stress_prob)` contract; differs from the earlier Random Forest wording in `FR-5.6`/`07_ML_SPEC.md`. | ASSUMPTION |
| D-84 | The deployed WESAD training script (`app/ml/training/wesad_advance_feature_extraction.py`) is not fully aligned with live inference: training uses 64 Hz BVP, 4th-order Butterworth, `0.333–1.5s` RR bounds with a `±30%` median filter and at least 20 valid intervals, plus a calm-label temperature baseline; live uses the configured 100 Hz PPG contract, 2nd-order Butterworth, `0.3–2.0s` RR bounds with at least 3 intervals, and a first-five-minute shift baseline. Live accelerometer triples are also sampled per packet rather than at WESAD's fixed 32 Hz. | Makes the delivered-v1 compatibility gap explicit; matching units and the rate-aware live sample math do not establish equivalent feature distributions. Confirm the sensor rate and retrain/validate with aligned preprocessing before field claims. | ASSUMPTION |

## Source open decisions and recommended answers

The following are the twelve open decisions listed in
`APP_CONTRACT_NOTES.md`, section 13. Their current status reflects the
user-approved backend contract; remaining FYP-2 and internal-policy items are
still explicitly open.

| Source item | Recommended answer | Status |
|---|---|---|
| 1. Base URL and API versioning | Use `/api/v1`; deployment hostname remains environment configuration. | LOCKED |
| 2. JWT claims, expiry, refresh, and logout | Include user ID, role, token version, issued-at, and expiry; configure the absolute expiry from the environment (default 480 minutes), no refresh in FYP-1, and increment `users.token_version` on logout. | LOCKED |
| 3. Final sensor batch schema, batch ID, max batch/payload | One queued item per POST, UUID `batch_id`, maximum 50 packets and 1 MiB body. | LOCKED |
| 4. Accelerometer handling | One triple per packet in FYP-1; support arrays when the real band is integrated in FYP-2. | LOCKED |
| 5. PPG time base and clock skew | Fixed 100 Hz from packet timestamp; reject future timestamps beyond five minutes and accept late data within the 24-hour grace period. | LOCKED |
| 6. Window, step, calibration, model version | 60-second window, 30-second step, approximately five-minute baseline, `is_calibrating`, and persisted `model_version`. | LOCKED |
| 7. Sustained stress, cooldown, SpO2 thresholds | Two minutes of capture-time `STRESSED` for the configurable FYP-1 demo threshold; no duplicate open alert per session/type; SpO2 `<95.0`. | LOCKED |
| 8. Shift rules, auto-close, overnight, timezone | One active session; assigned sessions lazily close at the roster's scheduled end; unassigned manual sessions lazily close after configurable duration (default 8 hours); timestamps are UTC and roster dates use `Asia/Karachi`. | ASSUMPTION |
| 9. Check-in uniqueness and edits | One `SHIFT_START` per session, idempotent existing-record response, multiple `ON_DEMAND`, no edits. | LOCKED |
| 10. Pagination and retention | Newest-first cursor/limit history, default 100/max 500, `items`/`next_cursor` response envelope; FYP-1 API history covers 24 hours, longer retention is a backend policy. | LOCKED |
| 11. No classification yet | Return `200` with `null`, scoped to the active session. | LOCKED |
| 12. Employee acknowledgement vs HR `handled_by` | Employee dismissal is local UI state only; HR/safety-officer handling records `handled_by` and final status. | LOCKED |

## Recorded conflicts

| Conflict | Resolution |
|---|---|
| Older documents say Flask; priority source says FastAPI. | FastAPI is LOCKED. |
| `FEATURES TO ADD.docx` proposes four ML classes; app/ML scope defines two for FYP-1. | Two classes are LOCKED for FYP-1; four states are FYP-2 future scope. |
| Older assumed routes use `/sensor-data`, user query parameters, and `/checkins`. | `/api/v1/me/...` routes are the current app-facing contract. |
| Older flow describes vibration/push; app contract removes them. | Polling and passive acknowledgement are LOCKED. |
| App wording says writes require an active session while offline uploads can arrive late. | Own closed/auto-closed sessions are accepted for 24 hours after closure; late closed-session data cannot create new alerts. |

**Sources:** `00_SOURCE_PRIORITY.md`; `APP_CONTRACT_NOTES.md`, sections 1–13;
`Requirements_v2.docx`; `DATABASE SCHEMA v1.docx`; current FYP-1 slice.

