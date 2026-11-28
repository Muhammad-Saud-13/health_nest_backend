import logging
from json import JSONDecodeError

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import (
    AppError,
    error_body,
    validation_details,
)

logger = logging.getLogger(__name__)


def request_id_for(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


def json_error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, object]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content=error_body(
            code=code,
            message=message,
            details=[] if details is None else details,
            request_id=request_id_for(request),
        ),
        headers=headers,
    )


async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
    headers = dict(exc.headers)
    if exc.status_code == 401:
        headers["WWW-Authenticate"] = "Bearer"
    return json_error_response(
        request,
        status_code=exc.status_code,
        code=exc.code,
        message=exc.message,
        details=exc.details,
        headers=headers or None,
    )


async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    errors = exc.errors()
    is_invalid_json = any(error.get("type") == "json_invalid" for error in errors)
    if is_invalid_json:
        return json_error_response(
            request,
            status_code=400,
            code="VALIDATION_JSON_INVALID",
            message="Request body is not valid JSON.",
        )
    is_sensor_ingestion = request.url.path.endswith("/sensor-data")
    has_body_error = any(
        error.get("loc") and error["loc"][0] == "body" for error in errors
    )
    if is_sensor_ingestion and has_body_error:
        return json_error_response(
            request,
            status_code=400,
            code="INVALID_SENSOR_BATCH",
            message="One or more sensor packets are invalid.",
        )
    return json_error_response(
        request,
        status_code=422,
        code="VALIDATION_ERROR",
        message="One or more fields are invalid.",
        details=validation_details(errors),
    )


async def http_exception_handler(
    request: Request, exc: StarletteHTTPException
) -> JSONResponse:
    status_code = exc.status_code
    if status_code == 401:
        code = (
            "AUTH_TOKEN_MISSING"
            if exc.detail == "Not authenticated"
            else "AUTH_TOKEN_INVALID"
        )
        message = (
            "Authentication is required."
            if code == "AUTH_TOKEN_MISSING"
            else "Authentication is invalid."
        )
        return json_error_response(
            request,
            status_code=status_code,
            code=code,
            message=message,
            headers={"WWW-Authenticate": "Bearer"},
        )
    if status_code == 403:
        code, message = "AUTH_FORBIDDEN", "You are not allowed to perform this action."
    elif status_code == 404:
        code, message = "NOT_FOUND", "The requested resource was not found."
    elif status_code == 405:
        code, message = "METHOD_NOT_ALLOWED", "This operation is not supported."
    elif status_code == 429:
        code, message = "RATE_LIMITED", "Too many requests. Try again later."
    else:
        code, message = "INTERNAL_ERROR", "An unexpected error occurred."
    headers = {"Retry-After": "60"} if status_code == 429 else None
    return json_error_response(
        request,
        status_code=status_code,
        code=code,
        message=message,
        headers=headers,
    )


async def database_error_handler(request: Request, exc: DBAPIError) -> JSONResponse:
    if isinstance(exc, OperationalError):
        code = "INTERNAL_SERVICE_UNAVAILABLE"
        status_code = 503
        message = "The service is temporarily unavailable."
    elif isinstance(exc, IntegrityError):
        code = "INTERNAL_DATABASE_ERROR"
        status_code = 500
        message = "A database error occurred."
    else:
        code = "INTERNAL_DATABASE_ERROR"
        status_code = 500
        message = "A database error occurred."
    logger.error(
        "Database error request_id=%s exception_type=%s",
        request_id_for(request),
        type(exc).__name__,
    )
    return json_error_response(
        request,
        status_code=status_code,
        code=code,
        message=message,
    )


async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, JSONDecodeError):
        return json_error_response(
            request,
            status_code=400,
            code="VALIDATION_JSON_INVALID",
            message="Request body is not valid JSON.",
        )
    logger.error(
        "Unhandled exception request_id=%s exception_type=%s",
        request_id_for(request),
        type(exc).__name__,
    )
    return json_error_response(
        request,
        status_code=500,
        code="INTERNAL_ERROR",
        message="An unexpected error occurred.",
    )


def install_exception_handlers(application) -> None:
    application.add_exception_handler(AppError, app_error_handler)
    application.add_exception_handler(RequestValidationError, validation_error_handler)
    application.add_exception_handler(HTTPException, http_exception_handler)
    application.add_exception_handler(StarletteHTTPException, http_exception_handler)
    application.add_exception_handler(DBAPIError, database_error_handler)
    application.add_exception_handler(Exception, unexpected_error_handler)
