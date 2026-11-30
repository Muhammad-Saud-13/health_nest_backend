# 02 — Backend Architecture

## Architectural shape

HealthNest uses a layered IoT-to-cloud architecture. The backend is a FastAPI
application over PostgreSQL/Supabase. Routers are thin: they authenticate and
validate requests, call services, and serialize responses. Domain and
integration logic belongs in services rather than route functions.

| Layer | Backend responsibility |
|---|---|
| Client gateway | Receives HTTPS/JSON requests from the mobile app and human-resources dashboard. The mobile app relays wearable data and queues delayed uploads. |
| API | FastAPI routers, authentication dependencies, request validation, response schemas, and authorization checks. |
| Services | Shift lifecycle, ingestion/idempotency, feature extraction, classification, SpO2 evaluation, alerts, self reports, and dashboard queries. |
| ML | Window preparation, feature processing, model loading, prediction, and model metadata. |
| Persistence | PostgreSQL/Supabase models and repositories for users, sessions, sensor-derived records, classifications, alerts, and self reports. |

**Sources:** `FYP-I-Report Draft.docx`, sections 3.4–3.7; `APP_CONTRACT_NOTES.md`,
sections 1–2 and 11; `00_SOURCE_PRIORITY.md`.

## End-to-end data flow

```text
Wearable
  -> mobile app BLE relay and offline queue
  -> FastAPI ingestion endpoint
  -> authenticated employee/session association
  -> per-employee 60-second buffer
  -> feature extraction
  -> ML classifier
  -> classification persistence
  -> alert engine
  -> PostgreSQL/Supabase
  -> mobile latest/history reads and human-resources dashboard reads
```

1. The wearable supplies raw PPG, one accelerometer triple, temperature, and
   SpO2 values to the mobile app.
2. The app sends JSON batches over HTTPS. Uploads may be delayed, out of order,
   or duplicated because of offline synchronization.
3. Ingestion derives the user and shift session from the JWT and URL/session
   context; it does not trust a client-supplied user identifier.
4. Valid packets are persisted or buffered without replacing their original
   capture timestamps. Invalid packets receive per-item rejection results.
5. Persisted packets are assembled into 60-second windows anchored at the
   session start, advancing by 30 seconds. Completeness and internal processing
   outcomes are recorded by session/window so out-of-order retries are safe.
6. The feature extractor derives heart rate, RMSSD, SMA, mean temperature, and
   temperature delta. The ML service predicts `CALM` or `STRESSED`.
7. The SpO2 rule runs independently of the ML model. The alert engine evaluates
   low SpO2 and sustained stress, then persists alerts.
8. Mobile clients poll lightweight latest-state and alert reads. The dashboard
   queries authorized employee, aggregate, and alert data.

**Sources:** `FYP-I-Report Draft.docx`, sections 3.5, 3.6, and 3.10;
`OPNEN QUESTIONS.docx`, Q8; `APP_CONTRACT_NOTES.md`, sections 4–10.

## Backend package structure

```text
app/
  core/       settings, security, error handling, logging, shared constants
  api/        FastAPI routers, dependencies, and API version grouping
  models/     SQLAlchemy database models and relationships
  schemas/    Pydantic request and response schemas
  services/   application/domain workflows and orchestration
  ml/         feature extraction, model loading, prediction, and artifacts
```

The database model layer describes persistence; schemas describe the external
API contract; services contain reusable business rules; and routers coordinate
HTTP concerns only. A router must not contain feature extraction, alert
decision logic, direct multi-step persistence workflows, or model inference.
The pure signal-conditioning and feature functions live in
`app/ml/features.py`; database access and operational logging remain in
services.

**Source:** requested backend structure and layering rule; `APP_CONTRACT_NOTES.md`,
sections 2, 5, 6, 8, and 11.

## Processing and persistence boundaries

- Raw sensor packets are accepted for backend processing but are not exposed as
  a long-term mobile-facing table.
- Extracted feature windows and classification records are persisted so latest
  and 24-hour history reads do not rerun inference.
- The window-processing service returns complete windows with a transient
  `FeatureVector` for synchronous classifier processing. Pending calibration
  returns no vector; extraction failures remain on the processing-window
  record. T-13 persists successful features with the classification rather than
  duplicating them in `processing_windows`.
- SpO2 readings remain independently queryable and independently alertable.
- Alert creation is a service concern triggered after classification or SpO2
  evaluation; clients do not create alerts.
- The model artifact is loaded by the ML service, not by an API router. The
  artifact location and version must be configured and returned as metadata
  only where the API contract permits.

**Sources:** `FYP-I-Report Draft.docx`, sections 3.6 and 3.10;
`APP_CONTRACT_NOTES.md`, sections 5–8 and 12.

## OPEN QUESTIONS

The following architecture decisions remain to be recorded in
`06_DECISIONS.md` before implementation:

| Item | Why it remains open |
|---|---|
| API base path/versioning | The app lists `/api/v1` as a question but does not lock it. |
| Exact buffer storage and retention mechanism | A purely in-memory buffer is lost on restart and is unsafe with multiple workers; offline uploads also arrive late and out of order. Recommended assumption, to confirm in `06_DECISIONS.md`: persist valid packets short-term in PostgreSQL, build windows from persisted data, and delete raw packets after a defined retention period. |
| Model artifact packaging and deployment location | The sources require a model service/artifact but do not define its file/package format or deployment path. |
| Production accelerometer representation | FYP-1 accepts one triple per packet; the real band may require arrays. |
| Window processing location | Inline processing after ingestion is recommended for FYP-1, subject to meeting NFR-1.1's five-second classification limit; a background task is an alternative if inline work cannot meet it. |
| Human-resources dashboard service boundaries | Dashboard endpoints are future scope and their exact decomposition is undefined. |

