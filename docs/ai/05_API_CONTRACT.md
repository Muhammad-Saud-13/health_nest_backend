# 05 — Backend-owned API Contract

This is the single app-facing contract for the HealthNest backend. The backend
implementation and its OpenAPI schema define the behavior; the app must adapt
to changes recorded here. A path or example in a source note is not a callable
API unless it is listed below as implemented.

## Contract authority and versioning

- The default API prefix is `/api/v1`. The deployment hostname and TLS
  configuration are environment-specific; the app supplies its configured
  base URL and appends these paths.
- Use HTTPS in deployed environments and JSON request/response bodies.
- Timestamps are ISO 8601 values with a timezone. Send UTC, for example
  `2026-11-13T08:15:00.123Z`. Responses use timezone-aware timestamps.
- The backend derives the caller from the bearer token. Do not send a
  `user_id` to choose whose data is read or written.
- Do not branch on human-readable error messages. Switch on stable `code`
  values and treat `details` as machine-readable context.
- The source documents in `docs/orignal/` are read-only input. If they differ
  from a route or schema below, this backend-owned contract and the running
  backend take priority.
- The Swagger UI and generated OpenAPI schema are available at the FastAPI
  defaults `/docs` and `/openapi.json` unless deployment configuration changes
  them. Use them to inspect the running version.

## Implemented endpoint inventory

| Method | Path | Auth | Success response |
|---|---|---|---|
| `GET` | `/api/v1/health` | No | `200` `{"status":"ok"}` |
| `POST` | `/api/v1/auth/login` | No | `200` `TokenResponse` |
| `GET` | `/api/v1/auth/me` | Bearer | `200` `UserResponse` |
| `POST` | `/api/v1/auth/logout` | Bearer | `204`, no body |
| `POST` | `/api/v1/auth/forgot-password` | No | `200` generic message |
| `GET` | `/api/v1/me/shift-sessions/active` | Bearer | `200` `ShiftSessionResponse` or `null` |
| `POST` | `/api/v1/me/shift-sessions` | Bearer | `201` `ShiftSessionResponse` |
| `POST` | `/api/v1/me/shift-sessions/{session_id}/end` | Bearer | `200` `ShiftSessionResponse` |
| `GET` | `/api/v1/me/shift-types` | Bearer | `200` list of `ShiftTypeResponse` |
| `POST` | `/api/v1/me/sensor-data` | Bearer | `200` `BootstrapSensorBatchResponse` |
| `POST` | `/api/v1/me/shift-sessions/{session_id}/sensor-data` | Bearer | `200` `SensorBatchResponse` |
| `GET` | `/api/v1/me/classifications/latest` | Bearer | `200` `LatestClassificationResponse` or `null` |

Protected routes use:

```text
Authorization: Bearer <access_token>
```

Current protected mobile routes act on the authenticated caller. The API
issues `HR` and `EMPLOYEE` roles, but no current route in this inventory
requires a particular role. There is no user-registration endpoint.

## Authentication schemas and behavior

### `POST /api/v1/auth/login`

Request body (`LoginRequest`):

```json
{
  "email": "worker@healthnest.com",
  "password": "example-password"
}
```

`email` must be a valid email address and `password` must be non-empty.

Success (`200`, `TokenResponse`):

```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "expires_at": "2026-11-13T16:15:00Z",
  "user": {
    "id": 1,
    "employee_code": "EMP-1042",
    "name": "Example Employee",
    "email": "worker@healthnest.com",
    "role": "EMPLOYEE",
    "department_id": 101,
    "plant_id": 1,
    "designation": "Assembly Specialist",
    "is_active": true
  }
}
```

`expires_at` is an absolute expiry. `token_type` is always `bearer`. The
default token lifetime is eight hours and can be changed by backend
configuration. There is no refresh-token endpoint.

Relevant failures:

- `401 AUTH_INVALID_CREDENTIALS`: email or password did not authenticate.
- `401 AUTH_ACCOUNT_INACTIVE`: the correct password was supplied for an
  inactive account.
- `429 RATE_LIMITED`: login is temporarily rate-limited. Respect the
  `Retry-After` header. The default limiter is five failures in 15 minutes per
  email/client-IP pair and is process-local.
- `422 VALIDATION_ERROR`: request fields do not validate.

The app must store the returned token securely and send it as a bearer token
for protected routes. Passwords are never returned.

### `GET /api/v1/auth/me`

No body. Returns the same `UserResponse` shape as `TokenResponse.user` with
`200`. `department_id`, `plant_id`, and `designation` may be `null`.

### `POST /api/v1/auth/logout`

No body. Returns `204 No Content`. The backend increments the user's token
version, invalidating that user's previously issued tokens. Discard the local
token after a successful response.

### `POST /api/v1/auth/forgot-password`

Request (`ForgotPasswordRequest`):

```json
{"email":"worker@healthnest.com"}
```

Returns `200`:

```json
{"message":"If the email exists, reset instructions will be sent."}
```

This is a generic FYP-1 stub. The response intentionally does not confirm
whether an account exists.

### `GET /api/v1/health`

Unauthenticated. Returns `200` with `StatusResponse`:

```json
{"status":"ok"}
```

## Shift-session schemas and behavior

### `ShiftSessionResponse`

Both shift-session start/read/end routes return this shape:

```json
{
  "id": 101,
  "user_id": 1,
  "shift_type_id": 1,
  "assignment_id": 22,
  "department_id": 101,
  "shift_date": "2026-11-13",
  "started_at": "2026-11-13T08:00:00Z",
  "ended_at": null,
  "status": "ACTIVE",
  "start_method": "MANUAL",
  "baseline_temp": null,
  "baseline_status": "PENDING",
  "baseline_window_count": 0
}
```

`assignment_id`, `ended_at`, and `baseline_temp` may be `null`. The session
fields are:

- `status`: `ACTIVE`, `CLOSED`, or `AUTO_CLOSED`
- `start_method`: `MANUAL` or `AUTO`
- `baseline_status`: `PENDING`, `DONE`, or `FALLBACK`
- `baseline_window_count`: number of valid temperature observations included
  in the selected baseline average

The mobile API currently creates `MANUAL` sessions through the start route.
`AUTO` sessions are created by bootstrap sensor ingestion.

### `GET /api/v1/me/shift-sessions/active`

No body. Returns `200` with the caller's active session, or JSON `null` if
there is no active session. The request also applies any due lazy auto-close.

### `POST /api/v1/me/shift-sessions`

Request (`ShiftSessionStartRequest`):

```json
{"start_method":"MANUAL"}
```

`start_method` is fixed to `MANUAL` (and defaults to that value in the
request schema). `shift_type_id` is optional and, when present, must be a
positive integer:

```json
{"start_method":"MANUAL","shift_type_id":1}
```

Success is `201 Created` with `ShiftSessionResponse`. The backend uses server
time as `started_at`; the client does not choose the start time.

Shift selection flow:

1. When the employee taps Start Shift, first check
   `GET /api/v1/me/shift-sessions/active` and reuse the returned session if
   one exists.
2. Otherwise call this endpoint without `shift_type_id`.
3. If exactly one unused roster assignment covers the current time, the
   backend selects its shift type and links the assignment automatically.
4. If zero or more than one unused matching assignments are found, the backend
   returns `409 SHIFT_TYPE_SELECTION_REQUIRED` without creating a session.
5. On that exact error code, call `GET /api/v1/me/shift-types`, show the
   returned choices, and retry this endpoint with the selected `shift_type_id`.
   Do not show the raw conflict message as the worker-facing interaction.
6. If the retry returns `409 SESSION_ALREADY_ACTIVE`, fetch the active session
   again; a session may have started between the initial read and the write.

When a selected type corresponds to one current unused roster assignment, the
backend links that assignment. If no roster assignment matches the selected
type, a manual session can be created without an assignment. A selected type
must belong to the employee's plant. Employees without a department cannot
start a session and receive `422 VALIDATION_ERROR`.

Relevant failures:

- `409 SHIFT_TYPE_SELECTION_REQUIRED`: show the shift-type picker and retry.
- `409 SESSION_ALREADY_ACTIVE`: refresh the active-session state.
- `422 VALIDATION_ERROR`: invalid `shift_type_id` or required employee data.
- `401` authentication errors: authenticate again.

### `GET /api/v1/me/shift-types`

No body. Returns all shift types belonging to the caller's plant, ordered by
name and then ID. An employee without a plant receives an empty list.

```json
[
  {
    "id": 1,
    "name": "Morning Shift",
    "start_time": "08:00:00",
    "end_time": "16:00:00",
    "crosses_midnight": false
  }
]
```

`start_time` and `end_time` are local wall-clock times in `HH:MM:SS` format.
`crosses_midnight` identifies a shift whose end falls on the following local
date.

### `POST /api/v1/me/shift-sessions/{session_id}/end`

No body. `session_id` is a positive integer. Returns `200` with the session
record. Ending an already closed session is idempotent. Before ending, the
backend applies a due scheduled auto-close; if the scheduled end has passed,
the response remains `AUTO_CLOSED` and uses the scheduled time as `ended_at`.
Otherwise the endpoint sets `CLOSED` and uses server time.

Assigned sessions auto-close at the assigned shift's scheduled local end.
Unassigned manual sessions auto-close after the configured
`MANUAL_SESSION_DURATION_HOURS` (default eight hours). Auto-close is lazy and
is applied when a request touches the session; no separate scheduler is
required.

End-session requests are online operations. Do not queue them for offline
delivery.

## Sensor-ingestion schemas and behavior

### Batch request

Both ingestion routes accept `SensorBatchRequest`:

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

Request and packet rules:

- `batch_id` is a client-generated UUID. Create a new UUID for every new or
  changed batch. On a network/5xx retry, resend the exact same body with the
  same `batch_id`; never reuse that ID for a different payload.
- `packets` must be non-empty and contain at most 50 items. The request body
  limit is 1 MiB.
- `timestamp` must include a timezone. Send UTC. Capture times more than five
  minutes in the future are rejected. Capture times older than the configured
  raw-packet retention window (default 48 hours before receipt) are rejected.
- `ppg_raw` is a non-empty array of strict integers. The backend interprets
  samples at 100 Hz, starting at `timestamp`. Send samples at this rate; the
  request has no field to declare a different rate. Each array's first value
  corresponds to `timestamp`; successive values are 0.01 seconds apart. A
  60-second window expects 6,000 PPG samples and must contain at least 5,400
  (90%) to be data-complete. The short three-value array in the example
  illustrates field shape only; it is not sufficient to produce a result.
  For simple mocks, put 100 PPG values in each one-second packet and set packet
  timestamps one second apart. Send 60 contiguous packets to supply 60 seconds
  of data. Since each request allows at most 50 packets, send them as two
  batches (50 packets, then 10), with a distinct `batch_id` per request; reuse
  that ID and exact body only for retries.
- `accel_x`, `accel_y`, and `accel_z` must be finite numbers already expressed
  in g.
- `temperature` must be a finite number in degrees Celsius.
- `spo2` may be omitted, `null`, or `0` when unavailable. Otherwise it must be
  between 1 and 100 inclusive. `0` and `null` are stored as unavailable.
- `local_heart_rate` is an optional UI-only value in the published packet
  example. The backend does not use it for classification.
- Do not send derived classification values, probability, or a client-selected
  `user_id`.

Packets are validated independently. A malformed envelope, empty packet list,
or too many packets fails the request. A malformed individual packet appears
in `rejected[]` while other valid packets can still be stored.

### `SensorBatchResponse`

The session-scoped endpoint returns:

```json
{
  "batch_id": "550e8400-e29b-41d4-a716-446655440000",
  "accepted": 1,
  "duplicates": 0,
  "rejected": []
}
```

- `accepted`: new sensor packets stored by this request.
- `duplicates`: valid packets already stored, including repeated capture
  timestamps. A duplicate is counted here, not returned as a packet error.
- `rejected`: packet-specific permanent validation failures. `index` is
  zero-based in the submitted `packets` array.
- A repeated batch ID for the same authenticated user returns the saved
  result with `accepted: 0`, a duplicate count for previously stored packets,
  and the original rejections.

After a `2xx` response, treat accepted and duplicate packets as synchronized.
Do not retry an unchanged rejected packet. Use its stable rejection `code` to
handle or report the permanent item failure. If correcting and resending
content, create a new batch ID.

### `POST /api/v1/me/sensor-data` — bootstrap

Use this route when the app does not yet have a session ID. It accepts the
same batch body and returns `BootstrapSensorBatchResponse`, which adds
`session_id`:

```json
{
  "session_id": 321,
  "batch_id": "550e8400-e29b-41d4-a716-446655440000",
  "accepted": 1,
  "duplicates": 0,
  "rejected": []
}
```

Behavior:

- If the caller already has an active session, the batch uses it.
- Otherwise, the first valid packet's capture time must match exactly one
  eligible unused roster assignment. The backend creates an `AUTO` session
  beginning at that packet's capture time and returns its ID.
- If every packet is rejected individually, the response is `200` with
  `session_id: null`, `accepted: 0`, `duplicates: 0`, and the rejection list.
  No session, batch, or packet rows are stored for this all-invalid bootstrap
  request.
- If no unique eligible unused assignment can start the session, the request
  fails with `409 SESSION_REQUIRED`. No sensor batch is accepted.
- Once the app has a session ID, use the session-scoped route for later and
  offline batches.

### `POST /api/v1/me/shift-sessions/{session_id}/sensor-data`

Use this route for later and offline uploads. `session_id` must be a positive
integer and owned by the authenticated caller. Returns
`SensorBatchResponse` with `200`.

The backend accepts the caller's `ACTIVE`, `CLOSED`, or `AUTO_CLOSED` session.
Closed sessions accept delayed data for 24 hours after `ended_at`; after that
the route returns `409 SESSION_NOT_ACCEPTING_DATA`. Missing or unowned sessions
return `404 SESSION_NOT_FOUND`. Accepted packets retain their original capture
timestamps and are associated with the caller/session by the backend.

For offline sync, upload each queued batch with its own `batch_id`. Retry a
transport failure or 5xx with the same ID and exact payload. Do not retry
permanent 4xx responses unchanged.

### `GET /api/v1/me/classifications/latest`

Poll this authenticated endpoint to read the newest completed classification
for the caller's active shift session. The response is `200 null` when there is
no active session or the active session has not produced a classification yet.
It never returns an old result from a previous session.

Example result:

```json
{
  "window_start": "2026-11-13T08:15:00Z",
  "window_end": "2026-11-13T08:16:00Z",
  "label": "STRESSED",
  "stress_prob": 0.91,
  "hr_mean": 104.2,
  "is_calibrating": false,
  "model_version": "v1"
}
```

Client flow:

1. Log in and send `Authorization: Bearer <access_token>` on both ingestion
   and classification-read requests.
2. Upload sensor data using the bootstrap route until it returns a non-null
   `session_id`; use the session-scoped route for subsequent batches.
3. Keep sending capture-timestamped batches with unique `batch_id` values.
   The batch response only reports packet acceptance, duplicates, and rejects;
   it does not contain a classification.
4. Poll `GET /api/v1/me/classifications/latest`. A `null` body means “not ready
   yet,” not an error. When a result is available, `label` is `CALM` or
   `STRESSED`; `stress_prob` is the model's `STRESSED` probability from 0.0 to
   1.0, and `hr_mean` is beats per minute. `model_version` identifies the
   configured classifier. Apply any display threshold in the app; the API
   returns the probability and does not apply the app's display rule.
5. Continue polling at the app's configured read cadence. Repeated reads may
   return the same window until a newer classification has been stored.

Classification readiness and sensor requirements:

- The backend assembles session-anchored 60-second windows, advancing every
  30 seconds. A completed classification requires at least 90% of expected
  PPG samples at the configured 100 Hz rate, plus accelerometer and
  temperature observations.
- Send each packet's PPG samples at 100 Hz; the first sample corresponds to
  the packet `timestamp`. Incorrect device-rate assumptions will misplace
  samples in windows and distort heart-rate features. The client cannot
  override the backend sample rate in the request.
- Temperature calibration uses the first five minutes of the shift. If that
  interval contains no valid readings, the backend waits until the next
  five-minute interval ends and tries those readings as a fallback. No result
  is available while calibration remains pending; delayed eligible readings
  can complete it.
- The backend classifies complete windows inline during ingestion when
  possible. A batch that does not complete a window, or arrives before its
  window end, will not immediately produce a result. Windows advance every
  30 seconds, so consecutive results use overlapping sensor samples.
- Results are wellness classifications, not medical diagnoses. SpO2 is not
  part of this classification and is evaluated separately.

The endpoint is read-only and scoped to the JWT caller's active session. It
does not accept `user_id` or `session_id` query parameters. Classification
history is not included in this FYP-1 client flow.

## Error response contract

All API error responses use this envelope:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "One or more fields are invalid.",
    "details": [
      {
        "field": "session_id",
        "message": "Input should be greater than 0",
        "type": "greater_than"
      }
    ],
    "request_id": "a1b2c3"
  }
}
```

`details` is always an array and can be empty. Validation details contain
`field`, `message`, and `type`; application errors may include safe field
details. The response includes an `X-Request-ID` header; provide the
`request_id` to support when reporting a failure. Never parse the message for
application logic.

### Implemented HTTP error codes

| Code | HTTP | Meaning and app action |
|---|---:|---|
| `AUTH_INVALID_CREDENTIALS` | 401 | Login failed; let the user correct credentials. |
| `AUTH_ACCOUNT_INACTIVE` | 401 | Account is inactive; show the safe message and do not retry automatically. |
| `AUTH_TOKEN_MISSING` | 401 | Bearer token was not sent; correct the request or authenticate. |
| `AUTH_TOKEN_INVALID` | 401 | Token is invalid; authenticate again. |
| `AUTH_TOKEN_EXPIRED` | 401 | Token expired; authenticate again. |
| `AUTH_TOKEN_REVOKED` | 401 | Token/user authorization state was revoked; authenticate again. |
| `AUTH_FORBIDDEN` | 403 | A role/scope guard rejected the caller; current listed mobile routes do not add an HR-only guard. |
| `NOT_FOUND` | 404 | Route/resource is not found. Session routes use `SESSION_NOT_FOUND`. |
| `METHOD_NOT_ALLOWED` | 405 | HTTP method is not supported. |
| `RATE_LIMITED` | 429 | Wait for `Retry-After` before another login attempt. |
| `SESSION_NOT_FOUND` | 404 | Session is absent or not owned by the caller. |
| `SESSION_ALREADY_ACTIVE` | 409 | Refresh `GET /api/v1/me/shift-sessions/active`. |
| `SHIFT_TYPE_SELECTION_REQUIRED` | 409 | Fetch shift types, ask the worker to choose, then retry manual start. |
| `SESSION_REQUIRED` | 409 | Bootstrap could not find a unique eligible roster assignment; start a manual session first. |
| `SESSION_NOT_ACCEPTING_DATA` | 409 | The session's post-close write grace period has expired; do not retry unchanged. |
| `INVALID_SENSOR_BATCH` | 400 | Sensor batch envelope is invalid or empty; correct the request. |
| `VALIDATION_JSON_INVALID` | 400 | Request body is malformed JSON; correct the request. |
| `VALIDATION_ERROR` | 422 | Request/path fields are invalid; inspect `details`. |
| `INGEST_BATCH_TOO_LARGE` | 413 | Batch packet count or request body exceeds its limit. |
| `INGEST_STORAGE_UNAVAILABLE` | 503 | Batch storage could not be completed; retry same batch ID/body later. |
| `INTERNAL_SERVICE_UNAVAILABLE` | 503 | Database/service is temporarily unavailable; retry later. |
| `INTERNAL_DATABASE_ERROR` | 500 | Database operation failed; retry only according to app policy and report recurring failures. |
| `INTERNAL_CONFIGURATION_ERROR` | 500 | Backend configuration is invalid; this is not an app input issue. |
| `INTERNAL_ERROR` | 500 | Unexpected backend failure; retry later using the same idempotency key for writes. |

Every `401` includes `WWW-Authenticate: Bearer`. `429` includes
`Retry-After`. For network failures and temporary server failures, retry with
bounded backoff. Do not automatically retry permanent `4xx` errors.

### Per-packet rejection codes

These are returned in `rejected[].code` in an otherwise successful batch
response; they are not HTTP error codes:

| Code | Meaning |
|---|---|
| `PACKET_TIMESTAMP_INVALID` | Timestamp is missing, malformed, or has no timezone. |
| `PACKET_TIMESTAMP_TOO_OLD` | Capture time is outside the configured raw-packet age window. |
| `PACKET_TIMESTAMP_FUTURE` | Capture time exceeds the five-minute future tolerance. |
| `PACKET_PAYLOAD_INVALID` | Packet is not an object or its fields do not match the packet contract. |
| `PACKET_PAYLOAD_TOO_LARGE` | A packet exceeds the configured request-size limit. |
| `PACKET_PPG_INVALID` | PPG samples are absent, empty, or not strict integers. |
| `PACKET_ACCEL_INVALID` | One or more acceleration values are invalid. |
| `PACKET_TEMPERATURE_INVALID` | Temperature is not a finite number. |
| `PACKET_SPO2_INVALID` | SpO2 is not null/zero or within 1–100. |

`PACKET_DUPLICATE` and `PACKET_SESSION_INVALID` are present in the response
schema's code union, but the current service reports duplicates using the
`duplicates` count and session failures as HTTP errors. Do not expect those
two values in `rejected[]` from the current implementation.

## Enums and schema summary

| Schema | Fields / allowed values |
|---|---|
| `UserResponse` | `id`, `employee_code`, `name`, `email`, `role` (`HR` or `EMPLOYEE`), nullable `department_id`, nullable `plant_id`, nullable `designation`, `is_active` |
| `TokenResponse` | `access_token`, `token_type` (`bearer`), `expires_at`, `user` |
| `ShiftSessionStartRequest` | `start_method` (`MANUAL` only), optional positive `shift_type_id` |
| `ShiftSessionResponse` | IDs, `shift_date`, start/end timestamps, `status`, `start_method`, baseline fields; see response example above |
| `ShiftTypeResponse` | `id`, `name`, `start_time`, `end_time`, `crosses_midnight` |
| `SensorBatchRequest` | UUID `batch_id`; non-empty list of packet objects, max 50 |
| `SensorPacketRejection` | zero-based `index`, rejection `code`, safe `message` |
| `SensorBatchResponse` | `batch_id`, `accepted`, `duplicates`, `rejected` |
| `BootstrapSensorBatchResponse` | `session_id` (integer or null), plus `SensorBatchResponse` fields |
| `LatestClassificationResponse` | `window_start`, `window_end`, `label`, `stress_prob`, `hr_mean`, `is_calibrating`, nullable `model_version`; or `null` |
| `StatusResponse` | `status` |

## Not yet implemented

The current router implements the latest active-session classification read,
but does not implement classification history, SpO2 history, alerts,
self-report/check-in writes, or HR/dashboard operations. Those are project
requirements or source-note proposals, not callable endpoints in this backend
version. The app must not call or assume request fields, response shapes,
status codes, or error codes for those capabilities until their routes and
schemas are implemented and added to this file.

In particular, `/api/v1/me/classifications` (history),
`/api/v1/me/shift-sessions/{session_id}/spo2`, `/api/v1/me/alerts`, and
`/api/v1/me/checkins` are not currently registered. The mobile app can
integrate the implemented login, shift-session, shift-type, sensor-ingestion,
and latest-classification flows, but cannot yet retrieve classification history
or those other records.

## App integration flow

1. Call `POST /api/v1/auth/login`, securely store `access_token`, and attach
   the bearer header to protected requests.
2. On app start, call `GET /api/v1/auth/me` and
   `GET /api/v1/me/shift-sessions/active` as needed to restore user/session
   state.
3. When the worker manually starts a shift, use the shift selection flow
   above. Persist the returned session ID.
4. If sending data before the app has a session ID, post a batch to
   `/api/v1/me/sensor-data`. Save the returned session ID when non-null.
   `SESSION_REQUIRED` means no unique roster assignment could start an
   automatic session; use the manual start and picker flow.
5. Send later and offline batches to
   `/api/v1/me/shift-sessions/{session_id}/sensor-data`. Generate one UUID per
   batch and preserve the ID and exact body across retries.
6. End a shift online with
   `POST /api/v1/me/shift-sessions/{session_id}/end`. It is not an offline
   queued operation.
7. Treat `401` as an authentication state change, `409` using the
   code-specific flow above, and per-packet rejection codes as item-level
   outcomes. Use bounded retries only for network/temporary server failures.
8. Poll `GET /api/v1/me/classifications/latest` after ingestion. Treat `null`
   as not-ready and keep sending data; show the returned label, probability,
   heart rate, and model version when present. History and alert reads are not
   implemented in this backend version.

## App-owner confirmation and implementation handoff

**Contract review: CONFIRMED by the app owner on 2026-11-28.** This completes
the T-07 contract sign-off. It does not mean the Flutter implementation has
been integrated or smoke-tested; that remains a separate app-side task.
The latest-classification endpoint and polling instructions were added on
2026-12-07 and were not part of that earlier app-owner confirmation.

> **Implementation request:** Adapt the Flutter app to the implemented routes
> and exact request/response/error shapes in this contract. Implement or update
> login and bearer-token handling, active/manual shift start (including the
> `SHIFT_TYPE_SELECTION_REQUIRED` → shift-type list → retry flow), bootstrap
> and session-scoped sensor upload, idempotent offline batch retries, and
> online session end, and latest-classification polling after sensor uploads.
> Do not invent or call classification-history, SpO2-history, alert, check-in,
> or dashboard endpoints; they are not implemented in the backend yet. Do not
> silently change backend paths, fields, enums, statuses,
> or error codes in the app.
>
> When integration work is available, report the app repo/branch, tests and
> `USE_MOCKS=false` smoke checks completed, or list each concrete blocker with
> its endpoint, contract detail, app expectation, and evidence. If a live
> backend is unavailable, state which live checks remain.
