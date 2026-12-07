import json
from pathlib import Path

import joblib
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

from app.core.config import Settings
from app.main import create_app
from app.ml.artifacts import DEFAULT_METADATA_PATH, DEFAULT_MODEL_PATH
from app.ml.classifier import (
    ArtifactClassifier,
    ClassifierLoadError,
    StubClassifier,
    create_classifier,
)
from app.ml.features import FeatureVector


def _sample_training_data() -> tuple[np.ndarray, np.ndarray]:
    calm = np.array(
        [
            [68.0, 0.08, 1.05, 34.0, 0.0],
            [72.0, 0.07, 1.10, 34.1, 0.1],
            [70.0, 0.09, 1.00, 33.9, -0.1],
            [74.0, 0.06, 1.15, 34.2, 0.0],
        ],
        dtype=np.float64,
    )
    stressed = np.array(
        [
            [102.0, 0.015, 2.4, 35.2, 1.1],
            [108.0, 0.012, 2.7, 35.4, 1.3],
            [98.0, 0.018, 2.2, 35.1, 1.0],
            [112.0, 0.010, 2.9, 35.5, 1.4],
        ],
        dtype=np.float64,
    )
    return np.vstack([calm, stressed]), np.array([0, 0, 0, 0, 1, 1, 1, 1])


def _write_rf_artifact(
    tmp_path: Path,
    *,
    feature_order: list[str] | None = None,
    class_map: dict[str, str] | None = None,
    model_version: str = "rf-test-v1",
) -> tuple[Path, Path]:
    x_train, y_train = _sample_training_data()
    model = RandomForestClassifier(
        n_estimators=20, random_state=42, class_weight="balanced"
    )
    model.fit(x_train, y_train)

    model_path = tmp_path / "healthnest_model.joblib"
    meta_path = tmp_path / "model_meta.json"
    joblib.dump(model, model_path)
    meta_path.write_text(
        json.dumps(
            {
                "model_version": model_version,
                "feature_order": feature_order
                or ["HR_mean", "RMSSD", "SMA", "TEMP_mean", "TEMP_delta"],
                "class_map": class_map or {"0": "CALM", "1": "STRESSED"},
                "sklearn_version": "1.9.1",
            }
        ),
        encoding="utf-8",
    )
    return model_path, meta_path


def test_stub_classifier_produces_calm_and_stressed_states() -> None:
    classifier = StubClassifier(
        model_version="stub-v1", rmssd_threshold=0.03, sma_threshold=2.0
    )

    calm_label, calm_prob = classifier.predict(
        FeatureVector(72.0, 0.06, 1.1, 34.0, 0.0)
    )
    low_rmssd = classifier.predict(FeatureVector(88.0, 0.02, 1.1, 34.0, 0.0))
    high_sma = classifier.predict(FeatureVector(88.0, 0.06, 2.5, 34.0, 0.0))

    assert (calm_label, calm_prob) == ("CALM", pytest.approx(0.10))
    assert (low_rmssd.label, low_rmssd.stress_prob) == (
        "STRESSED",
        pytest.approx(0.90),
    )
    assert (high_sma.label, high_sma.stress_prob) == (
        "STRESSED",
        pytest.approx(0.90),
    )


def test_stub_classifier_respects_configured_thresholds() -> None:
    classifier = StubClassifier(rmssd_threshold=0.08, sma_threshold=1.2)

    label, prob = classifier.predict((72.0, 0.07, 1.0, 34.0, 0.0))

    assert label == "STRESSED"
    assert prob == pytest.approx(0.90)


def test_stub_classifier_rejects_invalid_feature_inputs() -> None:
    classifier = StubClassifier()

    with pytest.raises(ValueError):
        classifier.predict((72.0, 0.05, 1.0, 34.0))
    with pytest.raises(ValueError):
        classifier.predict((72.0, float("nan"), 1.0, 34.0, 0.0))


def test_artifact_classifier_random_forest_roundtrip(tmp_path: Path) -> None:
    model_path, meta_path = _write_rf_artifact(tmp_path)
    classifier = ArtifactClassifier.from_paths(model_path, meta_path)

    calm = classifier.predict(FeatureVector(70.0, 0.08, 1.05, 34.0, 0.0))
    stressed = classifier.predict(FeatureVector(105.0, 0.012, 2.6, 35.3, 1.2))

    assert classifier.model_version == "rf-test-v1"
    assert calm.label == "CALM"
    assert 0.0 <= calm.stress_prob < 0.5
    assert stressed.label == "STRESSED"
    assert 0.5 < stressed.stress_prob <= 1.0


def test_artifact_classifier_supports_calibrated_svm_pipeline(
    tmp_path: Path,
) -> None:
    x_train, y_train = _sample_training_data()
    pipeline = Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "classifier",
                CalibratedClassifierCV(
                    SVC(class_weight="balanced"),
                    ensemble=False,
                    cv=3,
                ),
            ),
        ]
    )
    pipeline.fit(x_train, y_train)
    model_path = tmp_path / "svm.joblib"
    meta_path = tmp_path / "svm_meta.json"
    joblib.dump(pipeline, model_path)
    meta_path.write_text(
        json.dumps(
            {
                "model_version": "svm-v2",
                "feature_columns": [
                    "HR_mean_bpm",
                    "RMSSD_seconds",
                    "SMA_g",
                    "TEMP_mean",
                    "TEMP_delta",
                ],
                "label_mapping": {"0": "CALM", "1": "STRESSED"},
            }
        ),
        encoding="utf-8",
    )

    classifier = ArtifactClassifier.from_paths(model_path, meta_path)
    result = classifier.predict(FeatureVector(105.0, 0.012, 2.6, 35.3, 1.2))

    assert classifier.model_version == "svm-v2"
    assert result.label in {"CALM", "STRESSED"}
    assert 0.0 <= result.stress_prob <= 1.0


def test_artifact_classifier_rejects_mismatched_feature_order(tmp_path: Path) -> None:
    model_path, meta_path = _write_rf_artifact(
        tmp_path,
        feature_order=["HR_mean", "SMA", "RMSSD", "TEMP_mean", "TEMP_delta"],
    )

    with pytest.raises(ClassifierLoadError, match="feature order"):
        ArtifactClassifier.from_paths(model_path, meta_path)


def test_artifact_classifier_rejects_invalid_class_map(tmp_path: Path) -> None:
    model_path, meta_path = _write_rf_artifact(
        tmp_path,
        class_map={"0": "Non-stress", "1": "Stress"},
    )

    with pytest.raises(ClassifierLoadError, match="CALM"):
        ArtifactClassifier.from_paths(model_path, meta_path)


def test_artifact_classifier_rejects_model_without_predict_proba(
    tmp_path: Path,
) -> None:
    x_train, y_train = _sample_training_data()
    uncalibrated_svm = SVC(class_weight="balanced")
    uncalibrated_svm.fit(x_train, y_train)
    model_path = tmp_path / "no_proba.joblib"
    meta_path = tmp_path / "meta.json"
    joblib.dump(uncalibrated_svm, model_path)
    meta_path.write_text(
        json.dumps(
            {
                "model_version": "svm-no-proba",
                "feature_order": ["HR_mean", "RMSSD", "SMA", "TEMP_mean", "TEMP_delta"],
                "class_map": {"0": "CALM", "1": "STRESSED"},
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ClassifierLoadError, match="predict_proba"):
        ArtifactClassifier.from_paths(model_path, meta_path)


def test_packaged_artifact_loads_and_predicts_both_states() -> None:
    assert DEFAULT_MODEL_PATH.is_file()
    assert DEFAULT_METADATA_PATH.is_file()

    metadata = json.loads(DEFAULT_METADATA_PATH.read_text(encoding="utf-8"))
    assert metadata["model_version"] == "v1"
    assert metadata["macro_f1"] >= 0.75
    assert len(metadata["confusion_matrix"]) == 2
    assert metadata["loso_results"]["mean_subject_accuracy"] >= 0.75

    classifier = ArtifactClassifier.from_paths(
        DEFAULT_MODEL_PATH, DEFAULT_METADATA_PATH
    )
    calm = classifier.predict(FeatureVector(68.0, 0.16, 1.45, 33.5, 0.0))
    stressed = classifier.predict(FeatureVector(102.0, 0.04, 1.55, 32.0, -0.8))

    assert classifier.model_version == "v1"
    assert calm.label == "CALM"
    assert 0.0 <= calm.stress_prob < 0.5
    assert stressed.label == "STRESSED"
    assert 0.5 < stressed.stress_prob <= 1.0


def test_create_classifier_selects_configured_mode(tmp_path: Path) -> None:
    model_path, meta_path = _write_rf_artifact(tmp_path)
    stub_settings = Settings(
        database_url="postgresql://test:test@localhost/test",
        ml_classifier_mode="stub",
    )
    artifact_settings = Settings(
        database_url="postgresql://test:test@localhost/test",
        ml_classifier_mode="artifact",
        ml_model_path=str(model_path),
        ml_model_meta_path=str(meta_path),
    )

    assert isinstance(create_classifier(stub_settings), StubClassifier)
    assert isinstance(create_classifier(artifact_settings), ArtifactClassifier)


def test_app_loads_classifier_once_at_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    load_calls = 0
    stub = StubClassifier(model_version="startup-stub")

    def fake_create_classifier(settings: Settings) -> StubClassifier:
        nonlocal load_calls
        load_calls += 1
        return stub

    monkeypatch.setattr("app.main.create_classifier", fake_create_classifier)
    application = create_app()

    with TestClient(application) as client:
        assert load_calls == 1
        assert application.state.classifier is stub
        first = client.get("/api/v1/health")
        second = client.get("/api/v1/health")
        assert first.status_code == 200
        assert second.status_code == 200
        assert load_calls == 1
        assert application.state.classifier is stub


def test_app_default_startup_loads_packaged_artifact() -> None:
    application = create_app()

    with TestClient(application) as client:
        assert isinstance(application.state.classifier, ArtifactClassifier)
        assert application.state.classifier.model_version == "v1"
        response = client.get("/api/v1/health")
        assert response.status_code == 200
