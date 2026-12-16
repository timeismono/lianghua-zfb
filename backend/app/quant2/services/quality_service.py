from __future__ import annotations
from datetime import date, timedelta
from decimal import Decimal
from ..providers.base import NavRecord, valid_fund_code

PASS, WARNING, INVALID, STALE, UNKNOWN = "PASS", "WARNING", "INVALID", "STALE", "UNKNOWN"
JUMP_PCT = Decimal("30")  # single-day unit-nav jump beyond this is flagged, not dropped silently

def check_nav_series(code: str, rows: list[NavRecord], today: date | None = None) -> list[dict]:
    """Returns quality findings; INVALID rows must not enter quant use."""
    today = today or date.today()
    findings = []
    if not valid_fund_code(code):
        findings.append({"entity_key": code, "check": "fund_code", "status": INVALID,
                         "detail": "fund code must be 6 digits"})
    seen = set(); prev = None
    for r in sorted(rows, key=lambda x: x.nav_date):
        key = f"{code}:{r.nav_date.isoformat()}"
        if r.nav_date in seen:
            findings.append({"entity_key": key, "check": "duplicate", "status": WARNING, "detail": "duplicate nav date"})
        seen.add(r.nav_date)
        if r.unit_nav is None or r.unit_nav <= 0:
            findings.append({"entity_key": key, "check": "nav_positive", "status": INVALID, "detail": "unit_nav <= 0"})
        if r.nav_date > today:
            findings.append({"entity_key": key, "check": "future_date", "status": INVALID, "detail": "nav date in future (backfill/leakage guard)"})
        if r.accumulated_nav is not None and r.unit_nav and r.accumulated_nav < r.unit_nav * Decimal("0.5"):
            findings.append({"entity_key": key, "check": "accumulated_vs_unit", "status": WARNING,
                             "detail": "accumulated nav far below unit nav; possible A/C mix-up"})
        if prev is not None and prev.unit_nav and r.unit_nav:
            jump = abs(r.unit_nav / prev.unit_nav - 1) * 100
            if jump > JUMP_PCT:
                findings.append({"entity_key": key, "check": "abnormal_jump", "status": WARNING,
                                 "detail": f"single-step jump {jump:.1f}%"})
        prev = r
    if rows:
        latest = max(r.nav_date for r in rows)
        if latest < today - timedelta(days=14):
            findings.append({"entity_key": code, "check": "stale", "status": STALE,
                             "detail": f"latest nav {latest} older than 14 days"})
    return findings

def row_status(findings: list[dict], entity_key: str) -> str:
    rel = [f["status"] for f in findings if f["entity_key"] == entity_key]
    for s in (INVALID, WARNING, STALE):
        if s in rel: return s
    return PASS
