from pydantic import BaseModel, ConfigDict


class SchemaBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class StatusResponse(SchemaBase):
    status: str = "ok"


class ErrorDetail(SchemaBase):
    field: str | None = None
    issue: str


class ErrorPayload(SchemaBase):
    code: str
    message: str
    details: list[dict[str, str] | ErrorDetail | str] = []
    request_id: str


class ErrorResponse(SchemaBase):
    error: ErrorPayload
