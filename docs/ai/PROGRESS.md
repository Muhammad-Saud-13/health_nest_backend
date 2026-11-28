# HealthNest Backend Progress

This is the implementation work queue for the backend. It is ordered to make
the FYP-1 vertical slice usable early:

**login → start shift → simulated data → state shown**

## Status values

- **Ready** — prerequisites are available; work may start.
- **Not started** — work has not begun and is waiting for its dependencies.
- **In progress** — actively being implemented.
- **Blocked** — cannot proceed until the listed blocker is resolved.
- **Done** — implementation and required validation are complete.

## Task order

Every task's completion gate includes a clean `ruff` run and passing `pytest`.
IDs in `Covers` are requirement or test-case traceability IDs.

| ID | Phase | Task | Covers | Depends on | Done when | Status |
|---|---|---|---|---|---|---|
| T-01 | FYP-1 | FastAPI skeleton, configuration, and test infrastructure | FR-12.1, NFR-2.3, NFR-9.2, TC13-03, TC13-05, TC13-06, TC13-07, ERR-13, ERR-14 | None | FastAPI structure, settings, `.env` loading, Supabase/PostgreSQL connection, Alembic, PostgreSQL test database configuration, fixtures, and synthetic PPG generator are available; service starts; `ruff` is clean; `pytest` passes. | Done |
| T-02 | FYP-1 | Global exception handling and error catalog | NFR-2.4, NFR-5.5, ERR-01–ERR-14 | T-01 | Standard error body, `AppError`, handlers, request IDs, middleware body-size guard, and documented error codes behave as specified; `ruff` is clean; `pytest` passes. | Done |
| T-03 | FYP-1 | Database models and migrations | FR-12.1, NFR-5.2, NFR-5.3, NFR-6.1, TC12-01, TC13-02, TC13-04 | T-01, T-02 | PostgreSQL models, migrations, constraints, partial unique indexes, test isolation, and seed-schema prerequisites are verified; `ruff` is clean; `pytest` passes. | Done |
| T-04 | FYP-1 | Authentication core and authorization | FR-1.1, FR-1.2, FR-1.3, NFR-5.2, NFR-5.3, NFR-6.1, TC01-01–TC01-05, TC01-10, TC12-04, ERR-02–ERR-05 | T-02, T-03 | Password hashing, JWT bearer validation, caller identity, roles, inactive-user rejection, ownership checks, and `require_hr` are implemented; `ruff` is clean; `pytest` passes. | Done |
| T-05 | FYP-1 | Logout, token invalidation, configurable JWT expiry, login rate limit, and forgot-password stub | FR-1.6, TC01-06, TC13-03, ERR-03, ERR-08 | T-04 | Logout invalidates tokens, configured hard JWT expiry is enforced, login rate limiting returns the documented response, forgot-password uses the generic contract, and `GET /health` is unauthenticated; `ruff` is clean; `pytest` passes. Separate idle expiry is deferred; the employee token expires absolutely after its configured lifetime. | Done |
| T-06 | FYP-1 | Demo seed script | FR-1.4, FR-1.5, FR-2.1–FR-2.4, TC02-01–TC02-09, TC13-04 | T-03, T-04 | A repeatable seed creates one HR user, several employees, departments, one plant, shift types, and demo relationships without committed credentials; `ruff` is clean; `pytest` passes. | Done |
| T-07 | FYP-1 | API contract freeze with the app | FR-4.3, FR-4.5, FR-6.3, FR-7.1, FR-7.2, FR-7.3, FR-7.6, FR-8.1–FR-8.4, FR-9.3, NFR-1.1, NFR-1.2, NFR-2.2, NFR-2.4, NFR-9.2, TC04-02–TC04-05, TC04-13–TC04-15, TC07-01–TC07-04, TC07-07, TC08-01–TC08-05, TC09-04, TC13-08–TC13-14 | T-02, T-04, T-05 | All app-facing changes and assumptions are signed off; endpoint examples, error codes, idempotency, and timing contracts are synchronized; `ruff` is clean; `pytest` passes. | In progress |
| T-08 | FYP-1 | Shift sessions with lazy auto-close | FR-1.6, FR-4.2, FR-4.6, NFR-6.1, TC04-08–TC04-09, TC04-15, TC13-01–TC13-02, TC13-08–TC13-14, TC12-04, ERR-05, ERR-06, ERR-15 | T-04, T-05, T-06, T-07 | Manual and roster-triggered session starts, zero/ambiguous roster selection, plant shift-type lookup, one active session and one session per assignment, scheduled/manual lazy auto-close, manual end/idempotency, ownership, and 24-hour grace behavior are verified; `ruff` is clean; `pytest` passes. | In progress |
| T-09 | FYP-1 | Sensor-ingestion envelope validation and idempotent persistence | FR-4.2, FR-4.3, FR-4.5, NFR-2.2, NFR-2.4, NFR-5.5, TC04-02–TC04-05, TC04-07, TC04-09–TC04-15, TC12-05, TC12-06, ERR-06, ERR-09–ERR-11, ERR-15 | T-02, T-03, T-04, T-07, T-08 | Batch/body validation, packet validation, auto-session bootstrap, JWT ownership, timestamp checks, limits, out-of-order persistence, duplicate flags, per-item rejection, and no-sensitive-logging behavior are verified; OpenAPI/Swagger documents frontend request/response/error shapes; comments explain non-obvious FastAPI/data-flow behavior for new contributors; `ruff` is clean; `pytest` passes. | In progress |
| T-10 | FYP-1 | Persisted-window assembly and processing trigger | FR-4.6, NFR-1.1, NFR-2.4, TC04-06, TC05-04, TC05-06, TC05-07, TC05-08, TC05-11, ERR-12 | T-08, T-09, T-11 | Windows are assembled in capture-time order on a 60-second/30-second schedule anchored to the session start; completeness/calibration and skipped/failed processing states are recorded; complete windows trigger feature processing; late closed-session data creates no new alert; `ruff` is clean; `pytest` passes. | In progress |
| T-11 | FYP-1 | Pure feature-extraction library | FR-5.1–FR-5.5, NFR-3.2, TC05-01–TC05-04, TC05-07, TC05-08 | T-01 | A DB-independent library implements conditioning, peaks, RR, heart rate, RMSSD, SMA, temperature mean/delta, and validity rules with synthetic unit tests; `ruff` is clean; `pytest` passes. | Not started |
| T-12 | FYP-1 | ML training and model artifact | FR-5.6, FR-5.8, NFR-3.1, NFR-3.2, TC05-05, TC05-09, TC05-10 | T-01, T-11 | WESAD preparation, two-class training, LOSO evaluation, balanced classes, accuracy/macro-F1/confusion matrix, joblib artifact, and metadata are produced; `ruff` is clean; `pytest` passes. | Not started |
| T-13 | FYP-1 | Classifier service and classification storage | FR-5.6, FR-5.7, NFR-1.1, NFR-3.2, TC05-05, TC05-06, TC05-09, TC05-11 | T-10, T-11; T-12 may finish in parallel | Shared `predict(features)` supports the stub and Random Forest, both demo states are possible, model version is stored, duplicate windows are prevented, and startup loading is verified; `ruff` is clean; `pytest` passes. | Not started |
| T-14 | FYP-1 | SpO2 rule and low-SpO2 alerts | FR-6.1, FR-6.2, FR-6.3, FR-6.4, FR-9.3, TC06-01–TC06-05, TC09-04 | T-08, T-09 | The independent `<95%` rule, valid-value handling, persistence, mobile reads, HR data shape, and open-alert uniqueness are verified; `ruff` is clean; `pytest` passes. | Not started |
| T-15 | FYP-1 | Sustained-stress alerts | FR-9.1, FR-9.3, NFR-1.1, TC09-01, TC09-02, TC09-04, TC09-07 | T-10, T-13 | Capture-time duration uses the configured setting, demo timing is supported, duplicate open alerts/cooldown are enforced, and closed-session data cannot create new alerts; `ruff` is clean; `pytest` passes. | Not started |
| T-16 | FYP-1 | Check-ins and self reports | FR-8.1–FR-8.4, NFR-6.1, TC08-01–TC08-05, TC12-01 | T-04, T-08, T-09 | Check-in codes, once-per-shift rules, on-demand submissions, idempotency, ownership, timestamps, and validation are implemented; `ruff` is clean; `pytest` passes. | Not started |
| T-17 | FYP-1 | Latest and 24-hour history endpoints | FR-7.1, FR-7.2, FR-7.3, FR-7.6, FR-12.2, NFR-1.2, NFR-6.1, TC07-01–TC07-04, TC07-07, TC12-02, TC12-04 | T-08, T-13, T-14, T-15, T-16 | Active-session latest/null behavior, heart rate/probability/model data, caller-only history, pagination, and 24-hour reads are verified; `ruff` is clean; `pytest` passes. | Not started |
| T-18 | FYP-1 | WESAD replay simulator and FYP-1 acceptance flow | FR-4.3, FR-4.5, FR-5.6, FR-9.1, TC04-06, TC09-01, E2E-01 | T-06, T-09, T-13, T-15, T-17 | Simulator replays calm and stressed data through the real API; E2E-01 passes: login → start shift → replay batches → poll latest → state shown, with stressed data creating an alert; `ruff` is clean; `pytest` passes. | Not started |
| T-19 | FYP-1 | Health endpoint and early Render deployment | NFR-2.3, NFR-5.1, NFR-9.2, TC13-03, ERR-14 | T-01, T-02, T-05 | Health/readiness behavior and an early Render deployment are verified, including HTTPS/TLS configuration and sleep/wake implications for polling; `ruff` is clean; `pytest` passes. | Not started |
| T-20 | FYP-1 | App integration smoke test | FR-4.3, FR-4.5, FR-7.1, FR-7.6, NFR-1.2, NFR-2.2, NFR-2.3, TC04-04, TC07-01, TC07-07, E2E-01 | T-07, T-17, T-18, T-19 | The app runs with `USE_MOCKS=false` against the real API and completes login, shift, replay/poll, state, and offline-sync smoke checks; `ruff` is clean; `pytest` passes. | Not started |
| T-21 | FYP-1 | Raw-packet retention cleanup | FR-4.6, NFR-2.2, NFR-6.1, TC04-04, TC12-01 | T-03, T-09, T-10 | A safe, repeatable cleanup removes expired raw packets without removing required derived history and is covered by retention tests; `ruff` is clean; `pytest` passes. | Not started |
| T-22 | FYP-2 | HR and organization-management APIs | FR-1.4, FR-1.5, FR-2.1–FR-2.4, FR-9.2, FR-9.4, NFR-1.3, NFR-1.4, NFR-5.3, NFR-6.1, FR-12.2, TC01-07–TC01-09, TC02-01–TC02-09, TC09-03, TC10-01, TC12-03 | T-04, T-06, T-14, T-17 | Employee, department, plant, shift, device, and HR alert-management APIs are contract-resolved, authorized, paginated where required, and tested; `ruff` is clean; `pytest` passes. | Not started |
| T-23 | FYP-2 | Dashboard analytics APIs | FR-6.4, FR-9.2, FR-10.1–FR-10.10, FR-12.2, NFR-1.3, NFR-1.4, NFR-6.2, TC06-05, TC10-01–TC10-11, TC12-03 | T-22, T-17 | Dashboard aggregation, filters, trends, comparisons, employee detail, heatmap, team trend, and side-by-side self-report data meet the resolved contract and performance targets; `ruff` is clean; `pytest` passes. | Not started |
| T-24 | FYP-2 | Divergence alerts | FR-8.5, FR-9.3, TC08-06 | T-13, T-15, T-16, T-22 | Configured ML/self-report divergence creates the documented HR-review alert without changing classification; `ruff` is clean; `pytest` passes. | Not started |
| T-25 | FYP-2 | Weekly PDF report | FR-11.1, FR-11.2, TC11-01, TC11-02 | T-23 | Authorized HR users can generate/download the required weekly PDF and safe no-data behavior is tested; `ruff` is clean; `pytest` passes. | Not started |
| T-26 | FYP-2 | Hardening, deployment, and documentation | NFR-1.3, NFR-2.3, NFR-5.1, NFR-5.3, NFR-5.5, NFR-6.3, NFR-8.1, NFR-9.2, TC12-05, TC12-06, TC13-05–TC13-07, ERR-13, ERR-14 | T-01 through T-25 as applicable | Production configuration, observability, load/performance evidence, security checks, deployment/rollback checks, and synchronized documentation are complete; `ruff` is clean; `pytest` passes. | Not started |

### Parallel work

T-11 and T-12 can start after T-01; neither requires database window assembly.
T-06 can proceed after the schema/auth prerequisites. T-19 can begin early
after T-01/T-02/T-05. T-13 uses the stub while T-12 is still training.

## Requirement-to-task coverage

All requirements listed in [03_REQUIREMENTS_BACKEND.md](./03_REQUIREMENTS_BACKEND.md)
are mapped below. `OPEN` means the phase or acceptance details remain subject
to confirmation; it does not mean the requirement is unassigned.

| ID | Phase | Covered by |
|---|---|---|
| FR-1.1 | FYP-1 | T-04 |
| FR-1.2 | FYP-1 | T-04 |
| FR-1.3 | FYP-1 | T-04 |
| FR-1.4 | FYP-2 | T-06, T-22 |
| FR-1.5 | FYP-2 | T-06, T-22 |
| FR-1.6 | FYP-1 | T-05, T-08 |
| FR-2.1 | FYP-2 | T-06, T-22 |
| FR-2.2 | FYP-2 | T-06, T-22 |
| FR-2.3 | FYP-2 | T-06, T-22 |
| FR-2.4 | FYP-2 | T-06, T-22 |
| FR-4.2 | FYP-1 | T-08, T-09 |
| FR-4.3 | FYP-1 | T-07, T-09, T-18, T-20 |
| FR-4.5 | FYP-1 | T-07, T-09, T-18, T-20 |
| FR-4.6 | FYP-1 | T-08, T-10, T-21 |
| FR-5.1 | FYP-1 | T-11 |
| FR-5.2 | FYP-1 | T-11 |
| FR-5.3 | FYP-1 | T-11 |
| FR-5.4 | FYP-1 | T-11 |
| FR-5.5 | FYP-1 | T-11 |
| FR-5.6 | FYP-1 | T-12, T-13 |
| FR-5.7 | FYP-1 | T-13 |
| FR-5.8 | FYP-1 | T-12 |
| FR-6.1 | FYP-1 | T-14 |
| FR-6.2 | FYP-1 | T-14 |
| FR-6.3 | FYP-1 | T-14, T-17 |
| FR-6.4 | FYP-1 | T-14, T-23 |
| FR-7.1 | FYP-1 | T-07, T-17, T-20 |
| FR-7.2 | FYP-1 | T-07, T-17 |
| FR-7.3 | FYP-1 | T-07, T-17 |
| FR-7.6 | FYP-1 | T-07, T-17, T-20 |
| FR-8.1 | FYP-1 | T-07, T-16 |
| FR-8.2 | FYP-1 | T-07, T-16 |
| FR-8.3 | FYP-1 | T-07, T-16 |
| FR-8.4 | FYP-1 | T-07, T-16 |
| FR-8.5 | FYP-2 | T-24 |
| FR-9.1 | FYP-1 | T-15, T-18 |
| FR-9.2 | FYP-2 | T-22, T-23 |
| FR-9.3 | FYP-1 | T-07, T-14, T-15 |
| FR-9.4 | FYP-2 | T-22 |
| FR-10.1 | FYP-2 | T-23 |
| FR-10.2 | FYP-2 | T-23 |
| FR-10.3 | FYP-2 | T-23 |
| FR-10.4 | FYP-2 | T-23 |
| FR-10.5 | FYP-2 | T-23 |
| FR-10.6 | FYP-2 | T-23 |
| FR-10.7 | FYP-2 | T-23 |
| FR-10.8 | FYP-2 | T-23 |
| FR-10.9 | FYP-2 | T-23 |
| FR-10.10 | FYP-2 | T-23 |
| FR-11.1 | FYP-2 | T-25 |
| FR-11.2 | FYP-2 | T-25 |
| FR-12.1 | FYP-1 | T-01, T-03 |
| FR-12.2 | OPEN | T-17, T-22, T-23 |
| NFR-1.1 | FYP-1 | T-07, T-10, T-13, T-15 |
| NFR-1.2 | FYP-1 | T-07, T-17, T-20 |
| NFR-1.3 | OPEN | T-22, T-23, T-26 |
| NFR-1.4 | FYP-2 | T-22, T-23 |
| NFR-2.2 | FYP-1 | T-07, T-09, T-17, T-20, T-21 |
| NFR-2.3 | FYP-1 | T-01, T-19, T-26 |
| NFR-2.4 | FYP-1 | T-02, T-07, T-09 |
| NFR-3.1 | FYP-1 | T-12 |
| NFR-3.2 | FYP-1 | T-11, T-12, T-13 |
| NFR-5.1 | FYP-1 | T-19, T-26 |
| NFR-5.2 | FYP-1 | T-03, T-04 |
| NFR-5.3 | FYP-1 | T-03, T-04, T-22, T-26 |
| NFR-5.4 | OPEN | T-05 implements absolute JWT expiry only; separate inactivity expiry is deferred by D-60. |
| NFR-5.5 | FYP-1 | T-02, T-09, T-26 |
| NFR-6.1 | FYP-1 | T-03, T-04, T-08, T-14, T-16, T-17, T-22 |
| NFR-6.2 | FYP-2 | T-23 |
| NFR-6.3 | FYP-1 | T-26 |
| NFR-8.1 | OPEN | T-01, T-26 |
| NFR-9.2 | FYP-1 | T-01, T-07, T-19, T-26 |

### Uncovered requirements

NFR-5.4's separate inactivity timeout is deferred by the FYP-1 auth decision.
FR-12.2, NFR-1.3, and NFR-8.1 remain `OPEN` for phase/acceptance purposes, but
each has an assigned task.

## Known issues and blockers

| Issue / blocker | Impact | Owner / resolution |
|---|---|---|
| The Supabase project and a PostgreSQL test database must exist. | T-01 integration setup and all PostgreSQL-backed tests cannot run without them. | Provide connection details through environment configuration; never commit secrets. |
| WESAD download is approximately 2 GB and requires user action. | T-12 cannot complete dataset preparation until the data is available. | User obtains the dataset and places it in the agreed local/data location. |
| Render free tier sleeps. | Cold starts may affect polling and NFR-2.3 during demonstrations. | Measure wake-up behavior in T-19 and document the limitation; use a suitable deployment tier if required. |
| Flutter app source is not present in this backend workspace. | The revised session lifecycle is recorded as ASSUMPTION and cannot be smoke-tested against the app here. | Confirm app-side acceptance of the revised contract, then run `USE_MOCKS=false` smoke tests in T-20 after the FYP-1 endpoints are implemented. |
| NFR-5.4 requests expiry after inactivity; FYP-1 uses only an absolute JWT expiry. | The current worker token does not have a separate idle timeout. | Revisit inactivity expiry if the FYP-1 scope changes; current policy is recorded in D-60. |
| Dashboard endpoint paths and exact response fields are proposed, not app-defined. | T-22/T-23 cannot be contract-frozen from current mobile sources alone. | Resolve the FYP-2 dashboard contract before implementation. |
| The 48-hour raw-packet retention duration is an ASSUMPTION; derived-history retention remains open. | Cleanup and storage sizing cannot be finalized. | Confirm raw retention before T-21/T-26 and resolve derived-history retention before production hardening. |
| T-10 window assembly now persists complete/incomplete window states after ingestion, but feature extraction is not implemented and `TEST_DATABASE_URL` is unset. | The READY state is persisted for downstream processing, but T-10's dependency on T-11 and PostgreSQL-backed verification remain open; T-10 must not be marked Done yet. | Implement T-11, run the processing-window integration test against PostgreSQL, and verify late-session behavior before closing T-10. |
| Physical BLE-band integration and four-state classification are outside FYP-1. | Device and four-state acceptance cannot be completed in this phase. | Track as FYP-2 scope in [01_PROJECT_BRIEF.md](./01_PROJECT_BRIEF.md). |
| T-06 PostgreSQL repeatability gate remains open. | The repeatability integration test skips without `TEST_DATABASE_URL`; the seeder was run twice against Supabase and read-only counts remained stable. The latest full Ruff run passes. | Configure an isolated PostgreSQL test database and rerun the skipped integration test before marking T-06 Done. |

## Working rules

- Update this file when a task starts, is blocked, or is completed.
- Keep contract changes synchronized with [05_API_CONTRACT.md](./05_API_CONTRACT.md)
  and record decisions in [06_DECISIONS.md](./06_DECISIONS.md).
- Do not mark an assumption as locked until the user confirms it.
- A task is not **Done** until its focused tests pass and both `ruff` and
  `pytest` pass for the repository.
