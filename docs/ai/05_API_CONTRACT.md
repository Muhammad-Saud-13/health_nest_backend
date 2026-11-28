# 05 — API Contract

This is the canonical app-facing contract for FYP-1 mobile integration:
endpoint paths, request/response JSON, field meanings, status codes, stable
errors, idempotency, and timing expectations belong here. The deployed
hostname is environment-specific; clients append these `/api/v1/...` paths to
their configured service base URL. `08_ERROR_HANDLING.md` contains backend
implementation notes only.

## Contract rules

- REST over HTTPS/TLS with JSON bodies.
- Timestamps are ISO 8601 UTC, for example
  `2026-11-13T08:15:00.123Z`.
- Authenticated user identity is derived from the JWT. A client-supplied
  `user_id` is never trusted.
- Employees may read and write only their own records and their own session.
  Sensor data and self reports are accepted for `ACTIVE`, `CLOSED`, or
  `AUTO_CLOSED` sessions within 24 hours after session closure. Late data is
  classified and stored but must not create new
  alerts for a closed session.
- Enum strings are uppercase exactly as shown.
- Lists are newest first unless an endpoint says otherwise.
- Mobile polling reads must remain lightweight; the app polls approximately
  every five seconds.

## Versioning and health

All routes in this document use the `/api/v1` path prefix. This is the path
suffix after the deployment-specific hostname, not a complete base URL. For
example, the login route is `POST /api/v1/auth/login`. `GET /api/v1/health` is
an unauthenticated lightweight health check and returns `200` with
`{"status":"ok"}`.

## Authentication

All protected endpoints require:

```text
Authorization: Bearer <JWT>
```

JWTs are issued by this backend, not by Supabase. Invalid, expired, revoked, or
inactive-user tokens return `401`. Passwords are hashed and never returned.
Forgot-password responses are generic and must not reveal whether an email
exists. Logout invalidates the token according to the token-version/revocation
decision recorded in `06_DECISIONS.md`.

FYP-1 employee mobile authentication uses one JWT with an absolute expiry,
defaulting to eight hours (`JWT_ACCESS_TOKEN_EXPIRE_MINUTES=480`); no refresh
token or separate inactivity timeout is used. The expiry can be configured
through the environment.

Implementation security settings: passwords are stored using Argon2id.
Bearer JWTs use HS256 and carry the user ID (`sub`), role, token version,
issued-at time, and expiry. Set `JWT_SECRET_KEY` to a secret of at least 32
characters; there is no committed or implicit signing-key fallback.

Login distinguishes invalid email/password (`401 AUTH_INVALID_CREDENTIALS`)
from an inactive account when the supplied password is correct
(`401 AUTH_ACCOUNT_INACTIVE`). The in-memory login limiter allows five failed
attempts per email/client-IP pair in 15 minutes; it is process-local and is not
suitable for a multi-worker deployment. Configure its threshold and window
with `LOGIN_RATE_LIMIT_ATTEMPTS` and `LOGIN_RATE_LIMIT_WINDOW_SECONDS`.
FYP-2 may add access/refresh tokens for HR/safety-officer users while retaining
the eight-hour employee token.

## Part A — Mobile API

These operations are **DEFINED** by the existing app contract. Paths below use
the backend's `/api/v1` prefix; any change must be recorded in
`06_DECISIONS.md` and flagged for the app.

### Auth operations

#### `POST /api/v1/auth/login` — DEFINED — FYP-1

Request:

```json
{
  "email": "worker@healthnest.com",
  "password": "example-password"
}
```

Response body:

```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "expires_at": "2026-11-13T16:15:00Z",
  "user": {
    "id": 1,
    "employee_code": "EMP-1042",
    "name": "Muhammad Saud",
    "email": "worker@healthnest.com",
    "role": "EMPLOYEE",
    "department_id": 101,
    "plant_id": 1,
    "designation": "Assembly Specialist",
    "is_active": true
  }
}
```

Success status: `200 OK`. The response fields shown above are the backend
contract: clients must read `access_token`, `token_type`, `expires_at`, and
`user`.

#### `GET /api/v1/auth/me` — DEFINED — FYP-1

Request: no body; bearer token required.

Response body:

```json
{
  "id": 1,
  "employee_code": "EMP-1042",
  "name": "Muhammad Saud",
  "email": "worker@healthnest.com",
  "role": "EMPLOYEE",
  "department_id": 101,
  "plant_id": 1,
  "designation": "Assembly Specialist",
  "is_active": true
}
```

`department_id`, `plant_id`, and `designation` may be `null`.

Success status: `200 OK`.

#### `POST /api/v1/auth/logout` — DEFINED — FYP-1

Request: no body; bearer token required. Success status is `204 No Content`.
Logout increments the caller's `token_version`, invalidating that user's
previously issued access tokens.

#### `POST /api/v1/auth/forgot-password` — DEFINED — FYP-1

Request:

```json
{ "email": "worker@healthnest.com" }
```

Response: `200 OK` with a generic message, for example
`{ "message": "If the email exists, reset instructions will be sent." }`.
It must not reveal whether the address exists. A FYP-1 stub is permitted.

### Shift sessions

#### `GET /api/v1/me/shift-sessions/active` — DEFINED — FYP-1

Request: no body.

Response body when active:

```json
{
  "id": 101,
  "user_id": 1,
  "shift_type_id": 1,
  "department_id": 101,
  "shift_date": "2026-11-13",
  "started_at": "2026-11-13T08:00:00Z",
  "ended_at": null,
  "status": "ACTIVE",
  "start_method": "MANUAL",
  "baseline_temp": 36.4,
  "baseline_status": "DONE",
  "baseline_window_count": 12
}
```

Success status: `200 OK`. When no active session exists, return JSON `null`.
For an active session, `ended_at` is `null`; `baseline_temp` is `null` until
the baseline is available.

#### `POST /api/v1/me/shift-sessions` — DEFINED — FYP-1

Request:

```json
{ "start_method": "MANUAL" }
```

This operation always creates a `MANUAL` session; `AUTO` sessions are created
from the first sensor batch only. If exactly one unused roster assignment
covers the current time, the backend links it and uses its shift type.
If zero or multiple unused assignments match and `shift_type_id` is omitted,
the backend returns `409 SHIFT_TYPE_SELECTION_REQUIRED` without creating a
session. The app must then fetch the employee's shift types, show the picker,
and retry this request with the selected `shift_type_id`:

```json
{ "start_method": "MANUAL", "shift_type_id": 1 }
```

When the worker selects one of several overlapping roster shifts, the backend
links the corresponding assignment to the new session. If no roster assignment
matches, the manual session has `assignment_id: null`. A selected
`shift_type_id` must belong to the employee's plant. A roster assignment can
have at most one session, including closed sessions.
`status` values are `ACTIVE`, `CLOSED`, and `AUTO_CLOSED`; `start_method`
values are `MANUAL` and `AUTO`; `baseline_status` values are `PENDING`, `DONE`,
and `FALLBACK`. Response: `201 Created` with the created shift-session object
above.

Only one active session is allowed per employee. A second start returns
`409 SESSION_ALREADY_ACTIVE`; the app should refetch the active session. The
app must provide a Start Shift action, including when a first packet cannot
auto-start. It must also provide an End Session action.

#### `GET /api/v1/me/shift-types` — DEFINED — FYP-1

Returns all shift types for the authenticated employee's plant, ordered by
name and then ID. The app uses this list when manual session start returns
`SHIFT_TYPE_SELECTION_REQUIRED`.

Response: `200 OK`.

```json
[
  {
    "id": 1,
    "name": "Morning Shift",
    "start_time": "08:00:00",
    "end_time": "16:00:00",
    "crosses_midnight": false
  },
  {
    "id": 2,
    "name": "General Shift",
    "start_time": "09:00:00",
    "end_time": "17:00:00",
    "crosses_midnight": false
  }
]
```

An employee without a plant receives an empty list.

#### `POST /api/v1/me/shift-sessions/{session_id}/end` — DEFINED — FYP-1

Request: no body. The app must be online to end a session; end requests are not
queued for offline delivery. Before ending, the backend lazily applies any
scheduled auto-close. If the scheduled end has passed, the session is
`AUTO_CLOSED` with `ended_at` equal to the scheduled end and the response
returns it unchanged. Otherwise, the endpoint sets `status` to `CLOSED` and
`ended_at` to server time. Ending an already `CLOSED` or `AUTO_CLOSED` session
is idempotent and does not change `ended_at`. Response: `200 OK` with the
session object. `POST` is the selected method.

Assigned sessions (whether `MANUAL` or `AUTO`) auto-close at the assigned
shift's scheduled local end time. A manual session without a roster assignment
auto-closes after `MANUAL_SESSION_DURATION_HOURS` from `started_at` (default
eight hours). Auto-close is lazy: the backend applies it when any request
touches the session; no scheduler is required. `ended_at` is the scheduled
deadline, not the request time. The existing 24-hour post-closure write grace
period remains in effect.

The app's Start Shift and End Session actions are online API operations.
Ending a session while offline is not queued.

### Sensor ingestion

#### `POST /api/v1/me/sensor-data` — DEFINED — FYP-1

This bootstrap endpoint accepts the same batch request as the session-scoped
sensor endpoint below and is used when the app does not yet have a session ID.
If a session is already active, the batch is associated with it. Otherwise, if
the first valid packet's capture time is covered by an unused roster assignment,
the backend creates an `AUTO` session linked to that assignment. Its
`started_at` is the first valid packet's capture time. The backend returns its
`session_id` with the normal batch result.
If the request has packets but every packet is rejected individually, the
endpoint returns `200` with `session_id: null`, `accepted: 0`, and the rejection
details; no session, batch, or packet rows are stored. An empty `packets` array
or invalid batch envelope instead returns `400 INVALID_SENSOR_BATCH`.
For example:

```json
{
  "session_id": 321,
  "batch_id": "550e8400-e29b-41d4-a716-446655440000",
  "accepted": 48,
  "duplicates": 1,
  "rejected": []
}
```

No unique eligible roster assignment, or an assignment that already has a
session, returns `409 SESSION_REQUIRED` without creating a session or
processing the batch. After bootstrap, use the session-scoped endpoint for
later and offline batches.

#### `POST /api/v1/me/shift-sessions/{session_id}/sensor-data` — DEFINED — FYP-1

Batch request (also used by the bootstrap endpoint):

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440000",
  "packets": [
    {
      "timestamp": "2026-11-13T08:15:00.123Z",
      "ppg_raw": [10, 20, 30],
      "accel_x": 0.12,
      "accel_y": -0.04,
      "accel_z": 0.98,
      "temperature": 36.5,
      "spo2": 98.0,
      "local_heart_rate": 74.0
    }
  ]
}
```

`batch_id` is a client-generated UUID. `timestamp`, non-empty integer
`ppg_raw`, the accelerometer triple, and `temperature` in °C are required.
`ppg_raw` uses a fixed 100 Hz time base beginning at `timestamp`.
Accelerometer values are already in g. `spo2` may be `0` or null when
unavailable; otherwise it is in the range 1.0–100.0. `local_heart_rate` may
be omitted and is for UI only; it is never used for classification.

Response: `200 OK`.

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440000",
  "accepted": 48,
  "duplicates": 1,
  "rejected": [
    {
      "index": 7,
      "code": "PACKET_TIMESTAMP_FUTURE",
      "message": "Timestamp exceeds the allowed future clock skew."
    }
  ]
}
```

Each packet is validated independently. `rejected[].index` is zero-based and
refers to the packet's position in the submitted `packets` array. Invalid
packets do not fail the whole batch. The endpoint preserves capture timestamps
and associates user/session server-side. Each offline queued item is one POST
with its own `batch_id`; it is not a shared batch across the queue. The maximum
is 50 packets and 1 MiB per request body.
Timestamps more than five minutes in the future are rejected; delayed
timestamps are accepted within 24 hours after session closure.

The endpoint accepts the user's own `ACTIVE`, `CLOSED`, or `AUTO_CLOSED`
session within 24 hours after closure. A missing or unowned session
returns `404 SESSION_NOT_FOUND`; a session beyond the grace period returns
`409 SESSION_NOT_ACCEPTING_DATA`. Late packets may create classifications but
must not create new alerts for a closed session.
Packets with capture timestamps more than 48 hours older than server receipt
are rejected as `PACKET_TIMESTAMP_TOO_OLD`. This age limit is an ASSUMPTION
that matches the configured 48-hour raw-packet retention period; accepted raw
packets expire 48 hours after server receipt.

Per-item rejection codes are: `PACKET_TIMESTAMP_INVALID`,
`PACKET_TIMESTAMP_TOO_OLD`, `PACKET_TIMESTAMP_FUTURE`,
`PACKET_PAYLOAD_INVALID`, `PACKET_PAYLOAD_TOO_LARGE`,
`PACKET_PPG_INVALID`, `PACKET_ACCEL_INVALID`,
`PACKET_TEMPERATURE_INVALID`, `PACKET_SPO2_INVALID`,
`PACKET_DUPLICATE`, and `PACKET_SESSION_INVALID`; definitions are in the
per-item rejection table below.

### Classifications and history

#### `GET /api/v1/me/classifications/latest` — DEFINED — FYP-1

Request: no body. Response is `200 OK` with either the following object or
`null`:

```json
{
  "id": 1001,
  "session_id": 101,
  "user_id": 1,
  "window_start": "2026-11-13T08:14:00Z",
  "window_end": "2026-11-13T08:15:00Z",
  "hr_mean": 74.2,
  "rmssd": 58.4,
  "sma": 0.8,
  "temp_mean": 36.5,
  "temp_delta": 0.0,
  "label": "CALM",
  "stress_prob": 0.18,
  "is_calibrating": false,
  "model_version": "stub"
}
```

No result is `200` with `null`. `label` is `CALM` or `STRESSED`, and
`stress_prob` is 0.0–1.0. The app displays an elevated-stress notice when the
probability exceeds its configurable threshold (default `0.85`);
the backend returns the probability and does not apply the display threshold.
`model_version` is additive and may be `null`; clients may ignore it. The
latest result is scoped to the caller's active session; if there
is no active session, it returns `200` with `null`.

#### `GET /api/v1/me/classifications` — DEFINED — FYP-1

Success status: `200 OK`.

Query: use either `last=24h` or both `from` and `to` (ISO 8601 UTC, with
`from` less than or equal to `to`), plus `limit` and an optional opaque
`cursor`. Default `limit=100`, maximum `limit=500`. Response is newest first:

```json
{
  "items": [
    {
      "id": 1001,
      "session_id": 101,
      "user_id": 1,
      "window_start": "2026-11-13T08:14:00Z",
      "window_end": "2026-11-13T08:15:00Z",
      "hr_mean": 74.2,
      "rmssd": 58.4,
      "sma": 0.8,
      "temp_mean": 36.5,
      "temp_delta": 0.0,
      "label": "CALM",
      "stress_prob": 0.18,
      "is_calibrating": false,
      "model_version": "stub"
    }
  ],
  "next_cursor": null
}
```

`next_cursor` is an opaque string when another page exists and `null` at the
end. Clients must not parse or construct it. Derived classifications remain
available for at least 24 hours; longer retention is a backend policy.

### SpO2

#### `GET /api/v1/me/shift-sessions/{session_id}/spo2?last=24h` — DEFINED — FYP-1

Response: `200 OK`.

```json
[
  {
    "id": 500,
    "session_id": 101,
    "value": 98.0,
    "recorded_at": "2026-11-13T08:15:00Z"
  }
]
```

Each valid SpO2 value supplied in a sensor packet is stored and returned in
this history. `0` or `null` means unavailable and is not stored; values from
1.0 through 100.0 are accepted. Values below `95.0` independently create an
`SPO2_LOW` alert. At most one open alert of each type exists per session.

### Alerts

#### `GET /api/v1/me/alerts?status=OPEN` — DEFINED — FYP-1

Response: `200 OK`. `status` is optional and defaults to `OPEN`; allowed
values are `OPEN`, `ACK`, and `DISMISSED`.

```json
[
  {
    "id": 1,
    "session_id": 101,
    "user_id": 1,
    "type": "STRESS_SUSTAINED",
    "created_at": "2026-11-13T08:30:00Z",
    "status": "OPEN",
    "handled_by": null
  }
]
```

`type` values are `STRESS_SUSTAINED`, `SPO2_LOW`, and `DIVERGENCE`.
The backend generates alerts; the app does not create them.

Employees may dismiss an alert from their local UI, but this is presentation
state only: there is no employee acknowledgement endpoint or backend write.
The alert remains `OPEN` until an authorized HR/safety officer handles it
through the separate FYP-2 dashboard API. HR acknowledgement/dismissal records
`handled_by` and the resulting status.

### Self reports

#### `POST /api/v1/me/checkins` — DEFINED — FYP-1

Request:

```json
{
  "session_id": 101,
  "kind": "SHIFT_START",
  "feeling": 1,
  "pain": 1,
  "stress_self": 1,
  "submitted_at": "2026-11-13T08:00:00Z"
}
```

Answer codes are: feeling 1/2/3 = Fine/Tired/Unwell; pain 1/2/3 =
No/Mild/Severe; stress 1/2/3 = Low/Medium/High. `kind` is `SHIFT_START` or
`ON_DEMAND`. The backend validates ownership, session grace-period eligibility,
ranges, and
timestamp, then returns the created record including its server `id`. The
endpoint accepts the user's own `ACTIVE`, `CLOSED`, or `AUTO_CLOSED` session
within 24 hours after closure; beyond that it
returns `409 SESSION_NOT_ACCEPTING_DATA`, and a missing/unowned session returns
`404 SESSION_NOT_FOUND`. Late check-ins do not create new alerts for a closed
session.

Response: `201 Created` for a new check-in, or `200 OK` with the existing
record for an idempotent retry.

Response body:

```json
{
  "id": 501,
  "session_id": 101,
  "user_id": 1,
  "kind": "SHIFT_START",
  "feeling": 1,
  "pain": 1,
  "stress_self": 1,
  "submitted_at": "2026-11-13T08:00:00Z"
}
```

`SHIFT_START` is once per shift; `ON_DEMAND` may repeat. An exact retry
returns the existing record as a successful response. A different second
`SHIFT_START` record for the same session returns
`409 CHECKIN_ALREADY_SUBMITTED`. Use the client ID when available; otherwise use
`(session_id, kind, submitted_at)` as the idempotency key.
Divergence comparison is FYP-2 and remains OPEN; the suggested rule is Low
versus `STRESSED` or High versus `CALM`, with Medium never diverging.

## Part B — Human-resources dashboard API

The source documents define dashboard capabilities but do not define final
paths, request bodies, response schemas, or pagination. The following are
**PROPOSED** integration surfaces, not frozen contracts. Their fields must be
approved before implementation.

| Method and proposed path | Capability | Status | Phase |
|---|---|---|---|
| `GET /api/v1/dashboard/employees` | Employee list with current state and SpO2 alert badge | PROPOSED | FYP-2 |
| `GET /api/v1/dashboard/employees/{employee_id}` | Employee profile, state history, 24-hour graph data, and self-report comparison | PROPOSED | FYP-2 |
| `POST /api/v1/dashboard/employees` | Create employee account | PROPOSED | FYP-2 |
| `PATCH /api/v1/dashboard/employees/{employee_id}` | Edit or deactivate employee account | PROPOSED | FYP-2 |
| `DELETE /api/v1/dashboard/employees/{employee_id}` | Delete employee account | PROPOSED | FYP-2 |
| `GET /api/v1/dashboard/departments` | Department list | PROPOSED | FYP-2 |
| `POST /api/v1/dashboard/departments` | Create department | PROPOSED | FYP-2 |
| `PATCH /api/v1/dashboard/departments/{department_id}` | Edit department | PROPOSED | FYP-2 |
| `DELETE /api/v1/dashboard/departments/{department_id}` | Delete department | PROPOSED | FYP-2 |
| `GET /api/v1/dashboard/plants` | Plant list | PROPOSED | FYP-2 |
| `POST /api/v1/dashboard/plants` | Create plant | PROPOSED | FYP-2 |
| `GET /api/v1/dashboard/shifts` | Shift types and assignments | PROPOSED | FYP-2 |
| `POST /api/v1/dashboard/shifts` | Define shift type or assignment | PROPOSED | FYP-2 |
| `GET /api/v1/dashboard/devices` | Registered wearable devices | PROPOSED | FYP-2 |
| `POST /api/v1/dashboard/devices` | Register a device by unique identifier | PROPOSED | FYP-2 |
| `GET /api/v1/dashboard/analytics/departments` | Department averages, highest-stress department, comparisons | PROPOSED | FYP-2 |
| `GET /api/v1/dashboard/analytics/trends` | Daily/weekly employee and department trends | PROPOSED | FYP-2 |
| `GET /api/v1/dashboard/analytics/heatmap` | Weekly shift-versus-department heatmap | PROPOSED | FYP-2 |
| `GET /api/v1/dashboard/analytics/team-wellbeing` | Seven-day team average wellbeing trend | PROPOSED | FYP-2 |
| `GET /api/v1/dashboard/alerts` | At-risk employees and HR alert list | PROPOSED | FYP-2 |
| `POST /api/v1/dashboard/alerts/{alert_id}/acknowledge` | HR acknowledgement | PROPOSED | FYP-2 |
| `POST /api/v1/dashboard/alerts/{alert_id}/dismiss` | HR dismissal | PROPOSED | FYP-2 |
| `GET /api/v1/dashboard/reports/weekly.pdf` | Weekly PDF report export | PROPOSED | FYP-2 |

All dashboard operations require an HR role and must respect plant/department
authorization boundaries. Dashboard analytics use aggregated data where
required by privacy rules. Pagination, filter names, response JSON, PDF query
parameters, and exact endpoint paths are OPEN.

## Pagination and retention

For defined mobile history lists, the source requires newest-first ordering.
Use `limit=100` by default, maximum `limit=500`, and an optional opaque cursor.
The app's 24-hour history read may use `last=24h`. Raw sensor packets expire
48 hours after server receipt, and capture timestamps older than 48 hours are
rejected at ingestion (ASSUMPTION D-77). Derived classification/history
retention is OPEN and does not change the FYP-1 24-hour mobile read.

## Timing expectations

- The backend target is to return a classification within five seconds after
  receiving a complete 60-second window (NFR-1.1).
- The app polls latest state and alerts approximately every five seconds; the
  app should display an elevated-stress notice within five seconds after it is
  generated (NFR-1.2).
- The general target of 95% of API requests under two seconds during normal
  load is recorded in NFR-1.3, whose phase/acceptance remains OPEN.

These are service-level targets, not guarantees that each poll returns a new
classification; a new classification is produced only when a complete window
is available and processing succeeds.

## Idempotency

- Sensor batch retries use `batch_id`; duplicates return `200`/`201` with the
  existing result and increment `duplicates`, never `409`.
- Until the app adds a packet identifier, sensor fallback deduplication is
  `(authenticated user, session_id, packet timestamp)`.
- Check-in retries return the existing record as 2xx; use a client ID when
  available, otherwise `(session_id, kind, submitted_at)` as a fallback.
- Ending a closed shift is idempotent.
- All idempotency keys and duplicate outcomes must be scoped to the
  authenticated user and resource owner.

## Standard error envelope

Every non-2xx response, including FastAPI validation and server errors, uses:

```json
{
  "error": {
    "code": "INVALID_SENSOR_BATCH",
    "message": "One or more sensor packets are invalid.",
    "details": [],
    "request_id": "a1b2c3"
  }
}
```

`details` is always an array. For schema validation failures, each detail has
`field`, `message`, and `type`; for application errors it may contain safe
item/field-specific objects. It never contains credentials, tokens, SQL,
stack traces, or internal paths.

Status mapping: malformed input 400 (or 422 with this body), oversized request
413, invalid/expired token 401, forbidden role 403, missing or unowned resource
404, non-idempotent conflict 409, rate limit 429, and temporary backend failure
5xx. The complete
stable error-code catalog and client actions are defined below.

### HTTP error-code catalog

| Code | HTTP | When raised | Safe message | Client action | Phase |
|---|---:|---|---|---|---|
| `AUTH_INVALID_CREDENTIALS` | 401 | Email/password authentication fails | Email or password is incorrect. | RELOGIN | FYP-1 |
| `AUTH_ACCOUNT_INACTIVE` | 401 | Correct password is supplied for an inactive account | This account is inactive. | RELOGIN | FYP-1 |
| `AUTH_TOKEN_MISSING` | 401 | Protected route has no bearer token | Authentication is required. | RELOGIN | FYP-1 |
| `AUTH_TOKEN_INVALID` | 401 | Token is malformed or claims are invalid | Authentication is invalid. | RELOGIN | FYP-1 |
| `AUTH_TOKEN_EXPIRED` | 401 | Token expiry has passed | Authentication has expired. | RELOGIN | FYP-1 |
| `AUTH_TOKEN_REVOKED` | 401 | Token version/revocation check fails | Authentication has been revoked. | RELOGIN | FYP-1 |
| `AUTH_FORBIDDEN` | 403 | Authenticated role/scope is not allowed | You are not allowed to perform this action. | SHOW_MESSAGE | FYP-1 |
| `NOT_FOUND` | 404 | Generic resource is missing or not visible | The requested resource was not found. | SHOW_MESSAGE | FYP-1 |
| `METHOD_NOT_ALLOWED` | 405 | HTTP method is not supported on the route | This operation is not supported. | SHOW_MESSAGE | FYP-1 |
| `RATE_LIMITED` | 429 | Login or another protected operation exceeds its limit | Too many requests. Try again later. | RETRY_LATER | FYP-1 |
| `USER_NOT_FOUND` | 404 | Dashboard user is missing in an authorized scope | User was not found. | SHOW_MESSAGE | FYP-2 |
| `USER_EMAIL_EXISTS` | 409 | Email uniqueness is violated | An account with this email already exists. | FIX_INPUT | FYP-2 |
| `USER_EMPLOYEE_CODE_EXISTS` | 409 | Employee-code uniqueness is violated | An account with this employee code already exists. | FIX_INPUT | FYP-2 |
| `USER_INVALID_ROLE` | 422 | Unsupported dashboard role value | The user role is invalid. | FIX_INPUT | FYP-2 |
| `SESSION_NOT_FOUND` | 404 | Session is missing or not owned by caller | Shift session was not found. | SHOW_MESSAGE | FYP-1 |
| `SESSION_ALREADY_ACTIVE` | 409 | User creates a second active session | An active shift session already exists. | SHOW_MESSAGE | FYP-1 |
| `SESSION_REQUIRED` | 409 | Bootstrap batch has no unique eligible unused roster assignment | A shift session is required before sensor data can be accepted. | SHOW_MESSAGE | FYP-1 |
| `SHIFT_TYPE_SELECTION_REQUIRED` | 409 | Manual start has zero or multiple matching unused roster assignments | Select a shift type to start your session. | SELECT_SHIFT_TYPE | FYP-1 |
| `SESSION_NOT_ACTIVE` | 409 | Operation requires an active session outside grace handling | Shift session is not active. | SHOW_MESSAGE | FYP-1 |
| `SESSION_NOT_ACCEPTING_DATA` | 409 | Closed/auto-closed session is beyond grace | This shift session no longer accepts data. | SHOW_MESSAGE | FYP-1 |
| `SESSION_ALREADY_CLOSED` | 409 | Non-idempotent close is attempted after closure | Shift session is already closed. | SHOW_MESSAGE | FYP-1 |
| `INVALID_SENSOR_BATCH` | 400 | Batch envelope is malformed | One or more sensor packets are invalid. | FIX_INPUT | FYP-1 |
| `INGEST_BATCH_ID_REQUIRED` | 400 | Batch has no client batch ID | A batch ID is required. | FIX_INPUT | FYP-1 |
| `INGEST_BATCH_TOO_LARGE` | 413 | Packet count/body exceeds configured limit | The sensor batch is too large. | FIX_INPUT | FYP-1 |
| `INGEST_STORAGE_UNAVAILABLE` | 503 | Whole-batch persistence is temporarily unavailable | Sensor data could not be stored. Try again later. | RETRY_LATER | FYP-1 |
| `CHECKIN_INVALID_KIND` | 422 | Kind is not `SHIFT_START` or `ON_DEMAND` | Self-report type is invalid. | FIX_INPUT | FYP-1 |
| `CHECKIN_INVALID_VALUE` | 422 | Answer code is outside 1–3 | Self-report answer is invalid. | FIX_INPUT | FYP-1 |
| `CHECKIN_ALREADY_SUBMITTED` | 409 | Non-idempotent duplicate `SHIFT_START` | A shift-start self report already exists. | SHOW_MESSAGE | FYP-1 |
| `CHECKIN_NOT_ACCEPTING_DATA` | 409 | Session is outside the accepted grace period | This shift session no longer accepts self reports. | SHOW_MESSAGE | FYP-1 |
| `ALERT_NOT_FOUND` | 404 | Alert is missing or not visible | Alert was not found. | SHOW_MESSAGE | FYP-1 |
| `ALERT_INVALID_STATUS` | 409 | Requested alert transition is not allowed | Alert status cannot be changed. | SHOW_MESSAGE | FYP-2 |
| `ALERT_ALREADY_HANDLED` | 409 | HR handles a finalized alert | Alert has already been handled. | SHOW_MESSAGE | FYP-2 |
| `ALERT_NOT_AUTHORIZED` | 403 | Caller lacks employee/HR alert scope | You are not allowed to handle this alert. | SHOW_MESSAGE | FYP-1 |
| `VALIDATION_ERROR` | 422 | Field/schema validation fails; fields are in `details` | One or more fields are invalid. | FIX_INPUT | FYP-1 |
| `VALIDATION_JSON_INVALID` | 400 | Request body is malformed JSON | Request body is not valid JSON. | FIX_INPUT | FYP-1 |
| `INTERNAL_ERROR` | 500 | Unexpected unhandled exception | An unexpected error occurred. | SHOW_MESSAGE | FYP-1 |
| `INTERNAL_DATABASE_ERROR` | 500 | Unknown database failure | A database error occurred. | RETRY_LATER | FYP-1 |
| `INTERNAL_CONFIGURATION_ERROR` | 500 | Required backend configuration is missing | The service is not configured correctly. | SHOW_MESSAGE | FYP-1 |
| `INTERNAL_SERVICE_UNAVAILABLE` | 503 | Temporary dependency/service failure | The service is temporarily unavailable. | RETRY_LATER | FYP-1 |

Every `401` includes `WWW-Authenticate: Bearer`. `429` and `503` include
`Retry-After` when known. Clients retry network errors and 5xx responses, not
permanent 4xx responses. Error `code` is stable; clients must not branch on
`message`.

### Per-item sensor rejection codes

These appear only in `rejected[].code` in a successful sensor-batch response;
they are not HTTP error codes.

| Code | Meaning | Client action |
|---|---|---|
| `PACKET_TIMESTAMP_INVALID` | Timestamp is malformed | FIX_INPUT |
| `PACKET_TIMESTAMP_TOO_OLD` | Capture timestamp is more than 48 hours before server receipt | SHOW_MESSAGE |
| `PACKET_TIMESTAMP_FUTURE` | Timestamp exceeds allowed future skew | FIX_INPUT |
| `PACKET_PAYLOAD_INVALID` | Packet structure or numeric shape is invalid | FIX_INPUT |
| `PACKET_PAYLOAD_TOO_LARGE` | One packet exceeds its size limit | FIX_INPUT |
| `PACKET_PPG_INVALID` | PPG array is missing, empty, or invalid | FIX_INPUT |
| `PACKET_ACCEL_INVALID` | Accelerometer values are invalid | FIX_INPUT |
| `PACKET_TEMPERATURE_INVALID` | Temperature is invalid | FIX_INPUT |
| `PACKET_SPO2_INVALID` | SpO2 is outside the accepted range | FIX_INPUT |
| `PACKET_DUPLICATE` | Packet deduplication key already exists | SHOW_MESSAGE |
| `PACKET_SESSION_INVALID` | Packet cannot be associated with the requested session | SHOW_MESSAGE |

**Sources:** `APP_CONTRACT_NOTES.md`, sections 0–13;
`BACKEND_REQUIREMENTS_FROM_APP.md`, sections 1–5; `DASHBOARD necessary
features.docx`; `FEATURES TO ADD.docx`; `Requirements_v2.docx`.

