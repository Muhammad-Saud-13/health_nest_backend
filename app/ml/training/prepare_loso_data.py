from pathlib import Path

import pandas as pd

DATASET_PATH = Path("results/wesad_advanced_features.csv")
FEATURE_COLUMNS = [
    "HR_mean_bpm",
    "RMSSD_seconds",
    "SMA_g",
    "TEMP_mean",
    "TEMP_delta",
]


def prepare_loso_data(csv_path: Path = DATASET_PATH):
    # Load the selected advanced feature dataset as the only training dataset.
    dataset = pd.read_csv(csv_path)

    # Report the initial dataset size and data-quality summary.
    print("Dataset shape:", dataset.shape)
    print("\nMissing values per column:")
    print(dataset.isna().sum())
    print("\nClass balance of target:")
    print(dataset["target"].value_counts().sort_index())

    # Keep only windows with valid HRV and both HRV-derived features present.
    valid_windows = (
        dataset["hrv_valid"].eq(True)
        & dataset["HR_mean_bpm"].notna()
        & dataset["RMSSD_seconds"].notna()
    )
    filtered_dataset = dataset.loc[valid_windows].copy()

    # Report the number of windows removed by explicit quality filtering.
    removed_count = len(dataset) - len(filtered_dataset)
    print(f"\nInvalid HRV windows removed: {removed_count}")
    print(f"Remaining windows: {len(filtered_dataset)}")

    # Report the remaining sample counts per subject.
    print("\nRemaining windows per subject:")
    print(filtered_dataset.groupby("subject").size())

    # Select exactly the five physiological features for model training.
    X = filtered_dataset[FEATURE_COLUMNS].copy()

    # Keep the binary label separately and use subject only for LOSO grouping.
    y = filtered_dataset["target"].copy()
    groups = filtered_dataset["subject"].copy()

    print("\nX shape:", X.shape)
    print("\nClass balance of filtered target:")
    print(y.value_counts().sort_index())

    # Time columns and HRV quality columns are intentionally excluded from X.
    return X, y, groups


if __name__ == "__main__":
    X, y, groups = prepare_loso_data()