"""Read only explicitly authorised, timestamped CN observations."""
import os
from datetime import timezone
from statistics import median

from sqlalchemy import select

from app.api.daily_quotes import Daily, CST
from app.models import DailyQuote, Fund


def allowed(key, value):
    entries = {entry.strip() for entry in os.getenv(key, "").split(",") if entry.strip()}
    return bool(value and value in entries)


def series(db, fund_id, cutoff, cadence):
    if cadence not in ("daily", "weekly", "monthly"):
        raise ValueError("unsupported cadence")
    if cutoff is None or cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("cutoff must be timezone-aware")
    fund = db.get(Fund, fund_id)
    if not fund or fund.market != "CN" or not allowed("QUANT_FUNDS", fund_id):
        raise ValueError("unauthorised fund")
    rows = db.scalars(select(DailyQuote).where(
        DailyQuote.market == fund.market, DailyQuote.code == fund.code,
        DailyQuote.share_class == fund.share_class, DailyQuote.kind == "nav",
        DailyQuote.day <= cutoff.astimezone(CST).date()
    ).order_by(DailyQuote.day.desc()).limit(2000)).all()
    return adapt(fund, reversed(rows), cutoff, cadence)


def adapt(fund, rows, cutoff, cadence):
    low, high, limit = {"daily": (1, 2, 12), "weekly": (5, 9, 11),
                        "monthly": (25, 35, 40)}[cadence]
    points, gaps = [], []
    prev = None
    for row in rows:
        q = Daily.model_validate(row.payload)
        if (q.market, q.code, q.share_class, q.date, q.kind) != (
                fund.market, fund.code, fund.share_class, row.day, "nav"):
            raise ValueError("identity mismatch")
        if not allowed("QUANT_SOURCES", q.source) or q.available_at is None:
            raise ValueError("source or disclosure time missing")
        if q.available_at >= cutoff:  # C01 strict PIT: ==cutoff excluded
            continue
        lag = (q.available_at.astimezone(CST).date() - q.date).days
        if lag < 0:
            raise ValueError("premature disclosure")
        flags = ["delayed"] if lag > 1 else []
        if prev:
            gap = (q.date - prev.date).days
            if gap <= 0 or gap > limit or q.available_at <= prev.available_at:
                raise ValueError("duplicate, gap or nonchronological disclosure")
            # Extreme-jump gate on total return when accumulated NAV is
            # present on both days: a distribution day (unit drops,
            # accumulated flat) is not a crash. Implied distribution
            # dist = d(accumulated) - d(unit).
            if q.accumulated_nav is not None and prev.accumulated_nav is not None:
                dist = (q.accumulated_nav - prev.accumulated_nav) - (q.value - prev.value)
                step = float((q.value + max(dist, 0)) / prev.value)
            else:
                step = float(q.value / prev.value)
            if abs(step - 1) > .5:
                raise ValueError("verify extreme NAV")
            gaps.append(gap)
            if gap > high:
                flags.append("possible_gap")
        points.append(dict(fund_id=fund.id, share_class=q.share_class,
                           nav_date=q.date.isoformat(),
                           available_at=q.available_at.astimezone(timezone.utc).isoformat(),
                           unit_nav=str(q.value), accumulated_nav=str(q.accumulated_nav) if q.accumulated_nav is not None else None,
                           source=q.source, quality_status=",".join(flags) or "ok"))
        prev = q
    # Label the return basis honestly: total_return only when every
    # point carries accumulated NAV with sane implied distributions.
    basis = "unit_nav"
    if points and all(p["accumulated_nav"] is not None for p in points):
        sane = True
        for a, b in zip(points, points[1:]):
            dist = (float(b["accumulated_nav"]) - float(a["accumulated_nav"])) \
                - (float(b["unit_nav"]) - float(a["unit_nav"]))
            if dist < -1e-9:
                sane = False
                break
        basis = "total_return" if sane else "unit_nav"
    for point in points:
        point["nav_basis"] = basis
    if len(points) < 32 or not low <= median(gaps) <= high:
        raise ValueError("history too short or frequency mismatch")
    if (cutoff.astimezone(CST).date() - prev.date).days > limit:
        raise ValueError("stale history")
    return points
