"""Packaged ML model artifacts and metadata."""

from pathlib import Path

ARTIFACTS_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL_PATH = ARTIFACTS_DIR / "healthnest_model_v1.joblib"
DEFAULT_METADATA_PATH = ARTIFACTS_DIR / "model_v1_meta.json"

__all__ = [
    "ARTIFACTS_DIR",
    "DEFAULT_METADATA_PATH",
    "DEFAULT_MODEL_PATH",
]
