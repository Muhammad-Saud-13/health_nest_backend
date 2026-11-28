# 01 — Project Brief

## What HealthNest is

HealthNest is an employee-wellbeing monitoring and organizational decision-support
platform for a single organization. A wearable supplies physiological readings
through the mobile app; the backend authenticates users, stores capture data,
extracts features, classifies worker state, evaluates SpO2 independently, serves
alerts, and exposes data to the mobile and HR dashboard clients.

HealthNest is a wellness tool, not a medical diagnostic system. Its purpose is
to support wellbeing awareness, early warning, and HR/management decisions; it
does not replace a smartwatch, clinician, or medical assessment.

**Sources:** `FYP-I-Report Draft.docx`, chapter 1; `OPNEN QUESTIONS.docx`, Q1–Q2
and Q9.

## Backend role

The backend is a FastAPI service backed by PostgreSQL/Supabase. It is the
authoritative source for authenticated user data, heart rate, HRV/RMSSD, ML state,
SpO2-rule alerts, self reports, and history. The app communicates with it over
HTTPS/REST using JWT bearer authentication; the app does not connect directly
to the database. The backend supports employee self-service and the authorized
HR dashboard.

**Sources:** `00_SOURCE_PRIORITY.md`; `APP_CONTRACT_NOTES.md`, sections 1–3;
`BACKEND_REQUIREMENTS_FROM_APP.md`, sections 1–2.

## Scope by FYP phase

### FYP-1: demonstrable end-to-end slice

FYP-1 prioritizes a working path from login to a visible worker state:

1. FastAPI skeleton, configuration, Supabase connection, migrations, and
   global exception handling.
2. JWT authentication and seeded users/organization data.
3. Shift sessions and authenticated sensor ingestion.
4. Feature extraction over 60-second windows with a 30-second step.
5. Two-class ML classification: `CALM` or `STRESSED`; a stub is permitted
   until the trained artifact is available.
6. Independent SpO2 rule and alerts for low SpO2, plus sustained-stress alerts.
7. Self reports, latest state, 24-hour history, and a WESAD replay simulator.
8. A replayable demo flow: **login → start shift → simulated data → state
   shown**.

The seed script replaces HR/organization management for this phase. ML
training runs in parallel with backend integration.

### FYP-2: widening beyond the demo slice

FYP-2 includes HR/organization management APIs, dashboard analytics APIs,
weekly PDF reports, divergence alerts, real BLE-band integration, and the
four-state model proposal (`Healthy`, `Stressed`, `Fatigued`, `Overexerted`)
only if separately accepted and implemented.

**Sources:** `FEATURES TO ADD.docx`; `OPNEN QUESTIONS.docx`, Q3–Q5 and Q10–Q12;
current project scope supplied for this backend documentation setup.

## Core capabilities

The backend core is:

- employee authentication and authorization;
- shift-session lifecycle;
- raw sensor ingestion with delayed/offline and duplicate-upload handling;
- feature extraction and two-class state classification;
- independent SpO2 monitoring;
- sustained-stress and low-SpO2 alerts;
- employee self reports;
- latest-state and 24-hour history reads;
- seeded demonstration data and WESAD replay.

The mobile app polls; no push, vibration, WebSocket, or SSE delivery is part
of the backend contract.

**Sources:** `APP_CONTRACT_NOTES.md`, sections 1, 2, 4–9; `FEATURES TO ADD.docx`.

## Explicit constraints and exclusions

| Constraint / exclusion | Meaning |
|---|---|
| Single organization | No multi-tenant organization model in the FYP scope. |
| Two ML classes | Backend state output is `CALM` or `STRESSED`; SpO2 is not an ML input. |
| No push or vibration | Clients poll backend reads; active haptic/push delivery is excluded. |
| Not medical diagnosis | Alerts are wellness/operational signals, not diagnoses or treatment advice. |
| Reused demo band | FYP demo data belongs to the employee authenticated in the app; device ownership enforcement is future work. |
| No direct database access | Mobile and dashboard clients use the backend API only. |

**Sources:** `00_SOURCE_PRIORITY.md`; `APP_CONTRACT_NOTES.md`, sections 1–2;
`OPNEN QUESTIONS.docx`, Q5–Q7 and Q11.

## OPEN QUESTIONS

These items must be resolved in `06_DECISIONS.md`; none is silently decided by
this brief:

| Item | Current state |
|---|---|
| Exact HR/admin registration and organization-management API behavior | FYP-2 scope; details remain open. |
| Exact device-ownership enforcement for production deployments | Not required for the reused-band FYP demo; future behavior remains open. |
| Whether and how the four-state model replaces the FYP-1 two-class model | Proposed by `FEATURES TO ADD.docx`, but not current FYP-1 scope. |
| Future multi-organization support and advanced recommendations | Future work; no backend design is defined. |

