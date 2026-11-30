"""Pure signal conditioning and feature extraction for one sensor window."""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
from scipy.signal import butter, detrend, find_peaks, sosfiltfilt


class FeatureExtractionError(ValueError):
    """Base error for sensor windows that cannot produce valid features."""


class InsufficientSamplesError(FeatureExtractionError):
    """Raised when a required signal does not meet its sample-count threshold."""


class SignalQualityError(FeatureExtractionError):
    """Raised when the PPG signal cannot produce enough valid beat intervals."""


class CalibrationPendingError(FeatureExtractionError):
    """Raised when a temperature baseline is not available yet."""


@dataclass(frozen=True)
class FeatureExtractionConfig:
    window_seconds: int = 60
    minimum_sample_fraction: float = 0.9
    low_cutoff_hz: float = 0.5
    high_cutoff_hz: float = 4.0
    filter_order: int = 2
    peak_prominence_standard_deviations: float = 0.5
    minimum_peak_interval_seconds: float = 0.4
    minimum_rr_interval_seconds: float = 0.3
    maximum_rr_interval_seconds: float = 2.0
    minimum_valid_rr_intervals: int = 3


@dataclass(frozen=True)
class FeatureVector:
    hr_mean: float
    rmssd: float
    sma: float
    temp_mean: float
    temp_delta: float

    @property
    def values(self) -> tuple[float, float, float, float, float]:
        """Return features in the exact order expected by the classifier."""
        return (
            self.hr_mean,
            self.rmssd,
            self.sma,
            self.temp_mean,
            self.temp_delta,
        )


def _finite_vector(
    values: Sequence[float],
    name: str,
) -> np.ndarray:
    try:
        array = np.asarray(values, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise FeatureExtractionError(f"{name} must contain finite numbers.") from exc
    if array.ndim != 1 or array.size == 0 or not np.isfinite(array).all():
        raise FeatureExtractionError(
            f"{name} must contain finite one-dimensional data."
        )
    return array


def _validate_config(config: FeatureExtractionConfig) -> None:
    numeric_values = (
        config.minimum_sample_fraction,
        config.low_cutoff_hz,
        config.high_cutoff_hz,
        config.peak_prominence_standard_deviations,
        config.minimum_peak_interval_seconds,
        config.minimum_rr_interval_seconds,
        config.maximum_rr_interval_seconds,
    )
    if not all(math.isfinite(value) for value in numeric_values):
        raise ValueError("Feature-extraction settings must be finite.")
    if config.window_seconds <= 0:
        raise ValueError("window_seconds must be positive.")
    if not 0 < config.minimum_sample_fraction <= 1:
        raise ValueError("minimum_sample_fraction must be between 0 and 1.")
    if config.filter_order <= 0 or config.minimum_valid_rr_intervals < 2:
        raise ValueError("Filter order and minimum RR count must be positive.")
    if (
        config.low_cutoff_hz <= 0
        or config.high_cutoff_hz <= config.low_cutoff_hz
    ):
        raise ValueError("Bandpass cutoff frequencies are invalid.")
    if (
        config.minimum_peak_interval_seconds <= 0
        or config.minimum_rr_interval_seconds <= 0
        or config.maximum_rr_interval_seconds
        <= config.minimum_rr_interval_seconds
    ):
        raise ValueError("Peak and RR interval limits are invalid.")
    if config.peak_prominence_standard_deviations <= 0:
        raise ValueError("Peak prominence must be positive.")


def detect_ppg_peaks(
    ppg_samples: Sequence[float],
    sample_rate_hz: int,
    config: FeatureExtractionConfig = FeatureExtractionConfig(),
) -> tuple[tuple[int, ...], tuple[float, ...]]:
    """Condition PPG, find heartbeat peaks, and return valid RR intervals."""
    _validate_config(config)
    if sample_rate_hz <= 2 * config.high_cutoff_hz:
        raise ValueError("Sample rate must exceed twice the bandpass upper cutoff.")

    ppg = _finite_vector(ppg_samples, "PPG samples")
    expected_samples = config.window_seconds * sample_rate_hz
    minimum_samples = math.ceil(
        expected_samples * config.minimum_sample_fraction
    )
    if ppg.size < minimum_samples:
        raise InsufficientSamplesError(
            f"PPG needs at least {minimum_samples} samples for this window."
        )

    # Restrict processing to one window if a caller provides extra samples.
    conditioned_input = detrend(ppg[:expected_samples], type="linear")
    filter_sections = butter(
        config.filter_order,
        (config.low_cutoff_hz, config.high_cutoff_hz),
        btype="bandpass",
        fs=sample_rate_hz,
        output="sos",
    )
    try:
        conditioned = sosfiltfilt(filter_sections, conditioned_input)
    except ValueError as exc:
        raise SignalQualityError(
            "PPG window is too short for signal conditioning."
        ) from exc

    signal_scale = float(np.std(conditioned))
    if signal_scale <= np.finfo(np.float64).eps:
        raise SignalQualityError("PPG signal has no usable pulse variation.")

    # Normalize for peak detection because raw sensor amplitude is device-specific.
    normalized = conditioned / signal_scale
    peaks, _ = find_peaks(
        normalized,
        distance=math.ceil(
            config.minimum_peak_interval_seconds * sample_rate_hz
        ),
        prominence=config.peak_prominence_standard_deviations,
    )
    if peaks.size < config.minimum_valid_rr_intervals + 1:
        raise SignalQualityError("PPG contains too few detectable heartbeat peaks.")

    rr_intervals = np.diff(peaks) / sample_rate_hz
    valid_rr = rr_intervals[
        (rr_intervals >= config.minimum_rr_interval_seconds)
        & (rr_intervals <= config.maximum_rr_interval_seconds)
    ]
    if valid_rr.size < config.minimum_valid_rr_intervals:
        raise SignalQualityError(
            "PPG contains too few valid beat-to-beat intervals."
        )

    return (
        tuple(int(index) for index in peaks),
        tuple(float(interval) for interval in valid_rr),
    )


def heart_rate_features_from_rr_intervals(
    rr_intervals_seconds: Sequence[float],
    config: FeatureExtractionConfig = FeatureExtractionConfig(),
) -> tuple[float, float]:
    """Calculate mean heart rate and RMSSD from valid RR intervals."""
    _validate_config(config)
    rr_intervals = _finite_vector(rr_intervals_seconds, "RR intervals")
    valid_mask = (
        (rr_intervals >= config.minimum_rr_interval_seconds)
        & (rr_intervals <= config.maximum_rr_interval_seconds)
    )
    valid_rr = rr_intervals[valid_mask]
    if valid_rr.size < config.minimum_valid_rr_intervals:
        raise SignalQualityError(
            "Too few valid beat-to-beat intervals to calculate heart-rate features."
        )
    rr_differences = np.diff(rr_intervals)
    adjacent_valid = valid_mask[:-1] & valid_mask[1:]
    valid_differences = rr_differences[adjacent_valid]
    if valid_differences.size == 0:
        raise SignalQualityError(
            "Too few adjacent valid beat intervals to calculate RMSSD."
        )
    hr_mean = 60.0 / float(np.mean(valid_rr))
    rmssd = math.sqrt(float(np.mean(np.square(valid_differences))))
    return hr_mean, rmssd


def calculate_temperature_baseline(
    observations: Sequence[tuple[datetime, float]],
    shift_started_at: datetime,
    *,
    calibration_seconds: int = 300,
    calibration_offset_seconds: int = 0,
) -> float:
    """Average readings in a fixed calibration interval after shift start."""
    if (
        shift_started_at.tzinfo is None
        or shift_started_at.utcoffset() is None
    ):
        raise ValueError("Shift start must include a timezone.")
    if calibration_seconds <= 0:
        raise ValueError("calibration_seconds must be positive.")
    if calibration_offset_seconds < 0:
        raise ValueError("calibration_offset_seconds cannot be negative.")

    baseline_start = shift_started_at + timedelta(
        seconds=calibration_offset_seconds
    )
    baseline_end = baseline_start + timedelta(seconds=calibration_seconds)
    baseline_values: list[float] = []
    for captured_at, temperature in observations:
        if captured_at.tzinfo is None or captured_at.utcoffset() is None:
            raise ValueError("Temperature timestamps must include a timezone.")
        if baseline_start <= captured_at < baseline_end:
            value = float(temperature)
            if not math.isfinite(value):
                raise FeatureExtractionError(
                    "Temperature observations must be finite."
                )
            baseline_values.append(value)
    if not baseline_values:
        raise InsufficientSamplesError(
            "No temperature observations are available in the calibration window."
        )
    return float(np.mean(baseline_values))


def extract_features(
    ppg_samples: Sequence[float],
    sample_rate_hz: int,
    accelerometer_samples: Sequence[Sequence[float]],
    temperature_samples: Sequence[float],
    baseline_temperature: float | None,
    config: FeatureExtractionConfig = FeatureExtractionConfig(),
) -> FeatureVector:
    """Extract heart, activity, and temperature features from a complete window."""
    if baseline_temperature is None:
        raise CalibrationPendingError(
            "Temperature baseline is not ready for this shift."
        )
    if not math.isfinite(float(baseline_temperature)):
        raise FeatureExtractionError("Temperature baseline must be finite.")

    peaks, rr_intervals = detect_ppg_peaks(
        ppg_samples, sample_rate_hz, config
    )
    del peaks
    hr_mean, rmssd = heart_rate_features_from_rr_intervals(
        rr_intervals, config
    )

    try:
        accelerometer = np.asarray(accelerometer_samples, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise FeatureExtractionError(
            "Accelerometer observations must contain finite triples."
        ) from exc
    if (
        accelerometer.ndim != 2
        or accelerometer.shape[0] == 0
        or accelerometer.shape[1] != 3
        or not np.isfinite(accelerometer).all()
    ):
        raise InsufficientSamplesError(
            "At least one finite accelerometer triple is required."
        )

    temperatures = _finite_vector(temperature_samples, "Temperature observations")
    sma = float(np.mean(np.sum(np.abs(accelerometer), axis=1)))
    temp_mean = float(np.mean(temperatures))
    return FeatureVector(
        hr_mean=hr_mean,
        rmssd=rmssd,
        sma=sma,
        temp_mean=temp_mean,
        temp_delta=temp_mean - float(baseline_temperature),
    )
