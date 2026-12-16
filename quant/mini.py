"""Q03: Amazon Chronos-3 Mini, local weights only.

- Weights are read from CHRONOS_MODEL_DIR (default /models/mini, the
  read-only compose bind mount). No download, no remote code, no online
  fallback: HF_HUB_OFFLINE/TRANSFORMERS_OFFLINE are forced on.
- Both pinned files must match their SHA256 and must not be symlinks;
  anything else fails as inference_unavailable before any loading.
- predict_quantiles is called with cross_learning=False so batch series
  never leak information into each other.
- Pretraining cutoff (2025-01-15 per the model card) means backtests over
  earlier windows are not strictly out-of-sample; evaluation says so.
"""
import hashlib
import math
import os
import time
from pathlib import Path

from validate import MAX_BATCH, parse_request, parse_series, path_max_drawdown

MODEL_VERSION = "chronos-3-mini@5cb6b99"
PINNED_REVISION = "5cb6b99d5bc3d8c2817dd54045e683835aba4746"
EXPECTED_SHA256 = {
    "config.json": "3cef5aa4c2a8621292c12b2918b43a817a303efca30af38859726c4245a7b014",
    "model.safetensors": "dc42c2b3f18cfac3838af76fc325a54a88ddf44b170268a80f719b133504ca4c",
}
QUANTILES = [0.1, 0.5, 0.9]
_pipeline = None


def model_dir() -> Path:
    return Path(os.environ.get("CHRONOS_MODEL_DIR", "/models/mini"))


def verify_weights(directory=None) -> Path:
    directory = Path(directory) if directory is not None else model_dir()
    if directory.is_symlink() or not directory.is_dir():
        raise RuntimeError("inference_unavailable: Chronos model directory missing or symlinked")
    for name, expected in EXPECTED_SHA256.items():
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise RuntimeError(f"inference_unavailable: Chronos weight file missing/symlinked: {name}")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise RuntimeError(f"inference_unavailable: Chronos SHA256 mismatch for {name}")
    return directory


def _load_pipeline():
    global _pipeline
    if _pipeline is not None:
        return _pipeline
    directory = verify_weights()
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    try:
        from chronos import Chronos3Pipeline
    except Exception as exc:
        raise RuntimeError(
            f"inference_unavailable: chronos-forecasting not importable ({type(exc).__name__})"
        ) from None
    try:
        _pipeline = Chronos3Pipeline.from_pretrained(
            str(directory), device_map="cpu", trust_remote_code=False)
    except Exception as exc:
        raise RuntimeError(
            f"inference_unavailable: Chronos local load failed ({type(exc).__name__})"
        ) from None
    return _pipeline


def _to_rows(quantiles, batch, horizon):
    """Normalise tensor/list output to [batch][horizon][3] floats."""
    if isinstance(quantiles, tuple):  # (quantiles, mean) in some versions
        quantiles = quantiles[0]
    if hasattr(quantiles, "detach"):
        quantiles = quantiles.detach().cpu().tolist()
    if not isinstance(quantiles, list) or len(quantiles) != batch:
        raise RuntimeError("inference_unavailable: Chronos output batch mismatch")
    rows = []
    for series_rows in quantiles:
        if hasattr(series_rows, "detach"):
            series_rows = series_rows.detach().cpu().tolist()
        # Chronos-3 returns (n_variates=1, horizon, levels) per series.
        if isinstance(series_rows, list) and len(series_rows) == 1 \
                and isinstance(series_rows[0], list) and len(series_rows[0]) == horizon \
                and series_rows[0] and isinstance(series_rows[0][0], (list, tuple)):
            series_rows = series_rows[0]
        if not isinstance(series_rows, list) or len(series_rows) != horizon:
            raise RuntimeError("inference_unavailable: Chronos output horizon mismatch")
        cleaned = []
        for item in series_rows:
            if isinstance(item, (int, float)):
                item = [item, item, item]
            if not isinstance(item, (list, tuple)) or len(item) != len(QUANTILES):
                raise RuntimeError("inference_unavailable: Chronos quantile shape invalid")
            values = [float(v) for v in item]
            if any(not math.isfinite(v) or v <= 0 for v in values):
                raise RuntimeError("inference_unavailable: Chronos quantile not positive/finite")
            if values != sorted(values):
                raise RuntimeError("inference_unavailable: Chronos quantiles out of order")
            cleaned.append(values)
        rows.append(cleaned)
    return rows


def _forecast_batch(pipeline, contexts, horizon):
    started = time.monotonic()
    try:
        # Chronos-3 expects list-of-dicts (or tensors), not raw float lists.
        inputs = [{"target": context} for context in contexts]
        quantiles = pipeline.predict_quantiles(
            inputs, prediction_length=horizon, quantile_levels=QUANTILES,
            cross_learning=False)
    except TypeError as exc:
        # Signature drift must never silently enable cross-learning.
        raise RuntimeError(
            "inference_unavailable: Chronos predict_quantiles signature unsupported") from exc
    elapsed_ms = round(1000 * (time.monotonic() - started), 2)
    return _to_rows(quantiles, len(contexts), horizon), elapsed_ms


def _result_for(points, rows):
    last_nav = points[-1].get("nav_value", points[-1]["unit_nav"])
    forecasts = [{
        "step": step,
        "point_value": q50,
        "q10": q10, "q50": q50, "q90": q90,
    } for step, (q10, q50, q90) in enumerate(rows, start=1)]
    risk = {
        "quantile_width_last": rows[-1][2] - rows[-1][0],
        "quantile_width_ratio_last": (rows[-1][2] - rows[-1][0]) / rows[-1][1],
        "forecast_max_drawdown_q10": path_max_drawdown(last_nav, [r[0] for r in rows]),
        "return_trend_horizon": rows[-1][1] / last_nav - 1.0,
        "basis": "true peak-to-trough drawdown along q10 path from last disclosed NAV",
    }
    return forecasts, risk


def pinball_loss(actual, quantile_value, tau):
    """Pinball (quantile) loss for one actual/quantile pair."""
    if not 0 < tau < 1:
        raise ValueError("tau must be in (0, 1)")
    diff = actual - quantile_value
    return max(tau * diff, (tau - 1) * diff)


def score_quantiles(actuals, rows):
    """Score q10/q50/q90 rows against realised values.

    rows: iterable of (q10, q50, q90) aligned with actuals. CRPS is
    approximated by 2 * mean pinball over the available quantile levels
    (the standard quantile-integral approximation; with only 3 levels it
    is coarse and labelled as an approximation, not exact CRPS).
    """
    actuals, rows = list(actuals), [tuple(r) for r in rows]
    if not actuals or len(actuals) != len(rows):
        raise ValueError("actuals and rows must be non-empty and aligned")
    per_tau = {}
    for tau, idx in zip(QUANTILES, range(3)):
        per_tau[f"pinball_q{int(tau * 100)}"] = sum(
            pinball_loss(a, r[idx], tau) for a, r in zip(actuals, rows)) / len(actuals)
    return {**per_tau,
            "crps_approx": 2 * sum(per_tau.values()) / len(per_tau),
            "samples": len(actuals),
            "note": "CRPS approximated from 3 quantile levels via pinball integral"}


def predict(request):
    parsed = parse_request(request, min_points=32)
    horizon, cadence = parsed["horizon"], parsed["cadence"]
    groups = [(parsed["points"], None)]
    batch = request.get("series_batch")
    if batch is not None:
        if not isinstance(batch, list) or not 1 <= len(batch) <= MAX_BATCH:
            raise ValueError(f"series_batch must contain 1..{MAX_BATCH} series")
        groups = []
        for item in batch:
            if not isinstance(item, dict):
                raise ValueError("series_batch item must be an object")
            groups.append((parse_series(item.get("series"), cadence, 32, "series_batch"), item))
    contexts = [[p.get("nav_value", p["unit_nav"]) for p in points] for points, _ in groups]
    pipeline = _load_pipeline()
    rows, elapsed_ms = _forecast_batch(pipeline, contexts, horizon)
    results = []
    for (points, item), series_rows in zip(groups, rows):
        forecasts, risk = _result_for(points, series_rows)
        results.append({
            "fund_id": points[0]["fund_id"],
            "share_class": points[0]["share_class"],
            "forecasts": forecasts,
            "risk": risk,
        })
    first = results[0]
    return {
        "model_key": "chronos3_mini",
        "model_version": MODEL_VERSION,
        "model_params": {"revision": PINNED_REVISION, "quantiles": QUANTILES,
                         "cross_learning": False, "device": "cpu"},
        "artifact_sha256": EXPECTED_SHA256["model.safetensors"],
        "forecasts": first["forecasts"],
        "batch_results": results,
        "evaluation": {
            "note": "zero-shot; pretraining cutoff 2025-01-15, historical "
                    "backtests are not claimed strictly out-of-sample",
            "batch_size": len(results),
            "nav_basis": groups[0][0][-1].get("nav_basis", "unit_nav"),
            "quantile_scoring": "pinball/CRPS via score_quantiles when actuals exist",
        },
        "risk": first["risk"],
        "nav_basis": groups[0][0][-1].get("nav_basis", "unit_nav"),
        "elapsed_ms": elapsed_ms,
    }
