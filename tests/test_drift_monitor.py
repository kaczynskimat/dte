import unittest

from src.ml.drift_monitor import DriftMonitor, calibrate_drift_threshold


class DriftCalibrationTests(unittest.TestCase):
    def test_threshold_comes_from_rolling_validation_error(self) -> None:
        errors = [5.0] * 8 + [9.0] * 4
        threshold = calibrate_drift_threshold(
            errors,
            window_size=4,
            percentile=0.75,
        )
        self.assertGreater(threshold, 5.0)
        self.assertLessEqual(threshold, 9.0)


class DriftMonitorTests(unittest.TestCase):
    def test_normal_error_becomes_ok_after_warmup(self) -> None:
        monitor = DriftMonitor(10.0, window_size=4, confirmation_windows=2)
        result = None
        for error in [4.0, 5.0, 6.0, 5.0]:
            result = monitor.update(error)

        self.assertEqual(result["drift_status"], "ok")
        self.assertEqual(result["drift_detected"], 0)
        self.assertEqual(result["drift_window_mae_kw"], 5.0)

    def test_single_anomaly_does_not_trigger_drift(self) -> None:
        monitor = DriftMonitor(30.0, window_size=10, confirmation_windows=2)
        for error in [5.0] * 9 + [100.0]:
            result = monitor.update(error)

        self.assertEqual(result["drift_status"], "ok")
        self.assertEqual(result["drift_detected"], 0)

    def test_sustained_high_error_triggers_drift(self) -> None:
        monitor = DriftMonitor(10.0, window_size=4, confirmation_windows=3)
        statuses = [monitor.update(20.0)["drift_status"] for _ in range(6)]

        self.assertEqual(statuses[-2], "ok")
        self.assertEqual(statuses[-1], "possible_drift")

    def test_reset_requires_a_new_complete_window(self) -> None:
        monitor = DriftMonitor(10.0, window_size=2, confirmation_windows=1)
        monitor.update(20.0)
        self.assertEqual(monitor.update(20.0)["drift_status"], "possible_drift")

        monitor.reset()
        result = monitor.update(20.0)
        self.assertEqual(result["drift_status"], "warming_up")
        self.assertEqual(result["drift_samples_collected"], 1)


if __name__ == "__main__":
    unittest.main()
