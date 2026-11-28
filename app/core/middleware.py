from uuid import uuid4

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from app.core.config import get_settings
from app.core.errors import error_body


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = uuid4().hex
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response


class RequestBodyLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        content_length = request.headers.get("content-length")
        max_bytes = get_settings().max_request_body_bytes
        if content_length is not None:
            try:
                body_size = int(content_length)
            except ValueError:
                body_size = 0
            if body_size > max_bytes:
                request_id = getattr(request.state, "request_id", uuid4().hex)
                response = JSONResponse(
                    status_code=413,
                    content=error_body(
                        code="INGEST_BATCH_TOO_LARGE",
                        message="The sensor batch is too large.",
                        details=[],
                        request_id=request_id,
                    ),
                    headers={"X-Request-ID": request_id},
                )
                return response
        return await call_next(request)
