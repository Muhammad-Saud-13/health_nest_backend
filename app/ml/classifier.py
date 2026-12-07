"""Shared stress classification interface for stub and trained artifacts."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, NamedTuple, Protocol

import joblib
import numpy as np
import sklearn

from app.core.config import Settings
from app.ml.features import FeatureVector

logger = logging.getLogger(__name__)

StressLabel = Literal["CALM", "STRESSED"]
VALID_STRESS_LABELS: frozenset[str] = frozenset({"CALM", "STRESSED"})
EXPECTED_FEATURE_NAMES: tuple[str, ...] = (
    "hr_mean",
    "rmssd",
    "sma",
    "temp_mean",
    "temp_delta",
)
_FEATURE_ALIASES: dict[str, str] = {
    "hr_mean": "hr_mean",
    "hr_mean_bpm": "hr_mean",
    "rmssd": "rmssd",
    "rmssd_seconds": "rmssd",
    "sma": "sma",
    "sma_g": "sma",
    "temp_mean": "temp_mean",
    "temp_delta": "temp_delta",
}

try:
    import pandas as pd
except ImportError:  # pragma: no cover - optional runtime formatting helper
    pd = None


class ClassifierLoadError(RuntimeError):
    """Raised when a model artifact or its metadata fails startup validation."""


class PredictionResult(NamedTuple):
    """Ordered prediction pair matching ``predict(features) -> (label, prob)``."""

    label: StressLabel
    stress_prob: float


class Classifier(Protocol):
    """Shared classifier contract consumed by ingestion and classification services."""

    model_version: str

    def predict(
        self, features: FeatureVector | Sequence[float]
    ) -> PredictionResult: ...


def _coerce_feature_values(
    features: FeatureVector | Sequence[float],
) -> tuple[float, float, float, float, float]:
    raw_values = features.values if isinstance(features, FeatureVector) else features
    if len(raw_values) != len(EXPECTED_FEATURE_NAMES):
        raise ValueError(
            f"Classifier expects {len(EXPECTED_FEATURE_NAMES)} features, "
            f"got {len(raw_values)}."
        )
    coerced: list[float] = []
    for value in raw_values:
        numeric = float(value)
        if not math.isfinite(numeric):
            raise ValueError("Classifier features must be finite numbers.")
        coerced.append(numeric)
    return (coerced[0], coerced[1], coerced[2], coerced[3], coerced[4])


def _normalize_feature_list(raw_features: object) -> tuple[str, ...]:
    if not isinstance(raw_features, list) or not all(
        isinstance(item, str) for item in raw_features
    ):
        raise ClassifierLoadError(
            "Model metadata feature order must be a list of feature names."
        )
    normalized: list[str] = []
    for name in raw_features:
        canonical = _FEATURE_ALIASES.get(name.strip().lower())
        if canonical is None:
            raise ClassifierLoadError(
                f"Model metadata contains unsupported feature name: {name!r}."
            )
        normalized.append(canonical)
    return tuple(normalized)


def _validate_class_map(raw_class_map: object) -> dict[str, StressLabel]:
    if not isinstance(raw_class_map, dict) or not raw_class_map:
        raise ClassifierLoadError(
            "Model metadata class_map must be a non-empty mapping."
        )
    normalized: dict[str, StressLabel] = {}
    for raw_key, raw_label in raw_class_map.items():
        if not isinstance(raw_label, str) or raw_label not in VALID_STRESS_LABELS:
            raise ClassifierLoadError(
                "Model metadata class labels must be 'CALM' and 'STRESSED'; "
                f"got {raw_label!r}."
            )
        normalized[str(raw_key)] = raw_label  # type: ignore[assignment]
    if set(normalized.values()) != VALID_STRESS_LABELS:
        raise ClassifierLoadError(
            "Model metadata class_map must include both 'CALM' and 'STRESSED'."
        )
    return normalized


class StubClassifier:
    """Deterministic FYP-1 classifier stub before or alongside a trained model."""

    def __init__(
        self,
        *,
        model_version: str = "stub-v1",
        rmssd_threshold: float = 0.03,
        sma_threshold: float = 2.0,
    ) -> None:
        if not model_version.strip():
            raise ValueError("Stub model_version must not be empty.")
        if not math.isfinite(rmssd_threshold) or rmssd_threshold <= 0:
            raise ValueError("rmssd_threshold must be positive and finite.")
        if not math.isfinite(sma_threshold) or sma_threshold <= 0:
            raise ValueError("sma_threshold must be positive and finite.")
        self.model_version = model_version
        self.rmssd_threshold = rmssd_threshold
        self.sma_threshold = sma_threshold

    def predict(
        self, features: FeatureVector | Sequence[float]
    ) -> PredictionResult:
        _, rmssd, sma, _, _ = _coerce_feature_values(features)
        if rmssd < self.rmssd_threshold or sma > self.sma_threshold:
            return PredictionResult(label="STRESSED", stress_prob=0.90)
        return PredictionResult(label="CALM", stress_prob=0.10)


class ArtifactClassifier:
    """Scikit-learn joblib classifier validated against its JSON metadata."""

    def __init__(
        self,
        *,
        model: Any,
        model_version: str,
        feature_names: tuple[str, ...],
        class_map: dict[str, StressLabel],
    ) -> None:
        if not callable(getattr(model, "predict_proba", None)):
            raise ClassifierLoadError(
                "Loaded model artifact does not support predict_proba(); "
                "retrain with probability estimation enabled."
            )
        n_features = getattr(model, "n_features_in_", len(EXPECTED_FEATURE_NAMES))
        if n_features != len(EXPECTED_FEATURE_NAMES):
            raise ClassifierLoadError(
                f"Loaded model expects {n_features} features, "
                f"expected {len(EXPECTED_FEATURE_NAMES)}."
            )

        classes = getattr(model, "classes_", None)
        if classes is None or len(classes) != 2:
            raise ClassifierLoadError(
                "Loaded model must expose exactly two classes."
            )

        index_to_label: list[StressLabel] = []
        for raw_class in classes:
            if isinstance(raw_class, str) and raw_class in VALID_STRESS_LABELS:
                label: StressLabel = raw_class  # type: ignore[assignment]
            else:
                mapped = class_map.get(str(raw_class))
                if mapped is None:
                    raise ClassifierLoadError(
                        f"Model class {raw_class!r} is missing from metadata class_map."
                    )
                label = mapped
            index_to_label.append(label)

        if set(index_to_label) != VALID_STRESS_LABELS:
            raise ClassifierLoadError(
                "Loaded model classes must cover both 'CALM' and 'STRESSED'."
            )

        self._model = model
        self.model_version = model_version
        self.feature_names = feature_names
        self._index_to_label = tuple(index_to_label)
        self._stressed_index = index_to_label.index("STRESSED")
        self._model_feature_names: tuple[str, ...] | None = (
            tuple(str(col) for col in model.feature_names_in_)
            if hasattr(model, "feature_names_in_")
            else None
        )

    @classmethod
    def from_paths(
        cls,
        model_path: str | Path,
        meta_path: str | Path,
    ) -> ArtifactClassifier:
        resolved_model_path = Path(model_path)
        resolved_meta_path = Path(meta_path)
        if not resolved_model_path.is_file():
            raise ClassifierLoadError(
                f"ML model artifact not found at {resolved_model_path}."
            )
        if not resolved_meta_path.is_file():
            raise ClassifierLoadError(
                f"ML model metadata not found at {resolved_meta_path}."
            )

        try:
            metadata = json.loads(resolved_meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ClassifierLoadError(
                f"Could not read ML metadata from {resolved_meta_path}."
            ) from exc
        if not isinstance(metadata, dict):
            raise ClassifierLoadError("ML metadata file must contain a JSON object.")

        model_version = metadata.get("model_version")
        if not isinstance(model_version, str) or not model_version.strip():
            raise ClassifierLoadError(
                "ML metadata must define a non-empty 'model_version'."
            )

        raw_features = metadata.get("feature_order")
        if raw_features is None:
            raw_features = metadata.get("feature_columns")
        normalized_features = _normalize_feature_list(raw_features)
        if normalized_features != EXPECTED_FEATURE_NAMES:
            raise ClassifierLoadError(
                "Model metadata feature order does not match live extractor "
                f"{EXPECTED_FEATURE_NAMES}; got {normalized_features}."
            )

        raw_class_map = metadata.get("class_map")
        if raw_class_map is None:
            raw_class_map = metadata.get("label_mapping")
        class_map = _validate_class_map(raw_class_map)

        meta_sklearn = metadata.get("sklearn_version")
        if (
            isinstance(meta_sklearn, str)
            and meta_sklearn
            and meta_sklearn != sklearn.__version__
        ):
            logger.warning(
                "ML artifact sklearn_version=%s differs from runtime=%s",
                meta_sklearn,
                sklearn.__version__,
            )

        try:
            loaded_model = joblib.load(resolved_model_path)
        except Exception as exc:
            raise ClassifierLoadError(
                f"Failed to load joblib model artifact from {resolved_model_path}."
            ) from exc

        return cls(
            model=loaded_model,
            model_version=model_version.strip(),
            feature_names=tuple(raw_features),
            class_map=class_map,
        )

    def predict(
        self, features: FeatureVector | Sequence[float]
    ) -> PredictionResult:
        coerced = _coerce_feature_values(features)
        if self._model_feature_names is not None and pd is not None:
            model_input: Any = pd.DataFrame(
                [coerced], columns=list(self._model_feature_names)
            )
        else:
            model_input = np.asarray([coerced], dtype=np.float64)

        probabilities = np.asarray(
            self._model.predict_proba(model_input)[0], dtype=np.float64
        )
        if probabilities.shape != (2,) or not np.isfinite(probabilities).all():
            raise ValueError("Model predict_proba returned invalid probabilities.")

        stress_prob = float(
            min(1.0, max(0.0, float(probabilities[self._stressed_index])))
        )
        predicted_index = int(np.argmax(probabilities))
        label = self._index_to_label[predicted_index]
        return PredictionResult(label=label, stress_prob=stress_prob)


def create_classifier(settings: Settings) -> Classifier:
    """Create the configured classifier (deterministic stub or validated artifact)."""
    if settings.ml_classifier_mode == "stub":
        classifier = StubClassifier(
            model_version=settings.ml_stub_model_version,
            rmssd_threshold=settings.ml_stub_rmssd_threshold,
            sma_threshold=settings.ml_stub_sma_threshold,
        )
        logger.info(
            "Loaded ML stub classifier model_version=%s",
            classifier.model_version,
        )
        return classifier

    classifier_artifact = ArtifactClassifier.from_paths(
        settings.ml_model_path,
        settings.ml_model_meta_path,
    )
    logger.info(
        "Loaded ML artifact classifier model_version=%s path=%s",
        classifier_artifact.model_version,
        settings.ml_model_path,
    )
    return classifier_artifact


@lru_cache(maxsize=8)
def _cached_classifier(
    mode: Literal["stub", "artifact"],
    model_path: str,
    model_meta_path: str,
    stub_model_version: str,
    stub_rmssd_threshold: float,
    stub_sma_threshold: float,
) -> Classifier:
    if mode == "stub":
        return StubClassifier(
            model_version=stub_model_version,
            rmssd_threshold=stub_rmssd_threshold,
            sma_threshold=stub_sma_threshold,
        )
    return ArtifactClassifier.from_paths(model_path, model_meta_path)


def get_cached_classifier(settings: Settings) -> Classifier:
    """Return a reusable classifier instance when FastAPI lifespan was not run."""
    return _cached_classifier(
        settings.ml_classifier_mode,
        settings.ml_model_path,
        settings.ml_model_meta_path,
        settings.ml_stub_model_version,
        settings.ml_stub_rmssd_threshold,
        settings.ml_stub_sma_threshold,
    )
