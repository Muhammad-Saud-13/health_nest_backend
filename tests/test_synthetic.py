import numpy as np
import pytest

from app.ml.synthetic import generate_synthetic_ppg


def test_synthetic_ppg_has_expected_length_and_is_deterministic() -> None:
    first = generate_synthetic_ppg(duration_seconds=2, seed=10)
    second = generate_synthetic_ppg(duration_seconds=2, seed=10)

    assert first.samples.shape == (200,)
    assert first.samples.dtype == np.float32
    assert np.array_equal(first.samples, second.samples)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"duration_seconds": 0},
        {"sample_rate_hz": 0},
        {"heart_rate_bpm": 0},
        {"noise_std": -1},
    ],
)
def test_synthetic_ppg_rejects_invalid_parameters(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        generate_synthetic_ppg(**kwargs)
