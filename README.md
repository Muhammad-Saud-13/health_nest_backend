# HealthNest Backend

## Hosted API

- **Base URL:** <https://healthnest-backend-i1ck.onrender.com>
- **Swagger UI:** [Open interactive API docs](https://healthnest-backend-i1ck.onrender.com/docs)
- **ReDoc:** [Open ReDoc](https://healthnest-backend-i1ck.onrender.com/redoc)
- **OpenAPI schema:** [View the OpenAPI JSON](https://healthnest-backend-i1ck.onrender.com/openapi.json)
- **Health check:** [GET `/api/v1/health`](https://healthnest-backend-i1ck.onrender.com/api/v1/health)

The API v1 base path is:
-
```text
https://healthnest-backend-i1ck.onrender.com/api/v1
```

### API endpoints

Use the Swagger UI above to inspect request and response schemas and try
authenticated endpoints. Available routes include:

| Method | Path |
| --- | --- |
| `POST` | `/api/v1/auth/login` |
| `GET` | `/api/v1/auth/me` |
| `POST` | `/api/v1/auth/logout` |
| `POST` | `/api/v1/auth/forgot-password` |
| `GET` | `/api/v1/me/shift-sessions/active` |
| `POST` | `/api/v1/me/shift-sessions` |
| `POST` | `/api/v1/me/shift-sessions/{session_id}/end` |
| `GET` | `/api/v1/me/shift-types` |
| `POST` | `/api/v1/me/sensor-data` |
| `POST` | `/api/v1/me/shift-sessions/{session_id}/sensor-data` |
