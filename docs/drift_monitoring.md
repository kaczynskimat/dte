# ML drift monitoring

The prediction worker distinguishes two different conditions:

- An anomaly is one forecast whose absolute error exceeds the validation
  residual threshold.
- Possible drift is a sustained increase in forecast error over time.

## Offline calibration

Training calculates the absolute residuals on the separate validation mission.
It then calculates the mean absolute error over every 600-sample (10-minute)
rolling window. The drift threshold is the 99.5th percentile of those rolling
validation errors. The threshold and its configuration are stored in both the
model artifact and `src/ml/models/metrics.json`.

The test mission is not used to select the threshold.

## Online monitoring

After each 10-second forecast can be evaluated, the prediction worker sends its
absolute error to `DriftMonitor`. The monitor:

1. waits for 600 evaluated forecasts;
2. calculates their rolling MAE;
3. compares the rolling MAE with the validation threshold;
4. requires 60 consecutive threshold exceedances before reporting
   `possible_drift`.

Replay gaps reset the monitor because errors separated by missing snapshots do
not form one continuous 10-minute period. Drift detection only reports a
warning; it never retrains or replaces the model during replay.

## Redis output

The prediction hash and the bus state expose these fields:

| Prediction field | Bus-state field | Meaning |
| --- | --- | --- |
| `drift_status` | `ml_drift_status` | `warming_up`, `ok`, or `possible_drift` |
| `drift_detected` | `ml_drift_detected` | `1` only for confirmed possible drift |
| `drift_window_mae_kw` | `ml_drift_window_mae_kw` | Current 10-minute rolling MAE |
| `drift_threshold_kw` | `ml_drift_threshold_kw` | Threshold calibrated on validation data |
| `drift_samples_collected` | `ml_drift_samples_collected` | Errors currently available |
| `drift_samples_required` | `ml_drift_samples_required` | Errors required for one full window |
| `drift_consecutive_exceedances` | `ml_drift_consecutive_exceedances` | Current confirmation progress |

No dashboard integration is required for detection. Any consumer can read the
fields directly from Redis.

## Verification

`tests/test_drift_monitor.py` checks normal errors, an isolated anomaly, sustained high
errors and reset behavior using synthetic error sequences. It does not alter
the original CSV files. The offline test predictions also verify that the held-
out test mission does not produce a confirmed drift warning.
