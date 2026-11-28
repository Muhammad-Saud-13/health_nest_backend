from datetime import datetime
from typing import Literal

from pydantic import EmailStr, Field, SecretStr

from app.schemas.common import SchemaBase


class LoginRequest(SchemaBase):
    email: EmailStr
    password: SecretStr = Field(min_length=1)


class ForgotPasswordRequest(SchemaBase):
    email: EmailStr


class UserResponse(SchemaBase):
    id: int
    employee_code: str
    name: str
    email: EmailStr
    role: Literal["HR", "EMPLOYEE"]
    department_id: int | None
    plant_id: int | None
    designation: str | None
    is_active: bool


class TokenResponse(SchemaBase):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
    user: UserResponse


class ForgotPasswordResponse(SchemaBase):
    message: str
