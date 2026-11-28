# HealthNest Backend Requirements from the Flutter App

This document describes what the backend must provide for the current Flutter
client. It is derived from the app's data models, repository interfaces,
providers, offline-sync service, tests, and existing project decisions.

The app is currently **mock-first**. The mock repositories must eventually be
replaced by real implementations without changing the UI-facing repository
interfaces. The endpoint names shown below are proposed contract names, not
final API names.

## 1. Backend responsibilities

The backend must:

1. Authenticate employees and issue/validate JWT bearer tokens.
2. Return the authenticated employee profile.
3. Manage the employee's active shift session.
4. Receive raw wearable sensor data from the app.
5. Process sensor windows into heart-rate/HRV features and a two-class state:
   `CALM` or `STRESSED`.
6. Store and return SpO2 readings.
7. Generate and return alerts.
8. Accept employee self reports.
9. Return the employee's own 24-hour history.
10. Enforce employee/HR authorization and tenant/organization boundaries.

The app must not connect directly to the database. It expects a REST API over
HTTPS/TLS.

## 2. Authentication and session contract

### Required operations

The Flutter app exposes these operations through `AuthRepository`:

| Operation | Purpose |
|---|---|
| Login | Authenticate with email and password |
| Get current user | Restore a session after app restart |
| Logout | Invalidate/end the current session |
| Forgot password | Send reset instructions |
| Is authenticated | Validate whether the current session is usable |

### Proposed endpoints

| Method | Proposed path | Request | Response |
|---|---|---|---|
| `POST` | `/auth/login` | `{ "email": "...", "password": "..." }` | Access token plus `user` |
| `GET` | `/auth/me` | Bearer token | `User` object |
| `POST` | `/auth/logout` | Bearer token | `204` or success object |
| `POST` | `/auth/forgot-password` | `{ "email": "..." }` | Generic success response |

The exact paths may change, but the final contract must preserve these
operations.

### Token requirements

- Return a real JWT; the current `mock_jwt_...` value is only a placeholder.
- The app will store the token in secure storage and send it as:
  `Authorization: Bearer <token>`.
- Include an expiry and support inactivity/session expiry.
- Invalid, expired, revoked, or inactive-user tokens must return `401`.
- Do not reveal whether an email exists in forgot-password responses.
- Passwords must be hashed server-side and must never be returned to the app.
- Login should reject inactive users.

### User response shape

The current client expects these JSON keys:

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

`role` currently uses `EMPLOYEE` and `HR`. `department_id`, `plant_id`, and
`designation` may be null.

## 3. Shift sessions

The app needs to fetch, start, and end one employee's active shift:

| Operation | Required behavior |
|---|---|
| Get active session | Return the active session for the authenticated employee, or `null` |
| Start session | Create an active session and return it |
| End session | Close the requested session and return the closed record |

### Proposed endpoints

| Method | Proposed path | Request |
|---|---|---|
| `GET` | `/me/shift-sessions/active` | No body |
| `POST` | `/me/shift-sessions` | `{ "start_method": "MANUAL" }` |
| `POST` or `PATCH` | `/me/shift-sessions/{session_id}/end` | No body |

The authenticated user must be taken from the token, not trusted from a
client-supplied `user_id`.

### Shift session response shape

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

Allowed values currently used by the app:

- `status`: `ACTIVE`, `CLOSED`, `AUTO_CLOSED`
- `start_method`: `MANUAL`, `AUTO`
- `baseline_status`: `PENDING`, `DONE`, `FALLBACK`

The backend should prevent multiple active sessions for the same employee and
define what happens when a shift crosses midnight or is left open.

## 4. Sensor ingestion and processing

The wristband sends BLE notification bytes to the mobile app. The app parser
currently creates a `SensorPacket` with:

```json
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
```

### Proposed endpoint

`POST /me/shift-sessions/{session_id}/sensor-data`

The backend may accept one packet or, preferably, a batch:

```json
{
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

### Ingestion requirements

- Accept raw PPG samples; do not reduce the payload to only a displayed heart
  rate. Raw PPG is needed for backend HRV/RMSSD extraction.
- The expected design is approximately 100 Hz raw PPG and approximately 50 Hz
  accelerometer data, subject to the final wearable specification.
- Validate packet structure, numeric ranges, timestamps, and payload size.
- Handle duplicate uploads safely. The app retries queued data, so ingestion
  must be idempotent using a packet/batch id or a server-defined deduplication
  key.
- Preserve event timestamps and define the accepted clock-skew policy.
- Associate packets with the authenticated user and session server-side.
- Return per-item or per-batch acceptance information so the app can remove
  only successfully uploaded offline items.
- Never require the app to send or control derived classification values.
- Malformed packets should be rejected with a clear 4xx response and must not
  crash the ingestion service.

### Backend processing

The locked app design is hybrid:

- The app displays SpO2 directly from the wearable.
- The app may display a locally calculated heart rate immediately.
- The backend computes accurate heart rate, HRV/RMSSD, and the ML state from
  raw sensor data.
- The backend state model has only `CALM` and `STRESSED`.
- SpO2 is a separate rule-based signal; it is not an ML feature.

The backend should process rolling feature windows and persist classification
records. The app's mock data uses five-minute windows, but the final window
size, overlap, minimum sample count, and calibration period must be confirmed.

## 5. Classification and 24-hour history

### Required operations

1. Fetch the latest classification for the home screen.
2. Fetch the employee's classifications for the last 24 hours.

### Proposed endpoints

| Method | Proposed path | Query |
|---|---|---|
| `GET` | `/me/classifications/latest` | No user id required |
| `GET` | `/me/classifications` | `from`, `to`, or `last=24h` |

The current app polls the latest state and alerts approximately every five
seconds. The backend must support frequent lightweight reads. A push or
websocket channel may be added later, but is not required by the current
client.

### Classification response shape

```json
{
  "id": 1001,
  "session_id": 101,
  "user_id": 1,
  "window_start": "2026-11-13T08:10:00Z",
  "window_end": "2026-11-13T08:15:00Z",
  "hr_mean": 74.2,
  "rmssd": 58.4,
  "sma": 0.8,
  "temp_mean": 36.5,
  "temp_delta": 0.0,
  "label": "CALM",
  "stress_prob": 0.18,
  "is_calibrating": false
}
```

Required fields are all fields shown above. `label` must be `CALM` or
`STRESSED`; `stress_prob` should be a normalized value from `0.0` to `1.0`.
History should be returned newest first, or the API must document its ordering.

The app uses these display rules:

- No classification yet: `Getting Ready`
- `CALM`: calm state
- `STRESSED`: stressed state
- Stress threshold configured in the app: `0.85`

## 6. SpO2 readings

The app reads recent SpO2 values for a session and treats values below `95.0`
as low.

### Proposed endpoint

`GET /me/shift-sessions/{session_id}/spo2?last=24h`

### Response shape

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

The backend should define whether every sample or only periodic/violation
samples are stored. A low SpO2 event should be independently evaluated from
stress classification.

## 7. Alerts

The app fetches open alerts and can acknowledge an alert.

### Proposed endpoints

| Method | Proposed path | Purpose |
|---|---|---|
| `GET` | `/me/alerts?status=OPEN` | Return the employee's open alerts |
| `POST` or `PATCH` | `/me/alerts/{alert_id}/acknowledge` | Mark an alert acknowledged |

### Alert response shape

```json
{
  "id": 1,
  "session_id": 101,
  "user_id": 1,
  "type": "STRESS_SUSTAINED",
  "created_at": "2026-11-13T08:30:00Z",
  "status": "OPEN",
  "handled_by": null
}
```

Allowed values currently used:

- `type`: `STRESS_SUSTAINED`, `SPO2_LOW`, `DIVERGENCE`
- `status`: `OPEN`, `ACK`, `DISMISSED`

The backend generates sustained-stress alerts. The app does **not** vibrate
or actively disturb the worker; stress is shown passively in the UI. The
backend must define the sustained-stress rule, cooldown/deduplication rule,
and whether employee acknowledgement or HR handling changes `handled_by`.

## 8. Self reports

The app submits a three-answer self report once per shift or on demand.

### Proposed endpoint

`POST /me/checkins`

### Request shape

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

The app currently uses these option codes:

| Field | `1` | `2` | `3` |
|---|---|---|---|
| `feeling` | Fine | Tired | Unwell |
| `pain` | No | Mild | Severe |
| `stress_self` | Low | Medium | High |

The backend must validate that the session belongs to the authenticated user,
validate all values, preserve the submission timestamp, and return the created
record (including its server-generated `id`). It should enforce the
once-per-shift rule for `SHIFT_START` while allowing `ON_DEMAND` according to
the product policy.

## 9. Offline synchronization

The app stores pending payloads locally in FIFO queues:

- `sensor_batches`
- `checkins`

It retries synchronization when connectivity returns, in batches of up to 50
items, with a five-second sync cycle. The app can retry the same item after a
network failure, so the backend must:

- support idempotent sensor and check-in writes;
- distinguish transport failure from validation failure;
- return stable item-level errors for permanent failures;
- avoid acknowledging the entire batch if only some items succeeded;
- tolerate delayed uploads from an eight-hour shift;
- accept timestamps from the original capture time rather than replacing them
  with upload time.

The current local queue implementation is intended to retain at least one
eight-hour shift of data (approximately 17 MB according to the project
decision log). The backend should document maximum batch size and request
payload limits.

## 10. Authorization and privacy

Minimum authorization rules:

- An employee can read only their own profile, sessions, classifications,
  SpO2 readings, alerts, and self reports.
- An employee can submit sensor data and self reports only for their own active
  session.
- An employee can acknowledge only alerts they are allowed to acknowledge.
- HR can access employee data only within the authorized organization,
  department, plant, and role policy.
- Do not trust `user_id` values supplied by the app for authorization.
- Audit authentication, sensor ingestion, alert creation/handling, and
  self-report changes.
- Use HTTPS/TLS everywhere and avoid sensitive data in logs.

The project currently assumes a single organization rather than multi-tenancy,
but the API should still keep organization/plant/department authorization
boundaries explicit.

## 11. Error and HTTP behavior expected by the app

The real repository implementation should be able to distinguish:

| Condition | Suggested status |
|---|---:|
| Malformed JSON or invalid field | `400` |
| Invalid/expired token | `401` |
| Authenticated but not permitted | `403` |
| Resource does not belong to user | `404` or policy-approved `403` |
| Duplicate idempotent request | `200`/`201` with existing result |
| Rate limited | `429` |
| Temporary backend failure | `5xx` |

Error responses should have a stable machine-readable code and a safe message,
for example:

```json
{
  "error": {
    "code": "INVALID_SENSOR_BATCH",
    "message": "One or more sensor packets are invalid.",
    "details": []
  }
}
```

The app must be able to retry temporary/network failures but must not retry
permanent validation or authorization failures indefinitely.

## 12. Database entities referenced by the app

The existing project schema identifies these backend entities:

| Entity | App usage |
|---|---|
| `users` | Login response and current profile |
| `shift_sessions` | Active shift, start, end |
| `classifications` | Latest state and 24-hour history |
| `spo2_readings` | Recent/live SpO2 |
| `alerts` | Open alerts and acknowledgement |
| `checkins` | Self-report submissions |
| Sensor ingestion/buffer | Raw PPG, accelerometer, temperature, SpO2 |

The raw sensor stream should be buffered/processed by the backend and does not
need to be exposed as a direct database table to the app.

## 13. Contract decisions still required from the backend team

Before replacing the mocks, confirm and document:

1. Final base URL, endpoint paths, and API versioning.
2. Login response and JWT claims, expiry, refresh, and revocation behavior.
3. Whether logout is token revocation, short-lived token expiry, or both.
4. Final sensor packet/batch schema, encoding, maximum size, and idempotency
   key.
5. Final BLE UUIDs and vendor packet format; the app currently has placeholders.
6. Classification window length, overlap, calibration behavior, and model
   version returned to clients.
7. Sustained-stress and low-SpO2 alert thresholds, duration, cooldown, and
   notification policy.
8. Whether the client should poll every five seconds, use server-sent events,
   or use another push mechanism.
9. Shift assignment rules, automatic closure, overnight shifts, and timezone
   handling.
10. Check-in uniqueness rules and whether edits are allowed.
11. Pagination/retention policy for 24-hour history and older records.
12. Per-item partial-success behavior for offline batch uploads.
13. HR endpoints and dashboard-specific permissions, if HR functionality is
    added to this mobile app.

## 14. Current mock-only assumptions

These are not production credentials or backend behavior:

- `USE_MOCKS`/`AppConfig.useMocks` is currently enabled.
- Mock login uses a shared test password.
- Mock users and sensor data are hardcoded.
- Mock synchronization removes queued data without making an HTTP request.
- BLE service and characteristic UUIDs are `TBD`.
- The app's repository interfaces are the stable integration boundary until
  the backend contract is finalized.

