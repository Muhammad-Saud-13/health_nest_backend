import pickle
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.signal import butter, find_peaks, sosfiltfilt

DATA_ROOT = Path("WESAD")
OUTPUT_PATH = Path("results/wesad_advanced_features.csv")

LABEL_FS = 700
BVP_FS = 64
ACC_FS = 32
TEMP_FS = 4
WINDOW_SECONDS = 60
STEP_SECONDS = 30
TARGET_LABELS = {1: 0, 2: 1}  # calm -> 0, stress -> 1
MIN_LABEL_FRACTION = 0.90

MAX_HR_BPM = 180.0
MIN_RR_SECONDS = 60.0 / MAX_HR_BPM
MAX_RR_SECONDS = 1.5
RR_OUTLIER_FRACTION = 0.30
MIN_VALID_RR_INTERVALS = 20
MIN_RMSSD_PAIRS = 10
BVP_PROMINENCE_STD_FRACTION = 0.5
MIN_PEAK_DISTANCE = max(1, round(BVP_FS * MIN_RR_SECONDS))

BVP_FILTER = butter(4, (0.5, 4.0), btype="bandpass", fs=BVP_FS, output="sos")


def extract_subject_features(data):
    subject_id = str(data["subject"])
    wrist = data["signal"]["wrist"]

    bvp_raw = np.asarray(wrist["BVP"], dtype=np.float64).reshape(-1)
    acc = np.asarray(wrist["ACC"], dtype=np.float64)
    temp = np.asarray(wrist["TEMP"], dtype=np.float64).reshape(-1)
    labels = np.asarray(data["label"]).reshape(-1)

    if acc.ndim != 2 or acc.shape[1] != 3:
        raise ValueError(f"{subject_id}: expected 3-axis ACC, got shape {acc.shape}")
    if not np.issubdtype(labels.dtype, np.integer):
        raise ValueError(f"{subject_id}: expected integer labels, got {labels.dtype}")
    for name, signal in (("BVP", bvp_raw), ("ACC", acc), ("TEMP", temp)):
        if signal.size == 0 or not np.isfinite(signal).all():
            raise ValueError(
                f"{subject_id}: {name} is empty or contains non-finite values"
            )

    duration = min(
        len(labels) / LABEL_FS,
        len(bvp_raw) / BVP_FS,
        len(acc) / ACC_FS,
        len(temp) / TEMP_FS,
    )
    bvp = sosfiltfilt(BVP_FILTER, bvp_raw)

    # Align temperature samples with the nearest 700 Hz labels for the calm baseline.
    temp_times = np.arange(len(temp), dtype=np.float64) / TEMP_FS
    temp_label_indices = np.rint(temp_times * LABEL_FS).astype(np.int64)
    aligned_temp = temp_label_indices < len(labels)
    calm_temp_mask = np.zeros(len(temp), dtype=bool)
    calm_temp_mask[aligned_temp] = labels[temp_label_indices[aligned_temp]] == 1
    if not np.any(calm_temp_mask):
        raise ValueError(
            f"{subject_id}: no calm (label 1) temperature samples for baseline"
        )
    temp_baseline = float(np.mean(temp[calm_temp_mask]))

    rows = []
    start_seconds = 0
    while start_seconds + WINDOW_SECONDS <= duration:
        end_seconds = start_seconds + WINDOW_SECONDS
        label_start = round(start_seconds * LABEL_FS)
        label_end = round(end_seconds * LABEL_FS)
        label_window = labels[label_start:label_end]

        if len(label_window) == 0:
            start_seconds += STEP_SECONDS
            continue

        label_counts = np.bincount(
            label_window.astype(np.int64),
            minlength=max(TARGET_LABELS) + 1,
        )
        target_wesad_label = max(TARGET_LABELS, key=lambda label: label_counts[label])
        if label_counts[target_wesad_label] / len(label_window) < MIN_LABEL_FRACTION:
            start_seconds += STEP_SECONDS
            continue

        bvp_start = round(start_seconds * BVP_FS)
        bvp_end = round(end_seconds * BVP_FS)
        acc_start = round(start_seconds * ACC_FS)
        acc_end = round(end_seconds * ACC_FS)
        temp_start = round(start_seconds * TEMP_FS)
        temp_end = round(end_seconds * TEMP_FS)

        bvp_window = bvp[bvp_start:bvp_end]
        acc_window_g = acc[acc_start:acc_end] / 64.0
        temp_window = temp[temp_start:temp_end]
        if min(len(bvp_window), len(acc_window_g), len(temp_window)) == 0:
            raise ValueError(f"{subject_id}: empty signal segment at {start_seconds}s")

        prominence = max(
            float(np.std(bvp_window)) * BVP_PROMINENCE_STD_FRACTION,
            np.finfo(np.float64).eps,
        )
        peaks, _ = find_peaks(
            bvp_window,
            distance=MIN_PEAK_DISTANCE,
            prominence=prominence,
        )
        rr_intervals = np.diff(peaks) / BVP_FS
        physiological = (rr_intervals >= MIN_RR_SECONDS) & (
            rr_intervals <= MAX_RR_SECONDS
        )

        if np.count_nonzero(physiological) >= MIN_VALID_RR_INTERVALS:
            rr_median = float(np.median(rr_intervals[physiological]))
            valid_rr_mask = physiological & (
                np.abs(rr_intervals - rr_median) <= RR_OUTLIER_FRACTION * rr_median
            )
        else:
            valid_rr_mask = np.zeros(rr_intervals.shape, dtype=bool)

        valid_rr_intervals = rr_intervals[valid_rr_mask]
        if len(rr_intervals) > 1:
            adjacent_valid = valid_rr_mask[:-1] & valid_rr_mask[1:]
            rr_differences = np.diff(rr_intervals)[adjacent_valid]
        else:
            rr_differences = np.empty(0, dtype=np.float64)

        hrv_valid = (
            valid_rr_intervals.size >= MIN_VALID_RR_INTERVALS
            and rr_differences.size >= MIN_RMSSD_PAIRS
        )
        hr_mean_bpm = (
            60.0 / float(np.mean(valid_rr_intervals)) if hrv_valid else np.nan
        )
        rmssd_seconds = (
            float(np.sqrt(np.mean(rr_differences ** 2))) if hrv_valid else np.nan
        )

        temp_mean = float(np.mean(temp_window))
        rows.append(
            {
                "subject": subject_id,
                "start_seconds": start_seconds,
                "end_seconds": end_seconds,
                "target": TARGET_LABELS[target_wesad_label],
                "HR_mean_bpm": hr_mean_bpm,
                "RMSSD_seconds": rmssd_seconds,
                "SMA_g": float(np.mean(np.sum(np.abs(acc_window_g), axis=1))),
                "TEMP_mean": temp_mean,
                "TEMP_delta": temp_mean - temp_baseline,
                "hrv_valid": bool(hrv_valid),
                "detected_peaks": int(len(peaks)),
                "valid_rr_intervals": int(valid_rr_intervals.size),
                "valid_rmssd_pairs": int(rr_differences.size),
            }
        )
        start_seconds += STEP_SECONDS

    return rows


def main() -> None:
    subject_files = sorted(
        DATA_ROOT.glob("S*/*.pkl"),
        key=lambda path: int(path.parent.name[1:]),
    )
    if len(subject_files) != 15:
        raise RuntimeError(
            f"Expected 15 WESAD subject files, found {len(subject_files)}"
        )

    all_rows = []
    for subject_file in subject_files:
        with subject_file.open("rb") as file:
            subject_data = pickle.load(file, encoding="latin1")
        subject_rows = extract_subject_features(subject_data)
        if not subject_rows:
            raise RuntimeError(
                f"{subject_file}: no eligible calm/stress windows were produced"
            )
        all_rows.extend(subject_rows)
        print(f"{subject_data['subject']}: {len(subject_rows)} eligible windows")

    features = pd.DataFrame(all_rows)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    features.to_csv(OUTPUT_PATH, index=False)

    print(
        f"\nSaved {len(features)} windows from "
        f"{features['subject'].nunique()} subjects to {OUTPUT_PATH}"
    )
    print("Class counts:")
    print(features["target"].value_counts().sort_index())
    print(f"HRV-valid windows: {int(features['hrv_valid'].sum())} / {len(features)}")
    print("Missing feature values:")
    print(
        features[
            ["HR_mean_bpm", "RMSSD_seconds", "SMA_g", "TEMP_mean", "TEMP_delta"]
        ]
        .isna()
        .sum()
    )


if __name__ == "__main__":
    main()