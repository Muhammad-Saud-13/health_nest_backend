from datetime import UTC, datetime, timedelta

import pytest

from app.ml.features import (
    CalibrationPendingError,
    FeatureExtractionConfig,
    InsufficientSamplesError,
    SignalQualityError,
    calculate_temperature_baseline,
    detect_ppg_peaks,
    extract_features,
    heart_rate_features_from_rr_intervals,
)
from app.ml.synthetic import generate_synthetic_ppg

CONFIG = FeatureExtractionConfig()
SHIFT_STARTED_AT = datetime(2026, 11, 26, 4, tzinfo=UTC)


def test_synthetic_ppg_produces_peaks_and_valid_rr_intervals() -> None:
    signal = generate_synthetic_ppg(
        duration_seconds=60,
        sample_rate_hz=100,
        heart_rate_bpm=72,
        noise_std=0,
    )

    peaks, rr_intervals = detect_ppg_peaks(
        signal.samples, signal.sample_rate_hz
    )

    assert len(peaks) >= 70
    assert len(rr_intervals) >= 60
    assert all(0.3 <= interval <= 2.0 for interval in rr_intervals)


def test_known_rr_intervals_produce_expected_heart_rate_and_rmssd() -> None:
    hr_mean, rmssd = heart_rate_features_from_rr_intervals(
        [0.8, 0.82, 0.78, 0.8]
    )

    assert hr_mean == pytest.approx(75.0)
    assert rmssd == pytest.approx(0.0282842712)


def test_rmssd_does_not_bridge_over_rejected_rr_intervals() -> None:
    _, rmssd = heart_rate_features_from_rr_intervals(
        [0.8, 0.82, 2.5, 0.7, 0.72]
    )

    assert rmssd == pytest.approx(0.02)


def test_feature_vector_uses_documented_order_and_window_statistics() -> None:
    signal = generate_synthetic_ppg(
        duration_seconds=60,
        sample_rate_hz=100,
        heart_rate_bpm=72,
        noise_std=0,
    )
    features = extract_features(
        signal.samples,
        signal.sample_rate_hz,
        accelerometer_samples=[(1.0, -2.0, 0.5), (-1.0, 1.0, 1.0)],
        temperature_samples=[36.0, 36.4],
        baseline_temperature=36.1,
    )

    assert features.hr_mean == pytest.approx(72.0, abs=1.0)
    assert features.rmssd < 0.02
    assert features.sma == pytest.approx(3.25)
    assert features.temp_mean == pytest.approx(36.2)
    assert features.temp_delta == pytest.approx(0.1)
    assert features.values == (
        features.hr_mean,
        features.rmssd,
        features.sma,
        features.temp_mean,
        features.temp_delta,
    )


def test_feature_extraction_rejects_insufficient_ppg_samples() -> None:
    with pytest.raises(InsufficientSamplesError):
        extract_features(
            [1.0] * 5_399,
            100,
            accelerometer_samples=[(0.0, 0.0, 1.0)],
            temperature_samples=[36.5],
            baseline_temperature=36.0,
        )


def test_feature_extraction_rejects_flat_signal_without_fabricated_features() -> None:
    with pytest.raises(SignalQualityError):
        extract_features(
            [1.0] * 6_000,
            100,
            accelerometer_samples=[(0.0, 0.0, 1.0)],
            temperature_samples=[36.5],
            baseline_temperature=36.0,
        )


def test_feature_extraction_waits_for_temperature_baseline() -> None:
    with pytest.raises(CalibrationPendingError):
        extract_features(
            [1.0] * 6_000,
            100,
            accelerometer_samples=[(0.0, 0.0, 1.0)],
            temperature_samples=[36.5],
            baseline_temperature=None,
        )


def test_temperature_baseline_uses_only_first_five_shift_minutes() -> None:
    baseline = calculate_temperature_baseline(
        [
            (SHIFT_STARTED_AT, 36.0),
            (SHIFT_STARTED_AT + timedelta(minutes=4), 36.4),
            (SHIFT_STARTED_AT + timedelta(minutes=5), 40.0),
        ],
        SHIFT_STARTED_AT,
    )

    assert baseline == pytest.approx(36.2)


def test_temperature_baseline_can_use_a_later_fixed_calibration_window() -> None:
    baseline = calculate_temperature_baseline(
        [
            (SHIFT_STARTED_AT + timedelta(minutes=4), 35.0),
            (SHIFT_STARTED_AT + timedelta(minutes=5), 36.0),
            (SHIFT_STARTED_AT + timedelta(minutes=9), 37.0),
            (SHIFT_STARTED_AT + timedelta(minutes=10), 40.0),
        ],
        SHIFT_STARTED_AT,
        calibration_offset_seconds=300,
    )

    assert baseline == pytest.approx(36.5)


def test_temperature_baseline_requires_an_observation_in_calibration_window() -> None:
    with pytest.raises(InsufficientSamplesError):
        calculate_temperature_baseline(
            [(SHIFT_STARTED_AT + timedelta(minutes=5), 36.5)],
            SHIFT_STARTED_AT,
        )


def test_configurable_minimum_sample_fraction_is_applied() -> None:
    config = FeatureExtractionConfig(minimum_sample_fraction=0.95)
    with pytest.raises(InsufficientSamplesError):
        detect_ppg_peaks([1.0] * 5_600, 100, config)
