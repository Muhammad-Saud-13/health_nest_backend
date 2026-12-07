from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    StrictInt,
    field_validator,
)

from app.schemas.common import SchemaBase

PacketRejectionCode = Literal[
    "PACKET_TIMESTAMP_INVALID",
    "PACKET_TIMESTAMP_TOO_OLD",
    "PACKET_TIMESTAMP_FUTURE",
    "PACKET_PAYLOAD_INVALID",
    "PACKET_PAYLOAD_TOO_LARGE",
    "PACKET_PPG_INVALID",
    "PACKET_ACCEL_INVALID",
    "PACKET_TEMPERATURE_INVALID",
    "PACKET_SPO2_INVALID",
    "PACKET_DUPLICATE",
    "PACKET_SESSION_INVALID",
]


class SensorPacketInput(BaseModel):
    timestamp: AwareDatetime = Field(
        description="ISO 8601 capture timestamp with timezone, normally UTC."
    )
    ppg_raw: list[StrictInt] = Field(
        min_length=1,
        description=(
            "Non-empty raw PPG integer samples at 100 Hz. The first sample is "
            "captured at timestamp and subsequent samples are 0.01 seconds "
            "apart. A one-second packet therefore contains 100 samples. Each "
            "60-second window expects 6000 unique in-window samples and "
            "requires at least 5400; the short request example is illustrative "
            "only."
        ),
    )
    accel_x: FiniteFloat = Field(description="X acceleration already converted to g.")
    accel_y: FiniteFloat = Field(description="Y acceleration already converted to g.")
    accel_z: FiniteFloat = Field(description="Z acceleration already converted to g.")
    temperature: FiniteFloat = Field(description="Skin temperature in Celsius.")
    spo2: FiniteFloat | None = Field(
        default=None,
        description="SpO2 percentage from 1 to 100; 0 or null means unavailable.",
    )

    @field_validator("spo2")
    @classmethod
    def validate_spo2(cls, value: float | None) -> float | None:
        if value is not None and value != 0 and not 1 <= value <= 100:
            raise ValueError("SpO2 must be 0, null, or between 1 and 100.")
        return value


SENSOR_PACKET_OPENAPI_SCHEMA = {
    "type": "object",
    "required": [
        "timestamp",
        "ppg_raw",
        "accel_x",
        "accel_y",
        "accel_z",
        "temperature",
    ],
    "properties": {
        "timestamp": {"type": "string", "format": "date-time"},
        "ppg_raw": {
            "type": "array",
            "items": {"type": "integer"},
            "minItems": 1,
            "description": (
                "Raw PPG integer samples at 100 Hz. The first sample is captured "
                "at timestamp and subsequent samples are 0.01 seconds apart. "
                "A one-second packet therefore contains 100 samples. Each "
                "60-second window expects 6000 unique in-window samples and "
                "requires at least 5400; the short request example is "
                "illustrative only."
            ),
        },
        "accel_x": {"type": "number"},
        "accel_y": {"type": "number"},
        "accel_z": {"type": "number"},
        "temperature": {"type": "number"},
        "spo2": {"type": ["number", "null"]},
        "local_heart_rate": {
            "type": "number",
            "description": "Optional UI-only value; never used for classification.",
        },
    },
}


class SensorBatchRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "batch_id": "550e8400-e29b-41d4-a716-446655440000",
                    "packets": [
                        {
                            "timestamp": "2026-11-13T08:15:00.123Z",
                            "ppg_raw": [10, 20, 30],
                            "accel_x": 0.12,
                            "accel_y": -0.04,
                            "accel_z": 0.98,
                            "temperature": 36.5,
                            "spo2": 98.0,
                            "local_heart_rate": 74.0,
                        }
                    ],
                }
            ]
        }
    )

    batch_id: UUID = Field(
        description=(
            "Client-generated UUID; reuse it unchanged when retrying this batch."
        )
    )
    # Loose packet typing lets one invalid item leave its siblings processable.
    packets: Annotated[
        list[object],
        Field(
            description=(
                "1–50 packet objects. Each item is validated independently; "
                "invalid items appear in rejected[]."
            ),
            json_schema_extra={"items": SENSOR_PACKET_OPENAPI_SCHEMA},
        ),
    ]


class SensorPacketRejection(SchemaBase):
    index: int = Field(
        ge=0, description="Zero-based position in the submitted packets."
    )
    code: PacketRejectionCode = Field(description="Stable per-packet rejection code.")
    message: str = Field(description="Safe explanation for this rejected packet.")


class SensorBatchResponse(SchemaBase):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "batch_id": "550e8400-e29b-41d4-a716-446655440000",
                    "accepted": 1,
                    "duplicates": 0,
                    "rejected": [
                        {
                            "index": 1,
                            "code": "PACKET_TIMESTAMP_FUTURE",
                            "message": (
                                "Timestamp exceeds the allowed future clock skew."
                            ),
                        }
                    ],
                }
            ]
        }
    )

    batch_id: UUID = Field(description="ID of the submitted idempotent batch.")
    accepted: int = Field(
        ge=0, description="Number of new sensor packets stored."
    )
    duplicates: int = Field(
        ge=0, description="Packets already stored from this or another batch."
    )
    rejected: list[SensorPacketRejection] = Field(
        description="Per-packet validation rejections; index is zero-based."
    )


class BootstrapSensorBatchResponse(SensorBatchResponse):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "session_id": 321,
                    "batch_id": "550e8400-e29b-41d4-a716-446655440000",
                    "accepted": 1,
                    "duplicates": 0,
                    "rejected": [],
                },
                {
                    "session_id": None,
                    "batch_id": "550e8400-e29b-41d4-a716-446655440000",
                    "accepted": 0,
                    "duplicates": 0,
                    "rejected": [
                        {
                            "index": 0,
                            "code": "PACKET_PAYLOAD_INVALID",
                            "message": (
                                "Packet fields do not match the sensor data contract."
                            ),
                        }
                    ],
                },
            ]
        }
    )

    session_id: int | None = Field(
        description=(
            "Created or active session; null when every packet was rejected."
        )
    )


class ValidatedSensorPacket(SchemaBase):
    timestamp: datetime
    ppg_raw: list[int]
    accel_x: float
    accel_y: float
    accel_z: float
    temperature: float
    spo2: float | None = None
