"""Q02: Qlib LGBModel (LightGBM) walk-forward baseline.

Design choices, deliberately conservative:
- Direct per-horizon models: step s predicts log(nav[t+s]/nav[t]) with its
  own model, so no recursive error compounding and each step is auditable.
- Features at decision index t use only observations with
  available_at <= available_at[t] (the decision disclosure time).
- Walk-forward folds are expanding-window, one decision per fold, stepping
  by max(1, horizon//4) disclosures (denser than one fold per horizon).
  Adjacent test label windows therefore overlap; fold metrics are not
  independent samples and evaluation labels them as such. Training
  samples are purged so t+horizon < test_start:
  every training label was disclosed before the test decision. There is no
  random shuffle and no future data anywhere in training or evaluation.
- Comparison baseline is zero return (unchanged NAV). Beating it on
  synthetic data proves nothing about real funds; gates stay conditional.
- If qlib/lightgbm cannot be imported the worker fails clearly with
  inference_unavailable instead of fabricating predictions.
"""
import bisect
import math
import os
import time
from statistics import mean, pstdev

from validate import parse_request, path_max_drawdown

MODEL_VERSION = "qlib-lgbm-v1"
WARMUP = 20          # first decision index with usable short-window features
MIN_TRAIN = 30       # minimum purged training samples per fold/model
MIN_FOLDS = 3
MAX_FOLDS = 20  # cap training cost; denser step, bounded fold count
FEATURES = [
    "ret_1", "ret_5", "ret_20", "ret_60",
    "vol_20", "vol_60", "drawdown_60", "ma_ratio_5_20",
    "bench_ret_20", "bench_vol_20", "excess_ret_20",
]
PARAMS = {
    "objective": "regression",
    "learning_rate": 0.05,
    "num_leaves": 15,
    "min_data_in_leaf": 10,
    "feature_fraction": 0.9,
    "bagging_fraction": 0.9,
    "bagging_freq": 1,
    "verbose": -1,
}


class FundDataProvider:
    """Feature/label frames from one authorised fund series (+benchmark)."""

    def __init__(self, points, benchmark=None):
        self.points = points
        self.nav = [p.get("nav_value", p["unit_nav"]) for p in points]  # total-return basis when labelled so
        self.logret = [0.0] + [math.log(self.nav[i] / self.nav[i - 1])
                               for i in range(1, len(self.nav))]
        self.benchmark = benchmark or []
        self._bench_times = [b["available_at"] for b in self.benchmark]
        self._bench_values = [b["value"] for b in self.benchmark]

    def _window_return(self, t, window):
        if t < window:
            return float("nan")
        return math.log(self.nav[t] / self.nav[t - window])

    def _volatility(self, t, window):
        if t < window:
            return float("nan")
        return pstdev(self.logret[t - window + 1:t + 1])

    def _benchmark_features(self, t):
        nan = float("nan")
        if not self.benchmark:
            return nan, nan, nan
        # Only benchmark observations disclosed by the decision time.
        idx = bisect.bisect_right(self._bench_times, self.points[t]["available_at"]) - 1
        if idx < 20:
            return nan, nan, nan
        values = self._bench_values[:idx + 1]
        bench_ret = math.log(values[-1] / values[-21])
        bench_logret = [math.log(values[i] / values[i - 1])
                        for i in range(len(values) - 19, len(values))]
        fund_ret = self._window_return(t, 20)
        excess = fund_ret - bench_ret if math.isfinite(fund_ret) else nan
        return bench_ret, pstdev(bench_logret), excess

    def features_at(self, t):
        """Features visible at decision index t (disclosure-time safe)."""
        window = self.nav[max(0, t - 59):t + 1]
        drawdown = self.nav[t] / max(window) - 1.0
        ma5 = mean(self.nav[t - 4:t + 1]) if t >= 4 else float("nan")
        ma20 = mean(self.nav[t - 19:t + 1]) if t >= 19 else float("nan")
        bench_ret, bench_vol, excess = self._benchmark_features(t)
        values = {
            "ret_1": self.logret[t],
            "ret_5": self._window_return(t, 5),
            "ret_20": self._window_return(t, 20),
            "ret_60": self._window_return(t, 60),
            "vol_20": self._volatility(t, 20),
            "vol_60": self._volatility(t, 60),
            "drawdown_60": drawdown,
            "ma_ratio_5_20": (ma5 / ma20 - 1.0) if math.isfinite(ma5) and math.isfinite(ma20)
                             else float("nan"),
            "bench_ret_20": bench_ret,
            "bench_vol_20": bench_vol,
            "excess_ret_20": excess,
        }
        return [values[name] for name in FEATURES]

    def label_at(self, t, horizon):
        return math.log(self.nav[t + horizon] / self.nav[t])

    def dataset(self, decisions, horizon):
        X = [self.features_at(t) for t in decisions]
        y = [self.label_at(t, horizon) for t in decisions]
        return X, y


def walk_forward_step(horizon):
    return max(1, horizon // 4)


def walk_forward_folds(n, horizon):
    """Expanding folds: (train_decisions, test_decision), purged by horizon.

    Step is horizon//4 disclosures (5 at the default horizon 20), capped
    at MAX_FOLDS most-recent folds so training cost stays bounded.
    """
    step = walk_forward_step(horizon)
    earliest = WARMUP + MIN_TRAIN + horizon
    last_test = n - horizon - 1
    first_test = max(earliest, last_test - (MAX_FOLDS - 1) * step)
    folds = []
    test = first_test
    while test + horizon < n:
        train = list(range(WARMUP, test - horizon))  # label disclosed pre-test
        if len(train) >= MIN_TRAIN:
            folds.append((train, test))
        test += step
    return folds



class _QlibDataset:
    """Minimal DatasetH-shaped adapter LGBModel.fit/predict consume."""

    def __init__(self, frames):
        self._frames = frames  # segment -> (X, y)
        self.segments = {name: slice(None) for name in frames}

    def prepare(self, segments, col_set=None, data_key=None):
        import pandas as pd

        def frame(segment):
            X, y = self._frames[segment]
            if col_set == "feature":
                return pd.DataFrame(X, columns=FEATURES)
            columns = pd.MultiIndex.from_tuples(
                [("feature", name) for name in FEATURES] + [("label", "label")])
            rows = [list(row) + [label] for row, label in zip(X, y)]
            return pd.DataFrame(rows, columns=columns)

        if isinstance(segments, (list, tuple)):
            return [frame(segment) for segment in segments]
        return frame(segments)


_qlib_ready = False


def _prepare_state_env():
    """Point every writable-state lookup at the worker tmpfs.

    The container root filesystem is read-only and HOME/cwd (/worker)
    are not writable. mlflow (via qlib.workflow) resolves artifact and
    config paths relative to cwd/HOME when it creates the experiment
    during LGBModel.fit, which raised OSError on real data after the
    first fold trained. Pin HOME/TMPDIR/caches and the mlflow tracking
    URI under one state dir and chdir there so relative paths land on
    tmpfs too. Returns (provider_uri, mlflow_uri).
    """
    state = os.environ.get("QUANT_STATE_DIR", "/tmp/quant-state")
    home = os.path.join(state, "home")
    mlruns = os.path.join(state, "mlruns")
    provider = os.environ.get("QLIB_PROVIDER_URI", os.path.join(state, "qlib-provider"))
    for path in (state, home, mlruns, provider,
                 os.path.join(state, "cache"), os.path.join(state, "mplconfig")):
        os.makedirs(path, exist_ok=True)
    os.environ["HOME"] = home
    os.environ["TMPDIR"] = state
    os.environ["XDG_CACHE_HOME"] = os.path.join(state, "cache")
    os.environ["MPLCONFIGDIR"] = os.path.join(state, "mplconfig")
    os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    os.environ["MLFLOW_TRACKING_URI"] = "file:" + mlruns
    os.chdir(state)
    return provider, "file:" + mlruns


def _ensure_qlib_init():
    """LGBModel.fit logs via qlib.workflow.R, which needs qlib.init().

    Provider/mlflow state lives under /tmp (worker tmpfs); no market data
    provider is used because FundDataProvider supplies every feature.
    """
    global _qlib_ready
    if _qlib_ready:
        return
    import qlib

    provider, mlflow_uri = _prepare_state_env()
    qlib.init(
        provider_uri=provider, region="cn",
        exp_manager={"class": "MLflowExpManager", "module_path": "qlib.workflow.expm",
                     "kwargs": {"uri": mlflow_uri, "default_exp_name": "quant"}})
    _qlib_ready = True


def _train_model(X, y, seed):
    """Real Qlib LGBModel training. Returns a predict(X)->list[float]."""
    try:
        from qlib.contrib.model.gbdt import LGBModel

        _ensure_qlib_init()
    except Exception as exc:
        raise RuntimeError(
            f"inference_unavailable: qlib/lightgbm not importable ({type(exc).__name__})"
        ) from None
    split = max(MIN_TRAIN, int(len(X) * 0.8))
    dataset = _QlibDataset({
        "train": (X[:split], y[:split]),
        "valid": (X[split:], y[split:]),
        "test": (X[-1:], y[-1:]),
    })
    model = LGBModel(loss="mse", seed=seed, deterministic_force=True, **PARAMS)
    model.fit(dataset, num_boost_round=300, early_stopping_rounds=30, verbose_eval=False)
    booster = model.model

    def predict(rows):
        return [float(value) for value in booster.predict(rows)]

    return predict


def _metrics(pairs):
    """pairs: (predicted_log_return, actual_log_return); baseline is zero."""
    errors = [pred - actual for pred, actual in pairs]
    baseline_errors = [-actual for _, actual in pairs]
    directional = [1.0 if (pred > 0) == (actual > 0) else 0.0 for pred, actual in pairs]
    return {
        "folds": len(pairs),
        "mae": mean(abs(e) for e in errors),
        "rmse": math.sqrt(mean(e * e for e in errors)),
        "baseline_mae": mean(abs(e) for e in baseline_errors),
        "baseline_rmse": math.sqrt(mean(e * e for e in baseline_errors)),
        "directional_accuracy": mean(directional),
        "beats_zero_baseline_mae": mean(abs(e) for e in errors) < mean(abs(e) for e in baseline_errors),
    }


def predict(request):
    parsed = parse_request(request, min_points=32)
    points, horizon, seed = parsed["points"], parsed["horizon"], parsed["seed"]
    n = len(points)
    folds = walk_forward_folds(n, horizon)
    if len(folds) < MIN_FOLDS:
        raise ValueError(
            f"insufficient_history: walk-forward needs >={MIN_FOLDS} purged folds "
            f"at horizon {horizon}, got {len(folds)} from {n} disclosures")
    provider = FundDataProvider(points, parsed["benchmark"])

    fold_reports, pairs = [], []
    for train_decisions, test_decision in folds:
        started = time.monotonic()
        X, y = provider.dataset(train_decisions, horizon)
        model = _train_model(X, y, seed)
        predicted = model([provider.features_at(test_decision)])[0]
        actual = provider.label_at(test_decision, horizon)
        if not math.isfinite(predicted):
            raise RuntimeError("inference_unavailable: non-finite fold prediction")
        pairs.append((predicted, actual))
        fold_reports.append({
            "test_decision_index": test_decision,
            "test_nav_date": points[test_decision]["nav_date"].isoformat(),
            "train_samples": len(train_decisions),
            "train_seconds": round(time.monotonic() - started, 4),
            "predicted_log_return": predicted,
            "actual_log_return": actual,
            "baseline_log_return": 0.0,
            "abs_error": abs(predicted - actual),
            "baseline_abs_error": abs(actual),
        })
    evaluation = _metrics(pairs)
    evaluation["oos_samples"] = len(pairs)
    evaluation["oos_horizon_points_per_fold"] = horizon
    evaluation["oos_step_disclosures"] = walk_forward_step(horizon)
    evaluation["oos_note"] = ("step < horizon: adjacent test label windows overlap, "
                              "fold errors are not independent samples")
    evaluation["fold_reports"] = fold_reports
    evaluation["params"] = {**PARAMS, "seed": seed, "direct_per_horizon": True,
                            "purge": "train label disclosed before test decision"}

    # Final direct-per-horizon forecast from the last disclosed observation.
    last_nav = points[-1].get("nav_value", points[-1]["unit_nav"])
    forecasts = []
    for step in range(1, horizon + 1):
        decisions = list(range(WARMUP, n - step))
        if len(decisions) < MIN_TRAIN:
            raise ValueError("insufficient_history: final model training window too short")
        X, y = provider.dataset(decisions, step)
        model = _train_model(X, y, seed)
        predicted = model([provider.features_at(n - 1)])[0]
        if not math.isfinite(predicted):
            raise RuntimeError("inference_unavailable: non-finite forecast")
        forecasts.append({"step": step, "point_value": last_nav * math.exp(predicted),
                          "q10": None, "q50": None, "q90": None})
    residual_std = pstdev([pred - actual for pred, actual in pairs]) if len(pairs) > 1 else 0.0
    risk = {
        # Labelled risk measures derived from walk-forward residuals/path.
        "predicted_volatility_log_return": residual_std,
        "forecast_max_drawdown": path_max_drawdown(last_nav, [f["point_value"] for f in forecasts]),
        "return_trend_horizon": forecasts[-1]["point_value"] / last_nav - 1.0,
        "basis": "walk-forward residual std; true peak-to-trough drawdown along point path from last disclosed NAV",
    }
    return {
        "model_key": "qlib_lgbm",
        "model_version": MODEL_VERSION,
        "model_params": evaluation["params"],
        "forecasts": forecasts,
        "evaluation": evaluation,
        "risk": risk,
        "nav_basis": points[-1].get("nav_basis", "unit_nav"),
    }
