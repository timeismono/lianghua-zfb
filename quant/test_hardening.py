"""Hardening fixes: drawdown definition, denser folds, quantile scoring,
dividend total-return basis, worker readiness/threading. Synthetic only."""
import threading
import unittest
import urllib.request
from datetime import date, timedelta
from unittest.mock import patch

import mini
import server
from baseline import walk_forward_folds, walk_forward_step
from validate import parse_series, path_max_drawdown


def series(n=40, dividend_day=None, with_acc=True):
    points, unit, acc = [], 1.0, 1.0
    for i in range(n):
        if dividend_day is not None and i == dividend_day:
            unit *= 0.4  # 60% unit drop, accumulated flat = distribution
        elif i:
            unit *= 1.001
            acc *= 1.001
        day = date(2024, 1, 2) + timedelta(days=i)
        point = {"fund_id": "F1", "share_class": "A", "nav_date": day.isoformat(),
                 "available_at": f"{day.isoformat()}T20:00:00+08:00",
                 "unit_nav": f"{unit:.8f}"}
        if with_acc:
            point["accumulated_nav"] = f"{acc:.8f}"
        points.append(point)
    return points


class Drawdown(unittest.TestCase):
    def test_rise_then_fall_uses_peak_not_start(self):
        # Old口径 min(path)/start-1 would say -10%; true drawdown is -25%.
        self.assertAlmostEqual(path_max_drawdown(1.0, [1.2, 0.9]), -0.25)
        self.assertAlmostEqual(path_max_drawdown(1.0, [0.9, 1.1]), -0.1)
        self.assertEqual(path_max_drawdown(1.0, [1.1, 1.2]), 0.0)


class Folds(unittest.TestCase):
    def test_denser_step_purged_and_capped(self):
        self.assertEqual(walk_forward_step(20), 5)
        folds = walk_forward_folds(260, 20)
        self.assertGreaterEqual(len(folds), 10)  # was ~3 before the fix
        self.assertLessEqual(len(folds), 20)
        tests = [test for _, test in folds]
        self.assertEqual([b - a for a, b in zip(tests, tests[1:])],
                         [5] * (len(tests) - 1))
        for train, test in folds:
            self.assertTrue(all(t + 20 < test for t in train))


class QuantileScoring(unittest.TestCase):
    def test_pinball_and_crps_approx(self):
        self.assertAlmostEqual(mini.pinball_loss(1.0, 0.9, 0.5), 0.05)
        self.assertAlmostEqual(mini.pinball_loss(0.8, 0.9, 0.5), 0.05)
        perfect = mini.score_quantiles([1.0, 2.0], [(1.0, 1.0, 1.0), (2.0, 2.0, 2.0)])
        self.assertEqual(perfect["crps_approx"], 0.0)
        scored = mini.score_quantiles([1.0], [(0.9, 1.0, 1.1)])
        self.assertGreater(scored["crps_approx"], 0)
        self.assertEqual(scored["samples"], 1)
        with self.assertRaises(ValueError):
            mini.score_quantiles([1.0], [])


class NavBasis(unittest.TestCase):
    def test_dividend_day_not_extreme_on_total_return_basis(self):
        points = parse_series(series(dividend_day=20), "daily", 32)
        self.assertEqual(points[-1]["nav_basis"], "total_return")
        # Adjusted series is smooth across the distribution day.
        ratio = points[20]["nav_value"] / points[19]["nav_value"]
        self.assertAlmostEqual(ratio, 1.0, places=6)
        # Last adjusted value is anchored to last unit NAV.
        self.assertAlmostEqual(points[-1]["nav_value"], points[-1]["unit_nav"])

    def test_same_drop_without_accumulated_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_series(series(dividend_day=20, with_acc=False), "daily", 32)

    def test_missing_accumulated_falls_back_labelled(self):
        raw = series()
        raw[5]["accumulated_nav"] = None
        points = parse_series(raw, "daily", 32)
        self.assertEqual(points[-1]["nav_basis"], "unit_nav")
        self.assertEqual(points[-1]["nav_value"], points[-1]["unit_nav"])


class WorkerReadiness(unittest.TestCase):
    def setUp(self):
        server._ready_cache.update(ok=None, detail="", checked_at=0.0)

    def test_unknown_model_not_ready(self):
        with patch.object(server, "MODEL", "bad"):
            ok, detail = server.readiness()
        self.assertFalse(ok)
        self.assertEqual(detail, "unknown_worker")

    def test_chronos_missing_weights_not_ready_and_cached(self):
        with patch.object(server, "MODEL", "chronos"), \
                patch.dict("os.environ", {"CHRONOS_MODEL_DIR": "/nonexistent-quant-test"}):
            ok, detail = server.readiness()
            self.assertFalse(ok)
            self.assertIn("inference_unavailable", detail)
            # Second call within TTL must not re-run the check.
            with patch.object(server, "_check_ready",
                              side_effect=AssertionError("rechecked")):
                self.assertFalse(server.readiness()[0])

    def test_health_responds_while_inference_lock_held(self):
        with patch.object(server, "MODEL", "qlib"), \
                patch.object(server, "_check_ready", return_value=(True, "stub")):
            with server.Server(("127.0.0.1", 0), server.Handler) as service:
                thread = threading.Thread(target=service.serve_forever, daemon=True)
                thread.start()
                server._infer_lock.acquire()  # simulate a long inference
                try:
                    url = "http://127.0.0.1:%s/health" % service.server_port
                    with urllib.request.urlopen(url, timeout=5) as response:
                        self.assertEqual(response.status, 200)
                finally:
                    server._infer_lock.release()
                    service.shutdown()
                    thread.join()


if __name__ == "__main__":
    unittest.main()
