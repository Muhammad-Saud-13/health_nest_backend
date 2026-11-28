# 08 — Error Handling Implementation Notes

The canonical app-facing error envelope, HTTP statuses, stable codes, client
actions, and per-item sensor rejection codes are maintained in
[05_API_CONTRACT.md](./05_API_CONTRACT.md). Do not duplicate or independently
change that wire contract here.

## `AppError`

The implementation signature is:

```python
class AppError(Exception):
    def __init__(
        self,
        code: str,
        status_code: int,
        message: str,
        details: list[dict[str, object]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.code = code
        self.status_code = status_code
        self.message = message
        self.details = [] if details is None else details
        self.headers = {} if headers is None else headers
```

Application services raise `AppError`; they do not return silent or
success-shaped fallbacks.

## Global handlers

Install handlers for:

1. `AppError` — serialize its code, status, message, details, and request ID.
2. FastAPI/Pydantic validation — map field errors into `details` and return
   `VALIDATION_ERROR`.
3. JSON parsing — return `VALIDATION_JSON_INVALID`.
4. Authentication/authorization failures — map to stable `AUTH_*` codes.
5. Method-not-allowed responses — return `METHOD_NOT_ALLOWED`.
6. Known database integrity/conflict errors — map to stable codes without
   exposing SQL.
7. Unhandled exceptions — log the exception with `request_id` and return
   `INTERNAL_ERROR` without a traceback.

Request-ID middleware runs before handlers. Logs must not contain credentials,
bearer tokens, raw sensitive payloads, or unnecessary employee data.

## Ingestion exception model

`POST /api/v1/me/shift-sessions/{session_id}/sensor-data` is a batch operation
with per-item outcomes:

- malformed envelope or request too large: fail the request with a standard
  4xx response;
- valid envelope with bad packets: return 2xx with `accepted`, `duplicates`,
  and `rejected[]`;
- one rejected packet does not roll back valid packets;
- duplicate packets/batches are successful result flags, not HTTP errors;
- a whole-operation outage is 503 and is not reported as successful;
- `SESSION_NOT_FOUND` means missing or unowned;
- `SESSION_NOT_ACCEPTING_DATA` means the session exists but is outside the
  accepted grace period;
- late data in a closed session may be stored/classified but creates no new
  alerts.

## Internal processing states

These are logged/stored as window-processing outcomes and never fail the
ingestion request:

| State | Meaning |
|---|---|
| `ML_WINDOW_INSUFFICIENT_DATA` | Fewer than the proposed 90% expected samples are available. |
| `ML_WINDOW_FEATURE_FAILED` | Samples exist but peak/RR or another required feature cannot be computed. |
| `ML_MODEL_UNAVAILABLE` | Model artifact is unavailable; classification is deferred/failed internally. |
| `ML_MODEL_INCOMPATIBLE` | Artifact metadata does not match the live feature contract. |
| `ML_PREDICTION_FAILED` | Prediction failed after valid feature extraction. |

**Sources:** [05_API_CONTRACT.md](./05_API_CONTRACT.md);
[06_DECISIONS.md](./06_DECISIONS.md).
