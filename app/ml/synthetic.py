from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class SyntheticPPG:
    samples: np.ndarray
    sample_rate_hz: int


def generate_synthetic_ppg(
    duration_seconds: float = 10.0,
    sample_rate_hz: int = 100,
    heart_rate_bpm: float = 72.0,
    noise_std: float = 0.02,
    seed: int = 7,
) -> SyntheticPPG:
    """Generate deterministic sinusoidal PPG-like samples for tests and demos."""
    if duration_seconds <= 0:
        raise ValueError("duration_seconds must be positive")
    if sample_rate_hz <= 0:
        raise ValueError("sample_rate_hz must be positive")
    if heart_rate_bpm <= 0:
        raise ValueError("heart_rate_bpm must be positive")
    if noise_std < 0:
        raise ValueError("noise_std must not be negative")

    sample_count = int(round(duration_seconds * sample_rate_hz))
    time = np.arange(sample_count, dtype=np.float64) / sample_rate_hz
    frequency_hz = heart_rate_bpm / 60.0
    waveform = 0.5 + 0.35 * np.sin(2 * np.pi * frequency_hz * time)
    waveform += 0.08 * np.sin(4 * np.pi * frequency_hz * time)
    if noise_std:
        waveform += np.random.default_rng(seed).normal(
            0.0, noise_std, sample_count
        )
    return SyntheticPPG(
        samples=waveform.astype(np.float32),
        sample_rate_hz=sample_rate_hz,
    )
