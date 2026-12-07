# 07 — Machine-Learning Specification

## Scope and outputs

FYP-1 predicts exactly two states: `CALM` and `STRESSED`. SpO2 is evaluated
separately by a rule and is never passed to the classifier. The backend is the
source of truth for heart rate, RMSSD, and state; the app's local heart-rate
value is not a model input.

**Sources:** `HealthNest_ML_Guide_v2.docx`, sections 1 and 9.3;
`Requirements_v2.docx`, FR-5.1–FR-5.8.

## Training data: WESAD wrist signals

Use the Empatica E4 **wrist** signals, not the RespiBAN chest signals:

| WESAD signal | Source rate | Use |
|---|---:|---|
| `signal/wrist/BVP` | 64 Hz | PPG/BVP for heart-rate and HRV features |
| `signal/wrist/ACC` | 32 Hz, units of 1/64 g | Activity/SMA; convert to g |
| `signal/wrist/TEMP` | 4 Hz | Skin-temperature features |
| `label` | 700 Hz | Categorical training target; never continuous-resampled |

Load the subject `.pkl` files (`S2`–`S17`); the guide notes that `S12` is
usually excluded according to the WESAD README. Preserve `subject_id` for
subject-wise evaluation.

**Source:** `HealthNest_ML_Guide_v2.docx`, sections 2–3 and the feature summary.

## Label mapping and window eligibility

| WESAD label | Meaning | FYP-1 handling | Model label |
|---:|---|---|---:|
| 0 | Transient/not a condition | Skip | — |
| 1 | Baseline/relaxed | Keep | `CALM` / 0 |
| 2 | Stress | Keep | `STRESSED` / 1 |
| 3, 4+ | Amusement/other | Skip for FYP-1 | — |

For each window, select valid labels with `label > 0`. Skip windows with no
valid labels, mixed valid conditions, or a final label outside 1 and 2.
Downsample labels by nearest/index selection; never use FFT interpolation on
categorical labels.

**Source:** `HealthNest_ML_Guide_v2.docx`, sections 2.3, 4, and 7.

## Resampling and windowing

1. Use BVP's 64 Hz rate as the common training rate.
2. Resample continuous ACC and TEMP to 64 Hz with a continuous-signal method
   such as the guide's FFT-based `resample()`.
3. Do not resample labels as continuous values; select nearest source-label
   indices.
4. Use a 60-second window: `64 * 60 = 3840` samples.
5. Advance by 30 seconds: `64 * 30 = 1920` samples, giving 50% overlap.
6. In live processing, buffer raw samples for a 60-second window and emit a
   result every 30 seconds when sufficient new data exists.

The backend live contract uses raw PPG at an assumed 100 Hz time base. The
training 64 Hz BVP rate and live 100 Hz PPG rate therefore require the same
peak-detection and feature definitions to be implemented at each actual input
rate; the live rate must not be silently treated as 64 Hz.

The deployed v1 artifact is **not fully aligned** with the current live
extractor. Both pipelines express the feature vector in compatible units and
the live extractor uses its configured rate when converting samples to
seconds, but the committed training script uses different signal-quality
gates and temperature-baseline data. The 100 Hz live rate is also a backend
contract assumption; verify the wearable's actual output rate before relying
on live predictions. See D-83/D-84 in `06_DECISIONS.md` for the deployed
artifact and recorded gaps. The v1 LOSO scores are not evidence of equivalent
live-band performance.

**Sources:** `HealthNest_ML_Guide_v2.docx`, sections 4–5 and 9;
`APP_CONTRACT_NOTES.md`, section 5.

## Shared signal conditioning and quality gates

Training and live prediction must use the same signal-conditioning sequence:

1. Detrend the PPG/BVP signal.
2. Apply an approximately 0.5–4 Hz bandpass.
3. Detect peaks using a tuned prominence threshold.
4. Set the minimum peak distance from a **0.4-second physiological interval**:
   `ceil(0.4 * sample_rate)` samples. This is 26 samples at 64 Hz and 40
   samples at 100 Hz.
5. Convert peak intervals to RR seconds and reject RR intervals outside
   approximately 300–2000 ms.
6. Require a minimum number of valid beats before calculating features.

The cutoff frequencies, prominence, exact RR bounds, and minimum valid-beat
count are **ASSUMPTIONS** to tune against validation data. The original guide's
training example uses `distance=40` at 64 Hz (0.625 seconds), while its live
example uses 0.4 seconds at the live rate. The training constant must not be
copied unchanged; the seconds-based rule above is the shared contract.

The initial pure extractor uses a second-order Butterworth bandpass from
0.5–4 Hz, linear detrending, zero-phase filtering, a peak prominence of 0.5
standard deviations after signal normalization, RR bounds of 0.3–2.0 seconds,
and at least three valid RR intervals. These concrete defaults are
**ASSUMPTIONS**, are configurable for tests/validation, and are not claims of
clinical validation. The extractor requires at least 90% of the expected PPG
samples and never substitutes feature values when the signal is insufficient
or the temperature baseline is pending. RMSSD is expressed in seconds to
follow the source guide's RR-seconds calculation.

Require at least 90% of expected samples in each required signal window
(**ASSUMPTION**). Windows below this threshold enter an explicit
`WINDOW_INSUFFICIENT_DATA`/skipped state and do not produce a fabricated
classification. A window that has enough samples but fails peak/RR quality
enters an explicit failed-processing state and is not stored as a successful
classification.

## Feature vector

The deployed feature order is:

```text
[HR_mean, RMSSD, SMA, TEMP_mean, TEMP_delta]
```

| Feature | Computation | Interpretation |
|---|---|---|
| `HR_mean` | Condition PPG, detect peaks, reject invalid RR intervals, then `60 / mean(RR seconds)` | Mean heart rate |
| `RMSSD` | `sqrt(mean(diff(valid RR intervals)^2))` after artifact rejection | Heart-rate variability; lower values are associated with stress |
| `SMA` | `mean(abs(ax) + abs(ay) + abs(az))` | Activity magnitude |
| `TEMP_mean` | Mean skin temperature in the window | Skin temperature |
| `TEMP_delta` | `TEMP_mean - baseline_temperature` | Deviation from baseline |

For WESAD, convert wrist ACC from 1/64 g units to g before SMA. For live
packets, the app already sends accelerometer values in g. The current app sends
one accelerometer triple per packet while the vendor stream supplies
accelerometer samples separately at approximately 50 Hz. FYP-1 therefore uses
the available triples; FYP-2 may carry accelerometer arrays. This limitation
and its effect on SMA must be validated.

If a window lacks enough valid PPG peaks/RR intervals or required sensor data,
do not fabricate a feature value; retain an explicit processing failure or
calibration state according to the error contract.

**Sources:** `HealthNest_ML_Guide_v2.docx`, section 6 and feature summary;
`Requirements_v2.docx`, FR-5.1–FR-5.5.

## Baseline and calibration

- Capture the worker's baseline skin temperature during approximately the
  first five minutes of the shift.
- Store the baseline on the shift session.
- Before the baseline is ready, persist windows with
  `is_calibrating = true`.
- Once the baseline is ready, compute `TEMP_delta` against that shift's
  baseline.
- Use valid observations captured in the first five minutes. If none are
  available after that interval has elapsed, use valid observations from the
  fixed next five-minute interval and mark the baseline `FALLBACK`.
- If neither interval contains a valid observation, keep the baseline
  `PENDING`, skip feature extraction, and let delayed packets captured within
  the fallback interval complete calibration. A late first-interval reading
  supersedes a fallback baseline and refreshes prepared windows.
- `baseline_window_count` reports the number of valid temperature observations
  used in the selected average.

The intended training baseline is the mean skin temperature from the first
five minutes of each subject's recording, regardless of label. However, the
script used to create the deployed v1 artifact currently computes the mean of
all temperature samples whose WESAD label is calm (label 1). That differs from
the live shift baseline above, so v1 training and live `TEMP_delta` are not
baseline-aligned. Do not describe this artifact as fully aligned until it is
retrained or validated with a consistent baseline.

**Sources:** `HealthNest_ML_Guide_v2.docx`, sections 6.4 and 9.2;
`APP_CONTRACT_NOTES.md`, sections 4–6.

## Evaluation and model artifact

Use Leave-One-Subject-Out (LOSO) evaluation:

- Train on 14 subjects and test on the one held-out subject.
- Repeat for every subject group.
- Do not use random `train_test_split`; overlapping windows would leak a
  subject between training and test.
- Use `class_weight="balanced"` for the Random Forest to address class
  imbalance.
- Report accuracy, macro F1, and a confusion matrix alongside the aggregate
  classification report from LOSO.
- Target at least 75% accuracy or an equivalent F1 score
  (NFR-3.1).

The guide specifies a Random Forest with `n_estimators=100` and
`random_state=42` for the evaluation and final fit. Add
`class_weight="balanced"`. After LOSO evaluation, fit the deployment model on
all eligible subject windows.

## Model interface and stub

The classifier service exposes one interface for both the demo stub and the
trained artifact:

```text
predict(features) -> (label, probability)
```

`features` is the ordered five-value vector. `label` is `CALM` or `STRESSED`;
`probability` is the stressed probability in the range 0.0–1.0.

Until the trained artifact is available, the FYP-1 stub must produce both
states during simulator replay. Recommended deterministic stub:

- return `STRESSED` with probability `0.90` when `RMSSD` is below the
  configured demo threshold or `SMA` is above the configured activity
  threshold;
- otherwise return `CALM` with probability `0.10`.

The thresholds are **ASSUMPTIONS** for demo configuration, not trained-model
claims, and must be visible in configuration.

## Artifact handling

Package the trained model with `joblib` and include `model_meta.json` containing:

- feature order;
- class map;
- `model_version`;
- pinned scikit-learn version;
- training/evaluation metadata.

Load the artifact once at application startup, validate its metadata against the
live feature extractor, and reuse it for requests. Do not load the model for
each prediction.

The deployment artifact remains:

```text
healthnest_model.joblib
```

The source guide names `healthnest_model.pkl`; this specification proposes
`joblib` plus metadata for safe versioning. The filename change is an
**ASSUMPTION** and must be confirmed.

The currently deployed v1 artifact is the calibrated SVM pipeline recorded
in D-83, not the Random Forest described in the original training target.
Its training scores and feature metadata are documented in
`app/ml/artifacts/model_v1_meta.json`.

**Sources:** `HealthNest_ML_Guide_v2.docx`, section 8 and quick reference;
`Requirements_v2.docx`, NFR-3.1 and NFR-3.2.

## Live prediction pipeline

For each authenticated worker/session:

1. Validate and persist incoming raw sensor packets.
2. Assemble persisted data into a rolling 60-second window.
3. Apply the shared conditioning and detect PPG peaks using the live 100 Hz
   rate; derive beat-to-beat
   intervals.
4. Compute the five features in the exact deployed order.
5. Use the shift baseline for `TEMP_delta`; set `is_calibrating` while pending.
6. Run the configured artifact or the FYP-1 classifier stub.
7. Map `0` to `CALM` and `1` to `STRESSED`; retain probability in 0.0–1.0.
8. Persist the feature values, label, probability, timestamps,
   `is_calibrating`, and `model_version`.
9. Run the independent SpO2 rule and alert engine. A late window from a
   closed session may be stored but must not create a new alert.
10. Return the result through the latest/history API.

NFR-1.1 requires a classification result within five seconds after a complete
60-second window. FYP-1 recommends inline processing after ingestion, subject
to measuring this limit; a background worker is an alternative if needed.

## Limitations

- WESAD E4 BVP and the custom MAX30102 raw IR signal have a domain shift;
  laboratory performance does not guarantee field performance.
- LOSO validation is still laboratory-only and uses a limited subject set.
- FYP-1 receives one accelerometer triple per packet although the real band can
  stream separate accelerometer samples.
- Gravity is retained in both training and live accelerometer pipelines; SMA
  thresholds must therefore be tuned consistently.
- The database-independent implementation lives in `app/ml/features.py`.
  Operational logging belongs to its service caller so the pure calculations
  remain deterministic and do not log sensor payloads.

## SpO2 rule

SpO2 is not a feature and does not influence the ML label. For each valid
received value:

```text
if spo2 < 95.0:
    create or retain the deduplicated SPO2_LOW alert
```

The storage policy for every sample versus periodic/violation samples remains
an assumption recorded in `06_DECISIONS.md`.

## OPEN decision

FR-9.1 sustained-stress alerting must be based on the persisted `STRESSED`
label, not on the 0.85 probability used for the app's elevated-stress display
threshold. The recommended answer is to use the label and keep `0.85` as a
display threshold only; this remains an **ASSUMPTION** until confirmed.

**Sources:** `HealthNest_ML_Guide_v2.docx`, section 9.3;
`APP_CONTRACT_NOTES.md`, sections 1, 5, and 7; `Requirements_v2.docx`, FR-6.1
and FR-6.2.

## FYP-2 boundary

The four-state proposal (`Healthy`, `Stressed`, `Fatigued`, `Overexerted`) is
not part of this FYP-1 model. The ML guide requires new real-band/volunteer
data before adding fatigue and overexertion honestly. Any four-state artifact,
label mapping, API enum change, or UI contract requires a new decision.

