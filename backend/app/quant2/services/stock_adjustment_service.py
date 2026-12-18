"""D02-B03 stock unadjusted daily + adjustment-factor PIT foundation.

Frozen A02 rules (same style as B01/B02):
- Stock identity is MARKET:CODE; bare symbol is not an identity and
  cross-market collisions stay distinct. UNKNOWN market rejected.
- Adjustment bases NONE/FORWARD/BACKWARD/UNKNOWN are separate logical
  series. Only NONE (unadjusted) bars plus raw cumulative factors feed
  PIT adjustment maths; a currently-downloaded forward-adjusted series
  is never used directly for historical backtests.
- Raw factor convention CUMULATIVE: backward-adjusted price =
  raw * factor; PIT return [t1,t2] = (P2*f2)/(P1*f1) - 1 with only
  bars/factors available strictly before the cutoff. Missing factor
  is MISSING, never defaulted to 1; UNKNOWN convention or UNVERIFIED
  factors never generate a formal research series. A ratio
  reverse-derived from forward/backward prices is never a verified
  raw factor.
- Append-only versions; identical re-collection idempotent against
  the latest same-source version only (A->B->A retained); revisions
  carry their own available_at and never inherit. Future corporate
  actions/factors never change an old cutoff's result; time-illegal
  values are cleared from outputs, not merely blocked.
- Legacy quant2_stock_daily is retained untouched, never upgraded.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (Quant2StockAdjustFactor, Quant2StockCollectionRun,
                        Quant2StockDailyVersion)
from app.quant2.security_identity import normalize_security
from app.quant2.services.calendar_service import encode_source_record_id
from app.quant2.services.fund_foundation_service import _hash
from app.quant2.services.index_foundation_service import (
    bars_agreement_detail, market_close_available, upstream_of)

SHANGHAI = ZoneInfo("Asia/Shanghai")
VALID_QUALITY = ("PASS", "WARNING")
ADJUSTMENTS = ("NONE", "FORWARD", "BACKWARD", "UNKNOWN")
MAINLAND_MARKETS = ("CN_SH", "CN_SZ", "CN_BJ")
TIMELY_WINDOW_DAYS = 2
FACTOR_CONVENTIONS = ("CUMULATIVE", "UNKNOWN")
EVENT_TYPES = ("BASELINE", "DIVIDEND", "BONUS", "SPLIT", "RIGHTS",
               "COMBINED", "UNKNOWN")

SOURCE_INTERFACES = {
    "akshare_em": {"interface": "stock_zh_a_hist_em", "provider": "em",
                   "fields": "日期/开盘/收盘/最高/最低/成交量/成交额/涨跌幅",
                   "volume_unit": "UNKNOWN", "amount_unit": "UNKNOWN",
                   "adjustment": "NONE", "markets": ("CN_SH", "CN_SZ"),
                   "currency": "CNY",
                   "upstream_authorisation": "UNVERIFIED"},
    "akshare_sina": {"interface": "stock_zh_a_hist_sina",
                     "provider": "sina",
                     "fields": "date/open/high/low/close/volume/amount",
                     "volume_unit": "SHARES", "amount_unit": "CNY",
                     "adjustment": "NONE", "markets": ("CN_SH", "CN_SZ"),
                     "currency": "CNY",
                     "upstream_authorisation": "UNVERIFIED"},
    # D02-B05 candidate: tencent via AKShare. Probe 2026-12-18 timed
    # out (proxy.finance.qq.com read timeout); units therefore stay
    # UNKNOWN until a successful evidenced collection registers them.
    "akshare_tx": {"interface": "stock_zh_a_hist_tx",
                   "provider": "tencent",
                   "fields": "date/open/high/low/close/volume/amount",
                   "volume_unit": "UNKNOWN", "amount_unit": "UNKNOWN",
                   "adjustment": "NONE", "markets": ("CN_SH", "CN_SZ"),
                   "currency": "CNY",
                   "upstream_authorisation": "UNVERIFIED"},
    "baostock": {"interface": "query_history_k_data_plus",
                 "provider": "baostock",
                 "fields": "date/open/high/low/close/volume/amount",
                 "volume_unit": "UNKNOWN", "amount_unit": "UNKNOWN",
                 "adjustment": "NONE", "markets": ("CN_SH", "CN_SZ"),
                 "currency": "CNY",
                 "upstream_authorisation": "UNVERIFIED"},
}


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def parse_stock_identity(security_id: str) -> tuple[str, str]:
    raw = (security_id or "").strip().upper()
    if ":" not in raw:
        raise ValueError(
            "stock identity requires qualified MARKET:CODE, bare code "
            f"rejected: {security_id!r}")
    ident = normalize_security(raw)
    if ident is None or ident.market == "UNKNOWN" \
            or ident.security_id != raw:
        raise ValueError(f"invalid stock security identity: {security_id!r}")
    return ident.market, ident.code


def daily_record_id(security_id, trade_date, adjustment):
    return encode_source_record_id(
        ["stock_daily", security_id, trade_date.isoformat(), adjustment])


def factor_record_id(security_id, effective_date):
    return encode_source_record_id(
        ["stock_adjust_factor", security_id, effective_date.isoformat()])


def _next_version(existing) -> str:
    seq = [int(m.group(1)) for v in existing
           if (m := re.fullmatch(r"v(\d+)", v or ""))]
    return f"v{max(seq, default=0) + 1}"


def _finite(v) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


# --- 1. append-only unadjusted daily versions --------------------------------
def _bar_payload(security_id, r, adjustment, currency):
    payload = {"security_id": security_id, "trade_date": r["trade_date"],
               "open": r.get("open"), "high": r.get("high"),
               "low": r.get("low"), "close": r.get("close"),
               "volume": r.get("volume"), "amount": r.get("amount"),
               "change_pct": r.get("change_pct"), "currency": currency,
               "adjustment": adjustment}
    # Reported-precision evidence is part of the versioned claim:
    # adding/changing it is a new version, never a silent duplicate.
    # Absent evidence keeps the historical payload shape/hash.
    if r.get("reported_precision"):
        payload["reported_precision"] = r["reported_precision"]
    return payload


def _ohlc_valid(r) -> str | None:
    vals = [_finite(r.get(k)) for k in ("open", "high", "low", "close")]
    if any(v is None for v in vals):
        return "missing/non-finite OHLC field"
    o, h, lo, c = vals
    if min(o, h, lo, c) <= 0:
        return "non-positive price"
    if h < max(o, c, lo) or lo > min(o, c, h):
        return "OHLC ordering violated"
    for k in ("volume", "amount"):
        if r.get(k) is not None:
            v = _finite(r[k])
            if v is None or v < 0:
                return f"invalid {k}"
    return None


def ingest_stock_daily(db: Session, security_id: str, rows: list[dict], *,
                       source: str, fetched_at: datetime | None,
                       adjustment: str = "UNKNOWN", currency: str = "CNY",
                       volume_unit: str = "UNKNOWN",
                       amount_unit: str = "UNKNOWN",
                       collection_run_id: str | None = None) -> dict:
    """Append-only ingest; evidence classes mirror B02. A final mainland
    bar fetched before market close is time leakage and rejects the
    whole batch before any write (never silently downgraded)."""
    market, code = parse_stock_identity(security_id)
    if adjustment not in ADJUSTMENTS:
        raise ValueError(f"adjustment must be one of {ADJUSTMENTS}")
    currency = (currency or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{3}", currency) or currency == "UNKNOWN":
        raise ValueError("currency must be a verified 3-letter code")
    meta = SOURCE_INTERFACES.get(source)
    if meta is not None:
        if market not in meta["markets"]:
            raise ValueError(
                f"provider {source} verified markets {meta['markets']} "
                f"do not include {market}; collection refused/isolated")
        if currency != meta["currency"]:
            raise ValueError(
                f"provider {source} verified currency "
                f"{meta['currency']} != {currency}; refused")
        if adjustment != meta["adjustment"]:
            raise ValueError(
                f"provider {source} verified adjustment "
                f"{meta['adjustment']} != {adjustment}; refused "
                "(basis must not be relabelled)")
    fetched = _aware(fetched_at) if fetched_at else None
    if fetched is not None and market in MAINLAND_MARKETS:
        for r in rows:
            if fetched < market_close_available(r["trade_date"]):
                raise ValueError(
                    "time leakage: final daily bar fetched before market "
                    f"close for {r['trade_date']}; whole batch rejected")
    stats = {"inserted": 0, "duplicates": 0, "revisions": 0,
             "quarantined": 0, "invalid": 0, "by_evidence": {}}
    for r in rows:
        td = r["trade_date"]
        ph = _hash(_bar_payload(security_id, r, adjustment, currency))
        srid = daily_record_id(security_id, td, adjustment)
        existing = db.scalars(select(Quant2StockDailyVersion).where(
            Quant2StockDailyVersion.source == source,
            Quant2StockDailyVersion.source_record_id == srid)
            .order_by(Quant2StockDailyVersion.created_at,
                      Quant2StockDailyVersion.id)).all()
        latest = existing[-1] if existing else None
        if latest is not None and latest.raw_payload_hash == ph:
            stats["duplicates"] += 1
            continue
        is_revision = latest is not None
        problem = _ohlc_valid(r)
        if fetched is None or source in ("", "unknown"):
            evidence, basis, level, avail, quality = (
                "D_UNKNOWN", "UNKNOWN", "D", None, "QUARANTINED")
            detail = {"reason": "no source/observation-time evidence"}
        elif is_revision:
            evidence, basis, level, avail, quality = (
                "REVISION", "FIRST_OBSERVED", "A", fetched, "WARNING")
            detail = {"reason": "changed payload after first observation"}
        elif market in MAINLAND_MARKETS and fetched < datetime.combine(
                td + timedelta(days=TIMELY_WINDOW_DAYS), time(0, 0),
                tzinfo=SHANGHAI).astimezone(timezone.utc):
            evidence, basis, level, avail, quality = (
                "ORIGINAL_RULE", "MARKET_CLOSE", "A",
                market_close_available(td), "PASS")
            detail = {"stability_evidence": "timely_observation"}
        elif market not in MAINLAND_MARKETS:
            evidence, basis, level, avail, quality = (
                "BACKFILL_UNVERIFIED", "FIRST_OBSERVED", "B",
                fetched, "WARNING")
            detail = {"reason": "overseas market: mainland 16:00 rule "
                                "never reused; first-observed only"}
        else:
            evidence, basis, level, avail, quality = (
                "BACKFILL_UNVERIFIED", "BACKFILL_FIRST_OBSERVED", "B",
                fetched, "WARNING")
            detail = {"reason": "backfill; original vs pre-observation "
                                "revision indistinguishable"}
        if r.get("reported_precision"):
            detail = {**detail,
                      "reported_precision": r["reported_precision"]}
        if problem:
            quality = "INVALID"
            detail = {**detail, "ohlc_problem": problem}
            stats["invalid"] += 1
        if quality == "QUARANTINED":
            stats["quarantined"] += 1
        if is_revision:
            stats["revisions"] += 1
        stats["by_evidence"][evidence] = \
            stats["by_evidence"].get(evidence, 0) + 1
        db.add(Quant2StockDailyVersion(
            security_id=security_id, market=market, code=code,
            trade_date=td, open=r.get("open"), high=r.get("high"),
            low=r.get("low"), close=r.get("close"),
            volume=r.get("volume"), volume_unit=volume_unit,
            amount=r.get("amount"), amount_unit=amount_unit,
            change_pct=r.get("change_pct"), currency=currency,
            adjustment=adjustment, source=source, source_record_id=srid,
            version=_next_version([e.version for e in existing]),
            raw_payload_hash=ph, fetched_at=fetched, available_at=avail,
            available_at_basis=basis, basis_level=level,
            evidence_class=evidence, is_revision=is_revision,
            quality_status=quality, quality_detail=problem,
            collection_run_id=collection_run_id, detail=detail))
        stats["inserted"] += 1
        db.flush()
    db.commit()
    return stats


def _select_date(td: date, rows: list) -> dict:
    by_source: dict[str, list] = {}
    for r in rows:
        by_source.setdefault(r.source, []).append(r)
    winners = []
    for source in sorted(by_source):
        items = by_source[source]
        top_avail = max(_aware(r.available_at) for r in items)
        top = [r for r in items if _aware(r.available_at) == top_avail]
        if len({r.raw_payload_hash for r in top}) > 1:
            return {"conflict": {"trade_date": str(td),
                                 "reason": "DATA_SOURCE_CONFLICT",
                                 "detail": "same-time differing versions",
                                 "sources": sorted(by_source)}}
        winners.append(sorted(top, key=lambda r: r.id)[0])
    if len({w.currency for w in winners}) > 1 or \
            len({w.adjustment for w in winners}) > 1:
        return {"conflict": {"trade_date": str(td),
                             "reason": "DATA_SOURCE_CONFLICT",
                             "detail": "currency/adjustment mismatch",
                             "sources": sorted(w.source for w in winners)}}
    detail = bars_agreement_detail(winners) if len(winners) > 1 else {
        "status": "SINGLE_SOURCE", "compared_fields": [],
        "incomparable_fields": [], "conflict_fields": []}
    if len(winners) > 1 and detail["status"] == "CONFLICT":
        return {"conflict": {"trade_date": str(td),
                             "reason": "DATA_SOURCE_CONFLICT",
                             "sources": sorted(w.source for w in winners),
                             "conflict_fields": detail["conflict_fields"]}}
    winners.sort(key=lambda w: (w.source, w.id))
    return {"item": {"row": winners[0],
                     "sources": sorted(w.source for w in winners),
                     "cross_source_status": detail["status"]
                     if len(winners) > 1 else "SINGLE_SOURCE",
                     "compared_fields": detail["compared_fields"],
                     "incomparable_fields": detail["incomparable_fields"],
                     "conflict_fields": detail["conflict_fields"]}}


def stock_pit(db: Session, security_id: str, cutoff: datetime, *,
              adjustment: str = "NONE",
              start: date | None = None, end: date | None = None) -> dict:
    """Production PIT selection for one adjustment basis: A/B, valid
    quality, strict available_at < cutoff; other bases never
    substituted; missing reported, never future-filled."""
    parse_stock_identity(security_id)
    if adjustment not in ADJUSTMENTS:
        raise ValueError(f"adjustment must be one of {ADJUSTMENTS}")
    cutoff = _aware(cutoff)
    q = select(Quant2StockDailyVersion).where(
        Quant2StockDailyVersion.security_id == security_id)
    if start:
        q = q.where(Quant2StockDailyVersion.trade_date >= start)
    if end:
        q = q.where(Quant2StockDailyVersion.trade_date <= end)
    by_date: dict[date, list] = {}
    other_basis_dates: set[date] = set()
    for r in db.scalars(q).all():
        if r.quality_status not in VALID_QUALITY \
                or r.basis_level not in ("A", "B"):
            continue
        if r.available_at is None or not _aware(r.available_at) < cutoff:
            continue
        if r.adjustment != adjustment:
            other_basis_dates.add(r.trade_date)
            continue
        by_date.setdefault(r.trade_date, []).append(r)
    items, conflicts = [], []
    for td in sorted(by_date):
        out = _select_date(td, by_date[td])
        if "item" in out:
            items.append(out["item"])
        else:
            conflicts.append(out["conflict"])
    missing = []
    if start is not None and end is not None and end >= start:
        selected = {i["row"].trade_date for i in items}
        conflicted = {date.fromisoformat(c["trade_date"])
                      for c in conflicts}
        cur = start
        while cur <= end:
            if cur not in selected and cur not in conflicted:
                missing.append({
                    "trade_date": str(cur), "status": "MISSING",
                    "reason": "ADJUSTMENT_ONLY" if cur in other_basis_dates
                    else "NO_VERSION_AVAILABLE_BEFORE_CUTOFF",
                    "calendar_status": "UNKNOWN"})
            cur += timedelta(days=1)
    return {"security_id": security_id, "adjustment": adjustment,
            "cutoff": cutoff.isoformat(), "items": items,
            "conflicts": conflicts, "missing": missing,
            "research_eligible": bool(items) and not conflicts
            and adjustment == "NONE",
            "research_blocker": (None if adjustment == "NONE" else
                                 "ADJUSTED_SERIES_NOT_PIT_RESEARCH_INPUT")}


# --- 2. raw adjustment-factor versions ---------------------------------------
def ingest_adjust_factors(db: Session, security_id: str,
                          rows: list[dict], *, source: str,
                          fetched_at: datetime | None,
                          factor_convention: str = "UNKNOWN",
                          verification_status: str = "UNVERIFIED",
                          collection_run_id: str | None = None) -> dict:
    """Append raw factor claims. Only a registered, verified source may
    pass verification_status='VERIFIED' with CUMULATIVE convention;
    anything else is diagnostic. Invalid factor values are retained
    quarantined with raw text, never coerced. A factor effective in
    the future relative to observation with no disclosure evidence is
    time leakage for the batch only when claimed timely; historical
    backfill is B first-observed, never backdated to the ex-date."""
    market, code = parse_stock_identity(security_id)
    if factor_convention not in FACTOR_CONVENTIONS:
        raise ValueError(f"factor_convention must be {FACTOR_CONVENTIONS}")
    if verification_status not in ("VERIFIED", "UNVERIFIED",
                                   "QUARANTINED"):
        raise ValueError("verification_status invalid")
    if verification_status == "VERIFIED" and factor_convention != "CUMULATIVE":
        raise ValueError(
            "VERIFIED requires the registered CUMULATIVE convention; "
            "unknown-convention factors stay UNVERIFIED/BLOCKED")
    fetched = _aware(fetched_at) if fetched_at else None
    stats = {"inserted": 0, "duplicates": 0, "revisions": 0,
             "quarantined": 0, "invalid": 0, "by_evidence": {}}
    for r in rows:
        eff = r["effective_date"]
        raw_text = r.get("raw_factor_text")
        if raw_text is None and r.get("factor") is not None:
            raw_text = str(r["factor"])
        factor = _finite(r.get("factor"))
        problem = None
        if factor is None:
            problem = "missing/non-finite factor"
        elif factor <= 0:
            problem = "non-positive factor"
            factor = None
        event_type = r.get("event_type") or "UNKNOWN"
        if event_type not in EVENT_TYPES:
            raise ValueError(f"event_type must be one of {EVENT_TYPES}")
        disclosed = _aware(r["disclosed_at"]) if r.get("disclosed_at") \
            else None
        payload = {"security_id": security_id, "effective_date": eff,
                   "factor": factor, "raw_factor_text": raw_text,
                   "factor_convention": factor_convention,
                   "event_type": event_type,
                   "base_date": r.get("base_date")}
        ph = _hash(payload)
        srid = factor_record_id(security_id, eff)
        existing = db.scalars(select(Quant2StockAdjustFactor).where(
            Quant2StockAdjustFactor.source == source,
            Quant2StockAdjustFactor.source_record_id == srid)
            .order_by(Quant2StockAdjustFactor.created_at,
                      Quant2StockAdjustFactor.id)).all()
        latest = existing[-1] if existing else None
        if latest is not None and latest.raw_payload_hash == ph:
            stats["duplicates"] += 1
            continue
        is_revision = latest is not None
        if fetched is None and disclosed is None \
                or source in ("", "unknown"):
            evidence, basis, level, avail, quality = (
                "D_UNKNOWN", "UNKNOWN", "D", None, "QUARANTINED")
            detail = {"reason": "no source/observation-time evidence"}
        elif is_revision:
            avail = disclosed or fetched
            evidence, basis, level, quality = (
                "REVISION",
                "DISCLOSED_AT" if disclosed else "FIRST_OBSERVED",
                "A", "WARNING")
            detail = {"reason": "changed factor payload; own available_at"}
        elif disclosed is not None:
            evidence, basis, level, avail, quality = (
                "ORIGINAL_RULE", "DISCLOSED_AT", "A", disclosed, "PASS")
            detail = {"stability_evidence": "disclosure_time"}
        elif fetched is not None and fetched.astimezone(SHANGHAI).date() \
                <= eff + timedelta(days=TIMELY_WINDOW_DAYS) \
                and market in MAINLAND_MARKETS:
            # Timely mainland observation around the ex-date: usable
            # from first observation (never before it, never backdated
            # to the ex-date 16:00 without disclosure evidence).
            evidence, basis, level, avail, quality = (
                "ORIGINAL_RULE", "FIRST_OBSERVED", "A", fetched, "PASS")
            detail = {"stability_evidence": "timely_observation"}
        else:
            evidence, basis, level, avail, quality = (
                "BACKFILL_UNVERIFIED", "BACKFILL_FIRST_OBSERVED", "B",
                fetched, "WARNING")
            detail = {"reason": "historical factor backfill; original vs "
                                "pre-observation revision indistinguishable"}
        vstatus = verification_status
        if problem:
            quality = "INVALID"
            vstatus = "QUARANTINED"
            detail = {**detail, "factor_problem": problem}
            stats["invalid"] += 1
        if quality == "QUARANTINED":
            stats["quarantined"] += 1
        if is_revision:
            stats["revisions"] += 1
        stats["by_evidence"][evidence] = \
            stats["by_evidence"].get(evidence, 0) + 1
        db.add(Quant2StockAdjustFactor(
            security_id=security_id, market=market, code=code,
            effective_date=eff, factor=factor, raw_factor_text=raw_text,
            factor_convention=factor_convention,
            base_date=r.get("base_date"), event_type=event_type,
            verification_status=vstatus, source=source,
            source_record_id=srid,
            version=_next_version([e.version for e in existing]),
            raw_payload_hash=ph, fetched_at=fetched,
            disclosed_at=disclosed, available_at=avail,
            available_at_basis=basis, basis_level=level,
            evidence_class=evidence, is_revision=is_revision,
            quality_status=quality, quality_detail=problem,
            collection_run_id=collection_run_id, detail=detail))
        stats["inserted"] += 1
        db.flush()
    db.commit()
    return stats


def factor_pit(db: Session, security_id: str, on_date: date,
               cutoff: datetime) -> dict:
    """Factor applicable on on_date as knowable at cutoff: latest
    effective_date <= on_date among VERIFIED CUMULATIVE versions with
    available_at < cutoff. Missing -> MISSING (never 1); cross-source
    disagreement beyond tolerance isolates; unverified-only evidence
    is BLOCKED with the value cleared."""
    parse_stock_identity(security_id)
    cutoff = _aware(cutoff)
    rows = db.scalars(select(Quant2StockAdjustFactor).where(
        Quant2StockAdjustFactor.security_id == security_id,
        Quant2StockAdjustFactor.effective_date <= on_date)).all()
    usable, unverified_seen = [], False
    for r in rows:
        if r.available_at is None or not _aware(r.available_at) < cutoff:
            continue
        if r.quality_status not in VALID_QUALITY \
                or r.basis_level not in ("A", "B"):
            continue
        if r.verification_status != "VERIFIED" \
                or r.factor_convention != "CUMULATIVE" \
                or r.factor is None or _finite(r.factor) is None \
                or r.factor <= 0:
            unverified_seen = True
            continue
        usable.append(r)
    base = {"security_id": security_id, "on_date": str(on_date),
            "cutoff": cutoff.isoformat(), "factor": None,
            "effective_date": None, "source": None, "sources": [],
            "version": None, "available_at": None,
            "basis_level": None, "event_type": None}
    if not usable:
        return {**base,
                "status": "BLOCKED" if unverified_seen else "MISSING",
                "blocker": ("FACTOR_UNVERIFIED" if unverified_seen
                            else "FACTOR_MISSING_NO_DEFAULT")}
    latest_eff = max(r.effective_date for r in usable)
    cand = [r for r in usable if r.effective_date == latest_eff]
    by_source: dict[str, list] = {}
    for r in cand:
        by_source.setdefault(r.source, []).append(r)
    winners = []
    for source in sorted(by_source):
        items = by_source[source]
        top_avail = max(_aware(r.available_at) for r in items)
        top = [r for r in items if _aware(r.available_at) == top_avail]
        if len({r.raw_payload_hash for r in top}) > 1:
            return {**base, "status": "DATA_SOURCE_CONFLICT",
                    "blocker": "DATA_SOURCE_CONFLICT",
                    "sources": sorted(by_source)}
        winners.append(sorted(top, key=lambda r: r.id)[0])
    vals = [w.factor for w in winners]
    if max(vals) - min(vals) > Decimal("0.0000001"):
        return {**base, "status": "DATA_SOURCE_CONFLICT",
                "blocker": "DATA_SOURCE_CONFLICT",
                "sources": sorted(w.source for w in winners)}
    w = sorted(winners, key=lambda r: (r.source, r.id))[0]
    return {**base, "status": "OK", "blocker": None, "factor": w.factor,
            "effective_date": str(w.effective_date), "source": w.source,
            "sources": sorted(x.source for x in winners),
            "version": w.version,
            "available_at": _aware(w.available_at).isoformat(),
            "basis_level": w.basis_level, "event_type": w.event_type}


# --- 3. PIT adjustment maths --------------------------------------------------
def compute_adjusted_return(*, raw_close_start, raw_close_end,
                            factor_start, factor_end,
                            price_start_visible: bool = True,
                            price_end_visible: bool = True,
                            factor_start_visible: bool = True,
                            factor_end_visible: bool = True) -> dict:
    """Pure gate: only when every input is visible and valid may a
    return be computed; otherwise BLOCKED with values cleared.
    Dividend/split events enter only through the factor ratio, so an
    ex-date price drop is not a false market loss."""
    blockers = []
    vals = {}
    for name, v, visible in (
            ("raw_close_start", raw_close_start, price_start_visible),
            ("raw_close_end", raw_close_end, price_end_visible),
            ("factor_start", factor_start, factor_start_visible),
            ("factor_end", factor_end, factor_end_visible)):
        d = _finite(v)
        if not visible:
            blockers.append(f"{name.upper()}_NOT_VISIBLE")
            vals[name] = None
        elif d is None or d <= 0:
            blockers.append(f"{name.upper()}_INVALID_OR_MISSING")
            vals[name] = None
        else:
            vals[name] = d
    if blockers:
        return {"status": "BLOCKED", "return": None,
                "blockers": sorted(set(blockers)), **vals}
    ret = (vals["raw_close_end"] * vals["factor_end"]) / \
        (vals["raw_close_start"] * vals["factor_start"]) - 1
    return {"status": "OK", "return": ret, "blockers": [], **vals}


def pit_return(db: Session, security_id: str, start: date, end: date,
               cutoff: datetime) -> dict:
    """Historical research return from unadjusted closes + raw factors,
    all strictly knowable before cutoff. Future corporate actions and
    future factor revisions cannot change an old cutoff's result."""
    if end < start:
        raise ValueError("end must not precede start")
    bars = stock_pit(db, security_id, cutoff, adjustment="NONE",
                     start=start, end=end)
    by_date = {i["row"].trade_date: i["row"] for i in bars["items"]}
    conflicted = {date.fromisoformat(c["trade_date"])
                  for c in bars["conflicts"]}
    blockers = []
    closes = {}
    for label, td in (("start", start), ("end", end)):
        if td in conflicted:
            blockers.append(f"PRICE_CONFLICT_{label.upper()}")
            closes[label] = None
        elif td not in by_date:
            blockers.append(f"PRICE_MISSING_{label.upper()}")
            closes[label] = None
        else:
            closes[label] = by_date[td].close
    f_start = factor_pit(db, security_id, start, cutoff)
    f_end = factor_pit(db, security_id, end, cutoff)
    for label, f in (("start", f_start), ("end", f_end)):
        if f["status"] != "OK":
            blockers.append(f"FACTOR_{f['status']}_{label.upper()}")
    out = compute_adjusted_return(
        raw_close_start=closes["start"], raw_close_end=closes["end"],
        factor_start=f_start["factor"], factor_end=f_end["factor"],
        price_start_visible=closes["start"] is not None,
        price_end_visible=closes["end"] is not None,
        factor_start_visible=f_start["status"] == "OK",
        factor_end_visible=f_end["status"] == "OK")
    blockers = sorted(set(blockers + out["blockers"]))
    return {"security_id": security_id, "start": str(start),
            "end": str(end), "cutoff": _aware(cutoff).isoformat(),
            "status": "OK" if not blockers else "BLOCKED",
            "return": out["return"] if not blockers else None,
            "blockers": blockers,
            "raw_close_start": out["raw_close_start"]
            if not blockers else None,
            "raw_close_end": out["raw_close_end"]
            if not blockers else None,
            "factor_start": f_start["factor"]
            if f_start["status"] == "OK" else None,
            "factor_end": f_end["factor"]
            if f_end["status"] == "OK" else None,
            "factor_start_effective": f_start["effective_date"],
            "factor_end_effective": f_end["effective_date"]}


def adjusted_price(db: Session, security_id: str, trade_date: date,
                   cutoff: datetime, *, basis: str = "BACKWARD",
                   reference_date: date | None = None) -> dict:
    """Backward price = raw*factor(t). Forward price additionally
    divides by factor(reference) knowable at cutoff; a future
    reference factor blocks instead of leaking. NONE returns raw."""
    if basis not in ("NONE", "FORWARD", "BACKWARD"):
        raise ValueError("basis must be NONE/FORWARD/BACKWARD")
    bars = stock_pit(db, security_id, cutoff, adjustment="NONE",
                     start=trade_date, end=trade_date)
    base = {"security_id": security_id, "trade_date": str(trade_date),
            "basis": basis, "cutoff": _aware(cutoff).isoformat(),
            "adjusted_close": None, "raw_close": None, "factor": None}
    if bars["conflicts"]:
        return {**base, "status": "BLOCKED",
                "blockers": ["PRICE_CONFLICT"]}
    if not bars["items"]:
        return {**base, "status": "BLOCKED",
                "blockers": ["PRICE_MISSING"]}
    raw = bars["items"][0]["row"].close
    if basis == "NONE":
        return {**base, "status": "OK", "blockers": [],
                "adjusted_close": raw, "raw_close": raw}
    f = factor_pit(db, security_id, trade_date, cutoff)
    if f["status"] != "OK":
        return {**base, "status": "BLOCKED",
                "blockers": [f"FACTOR_{f['status']}"]}
    if basis == "BACKWARD":
        return {**base, "status": "OK", "blockers": [],
                "adjusted_close": raw * f["factor"], "raw_close": raw,
                "factor": f["factor"]}
    ref = reference_date or trade_date
    fr = factor_pit(db, security_id, ref, cutoff)
    if fr["status"] != "OK":
        return {**base, "status": "BLOCKED",
                "blockers": [f"REFERENCE_FACTOR_{fr['status']}"]}
    return {**base, "status": "OK", "blockers": [],
            "adjusted_close": raw * f["factor"] / fr["factor"],
            "raw_close": raw, "factor": f["factor"],
            "reference_date": str(ref),
            "reference_factor": fr["factor"]}


# --- 4. collection + coverage -------------------------------------------------
def collect_stock(db: Session, provider, security_id: str, *,
                  source_kind: str = "akshare_em",
                  start: date | None = None, end: date | None = None,
                  limit_recent: int | None = None) -> dict:
    """Low-frequency isolated collection of unadjusted bars via a
    registered interface. Factor collection stays BLOCKED until a
    verified independent factor source is registered (probe evidence
    in the B03 data-source report); never reverse-derived."""
    market, code = parse_stock_identity(security_id)
    meta = SOURCE_INTERFACES.get(source_kind)
    if meta is None:
        raise ValueError(f"unknown source_kind {source_kind!r}")
    if market not in meta["markets"]:
        raise ValueError(
            f"provider {source_kind} verified markets {meta['markets']} "
            f"do not include {market}; refused")
    end = end or datetime.now(SHANGHAI).date()
    start = start or (end - timedelta(days=365))
    started = datetime.now(timezone.utc)
    run = Quant2StockCollectionRun(
        security_id=security_id, source=source_kind,
        interface=meta["interface"], provider_code=code,
        adjustment="NONE", status="FETCH_FAILED", started_at=started,
        completed_at=started,
        detail={"akshare_library_licence": "see provider registry",
                "upstream_authorisation": meta["upstream_authorisation"],
                "factor_collection": "BLOCKED_UNVERIFIED_SOURCE"})
    db.add(run)
    db.flush()
    try:
        if source_kind == "baostock":
            bars = provider.get_stock_daily(code, start, end,
                                            adjust="none")
        elif source_kind == "akshare_sina":
            bars = provider.get_stock_daily_alt(code, start, end,
                                                source="sina", adjust="")
        elif source_kind == "akshare_tx":
            bars = provider.get_stock_daily_alt(code, start, end,
                                                source="tx", adjust="")
        else:
            bars = provider.get_stock_daily(code, start, end, adjust="")
    except Exception as e:
        run.error = f"{type(e).__name__}: {e}"[:500]
        run.completed_at = datetime.now(timezone.utc)
        db.commit()
        return {"run_id": run.id, "status": "FETCH_FAILED",
                "error": run.error, "security_id": security_id}
    rows = [{"trade_date": b.trade_date, "open": b.open, "high": b.high,
             "low": b.low, "close": b.close, "volume": b.volume,
             "amount": b.amount_cny, "change_pct": b.change_pct}
            for b in bars if b.trade_date]
    rows.sort(key=lambda r: r["trade_date"])
    if limit_recent:
        rows = rows[-limit_recent:]
    fetched = datetime.now(timezone.utc)
    stats = ingest_stock_daily(
        db, security_id, rows, source=source_kind, fetched_at=fetched,
        adjustment="NONE", currency=meta["currency"],
        volume_unit=meta["volume_unit"], amount_unit=meta["amount_unit"],
        collection_run_id=run.id)
    run.status = "SUCCESS"
    run.raw_result_count = len(rows)
    run.raw_result_hash = _hash(
        [{"d": str(r["trade_date"]), "c": r["close"]} for r in rows])
    run.range_from = rows[0]["trade_date"] if rows else None
    run.range_to = rows[-1]["trade_date"] if rows else None
    run.completed_at = fetched
    db.commit()
    return {"run_id": run.id, "status": "SUCCESS",
            "security_id": security_id, "rows": len(rows), **stats,
            "factor_collection": "BLOCKED_UNVERIFIED_SOURCE"}


FACTOR_SOURCE_INTERFACES = {
    # Probe 2026-12-18: independent upstream hfq.js change-point table,
    # backward price = raw * hfq_factor (akshare source), anchored 1.0
    # at listing. Ex-date semantics not independently cross-checked
    # against corporate-action announcements, so rows stay UNVERIFIED
    # and formal research series remain BLOCKED until that evidence.
    "akshare_sina_factor": {"interface": "stock_zh_a_hist_sina:adjust=hfq-factor",
                            "provider": "sina", "markets": ("CN_SH", "CN_SZ"),
                            "currency": "CNY",
                            "factor_convention": "CUMULATIVE",
                            "verification_status": "UNVERIFIED",
                            "upstream_authorisation": "UNVERIFIED"},
}


def collect_adjust_factors(db: Session, provider, security_id: str, *,
                           source_kind: str = "akshare_sina_factor") -> dict:
    market, code = parse_stock_identity(security_id)
    meta = FACTOR_SOURCE_INTERFACES.get(source_kind)
    if meta is None:
        raise ValueError(f"unknown factor source_kind {source_kind!r}")
    if market not in meta["markets"]:
        raise ValueError(
            f"provider {source_kind} verified markets {meta['markets']} "
            f"do not include {market}; refused")
    prefix = "sh" if market == "CN_SH" else "sz"
    started = datetime.now(timezone.utc)
    run = Quant2StockCollectionRun(
        security_id=security_id, source=source_kind,
        interface=meta["interface"], provider_code=prefix + code,
        adjustment="FACTOR", status="FETCH_FAILED", started_at=started,
        completed_at=started,
        detail={"upstream_authorisation": meta["upstream_authorisation"],
                "verification_status": meta["verification_status"],
                "formal_research": "BLOCKED_FACTOR_UNVERIFIED"})
    db.add(run)
    db.flush()
    try:
        raw_rows = provider.get_stock_adjust_factor_sina(prefix + code)
    except Exception as e:
        run.error = f"{type(e).__name__}: {e}"[:500]
        run.completed_at = datetime.now(timezone.utc)
        db.commit()
        return {"run_id": run.id, "status": "FETCH_FAILED",
                "error": run.error, "security_id": security_id}
    rows, skipped_sentinel = [], 0
    for r in raw_rows:
        if r["effective_date"].year < 1990:  # 1900-01-01 sentinel row
            skipped_sentinel += 1
            continue
        rows.append({"effective_date": r["effective_date"],
                     "factor": r["factor"],
                     "raw_factor_text": r.get("raw_factor_text"),
                     "event_type": "UNKNOWN"})
    rows.sort(key=lambda r: r["effective_date"])
    fetched = datetime.now(timezone.utc)
    stats = ingest_adjust_factors(
        db, security_id, rows, source=source_kind, fetched_at=fetched,
        factor_convention=meta["factor_convention"],
        verification_status=meta["verification_status"],
        collection_run_id=run.id)
    run.status = "SUCCESS"
    run.raw_result_count = len(raw_rows)
    run.raw_result_hash = _hash(
        [{"d": str(r["effective_date"]), "f": r["factor"]} for r in rows])
    run.range_from = rows[0]["effective_date"] if rows else None
    run.range_to = rows[-1]["effective_date"] if rows else None
    run.completed_at = fetched
    db.commit()
    return {"run_id": run.id, "status": "SUCCESS",
            "security_id": security_id, "rows": len(rows),
            "skipped_sentinel": skipped_sentinel, **stats,
            "verification_status": meta["verification_status"],
            "formal_research": "BLOCKED_FACTOR_UNVERIFIED"}


def coverage_report(db: Session, cutoff: datetime | None = None) -> dict:
    cutoff = _aware(cutoff) if cutoff else datetime.now(timezone.utc)
    bars = db.scalars(select(Quant2StockDailyVersion)).all()
    factors = db.scalars(select(Quant2StockAdjustFactor)).all()
    def _visible(r):
        return r.available_at is not None \
            and _aware(r.available_at) < cutoff \
            and r.quality_status in VALID_QUALITY \
            and r.basis_level in ("A", "B")
    return {
        "cutoff": cutoff.isoformat(),
        "collected_bar_versions": len(bars),
        "collected_securities": len({r.security_id for r in bars}),
        "current_visible_none_bars": len(
            [r for r in bars if _visible(r) and r.adjustment == "NONE"]),
        "historical_pit_none_bars": len(
            [r for r in bars if _visible(r) and r.adjustment == "NONE"
             and r.basis_level == "A"]),
        "collected_factor_versions": len(factors),
        "verified_factor_versions": len(
            [r for r in factors if r.verification_status == "VERIFIED"
             and r.factor_convention == "CUMULATIVE"]),
        "current_visible_verified_factors": len(
            [r for r in factors if _visible(r)
             and r.verification_status == "VERIFIED"]),
        "cross_source_verified_coverage": "BLOCKED",
        "authoritative_calendar_coverage": "UNKNOWN",
        "data_coverage_gate": "PARTIAL",
        "legacy_quant2_stock_daily": "RETAINED_NOT_UPGRADED",
    }
