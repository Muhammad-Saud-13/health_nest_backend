from collections.abc import Mapping
from typing import Any


class AppError(Exception):
    def __init__(
        self,
        code: str,
        status_code: int,
        message: str,
        details: list[dict[str, object]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code
        self.message = message
        self.details = [] if details is None else details
        self.headers = {} if headers is None else headers


def error_body(
    *,
    code: str,
    message: str,
    details: list[dict[str, object]],
    request_id: str,
) -> dict[str, dict[str, Any]]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": request_id,
        }
    }


def validation_details(errors: list[dict[str, Any]]) -> list[dict[str, object]]:
    details: list[dict[str, object]] = []
    for error in errors:
        location = error.get("loc", ())
        details.append(
            {
                "field": ".".join(str(part) for part in location),
                "message": str(error.get("msg", "Invalid value.")),
                "type": str(error.get("type", "validation_error")),
            }
        )
    return details


def safe_http_detail(detail: object) -> str:
    if isinstance(detail, str):
        return detail
    if isinstance(detail, Mapping):
        return "The request could not be completed."
    return "The request could not be completed."
