"""Shared worker-side request validation. Fail closed, never fabricate data.

A series point is the quant_data adapter output:
{fund_id, share_class, nav_date, available_at, unit_nav, accumulated_nav,
 source, quality_status}. Workers re-validate everything because the payload
crosses a process boundary.
"""
import math
from datetime import datetime
from statistics import median

CADENCE_GAPS = {"daily": (1, 2, 12), "weekly": (5, 9, 11), "monthly": (25, 35, 40)}
MAX_POINTS = 2000
MAX_BATCH = 32


def _parse_time(value, field):
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{field} must be an ISO timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return parsed


def parse_series(raw, cadence="daily", min_points=32, field="series"):
    if cadence not in CADENCE_GAPS:
        raise ValueError("unsupported cadence")
    if not isinstance(raw, list) or not min_points <= len(raw) <= MAX_POINTS:
        raise ValueError(f"{field} length must be {min_points}..{MAX_POINTS}")
    low, high, limit = CADENCE_GAPS[cadence]
    points, gaps = [], []
    previous = None
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError(f"{field} point must be an object")
        try:
            nav = float(item["unit_nav"])
            nav_date = datetime.fromisoformat(str(item["nav_date"])).date()
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"{field} point has invalid nav_date/unit_nav") from None
        if not math.isfinite(nav) or nav <= 0:
            raise ValueError(f"{field} unit_nav must be positive and finite")
        available_at = _parse_time(item.get("available_at"), "available_at")
        accumulated = item.get("accumulated_nav")
        if accumulated is not None:
            try:
                accumulated = float(accumulated)
            except (TypeError, ValueError):
                accumulated = None
            if accumulated is not None and (not math.isfinite(accumulated) or accumulated <= 0):
                accumulated = None
        if previous is not None:
            gap = (nav_date - previous[0]).days
            if gap <= 0 or gap > limit or available_at <= previous[1]:
                raise ValueError(f"{field} duplicate, gap or nonchronological disclosure")
            gaps.append(gap)
        points.append({
            "fund_id": str(item.get("fund_id", "")),
            "share_class": str(item.get("share_class", "")),
            "nav_date": nav_date,
            "available_at": available_at,
            "unit_nav": nav,
            "accumulated_nav": accumulated,
        })
        previous = (nav_date, available_at, nav)
    if gaps and not low <= median(gaps) <= high:
        raise ValueError(f"{field} frequency does not match cadence")
    identities = {(p["fund_id"], p["share_class"]) for p in points}
    if len(identities) != 1:
        raise ValueError(f"{field} mixes funds or share classes")
    _apply_nav_basis(points, field)
    return points


def _apply_nav_basis(points, field):
    """Total-return basis when accumulated_nav is complete and sane.

    accumulated_nav = unit_nav + cumulative distributions, so the implied
    distribution on day t is d(acc)-d(unit) and the total return is
    (unit_t + dist_t)/unit_{t-1} - 1. A dividend day (unit drops,
    accumulated flat) then shows ~0 return instead of a fake crash.
    The adjusted series is scaled so its last value equals the last
    unit_nav, keeping forecasts in unit-NAV units. Any missing/invalid
    accumulated value or materially negative implied distribution falls
    back to unit_nav; the basis is labelled on every point, never hidden.
    The extreme-jump gate runs on the chosen basis either way.
    """
    values, basis = None, "unit_nav"
    if all(p["accumulated_nav"] is not None for p in points):
        index = [1.0]
        sane = True
        for prev, cur in zip(points, points[1:]):
            dist = (cur["accumulated_nav"] - prev["accumulated_nav"]) \
                - (cur["unit_nav"] - prev["unit_nav"])
            if dist < -1e-9:
                sane = False
                break
            step = (cur["unit_nav"] + max(dist, 0.0)) / prev["unit_nav"]
            if not math.isfinite(step) or step <= 0:
                sane = False
                break
            index.append(index[-1] * step)
        if sane:
            scale = points[-1]["unit_nav"] / index[-1]
            values = [v * scale for v in index]
            basis = "total_return"
    if values is None:
        values = [p["unit_nav"] for p in points]
    for prev, cur in zip(values, values[1:]):
        if abs(cur / prev - 1) > 0.5:
            raise ValueError(f"{field} extreme NAV jump needs verification")
    for point, value in zip(points, values):
        point["nav_value"] = value
        point["nav_basis"] = basis


def parse_benchmark(raw, cutoff):
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_POINTS:
        raise ValueError("benchmark_series too large")
    points, previous = [], None
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("benchmark point must be an object")
        try:
            value = float(item["value"])
            observed = datetime.fromisoformat(str(item["observation_date"])).date()
        except (KeyError, TypeError, ValueError):
            raise ValueError("benchmark point invalid") from None
        available_at = _parse_time(item.get("available_at"), "available_at")
        if not math.isfinite(value) or value <= 0:
            raise ValueError("benchmark value must be positive and finite")
        if cutoff is not None and available_at > cutoff:
            raise ValueError("benchmark point disclosed after cutoff")
        if previous is not None and (observed <= previous[0] or available_at <= previous[1]):
            raise ValueError("benchmark duplicate or nonchronological")
        points.append({"observation_date": observed, "available_at": available_at,
                       "value": value})
        previous = (observed, available_at)
    return points


def parse_request(request, min_points=32):
    if not isinstance(request, dict):
        raise ValueError("request must be an object")
    horizon = request.get("horizon", 20)
    if isinstance(horizon, bool) or not isinstance(horizon, int) or not 1 <= horizon <= 60:
        raise ValueError("horizon must be an integer in 1..60")
    cadence = request.get("cadence", "daily")
    cutoff = _parse_time(request["cutoff_at"], "cutoff_at") if request.get("cutoff_at") else None
    params = request.get("params") or {}
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    seed = params.get("seed", 42)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2_147_483_647:
        raise ValueError("seed out of range")
    points = parse_series(request.get("series"), cadence, min_points)
    if cutoff is not None and points[-1]["available_at"] > cutoff:
        raise ValueError("series disclosed after cutoff")
    benchmark = parse_benchmark(request.get("benchmark_series"), cutoff)
    return {
        "horizon": horizon,
        "cadence": cadence,
        "cutoff": cutoff,
        "seed": seed,
        "job_type": request.get("job_type", "forecast"),
        "points": points,
        "benchmark": benchmark,
    }


def path_max_drawdown(start, path):
    """True peak-to-trough drawdown along start+path (<= 0).

    Unlike min(path)/start-1, a rise-then-fall path reports the fall
    from the intervening peak, which is the standard definition.
    """
    peak, worst = start, 0.0
    for value in path:
        peak = max(peak, value)
        worst = min(worst, value / peak - 1.0)
    return worst
