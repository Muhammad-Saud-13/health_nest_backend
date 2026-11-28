# APP CONTRACT NOTES (final, for backend repo)

Place in: `docs/original/APP_CONTRACT_NOTES.md`
Companion (raw, from the app repo): `docs/original/BACKEND_REQUIREMENTS_FROM_APP.md`

## 0. How to use this file

- The Flutter app exists and runs on a mock layer (`USE_MOCKS`). Its repository interfaces are the integration boundary. The real API must satisfy them without UI changes.
- Paths below are **proposed**. The backend may finalize paths, but every **operation, field name, enum value and shape** here must be preserved. Any change goes in `docs/ai/06_DECISIONS.md` and is flagged for the app side.
- Backend framework is **FastAPI** (older docs say Flask; FastAPI wins).
- Conflict priority: Requirements_v2 > Database Schema v1 > ML Guide v2 > this file for app-facing JSON shapes > Use Cases / Test Cases > Report Draft.
- Supersedes the older assumed endpoints D-11 to D-16 (`/sensor-data`, `/classifications?user_id=`, `/alerts?user_id=`, `/checkins`). The `/me/...` paths below replace them.

---

## 1. Backend-relevant app decisions

| ID | Decision | Meaning for the backend |
|---|---|---|
| D-03 | Two ML states: Calm and Stressed | Model outputs 2 classes only. |
| D-04 | SpO2 < 95% is a separate rule | Never a model input. Evaluated independently. |
| D-05 | Single organization | No tenant IDs. Keep plant/department boundaries explicit in authorization. |
| D-06 | One band reused in demo | Data belongs to the logged-in employee. No device-ownership check. |
| D-10 | Custom JWT, `Authorization: Bearer` | App talks only to this backend, never to Supabase. |
| D-19 | Raw PPG at ~100 Hz | Backend computes RR intervals and RMSSD. |
| D-23 | Hybrid processing | App shows SpO2 from the band and a rough local HR for instant UI. **Backend is the source of truth** for HR, RMSSD and state. |
| D-24 | No vibration or push | App only polls. No FCM, WebSockets or SSE needed. |
| D-09 | Offline queue (~17 MB per 8 h shift) | Uploads arrive late, batched, out of order, possibly duplicated. |
| D-25 | UI label "Self Report" | API and DB keep `checkins`. |

Ignored (app-internal): D-01, D-02, D-07, D-08, D-18, D-20, D-21, D-22.

---

## 2. Global API rules

- REST over HTTPS/TLS. JSON. Timestamps are ISO 8601 UTC (`2026-11-13T08:15:00.123Z`).
- Derive the user **from the JWT**. Never trust a client-supplied `user_id`.
- Employees read and write only their own data.
- Enums are uppercase strings exactly as listed below.
- Lists are returned **newest first** unless stated.
- App polls latest state and alerts about every **5 seconds**. These reads must be lightweight (NFR-1.3: 95% under 2 s).

### Error format (every non-2xx response, including 401, 403, 404, 422, 500)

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

- App switches on `code`, never on `message`.
- `message` is plain language, safe to show a worker (NFR-4.1).
- Override FastAPI default 422 and 500 handlers into this shape. Field errors go in `details`.
- Never leak stack traces, SQL or internal paths. Log `request_id` server-side.

| Condition | Status |
|---|---:|
| Malformed JSON or invalid field | 400 (validation may use 422, same body shape) |
| Invalid, expired, revoked token or inactive user | 401 |
| Authenticated but role not allowed | 403 |
| Resource not found or not owned by caller | 404 |
| Conflict (duplicate email, active session already exists, etc.) | 409 |
| Duplicate **idempotent** request | 200/201 with the existing result, never 409 |
| Rate limited | 429 |
| Temporary backend failure | 5xx |

The app retries network failures and 5xx, but **must not retry** permanent 4xx failures. Error codes must therefore be stable. Maintain the full code catalog in `docs/ai/03_API_CONTRACT.md`.

---

## 3. Authentication

App operations (`AuthRepository`): login, get current user, logout, forgot password, is-authenticated.

| Method | Path | Request | Response |
|---|---|---|---|
| POST | `/auth/login` | `{ "email", "password" }` | access token + `user` + expiry |
| GET | `/auth/me` | Bearer | `User` |
| POST | `/auth/logout` | Bearer | 204 or success object |
| POST | `/auth/forgot-password` | `{ "email" }` | Generic success. Never reveal whether the email exists. |

Rules:
- Real JWT (the app currently uses a `mock_jwt_...` placeholder). Include expiry and support inactivity expiry (NFR-5.4).
- Invalid, expired, revoked or inactive-user token returns 401.
- Reject login for inactive users.
- Hash passwords server-side. Never return them.
- Forgot-password can be a stub in FYP-1 but must return the generic success response.

### `User` shape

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

`role` is `EMPLOYEE` or `HR`. `department_id`, `plant_id`, `designation` may be null.

---

## 4. Shift sessions

| Method | Path | Body | Behavior |
|---|---|---|---|
| GET | `/me/shift-sessions/active` | none | Active session for the caller, or `null` |
| POST | `/me/shift-sessions` | `{ "start_method": "MANUAL" }` | Create active session, return it |
| POST or PATCH | `/me/shift-sessions/{session_id}/end` | none | Close the session, return the closed record |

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

Enums:
- `status`: `ACTIVE`, `CLOSED`, `AUTO_CLOSED`
- `start_method`: `MANUAL`, `AUTO`
- `baseline_status`: `PENDING`, `DONE`, `FALLBACK`

Rules:
- Only one `ACTIVE` session per employee (409 `SESSION_ALREADY_ACTIVE`, or return the existing one; decide and log).
- Ending a session that is already closed is idempotent.
- Define auto-close for sessions left open and handling of shifts crossing midnight.

---

## 5. Sensor ingestion

`POST /me/shift-sessions/{session_id}/sensor-data` (batch preferred)

### Packet shape (what the app parser produces)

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

- `ppg_raw`: array of raw PPG (IR) integer samples, ~100 Hz.
- `accel_*`: already converted to **g** by the app.
- `temperature`: skin temperature in °C.
- `spo2`: percent, computed on the band. `0` or null means not available.
- `local_heart_rate`: app's rough HR for UI only. **Do not use it for classification.**

### Batch request

```json
{
  "batch_id": "uuid-generated-by-app",
  "packets": [ { "...packet..." } ]
}
```

> **GAP:** the current app packet has **no packet or batch ID**. Add a client-generated `batch_id` (UUID) to the batch so uploads can be deduplicated. This is an app change to schedule in T-11. Until then, dedupe server-side on `(user_id, session_id, packet timestamp)`.

### Response (per-item result, so the app deletes only what succeeded)

```json
{
  "batch_id": "uuid",
  "accepted": 48,
  "duplicates": 1,
  "rejected": [
    { "index": 7, "code": "PACKET_TIMESTAMP_INVALID", "message": "Timestamp is in the future." }
  ]
}
```

Rules:
- Accept raw PPG. Do not reduce it to displayed HR; raw PPG is needed for RR/RMSSD.
- Validate structure, numeric ranges, timestamps, payload size. Bad packets are rejected individually and **never fail the whole batch**.
- Idempotent: re-uploading the same batch returns success with `duplicates` counted.
- Keep the **original capture timestamp**. Never replace it with upload time. Define the allowed clock skew.
- Associate data with the authenticated user and the session server-side. Reject a session that is not the caller's or is not `ACTIVE`.
- The client never sends derived values (state, HRV, probability).
- Document max batch size and max payload size. The app sends up to **50 items per sync cycle** (5 s cycle).
- Accept delayed uploads from a full 8-hour shift.

> **GAP (decide in backend):** the app sends **one accel triple per packet** while PPG is an array of samples. The vendor spec streams accel at 50 Hz in its own packets. For FYP-1, SMA computed from one triple per packet is acceptable if packets are frequent. For FYP-2 with the real band, change the packet to carry accel arrays. Log the decision.

> **GAP (decide in backend):** the packet has no per-sample time base for `ppg_raw`. Assume a fixed 100 Hz rate starting at `timestamp` and record that assumption in `05_ML_SPEC.md`.

### Processing (backend)

- Buffer 60 s of data per employee (FR-4.6), per ML Guide v2: peaks, RR intervals, `HR_mean`, `RMSSD`, `SMA`, `TEMP_mean`, `TEMP_delta`.
- The app's mock uses **5-minute windows**. That is mock-only. **Backend uses 60 s windows with 30 s step** (ML Guide v2, FR-5.2) unless a decision says otherwise.
- Baseline temp: first ~5 minutes of the shift. Windows before the baseline is ready are stored with `is_calibrating = true`.
- Persist classification records. Evaluate SpO2 independently of the model.

---

## 6. Classification and history

| Method | Path | Query |
|---|---|---|
| GET | `/me/classifications/latest` | none |
| GET | `/me/classifications` | `last=24h` or `from` / `to` |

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

- `label`: `CALM` or `STRESSED`. `stress_prob`: 0.0 to 1.0.
- All fields above are required.
- `latest` when nothing exists yet: return `200` with `null` (app shows "Getting Ready"). Log this decision.
- History is newest first. Document pagination and retention.
- App stress display threshold is `0.85`.
- Consider returning `model_version` as an extra field (the app ignores unknown fields).

---

## 7. SpO2 readings

`GET /me/shift-sessions/{session_id}/spo2?last=24h`

```json
[
  { "id": 500, "session_id": 101, "value": 98.0, "recorded_at": "2026-11-13T08:15:00Z" }
]
```

- App treats `value < 95.0` as low.
- Decide: store every sample, or only violations plus a periodic sample (schema v1 allows either).
- A low SpO2 event is evaluated independently of stress and creates an `SPO2_LOW` alert.

---

## 8. Alerts

| Method | Path | Purpose |
|---|---|---|
| GET | `/me/alerts?status=OPEN` | Employee's open alerts |
| POST or PATCH | `/me/alerts/{alert_id}/acknowledge` | Mark acknowledged |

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

- `type`: `STRESS_SUSTAINED`, `SPO2_LOW`, `DIVERGENCE`
- `status`: `OPEN`, `ACK`, `DISMISSED`
- The backend generates all alerts. The app never vibrates; alerts show passively.
- Define and document: sustained-stress rule (duration), cooldown and deduplication (no new alert while one is open for the same session and type), and what an employee acknowledgement does to `handled_by` (employee ack should not masquerade as HR handling; consider a separate `acknowledged_by_employee` flag or leave `handled_by` for HR).
- HR acknowledge and dismiss belong to the dashboard API, not this mobile contract.

---

## 9. Self reports (checkins)

`POST /me/checkins`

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

| Field | 1 | 2 | 3 |
|---|---|---|---|
| `feeling` | Fine | Tired | Unwell |
| `pain` | No | Mild | Severe |
| `stress_self` | Low | Medium | High |

- `kind`: `SHIFT_START` or `ON_DEMAND`.
- The API uses **integer codes 1 to 3**. Schema v1 doesn't fix the column type; store as smallint with a check constraint, or map to text internally. Responses keep integers.
- Validate: session belongs to the caller, all values in range, preserve `submitted_at`.
- Return the created record including its server `id`.
- `SHIFT_START`: once per shift (409 `CHECKIN_ALREADY_SUBMITTED`, or idempotent return of the existing one; decide and log). `ON_DEMAND`: allowed multiple times.
- Idempotent for offline retries (the app queues check-ins too). Use a client-generated ID or `(session_id, kind, submitted_at)`.
- Divergence rule (FR-8.5): compare against the classification of the same shift. Suggested default: `stress_self = 1` (Low) vs `STRESSED`, or `stress_self = 3` (High) vs `CALM`, creates a `DIVERGENCE` alert. `Medium` never diverges. Log this decision.

---

## 10. Offline synchronization (app behavior)

- Local FIFO queues: `sensor_batches` and `checkins` (sqflite).
- Sync cycle every 5 s when online, up to 50 items per cycle, oldest first.
- On network failure the app retries the same item later.

Backend must therefore:
- make sensor and check-in writes idempotent;
- distinguish transport failure from validation failure;
- return stable item-level errors for permanent failures;
- never acknowledge a whole batch when only part succeeded;
- tolerate uploads delayed by up to a full 8-hour shift;
- keep capture timestamps.

> **GAP:** the mock sync removes queued data without an HTTP call. In T-11 the app must delete an item only after a 2xx per-item success.

---

## 11. Authorization and privacy

- Employees: own profile, sessions, classifications, SpO2, alerts, check-ins only.
- Employees submit sensor data and check-ins only for their **own ACTIVE** session.
- HR scope is the dashboard API (separate from this mobile contract). Respect plant/department boundaries.
- Audit: authentication, sensor ingestion, alert creation and handling, check-in changes.
- HTTPS/TLS everywhere. No sensitive data in logs.
- Passwords hashed. Role-based access on every endpoint (NFR-5.3). Parameterized queries only (NFR-5.5).
- Output is wellness information, not a medical diagnosis (NFR-6.3).

---

## 12. Entities used by the app

| Entity | App usage |
|---|---|
| `users` | Login and profile |
| `shift_sessions` | Active shift, start, end |
| `classifications` | Latest state and 24 h history |
| `spo2_readings` | Live and recent SpO2 |
| `alerts` | Open alerts and acknowledgement |
| `checkins` | Self-report submissions |
| Raw sensor buffer | PPG, accel, temp, SpO2 for processing. Not exposed as a table to the app and not stored long-term (store feature windows only, per schema v1). |

---

## 13. Open decisions the backend agent must propose answers for (do not guess silently)

1. Base URL and API versioning (`/api/v1`?).
2. JWT claims, expiry, refresh, and what logout does (revocation list vs short expiry).
3. Final sensor batch schema, `batch_id` field, max batch and payload size.
4. Accel handling: single triple per packet now, arrays for the real band.
5. PPG time base and clock-skew policy.
6. Window length and step (default: 60 s window, 30 s step), calibration behavior, `model_version`.
7. Sustained-stress duration, cooldown, SpO2 alert thresholds.
8. Shift rules: one active session, auto-close, overnight shifts, timezone (store UTC, convert for display).
9. Check-in uniqueness and whether edits are allowed.
10. Pagination and retention for history.
11. Behavior when no classification exists yet (default: `200 null`).
12. Employee acknowledge vs HR `handled_by`.

Not yet defined by the app and out of scope here: BLE UUIDs (app T-10 is blocked on the vendor), HR dashboard endpoints.

---

## 14. Mock-only behavior in the app (not production)

- `USE_MOCKS` / `AppConfig.useMocks` is on.
- Mock login uses a shared test password and hardcoded users.
- Mock sync deletes queued data with no HTTP call.
- Mock classification windows are 5 minutes.
- BLE service and characteristic UUIDs are `TBD`.

---

## 15. Backend task implications (for PROGRESS.md)

- T-02 (right after skeleton): global exception handling and the error catalog.
- Contract freeze with the app **before** building ingestion.
- Simulator script that replays WESAD windows as `sensor-data` batches, so the full pipeline can be demoed without the band.
- The app side unblocks T-11 once this contract is frozen and the `batch_id` gap is closed.
