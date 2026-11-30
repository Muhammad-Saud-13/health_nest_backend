# 04 — Database Schema

## Authority and type convention

This schema is based on `DATABASE SCHEMA v1.docx`, the persistence description
in `FYP-I-Report Draft.docx` section 3.6, and the app contract. The source
defined column lists are preserved. The **Proposed type** values below are
PostgreSQL implementation assumptions and must be confirmed before migrations.

Use `timestamptz` with UTC for event/capture timestamps. Enum-like values use
`text` plus a `CHECK` constraint unless the final migration chooses a database
enum. Feature values use `real` unless precision requirements change.

## Source-defined tables

### Organization and identity

| Table | Source-defined column | Proposed type (ASSUMPTION) | Constraints / foreign keys |
|---|---|---|---|
| `departments` | `id` | `bigint generated always as identity` | Primary key. |
| `departments` | `name` | `text` | Non-empty; uniqueness is an ASSUMPTION. |
| `plants` | `id` | `bigint generated always as identity` | Primary key. |
| `plants` | `name` | `text` | Non-empty; uniqueness is an ASSUMPTION. |
| `users` | `id` | `bigint generated always as identity` | Primary key. |
| `users` | `employee_code` | `text` | Unique partial/ordinary index as applicable; uniqueness is an ASSUMPTION. |
| `users` | `name` | `text` | Required. |
| `users` | `email` | `text` | Required; unique index is an ASSUMPTION. |
| `users` | `password_hash` | `text` | Required; never returned. |
| `users` | `role` | `text` | `CHECK (role IN ('HR', 'EMPLOYEE'))`. |
| `users` | `department_id` | `bigint` | Nullable FK to `departments.id`. |
| `users` | `plant_id` | `bigint` | Nullable FK to `plants.id`. |
| `users` | `designation` | `text` | Nullable. |
| `users` | `is_active` | `boolean` | Required. |
| `devices` | `id` | `bigint generated always as identity` | Primary key. |
| `devices` | `device_uuid` | `uuid` | Required; unique index is an ASSUMPTION. |
| `devices` | `label` | `text` | Nullable/required status is OPEN. |
| `devices` | `assigned_user_id` | `bigint` | Nullable FK to `users.id`; supports one-band demo reuse. |

### Shifts

| Table | Source-defined column | Proposed type (ASSUMPTION) | Constraints / foreign keys |
|---|---|---|---|
| `shift_types` | `id` | `bigint generated always as identity` | Primary key. |
| `shift_types` | `plant_id` | `bigint` | FK to `plants.id`. |
| `shift_types` | `name` | `text` | Required. |
| `shift_types` | `start_time` | `time` | Required. |
| `shift_types` | `end_time` | `time` | Required. |
| `shift_types` | `crosses_midnight` | `boolean` | Required. |
| `shift_assignments (roster)` | `id` | `bigint generated always as identity` | Primary key. |
| `shift_assignments (roster)` | `user_id` | `bigint` | FK to `users.id`. |
| `shift_assignments (roster)` | `shift_type_id` | `bigint` | FK to `shift_types.id`. |
| `shift_assignments (roster)` | `shift_date` | `date` | Required. |
| `shift_assignments (roster)` | `UNIQUE(user_id, shift_date, shift_type_id)` | Unique constraint | Source-defined uniqueness requirement. |
| `shift_sessions` | `id` | `bigint generated always as identity` | Primary key. |
| `shift_sessions` | `user_id` | `bigint` | FK to `users.id`. |
| `shift_sessions` | `shift_type_id` | `bigint` | FK to `shift_types.id`. |
| `shift_sessions` | `assignment_id` | `bigint` | Nullable FK to `shift_assignments.id`. |
| `shift_sessions` | `department_id` | `bigint` | FK to `departments.id`. |
| `shift_sessions` | `shift_date` | `date` | Required. |
| `shift_sessions` | `started_at` | `timestamptz` | UTC. |
| `shift_sessions` | `ended_at` | `timestamptz` | Nullable UTC. |
| `shift_sessions` | `status` | `text` | `CHECK (status IN ('ACTIVE', 'CLOSED', 'AUTO_CLOSED'))`. |
| `shift_sessions` | `start_method` | `text` | `CHECK (start_method IN ('MANUAL', 'AUTO'))`. |
| `shift_sessions` | `baseline_temp` | `real` | Nullable until baseline is available. |
| `shift_sessions` | `baseline_status` | `text` | `CHECK (baseline_status IN ('PENDING', 'DONE', 'FALLBACK'))`. |
| `shift_sessions` | `baseline_window_count` | `integer` | Non-negative assumption. |

### Monitoring and wellbeing records

| Table | Source-defined column | Proposed type (ASSUMPTION) | Constraints / foreign keys |
|---|---|---|---|
| `classifications` | `id` | `bigint generated always as identity` | Primary key. |
| `classifications` | `session_id` | `bigint` | FK to `shift_sessions.id`. |
| `classifications` | `user_id` | `bigint` | FK to `users.id`. |
| `classifications` | `window_start` | `timestamptz` | UTC. |
| `classifications` | `window_end` | `timestamptz` | UTC. |
| `classifications` | `hr_mean` | `real` | Derived heart-rate feature. |
| `classifications` | `rmssd` | `real` | Derived feature. |
| `classifications` | `sma` | `real` | Derived feature. |
| `classifications` | `temp_mean` | `real` | Derived feature. |
| `classifications` | `temp_delta` | `real` | Derived feature. |
| `classifications` | `label` | `text` | `CHECK (label IN ('CALM', 'STRESSED'))`. |
| `classifications` | `stress_prob` | `real` | `CHECK (stress_prob >= 0 AND stress_prob <= 1)`. |
| `classifications` | `is_calibrating` | `boolean` | Required. |
| `classifications` | `model_version` | `text` | Added contract-supporting column; nullable during stub use. |
| `spo2_readings` | `id` | `bigint generated always as identity` | Primary key. |
| `spo2_readings` | `session_id` | `bigint` | FK to `shift_sessions.id`. |
| `spo2_readings` | `value` | `real` | Low-value rule is `< 95.0`. |
| `spo2_readings` | `recorded_at` | `timestamptz` | UTC capture time. |
| `alerts` | `id` | `bigint generated always as identity` | Primary key. |
| `alerts` | `session_id` | `bigint` | FK to `shift_sessions.id`. |
| `alerts` | `user_id` | `bigint` | FK to `users.id`. |
| `alerts` | `type` | `text` | `CHECK (type IN ('STRESS_SUSTAINED', 'SPO2_LOW', 'DIVERGENCE'))`. |
| `alerts` | `created_at` | `timestamptz` | UTC. |
| `alerts` | `status` | `text` | `CHECK (status IN ('OPEN', 'ACK', 'DISMISSED'))`. |
| `alerts` | `handled_by` | `bigint` | Nullable FK to `users.id`; HR handler only. |
| `alerts` | `acknowledged_at` | `timestamptz` | Legacy nullable UTC column; employee UI dismissal does not write or expose it in the API contract. |
| `checkins` | `id` | `bigint generated always as identity` | Primary key. |
| `checkins` | `session_id` | `bigint` | FK to `shift_sessions.id`. |
| `checkins` | `user_id` | `bigint` | FK to `users.id`. |
| `checkins` | `kind` | `text` | `CHECK (kind IN ('SHIFT_START', 'ON_DEMAND'))`. |
| `checkins` | `feeling` | `smallint` | `CHECK (feeling BETWEEN 1 AND 3)`. |
| `checkins` | `pain` | `smallint` | `CHECK (pain BETWEEN 1 AND 3)`. |
| `checkins` | `stress_self` | `smallint` | `CHECK (stress_self BETWEEN 1 AND 3)`. |
| `checkins` | `submitted_at` | `timestamptz` | Preserved capture/submission timestamp in UTC. |

## Proposed FYP-1 ingestion tables

The report describes eleven tables. The following two additional tables are
proposed for reliable, idempotent, delayed ingestion, making thirteen tables
in this backend design. These tables and all their types are ASSUMPTIONS.

### `ingestion_batches`

| Column | Proposed type | Constraints |
|---|---|---|
| `id` | `bigint generated always as identity` | Primary key. |
| `batch_id` | `uuid` | Required; unique with `user_id`. |
| `user_id` | `bigint` | Required FK to `users.id`. |
| `session_id` | `bigint` | Required FK to `shift_sessions.id`. |
| `accepted_count` | `integer` | Non-negative. |
| `duplicate_count` | `integer` | Non-negative. |
| `rejected_count` | `integer` | Non-negative. |
| `received_at` | `timestamptz` | Required UTC server receipt time. |

### `sensor_packets`

| Column | Proposed type | Constraints |
|---|---|---|
| `id` | `bigint generated always as identity` | Primary key. |
| `session_id` | `bigint` | Required FK to `shift_sessions.id`. |
| `user_id` | `bigint` | Required FK to `users.id`. |
| `captured_at` | `timestamptz` | Required UTC client capture time. |
| `ppg_raw` | `integer[]` | Raw PPG samples; fixed 100 Hz time-base assumption. |
| `accel_x` | `real` | App-converted g value. |
| `accel_y` | `real` | App-converted g value. |
| `accel_z` | `real` | App-converted g value. |
| `temperature` | `real` | Skin temperature in Celsius. |
| `spo2` | `real` | Nullable when unavailable. |
| `expires_at` | `timestamptz` | Required UTC retention expiry. |

Fallback deduplication is `UNIQUE(session_id, captured_at)`. A client
`packet_id` is still preferred because timestamps can collide. `batch_id` is
stored in `ingestion_batches`; linking each packet to its batch is OPEN because
the source schema does not define a packet-to-batch column.

### `processing_windows`

This internal table tracks completeness and processing outcomes independently
from successful classification rows. It is not exposed by an API.

| Column | Proposed type | Constraints |
|---|---|---|
| `id` | `bigint generated always as identity` | Primary key. |
| `session_id` | `bigint` | Required FK to `shift_sessions.id`. |
| `window_start` | `timestamptz` | Required UTC start; unique with `session_id`. |
| `window_end` | `timestamptz` | Required UTC end; must be after `window_start`. |
| `status` | `text` | `CHECK` in `INSUFFICIENT_DATA`, `READY`, `FAILED`, `PROCESSED`. |
| `ppg_sample_count` | `integer` | Non-negative count of unique in-window PPG samples. |
| `accelerometer_sample_count` | `integer` | Non-negative in-window observation count. |
| `temperature_sample_count` | `integer` | Non-negative in-window observation count. |
| `is_calibrating` | `boolean` | Required; true while the session baseline is pending. |
| `failure_code` | `text` | Nullable safe internal processing failure identifier; no exception text. |

Window boundaries are anchored to `shift_sessions.started_at` and advance by
30 seconds. A window needs at least 90% of its expected PPG samples and at least
one accelerometer and temperature observation to be `READY`; sample counts and
calibration state are retained for incomplete windows too. See D-78 and D-79.
When the baseline is ready, the processing service returns a feature vector for
the classifier; classification persistence owns the successful feature values.
Baseline-pending windows return no vector and can be retried when delayed
capture-time readings arrive.

## Proposed database-level enforcement

The following are partial unique indexes, all marked **ASSUMPTION**:

```sql
CREATE UNIQUE INDEX one_active_session_per_user
  ON shift_sessions (user_id) WHERE status = 'ACTIVE';

CREATE UNIQUE INDEX one_session_per_assignment
  ON shift_sessions (assignment_id) WHERE assignment_id IS NOT NULL;

CREATE UNIQUE INDEX one_open_alert_per_session_type
  ON alerts (session_id, type) WHERE status = 'OPEN';

CREATE UNIQUE INDEX one_shift_start_checkin_per_session
  ON checkins (session_id) WHERE kind = 'SHIFT_START';

CREATE UNIQUE INDEX one_classification_per_window
  ON classifications (session_id, window_start);

CREATE UNIQUE INDEX unique_user_email ON users (email);
CREATE UNIQUE INDEX unique_employee_code ON users (employee_code);
CREATE UNIQUE INDEX unique_device_uuid ON devices (device_uuid);

CREATE UNIQUE INDEX unique_batch_per_user
  ON ingestion_batches (user_id, batch_id);

CREATE UNIQUE INDEX unique_sensor_packet_fallback
  ON sensor_packets (session_id, captured_at);

CREATE UNIQUE INDEX unique_processing_window
  ON processing_windows (session_id, window_start);
```

## Token invalidation and expiry

FYP-1 includes `users.token_version` as `integer NOT NULL DEFAULT 0` in the
JWT claims and increments it on logout, invalidating previously issued tokens.
JWT expiry is an absolute lifetime configured by
`JWT_ACCESS_TOKEN_EXPIRE_MINUTES` (default 480 minutes). There is no separate
inactivity timeout in FYP-1. The schema's `last_activity_at` column is retained
but is not used by the current authentication flow. NFR-5.4's idle-timeout
behavior is deferred; see `06_DECISIONS.md`.

## Seed data

The FYP-1 seed script must create:

- one active HR user;
- a few active employee users;
- representative departments;
- one plant;
- shift types for the plant;
- the relationships needed for employee/session demonstration.

Run it from the repository root with `python -m app.seed_demo` after setting
`SEED_HR_PASSWORD` and `SEED_EMPLOYEE_PASSWORD` in the local environment, and
after applying the database migrations. The HR account uses
`hr@example.com`; three employee accounts use `employee01@example.com` through
`employee03@example.com` and share the employee seed password. The script
hashes these passwords with Argon2id, persists only hashes, and does not print
the passwords. Its repeatable demo records use three departments, a demo plant,
day/night shift types, and employee assignments for the current date in the
configured organization timezone. Re-running it updates the same demo accounts
and does not duplicate the organization, shift, or assignment records.

The seed script replaces FYP-1 HR/organization-management APIs; the schema
still supports those FYP-2 APIs.

## Idempotency, retention, and source gaps

- Valid packets are persisted short-term, windows are built from persisted
  data, and raw packets expire 48 hours after server receipt by default. The
  retention duration is an ASSUMPTION to confirm; packet capture timestamps
  older than 48 hours are rejected at ingestion.
- Capture timestamps are preserved; server receipt timestamps are separate.
- A duplicate idempotent upload returns the existing result, not a conflict.
- Per-item rejection is returned without failing a whole sensor batch.
- The app contract's `batch_id`, packet identifier, PPG time-base field, and
  check-in client idempotency key are not all present in the current payload.
- Employee dismissal is local UI state and does not change alert rows.
  `handled_by` and `status` represent authorized HR/safety-officer handling.
  The existing `acknowledged_at` column is not part of the mobile API contract.

**Sources:** `DATABASE SCHEMA v1.docx`; `FYP-I-Report Draft.docx` section 3.6;
`APP_CONTRACT_NOTES.md`, sections 5, 9, 10, and 13; `Requirements_v2.docx`,
NFR-5.4.

