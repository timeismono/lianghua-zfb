"""Q02 unit tests on synthetic series. Stubbed model = engineering only."""
import math
import os
import sys
import tempfile
import types
import unittest
from datetime import date, timedelta
from unittest.mock import patch

import baseline
from baseline import FEATURES, FundDataProvider, walk_forward_folds
from validate import parse_request


def synthetic_points(n=220, base=1.0):
    points = []
    nav = base
    for i in range(n):
        nav *= 1 + 0.0008 + 0.004 * math.sin(i / 9.0)
        day = date(2024, 1, 2) + timedelta(days=i)
        points.append({
            "fund_id": "F1", "share_class": "A", "nav_date": day.isoformat(),
            "available_at": f"{day.isoformat()}T20:00:00+08:00",
            "unit_nav": f"{nav:.8f}", "accumulated_nav": f"{nav:.8f}",
            "source": "synthetic", "quality_status": "ok",
        })
    return points


def request(n=220, horizon=20):
    return {"model_key": "qlib_lgbm", "job_type": "forecast", "horizon": horizon,
            "cadence": "daily", "cutoff_at": "2025-01-01T00:00:00+00:00",
            "series": synthetic_points(n), "benchmark_series": [],
            "params": {"seed": 7}}


class BaselineLogic(unittest.TestCase):
    def test_folds_are_purged_and_expanding(self):
        folds = walk_forward_folds(220, 20)
        self.assertGreaterEqual(len(folds), 3)
        previous_train = 0
        for train, test in folds:
            self.assertTrue(all(t + 20 < test for t in train))  # label pre-disclosed
            self.assertGreater(len(train), previous_train)
            previous_train = len(train)

    def test_features_use_no_future_data(self):
        parsed = parse_request(request(), min_points=32)
        provider = FundDataProvider(parsed["points"], [])
        before = provider.features_at(100)
        # Mutating every future observation must not change decision features.
        for point in parsed["points"][101:]:
            point["unit_nav"] *= 3
        mutated = FundDataProvider(parsed["points"], [])
        for a, b in zip(before, mutated.features_at(100)):
            self.assertTrue(a == b or (math.isnan(a) and math.isnan(b)))
        self.assertEqual(len(before), len(FEATURES))

    def test_benchmark_alignment_respects_disclosure(self):
        parsed = parse_request(request(), min_points=32)
        bench = [{"observation_date": date(2024, 1, 2) + timedelta(days=i),
                  "available_at": parsed["points"][i]["available_at"],
                  "value": 100.0 * (1 + 0.001 * i)} for i in range(120)]
        provider = FundDataProvider(parsed["points"], bench)
        features = dict(zip(FEATURES, provider.features_at(100)))
        self.assertTrue(math.isfinite(features["bench_ret_20"]))
        # Benchmark disclosed only after the decision time is invisible.
        late = [dict(b, available_at=parsed["points"][-1]["available_at"]) for b in bench]
        provider = FundDataProvider(parsed["points"], late)
        features = dict(zip(FEATURES, provider.features_at(100)))
        self.assertTrue(math.isnan(features["bench_ret_20"]))

    def test_predict_with_stub_model(self):
        def stub_train(X, y, seed):
            mean_y = sum(y) / len(y)
            return lambda rows: [mean_y] * len(rows)

        with patch.object(baseline, "_train_model", stub_train):
            result = baseline.predict(request())
        self.assertEqual(len(result["forecasts"]), 20)
        self.assertTrue(all(f["point_value"] > 0 for f in result["forecasts"]))
        evaluation = result["evaluation"]
        self.assertGreaterEqual(evaluation["folds"], 3)
        self.assertIn("baseline_mae", evaluation)
        self.assertIn("predicted_volatility_log_return", result["risk"])
        self.assertIn("return_trend_horizon", result["risk"])

    def test_insufficient_history_rejected(self):
        with self.assertRaises(ValueError):
            baseline.predict(request(n=60))

    def test_qlib_init_pins_state_to_writable_dir(self):
        # Regression: read-only rootfs + unwritable HOME/cwd made mlflow
        # experiment creation raise OSError after the first fold trained.
        fake = types.ModuleType("qlib")
        captured = {}
        fake.init = lambda **kwargs: captured.update(kwargs)
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as state, \
                patch.dict(os.environ, {"QUANT_STATE_DIR": state}), \
                patch.dict(sys.modules, {"qlib": fake}):
            baseline._qlib_ready = False
            try:
                baseline._ensure_qlib_init()
                self.assertEqual(os.environ["HOME"], os.path.join(state, "home"))
                self.assertEqual(os.environ["MLFLOW_TRACKING_URI"],
                                 "file:" + os.path.join(state, "mlruns"))
                self.assertEqual(os.environ["MLFLOW_ALLOW_FILE_STORE"], "true")
                self.assertEqual(os.getcwd(), state)
                self.assertTrue(captured["provider_uri"].startswith(state))
                uri = captured["exp_manager"]["kwargs"]["uri"]
                self.assertTrue(uri.startswith("file:" + state))
                for sub in ("home", "mlruns", "cache", "mplconfig"):
                    self.assertTrue(os.path.isdir(os.path.join(state, sub)))
            finally:
                baseline._qlib_ready = False
                os.chdir(cwd)

    def test_missing_qlib_fails_clearly(self):
        # In environments without qlib the error must name inference_unavailable,
        # never a fabricated forecast. Skip if qlib is actually installed.
        try:
            import qlib  # noqa: F401
            self.skipTest("qlib installed; real training covered by smoke log")
        except Exception:
            pass
        with self.assertRaises(RuntimeError) as caught:
            baseline._train_model([[0.0] * len(FEATURES)] * 40, [0.0] * 40, 1)
        self.assertTrue(str(caught.exception).startswith("inference_unavailable"))


if __name__ == "__main__":
    unittest.main()
