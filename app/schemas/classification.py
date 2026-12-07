from datetime import datetime
from typing import Literal

from pydantic import ConfigDict, Field

from app.schemas.common import SchemaBase


class LatestClassificationResponse(SchemaBase):
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "examples": [
                {
                    "window_start": "2026-11-13T08:15:00Z",
                    "window_end": "2026-11-13T08:16:00Z",
                    "label": "STRESSED",
                    "stress_prob": 0.91,
                    "hr_mean": 104.2,
                    "is_calibrating": False,
                    "model_version": "v1",
                }
            ]
        },
    )

    window_start: datetime = Field(
        description="Start time of the classified 60-second sensor window."
    )
    window_end: datetime = Field(
        description="End time of the classified 60-second sensor window."
    )
    label: Literal["CALM", "STRESSED"] = Field(
        description="Backend classification for this window."
    )
    stress_prob: float = Field(
        ge=0,
        le=1,
        description="Model probability of STRESSED, from 0.0 to 1.0.",
    )
    hr_mean: float = Field(
        description="Mean heart rate in beats per minute for this window."
    )
    is_calibrating: bool = Field(
        description="Whether the shift temperature baseline is still pending."
    )
    model_version: str | None = Field(
        description="Classifier artifact or stub version used for this result."
    )
