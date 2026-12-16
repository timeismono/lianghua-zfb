"""Q03 unit tests. Stub pipeline = engineering only, not real inference."""
import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import mini
from test_baseline import synthetic_points


def request(horizon=20, batch=None):
    payload = {"model_key": "chronos3_mini", "job_type": "forecast",
               "horizon": horizon, "cadence": "daily",
               "cutoff_at": "2025-01-01T00:00:00+00:00",
               "series": synthetic_points(60), "benchmark_series": [],
               "params": {"seed": 1}}
    if batch is not None:
        payload["series_batch"] = batch
    return payload


class StubPipeline:
    def __init__(self):
        self.calls = []

    def predict_quantiles(self, contexts, prediction_length, quantile_levels,
                          cross_learning):
        self.calls.append((len(contexts), prediction_length,
                           list(quantile_levels), cross_learning))
        # Real Chronos-3 shape: (quantiles, mean), each a per-series list of
        # (n_variates=1, horizon, levels) tensors.
        quantiles = [[[[1.0 + 0.01 * step, 1.1 + 0.01 * step, 1.3 + 0.01 * step]
                       for step in range(prediction_length)]] for _ in contexts]
        mean = [[[1.1 + 0.01 * step for step in range(prediction_length)]]
                for _ in contexts]
        return quantiles, mean


class MiniLogic(unittest.TestCase):
    def test_single_and_batch_with_cross_learning_off(self):
        stub = StubPipeline()
        with patch.object(mini, "_load_pipeline", return_value=stub):
            single = mini.predict(request())
            batch = mini.predict(request(batch=[
                {"series": synthetic_points(60)},
                {"series": synthetic_points(60, base=2.0)},
            ]))
        self.assertEqual(len(single["forecasts"]), 20)
        self.assertEqual(single["forecasts"][0]["q50"], 1.1)
        self.assertEqual(len(batch["batch_results"]), 2)
        self.assertTrue(all(call[3] is False for call in stub.calls))
        self.assertTrue(all(call[2] == [0.1, 0.5, 0.9] for call in stub.calls))
        self.assertIn("quantile_width_last", single["risk"])
        self.assertIn("return_trend_horizon", single["risk"])

    def test_invalid_quantile_output_rejected(self):
        class BadPipeline:
            def predict_quantiles(self, contexts, prediction_length,
                                  quantile_levels, cross_learning):
                return [[[[1.3, 1.1, 1.0]] * prediction_length] for _ in contexts], []

        with patch.object(mini, "_load_pipeline", return_value=BadPipeline()):
            with self.assertRaises(RuntimeError):
                mini.predict(request())

    def test_weight_verification_rejects_missing_mismatch_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            with self.assertRaises(RuntimeError):
                mini.verify_weights(directory)
            (directory / "config.json").write_text("{}")
            (directory / "model.safetensors").write_bytes(b"not the real weights")
            with self.assertRaises(RuntimeError) as caught:
                mini.verify_weights(directory)
            self.assertIn("SHA256 mismatch", str(caught.exception))
            # Correct hashes pass; a symlink in place of a file does not.
            for name, expected in mini.EXPECTED_SHA256.items():
                target = directory / name
                target.unlink()
                # Forge content with the expected digest is impossible here, so
                # temporarily pin the digest of known content instead.
                content = f"content-{name}".encode()
                target.write_bytes(content)
                mini.EXPECTED_SHA256[name] = hashlib.sha256(content).hexdigest()
            try:
                self.assertEqual(mini.verify_weights(directory), directory)
                link = directory / "config.json"
                real = directory / "real.json"
                link.rename(real)
                os.symlink(real, link)
                with self.assertRaises(RuntimeError):
                    mini.verify_weights(directory)
            finally:
                mini.EXPECTED_SHA256.update({
                    "config.json": "3cef5aa4c2a8621292c12b2918b43a817a303efca30af38859726c4245a7b014",
                    "model.safetensors": "dc42c2b3f18cfac3838af76fc325a54a88ddf44b170268a80f719b133504ca4c",
                })

    def test_missing_weights_fail_clearly(self):
        with patch.dict(os.environ, {"CHRONOS_MODEL_DIR": "/nonexistent/mini"}):
            mini._pipeline = None
            with self.assertRaises(RuntimeError) as caught:
                mini._load_pipeline()
            self.assertTrue(str(caught.exception).startswith("inference_unavailable"))


if __name__ == "__main__":
    unittest.main()
