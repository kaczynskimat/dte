import copy
import unittest

from src.dashboard.drift_indicator import DRIFT_LABELS, drift_indicator, finite_number, whole_count


# A state as the bridge and the ML worker write it today, with no drift field at all.
STATE_WITHOUT_DRIFT = {
    "bus_id": "B208",
    "speed_kmh": "23.5",
    "power_kw": "41.2",
    "operational_state": "Driving",
    "ml_status": "warming_up",
    "ml_samples_collected": "12",
    "ml_samples_required": "60",
}

WARMING_UP = {
    "ml_drift_status": "warming_up",
    "ml_drift_detected": "0",
    "ml_drift_samples_collected": "120",
    "ml_drift_samples_required": "600",
}

OK = {
    "ml_drift_status": "ok",
    "ml_drift_detected": "0",
    "ml_drift_window_mae_kw": "12.34",
    "ml_drift_threshold_kw": "30.0",
    "ml_drift_samples_collected": "600",
    "ml_drift_samples_required": "600",
    "ml_drift_consecutive_exceedances": "0",
    "ml_drift_confirmation_windows": "3",
}

POSSIBLE_DRIFT = {
    "ml_drift_status": "possible_drift",
    "ml_drift_detected": "1",
    "ml_drift_window_mae_kw": "41.27",
    "ml_drift_threshold_kw": "30.0",
    "ml_drift_consecutive_exceedances": "3",
    "ml_drift_confirmation_windows": "3",
}


def state_with(drift: dict) -> dict:
    return {**STATE_WITHOUT_DRIFT, **drift}


class DriftIndicatorVisibilityTests(unittest.TestCase):
    def test_hidden_by_default(self) -> None:
        self.assertIsNone(drift_indicator(state_with(OK)))

    def test_hidden_without_an_active_stream(self) -> None:
        for drift in (WARMING_UP, OK, POSSIBLE_DRIFT):
            with self.subTest(status=drift["ml_drift_status"]):
                self.assertIsNone(drift_indicator(state_with(drift), stream_active=False))

    def test_hidden_when_there_is_no_state(self) -> None:
        for state in (None, {}, "ok", ["ml_drift_status"]):
            with self.subTest(state=state):
                self.assertIsNone(drift_indicator(state, stream_active=True))

    def test_hidden_when_the_stream_is_active_but_the_drift_fields_are_absent(self) -> None:
        self.assertIsNone(drift_indicator(STATE_WITHOUT_DRIFT, stream_active=True))

    def test_missing_status_is_not_read_as_ok(self) -> None:
        # Numbers and even the detection flag say nothing without a status.
        for drift in (
            {"ml_drift_detected": "0"},
            {"ml_drift_detected": "1"},
            {"ml_drift_window_mae_kw": "5.0", "ml_drift_threshold_kw": "30.0"},
            {"ml_drift_status": ""},
            {"ml_drift_status": "   "},
            {"ml_drift_status": None},
        ):
            with self.subTest(drift=drift):
                self.assertIsNone(drift_indicator(state_with(drift), stream_active=True))

    def test_the_status_of_the_forecast_is_not_the_drift_status(self) -> None:
        state = {**STATE_WITHOUT_DRIFT, "ml_status": "ok"}
        self.assertIsNone(drift_indicator(state, stream_active=True))

    def test_hidden_again_when_the_stream_becomes_stale(self) -> None:
        state = state_with(OK)
        self.assertIsNotNone(drift_indicator(state, stream_active=True))
        self.assertIsNone(drift_indicator(state, stream_active=False))
        self.assertIsNotNone(drift_indicator(state, stream_active=True))

    def test_hidden_for_an_unknown_or_malformed_status(self) -> None:
        for status in ("OK", "Ok", "drift", "warning", "insufficient_data", "possible drift", "1", "true",
                       "null", "DRIFTING!!", "ok;possible_drift", 0, 1, True, 3.5, ["ok"], {"status": "ok"},
                       b"\xff\xfe"):
            with self.subTest(status=status):
                state = state_with({**OK, "ml_drift_status": status})
                self.assertIsNone(drift_indicator(state, stream_active=True))

    def test_an_unknown_status_stays_hidden_even_with_the_detection_flag(self) -> None:
        state = state_with({"ml_drift_status": "broken", "ml_drift_detected": "1"})
        self.assertIsNone(drift_indicator(state, stream_active=True))

    def test_the_state_is_not_changed(self) -> None:
        state = state_with(POSSIBLE_DRIFT)
        before = copy.deepcopy(state)
        drift_indicator(state, stream_active=True)
        self.assertEqual(state, before)


class DriftIndicatorTextTests(unittest.TestCase):
    def test_warming_up_is_shown(self) -> None:
        shown = drift_indicator(state_with(WARMING_UP), stream_active=True)
        self.assertEqual(shown["status"], "warming_up")
        self.assertEqual(shown["label"], "Drift monitoring warming up")
        self.assertFalse(shown["warning"])
        self.assertEqual(shown["detail"], "120/600 samples")
        self.assertEqual((shown["samples_collected"], shown["samples_required"]), (120, 600))

    def test_ok_is_shown(self) -> None:
        shown = drift_indicator(state_with(OK), stream_active=True)
        self.assertEqual(shown["status"], "ok")
        self.assertEqual(shown["label"], "No drift detected")
        self.assertFalse(shown["warning"])
        self.assertEqual(
            shown["detail"],
            "rolling MAE 12.3 kW · threshold 30.0 kW · 0 of 3 consecutive windows above the threshold",
        )
        self.assertEqual((shown["window_mae_kw"], shown["threshold_kw"]), (12.34, 30.0))

    def test_possible_drift_is_shown_as_a_warning(self) -> None:
        shown = drift_indicator(state_with(POSSIBLE_DRIFT), stream_active=True)
        self.assertEqual(shown["status"], "possible_drift")
        self.assertEqual(shown["label"], "Possible model drift")
        self.assertTrue(shown["warning"])
        self.assertEqual(
            shown["detail"],
            "rolling MAE 41.3 kW · threshold 30.0 kW · 3 of 3 consecutive windows above the threshold",
        )

    def test_the_detection_flag_alone_means_possible_drift(self) -> None:
        for flag in ("1", 1, "1.0", b"1", " 1 "):
            with self.subTest(flag=flag):
                shown = drift_indicator(state_with({**OK, "ml_drift_detected": flag}), stream_active=True)
                self.assertEqual(shown["label"], "Possible model drift")
                self.assertTrue(shown["warning"])

    def test_a_flag_that_is_not_one_does_not_raise_a_warning(self) -> None:
        for flag in ("0", "", "yes", "true", "nan", "2", None, True):
            with self.subTest(flag=flag):
                shown = drift_indicator(state_with({**OK, "ml_drift_detected": flag}), stream_active=True)
                self.assertEqual(shown["status"], "ok")
                self.assertFalse(shown["warning"])

    def test_a_status_alone_is_shown_without_numbers(self) -> None:
        for status, label in DRIFT_LABELS.items():
            with self.subTest(status=status):
                shown = drift_indicator({"ml_drift_status": status}, stream_active=True)
                self.assertEqual(shown["label"], label)
                self.assertEqual(shown["detail"], "")
                for name in ("window_mae_kw", "threshold_kw", "samples_collected", "samples_required",
                             "consecutive_exceedances", "confirmation_windows"):
                    self.assertIsNone(shown[name])

    def test_a_status_as_bytes_or_with_spaces_is_read(self) -> None:
        for status in (b"ok", " ok ", "ok\n"):
            with self.subTest(status=status):
                shown = drift_indicator({"ml_drift_status": status}, stream_active=True)
                self.assertEqual(shown["status"], "ok")

    def test_only_valid_finite_numbers_are_shown(self) -> None:
        for bad in ("", "abc", "nan", "NaN", "inf", "-inf", "1e999", "12,5", None, True, [], {}, "-3"):
            with self.subTest(value=bad):
                state = state_with({**OK, "ml_drift_window_mae_kw": bad, "ml_drift_threshold_kw": bad})
                shown = drift_indicator(state, stream_active=True)
                self.assertEqual(shown["label"], "No drift detected")
                self.assertIsNone(shown["window_mae_kw"])
                self.assertIsNone(shown["threshold_kw"])
                self.assertEqual(shown["detail"], "0 of 3 consecutive windows above the threshold")

    def test_a_threshold_of_zero_is_not_shown(self) -> None:
        shown = drift_indicator(state_with({**OK, "ml_drift_threshold_kw": "0"}), stream_active=True)
        self.assertIsNone(shown["threshold_kw"])
        self.assertNotIn("threshold 0", shown["detail"])

    def test_numbers_that_are_not_strings_are_read_too(self) -> None:
        state = state_with({**OK, "ml_drift_window_mae_kw": 8, "ml_drift_threshold_kw": 30.5,
                            "ml_drift_consecutive_exceedances": 1.0, "ml_drift_confirmation_windows": b"3"})
        shown = drift_indicator(state, stream_active=True)
        self.assertEqual(
            shown["detail"],
            "rolling MAE 8.0 kW · threshold 30.5 kW · 1 of 3 consecutive windows above the threshold",
        )

    def test_progress_needs_two_valid_counts(self) -> None:
        for collected, required in (("120", ""), ("", "600"), ("120", "0"), ("12.5", "600"), ("-1", "600"),
                                    ("nan", "600"), ("120", "inf"), ("abc", "600")):
            with self.subTest(collected=collected, required=required):
                state = state_with({"ml_drift_status": "warming_up", "ml_drift_samples_collected": collected,
                                    "ml_drift_samples_required": required})
                shown = drift_indicator(state, stream_active=True)
                self.assertEqual(shown["label"], "Drift monitoring warming up")
                self.assertEqual(shown["detail"], "")

    def test_confirmation_windows_need_two_valid_counts(self) -> None:
        for exceedances, windows in (("2", ""), ("", "3"), ("2", "0"), ("1.5", "3"), ("-1", "3"), ("x", "3")):
            with self.subTest(exceedances=exceedances, windows=windows):
                state = state_with({"ml_drift_status": "ok", "ml_drift_consecutive_exceedances": exceedances,
                                    "ml_drift_confirmation_windows": windows})
                self.assertEqual(drift_indicator(state, stream_active=True)["detail"], "")


class SafeNumberTests(unittest.TestCase):
    def test_finite_number(self) -> None:
        for value, expected in (("12.5", 12.5), (" 7 ", 7.0), (3, 3.0), (2.5, 2.5), (b"4", 4.0), ("1e2", 100.0),
                                ("-3.5", -3.5), ("0", 0.0)):
            with self.subTest(value=value):
                self.assertEqual(finite_number(value), expected)
        for value in (None, "", " ", "abc", "nan", "inf", "-inf", float("nan"), float("inf"), True, False,
                      [], {}, b"\xff", "1e999", "12,5"):
            with self.subTest(value=value):
                self.assertIsNone(finite_number(value))

    def test_whole_count(self) -> None:
        for value, expected in (("0", 0), ("600", 600), (3, 3), ("3.0", 3), (b"2", 2)):
            with self.subTest(value=value):
                self.assertEqual(whole_count(value), expected)
        for value in ("-1", "2.5", "nan", "inf", "", None, True, "three"):
            with self.subTest(value=value):
                self.assertIsNone(whole_count(value))


if __name__ == "__main__":
    unittest.main()
