# HealthNest Backend — Start Here

This is the operating guide for anyone changing or reviewing the HealthNest
backend documentation or implementation.

## Read in this order

### Always read first

1. [AGENTS.md](../../AGENTS.md)
2. [HANDOFF_LOG.md](./HANDOFF_LOG.md)
3. [PROGRESS.md](./PROGRESS.md)
4. [06_DECISIONS.md](./06_DECISIONS.md)
5. [01_PROJECT_BRIEF.md](./01_PROJECT_BRIEF.md)

### Then read what the task needs

- [03_REQUIREMENTS_BACKEND.md](./03_REQUIREMENTS_BACKEND.md): requirements and IDs
- [04_DB_SCHEMA.md](./04_DB_SCHEMA.md): tables, indexes, migrations
- [05_API_CONTRACT.md](./05_API_CONTRACT.md): canonical app-facing endpoints, JSON, statuses, and error codes (read for any endpoint work)
- [08_ERROR_HANDLING.md](./08_ERROR_HANDLING.md): backend error-handler implementation notes
- [02_ARCHITECTURE.md](./02_ARCHITECTURE.md): layers and data flow
- [07_ML_SPEC.md](./07_ML_SPEC.md): features, model, classifier, simulator
- [09_TEST_CASES.md](./09_TEST_CASES.md): tests

Use the task's **Covers** column in PROGRESS.md to decide. When unsure, read the file.

For source evidence, read [00_SOURCE_PRIORITY.md](../orignal/00_SOURCE_PRIORITY.md)
first. The source documents in `docs/orignal/` are read-only. Their directory
name is currently `orignal`; do not silently create or use a corrected
`original` path.

## Non-negotiable rules

- Work on one task at a time. Start with the first **Ready** task in
  [PROGRESS.md](./PROGRESS.md), respect its dependencies, and update its status.
- Never invent endpoints, fields, status values, error codes, or source facts.
- Preserve requirement and test IDs exactly.
- Treat `ASSUMPTION` and `OPEN` decisions as unconfirmed. Do not change a
  decision to `LOCKED` until the user confirms it.
- If an undefined behavior is discovered, record it as `OPEN` or a recommended
  `ASSUMPTION` in [06_DECISIONS.md](./06_DECISIONS.md) before implementing it.
- Update [05_API_CONTRACT.md](./05_API_CONTRACT.md) before changing an
  app-facing endpoint, request, response, error, pagination rule, or idempotency
  behavior.
- Use the standard library `logging` module with a module-level
  `logging.getLogger(__name__)` logger. Log unexpected failures and operational
  errors once, with the request ID and safe diagnostic context; do not log
  expected validation, authentication, or conflict outcomes as server errors.
  Never log passwords, bearer tokens, raw sensor payloads, or unnecessary
  employee data, and do not expose internal exception details in API responses.
- Write comments and docstrings for a developer who may be new to Python and
  FastAPI: briefly explain non-obvious framework behavior, request/data flow,
  domain rules, security boundaries, and edge cases. Keep them close to the
  relevant code, concise, and focused on why or how; do not narrate every line
  or repeat what the code already says.
- Keep routers thin. Put validation orchestration and business logic in
  services, and keep the pure feature extractor independent of the database.
- Follow the package structure rules:
  - Put routers in `app/api/v1/endpoints/` and register them in `app/api/v1/router.py`. Routers handle HTTP parsing, dependency injection, and response formatting only.
  - Put shared endpoint dependencies (`get_db_session`, `get_current_user`, `require_hr`) in `app/api/deps.py`.
  - Put business logic and orchestration in `app/services/` (domain-grouped, e.g. `auth.py`, `shift.py`, `ingestion.py`).
  - Put Pydantic request/response schemas in `app/schemas/` (domain-grouped, e.g. `common.py`, `auth.py`, `shift.py`). Never expose raw SQLAlchemy models directly to the API layer.
  - Keep SQLAlchemy models modular in `app/models/` organized by domain (`organization.py`, `user.py`, `shift.py`, `sensor.py`, `classification.py`, `alert.py`, `checkin.py`). Never lump all models into a single file. Every model must inherit from `Base` in `app/models/base.py` and be exported in `app/models/__init__.py`.
  - Put signal processing and ML inference in `app/ml/`, keeping feature extraction pure and database-independent. Store packaged model artifacts and metadata in `app/ml/artifacts/` (`healthnest_model_v1.joblib`, `model_v1_meta.json`), and offline WESAD preparation/training scripts in `app/ml/training/`.
- Preserve the backend terminology convention: write **heart rate** in full;
  use `HR` only for the human-resources role.
- Backend scope is FastAPI with PostgreSQL/Supabase. Mobile UI, BLE transport,
  Flutter internals, and presentation-only behavior do not belong in backend
  implementation or documentation.

## Current scope

FYP-1 is the demonstrable vertical slice:

**login → start shift → simulated data → state shown**

It includes the skeleton, exception handling, migrations, JWT auth, seed data,
shift sessions, ingestion, pure feature extraction, two-class classification
with a stub available before training, independent SpO2 and sustained-stress
alerts, self reports, latest/history reads, and the WESAD replay simulator.

FYP-2 includes HR/organization APIs, dashboard analytics, PDF reports,
divergence alerts, real BLE-band integration, and the proposed four-state model.

## Repository locations

- Backend documentation: [docs/ai/](.)
- Read-only source documents: [docs/orignal/](../orignal/)
- Backend source code: [app/](../../app/)
  - `app/api/`: routers, versioning (`v1/endpoints/`), route dependencies (`deps.py`)
  - `app/core/`: config, database engine/session, error definitions, handlers, middleware
  - `app/models/`: SQLAlchemy models split by domain (`organization.py`, `user.py`, `shift.py`, `sensor.py`, `classification.py`, `alert.py`, `checkin.py`, `base.py`)
  - `app/schemas/`: Pydantic request/response models (`common.py`, domain schemas)
  - `app/services/`: business logic and orchestration
  - `app/ml/`: feature extraction, model loading, inference, packaged artifacts (`artifacts/`), and offline training scripts (`training/`)
- Database migrations: [alembic/](../../alembic/)
- Automated tests: [tests/](../../tests/)
- Environment files: `.env`, `.env.example`; never commit secrets or credentials.

## Validation commands

Run commands from the repository root with the project virtual environment
selected:

```powershell
ruff check .
pytest
```

Use focused tests while developing, then run both commands before marking a
task **Done**. Backend integration tests must use PostgreSQL/Supabase-compatible
PostgreSQL rather than SQLite because partial unique indexes, constraints, and
`timestamptz` behavior are part of the contract.

## End every session

1. Update the active task status and evidence in [PROGRESS.md](./PROGRESS.md).
2. Record new decisions, conflicts, assumptions, and open questions in
   [06_DECISIONS.md](./06_DECISIONS.md).
3. If the API contract changed, update [05_API_CONTRACT.md](./05_API_CONTRACT.md)
   before recording the task as complete.
4. Add a concise dated entry to [HANDOFF_LOG.md](./HANDOFF_LOG.md) describing
   completed work, remaining risks, and the next safe action.
5. Confirm `ruff` and `pytest` results, or record the exact blocker.