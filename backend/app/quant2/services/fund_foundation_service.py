"""D02-A fund profile / NAV PIT foundation service.

Frozen A02 rules enforced here (single implementation, no per-module copies):
- available_at only from evidence or approved rules; D level stays NULL.
- PIT selection is strict: available_at < cutoff (equal is leakage).
- Append-only versions; revisions never overwrite, never reuse an earlier
  version's assumed available_at.
- ASSUMED_T_PLUS_N is research-only, stored separately with N + calendar
  basis, sensitivity-queryable; production PIT excludes it.
- Same-day profile conflicts are quarantined observations, never silently
  overwritten and never given a fabricated time.
- Liquidated funds are retained; survivorship stays
  SURVIVORSHIP_BIAS_UNRESOLVED (no historical liquidation universe source).
- Manager/scale history accrues only from real observations; factor use
  blocked until 8 quarters of observation.
- Accumulated NAV is never labelled TOTAL_RETURN without verified
  dividend-reinvestment reconstruction.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (Quant2Fund, Quant2FundDividend, Quant2FundFeeTier,
                        Quant2FundNav, Quant2FundNavVersion,
                        Quant2FundProfileObservation, Quant2FundProfileVersion)

SHANGHAI = ZoneInfo("Asia/Shanghai")
CLASSIFICATION_VERSION = "d02a-v1"
SURVIVORSHIP_MARKER = "SURVIVORSHIP_BIAS_UNRESOLVED"
COST_MARKER = "COST_DATA_INCOMPLETE"
BASIS_LEVEL = {
    "DISCLOSED_AT": "A", "DISCLOSED_DATE_ONLY": "A", "FIRST_OBSERVED": "A",
    "MARKET_CLOSE": "A", "BACKFILL_FIRST_OBSERVED": "B",
    "FIRST_OBSERVED_PUBLISHED_UNKNOWN": "B", "ASSUMED_T_PLUS_N": "C",
    "UNKNOWN_DISCLOSED_ON": "D", "UNKNOWN": "D",
}
PROFILE_ATTRS = ("name", "fund_type_raw", "company", "share_class",
                 "manager_names", "scale_cny", "scale_as_of", "benchmark_name",
                 "risk_level", "status", "status_event_on",
                 "management_fee_pct", "custody_fee_pct",
                 "subscription_fee_pct", "redemption_fee_pct")


def _hash(payload) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# --- A8 canonical classification -------------------------------------------
def canonicalize_fund_type(raw_type: str | None, name: str = "") -> dict:
    """Raw text preserved by caller; canonical category + calendar product
    attribution with source/confidence. Formal open-day conclusion is never
    produced here (R1/R2 unruled)."""
    raw = (raw_type or "").strip()
    text = f"{raw} {name}"
    if "ETF联接" in text or "ETF 联接" in text or "联接" in raw:
        cat, product, conf = "ETF_LINK", "otc_fund_cn_a", "MEDIUM"
    elif raw.startswith("QDII") or "QDII" in raw:
        cat, product, conf = "QDII", "qdii_hk", "MEDIUM"
    elif "ETF" in text or "指数型" in raw and "ETF" in name:
        cat, product, conf = "ETF", "etf_cn_a", "MEDIUM"
    elif "货币" in raw:
        cat, product, conf = "MONEY_MARKET", "otc_fund_cn_a", "MEDIUM"
    elif "债券" in raw or "纯债" in raw or "固收" in raw:
        cat, product, conf = "BOND", "otc_fund_cn_a", "MEDIUM"
    elif "指数" in raw:
        cat, product, conf = "INDEX", "otc_fund_cn_a", "MEDIUM"
    elif "股票" in raw:
        cat, product, conf = "EQUITY", "otc_fund_cn_a", "MEDIUM"
    elif "混合" in raw:
        cat, product, conf = "MIXED", "otc_fund_cn_a", "MEDIUM"
    elif "FOF" in raw:
        cat, product, conf = "FOF", "otc_fund_cn_a", "MEDIUM"
    elif "商品" in raw or "黄金" in raw:
        cat, product, conf = "COMMODITY", "otc_fund_cn_a", "LOW"
    elif raw:
        cat, product, conf = "OTHER", "otc_fund_cn_a", "LOW"
    else:
        cat, product, conf = "UNKNOWN", None, "UNKNOWN"
    return {"canonical_category": cat, "classification_version": CLASSIFICATION_VERSION,
            "calendar_product": product,
            "calendar_product_source": f"canonicalize:{CLASSIFICATION_VERSION}:raw_type",
            "calendar_product_confidence": conf, "calendar_product_formal": False}


# --- A1/A2/A3 profile versions ---------------------------------------------
def _profile_payload(rec: dict) -> dict:
    out = {}
    for k in PROFILE_ATTRS:
        v = rec.get(k)
        out[k] = str(v) if isinstance(v, (Decimal, date)) else v
    return out


def current_profile(db: Session, code: str) -> Quant2FundProfileVersion | None:
    return db.scalar(select(Quant2FundProfileVersion).where(
        Quant2FundProfileVersion.fund_code == code,
        Quant2FundProfileVersion.valid_to.is_(None)))


def observe_profile(db: Session, code: str, rec: dict, *, source: str,
                    observed_at: datetime, valid_from: date | None = None,
                    valid_from_basis: str = "OBSERVED",
                    disclosed_at: datetime | None = None,
                    commit: bool = True) -> dict:
    """One observation -> NEW_VERSION / UNCHANGED / SAME_DAY_CONFLICT /
    CROSS_SOURCE_CONFLICT. Close-old/open-new in one transaction; failure
    rolls back whole. Same-day attribute change cannot be expressed by
    date intervals: quarantined, current version untouched."""
    observed_at = _aware(observed_at)
    obs_date = observed_at.astimezone(SHANGHAI).date()
    vf = valid_from or obs_date
    if valid_from_basis not in ("DISCLOSED", "OBSERVED"):
        raise ValueError("valid_from_basis must be DISCLOSED or OBSERVED (ASSUMED forbidden)")
    if valid_from_basis == "OBSERVED" and vf != obs_date:
        raise ValueError("OBSERVED valid_from must equal observation date (no backfill)")
    cls = canonicalize_fund_type(rec.get("fund_type_raw") or rec.get("fund_type"),
                                 rec.get("name") or "")
    attrs = {k: rec.get(k) for k in PROFILE_ATTRS}
    attrs["fund_type_raw"] = rec.get("fund_type_raw") or rec.get("fund_type")
    if attrs.get("manager_names") is None:
        mgr = rec.get("manager")
        attrs["manager_names"] = [m.strip() for m in re.split(r"[、,，/]", mgr) if m.strip()] if mgr else []
    attrs["status"] = attrs.get("status") or "UNKNOWN"  # no evidence, no assertion
    payload_hash = _hash(_profile_payload(attrs))
    obs = Quant2FundProfileObservation(
        fund_code=code, observed_at=observed_at, source=source, outcome="PENDING",
        raw_payload={k: str(v) if isinstance(v, (Decimal, date)) else v
                     for k, v in attrs.items()},
        raw_payload_hash=payload_hash)
    try:
        if db.get(Quant2Fund, code) is None:
            raise ValueError(f"fund {code} profile anchor missing; sync profile first")
        stmt = select(Quant2FundProfileVersion).where(
            Quant2FundProfileVersion.fund_code == code,
            Quant2FundProfileVersion.valid_to.is_(None))
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            stmt = stmt.with_for_update()
        cur = db.scalar(stmt)
        if cur is not None and cur.raw_payload_hash == payload_hash:
            cur.last_seen_at = observed_at
            obs.outcome, obs.profile_version_id = "UNCHANGED", cur.id
            db.add(obs)
            if commit: db.commit()
            return {"outcome": "UNCHANGED", "version_id": cur.id}
        if cur is not None and vf <= cur.valid_from:
            obs.outcome = ("SAME_DAY_CONFLICT" if vf == cur.valid_from
                           else "CROSS_SOURCE_CONFLICT")
            obs.detail = (f"valid_from {vf} <= current valid_from {cur.valid_from}; "
                          "quarantined, current version untouched, no fabricated time")
            db.add(obs)
            if commit: db.commit()
            return {"outcome": obs.outcome, "version_id": cur.id}
        if disclosed_at is not None:
            available, basis = _aware(disclosed_at), "DISCLOSED_AT"
        elif vf < obs_date:
            available, basis = observed_at, "BACKFILL_FIRST_OBSERVED"
        else:
            available, basis = observed_at, "FIRST_OBSERVED"
        new = Quant2FundProfileVersion(
            fund_code=code, valid_from=vf, valid_to=None,
            valid_from_basis=valid_from_basis, source=source,
            source_record_id=f"{source}:{code}:{payload_hash[:16]}",
            raw_payload_hash=payload_hash, fetched_at=observed_at,
            last_seen_at=observed_at, available_at=available,
            available_at_basis=basis, basis_level=BASIS_LEVEL[basis],
            quality_status="PASS", **cls, **attrs)
        if cur is not None:
            cur.valid_to = vf  # close old + open new: same transaction
        db.add(new); db.flush()
        obs.outcome, obs.profile_version_id = "NEW_VERSION", new.id
        db.add(obs)
        if commit: db.commit()
        return {"outcome": "NEW_VERSION", "version_id": new.id}
    except Exception:
        db.rollback()
        raise


def profile_as_of(db: Session, code: str, as_of: date, cutoff: datetime):
    """PIT profile: interval contains as_of AND available_at < cutoff
    (strict). Missing returns None; never falls back to current version."""
    cutoff = _aware(cutoff)
    return db.scalar(select(Quant2FundProfileVersion).where(
        Quant2FundProfileVersion.fund_code == code,
        Quant2FundProfileVersion.valid_from <= as_of,
        (Quant2FundProfileVersion.valid_to.is_(None)
         | (Quant2FundProfileVersion.valid_to > as_of)),
        Quant2FundProfileVersion.available_at.is_not(None),
        Quant2FundProfileVersion.available_at < cutoff,
        Quant2FundProfileVersion.basis_level.in_(("A", "B")))
        .order_by(Quant2FundProfileVersion.available_at.desc()))


def survivorship_status(db: Session) -> dict:
    counts = dict(db.execute(select(Quant2FundProfileVersion.status, func.count())
                             .where(Quant2FundProfileVersion.valid_to.is_(None))
                             .group_by(Quant2FundProfileVersion.status)).all())
    return {"marker": SURVIVORSHIP_MARKER, "current_status_counts": counts,
            "note": "no historical liquidation universe source; liquidated funds "
                    "retained from first observation, bias NOT resolved"}


def manager_scale_factor_eligible(db: Session, code: str) -> dict:
    rows = db.scalars(select(Quant2FundProfileVersion).where(
        Quant2FundProfileVersion.fund_code == code)).all()
    quarters = {(r.fetched_at.year, (r.fetched_at.month - 1) // 3)
                for r in rows if r.manager_names or r.scale_cny is not None}
    return {"observed_quarters": len(quarters), "required_quarters": 8,
            "eligible": len(quarters) >= 8}


def enrich_fund(db: Session, provider, code: str, *,
                observed_at: datetime | None = None) -> dict:
    """A3 standard enrich: repeatable, traceable, idempotent. Uses probed
    overview interface when provider supports it, else fund info."""
    observed_at = _aware(observed_at or datetime.now(timezone.utc))
    getter = getattr(provider, "get_fund_overview", None) or provider.get_fund_info
    rec = getter(code)
    data = rec if isinstance(rec, dict) else {
        "name": rec.name, "fund_type_raw": rec.fund_type, "company": rec.company,
        "manager": rec.manager, "scale_cny": rec.scale_cny,
        "share_class": rec.share_class, "status": getattr(rec, "status", None),
        "management_fee_pct": rec.management_fee_pct,
        "custody_fee_pct": rec.custody_fee_pct,
        "benchmark_name": getattr(rec, "benchmark_name", None),
        "scale_as_of": getattr(rec, "scale_as_of", None)}
    if db.get(Quant2Fund, code) is None:
        db.add(Quant2Fund(code=code, name=data["name"],
                          fund_type=data.get("fund_type_raw"),
                          company=data.get("company"), source=provider.name,
                          fetched_at=observed_at, quality_status="PASS"))
        db.flush()
    result = observe_profile(db, code, data, source=provider.name,
                             observed_at=observed_at, commit=False)
    db.commit()
    return {"code": code, **result,
            "manager_scale": manager_scale_factor_eligible(db, code)}


# --- A4 NAV append-only PIT --------------------------------------------------
def assumed_available(nav_date: date, n: int) -> datetime:
    """ASSUMED_T_PLUS_N: nav_date + N weekdays 09:00 Asia/Shanghai.
    Weekday calendar basis is labelled, never presented as authoritative."""
    d, added = nav_date, 0
    while added < n:
        d += timedelta(days=1)
        if d.weekday() < 5:
            added += 1
    return datetime.combine(d, time(9, 0), tzinfo=SHANGHAI).astimezone(timezone.utc)


def ingest_nav_versions(db: Session, code: str, rows: list, *, source: str,
                        observed_at: datetime,
                        disclosed_at: datetime | None = None,
                        disclosed_on: date | None = None,
                        assumed_n: int = 2, commit: bool = True) -> dict:
    """Append NAV versions. Same payload re-observed = deduped (case H);
    changed payload = revision with available_at from ITS OWN evidence
    (disclosed or first-observed), never the earlier assumed time."""
    observed_at = _aware(observed_at)
    out = {"inserted": 0, "deduped": 0, "revisions": 0}
    try:
        for r in rows:
            nav_date = r.nav_date if hasattr(r, "nav_date") else r["nav_date"]
            unit = r.unit_nav if hasattr(r, "unit_nav") else r["unit_nav"]
            accum = getattr(r, "accumulated_nav", None) if hasattr(r, "nav_date") else r.get("accumulated_nav")
            growth = getattr(r, "daily_growth_pct", None) if hasattr(r, "nav_date") else r.get("daily_growth_pct")
            payload = {"fund_code": code, "nav_date": str(nav_date),
                       "unit_nav": str(unit), "accumulated_nav": str(accum)}
            ph = _hash(payload)
            existing = db.scalars(select(Quant2FundNavVersion).where(
                Quant2FundNavVersion.fund_code == code,
                Quant2FundNavVersion.nav_date == nav_date)).all()
            if any(e.raw_payload_hash == ph and e.source == source for e in existing):
                out["deduped"] += 1
                continue
            is_revision = len(existing) > 0
            if disclosed_at is not None:
                available, basis = _aware(disclosed_at), "DISCLOSED_AT"
            elif disclosed_on is not None:
                available = datetime.combine(disclosed_on, time(23, 59, 59),
                                             tzinfo=SHANGHAI).astimezone(timezone.utc)
                basis = "DISCLOSED_DATE_ONLY"
            elif (observed_at.astimezone(SHANGHAI).date() - nav_date).days > 7:
                available, basis = observed_at, "BACKFILL_FIRST_OBSERVED"
            else:
                available, basis = observed_at, "FIRST_OBSERVED"
            assumed = assumed_available(nav_date, assumed_n)
            if is_revision:
                # Revision must not reuse early assumed time.
                assumed = max(assumed, observed_at)
                out["revisions"] += 1
            db.add(Quant2FundNavVersion(
                fund_code=code, nav_date=nav_date, unit_nav=unit,
                accumulated_nav=accum, daily_growth_pct=growth, source=source,
                source_record_id=f"{source}:{code}:{nav_date}:{ph[:16]}",
                raw_payload_hash=ph, disclosed_at=disclosed_at,
                disclosed_on=disclosed_on, fetched_at=observed_at,
                available_at=available, available_at_basis=basis,
                basis_level=BASIS_LEVEL[basis], assumed_available_at=assumed,
                assumed_n=assumed_n,
                assumed_calendar_basis="weekday_only_holidays_not_configured",
                is_revision=is_revision, quality_status="PASS"))
            out["inserted"] += 1
        if commit: db.commit()
        return out
    except Exception:
        db.rollback()
        raise


def nav_pit(db: Session, code: str, cutoff: datetime, *,
            mode: str = "production", assumed_n: int | None = None) -> list:
    """Per nav_date latest version available strictly before cutoff.
    production: A/B basis only. assumed_research: C-level assumed times
    (sensitivity via assumed_n recompute; revisions keep observed floor)."""
    cutoff = _aware(cutoff)
    rows = db.scalars(select(Quant2FundNavVersion).where(
        Quant2FundNavVersion.fund_code == code)).all()
    best: dict[date, tuple] = {}
    for r in rows:
        if mode == "production":
            if r.basis_level not in ("A", "B") or r.available_at is None:
                continue
            avail = _aware(r.available_at)
        elif mode == "assumed_research":
            if assumed_n is not None and not r.is_revision:
                avail = assumed_available(r.nav_date, assumed_n)
            elif r.assumed_available_at is not None:
                avail = _aware(r.assumed_available_at)
            else:
                continue
        else:
            raise ValueError("mode must be production or assumed_research")
        if not avail < cutoff:  # strict; equal = leakage
            continue
        cur = best.get(r.nav_date)
        if cur is None or avail > cur[0]:
            best[r.nav_date] = (avail, r)
    return [best[d][1] for d in sorted(best)]


# --- A5 dividends / return basis ---------------------------------------------
def ingest_dividends(db: Session, code: str, rows: list[dict], *, source: str,
                     observed_at: datetime, commit: bool = True) -> dict:
    observed_at = _aware(observed_at)
    out = {"inserted": 0, "deduped": 0, "quarantined": 0}
    try:
        for r in rows:
            raw_amount, raw_unit = r.get("raw_amount"), r.get("raw_unit", "PER_10_SHARES")
            if raw_amount is None or r.get("ex_date") is None:
                out["quarantined"] += 1
                continue
            per_share = (Decimal(raw_amount) / 10 if raw_unit == "PER_10_SHARES"
                         else Decimal(raw_amount))
            ph = _hash({"code": code, "ex": str(r["ex_date"]),
                        "raw": str(raw_amount), "unit": raw_unit})
            exists = db.scalar(select(Quant2FundDividend).where(
                Quant2FundDividend.fund_code == code,
                Quant2FundDividend.ex_date == r["ex_date"],
                Quant2FundDividend.source == source,
                Quant2FundDividend.raw_payload_hash == ph))
            if exists is not None:
                out["deduped"] += 1
                continue
            db.add(Quant2FundDividend(
                fund_code=code, record_date=r.get("record_date"),
                ex_date=r["ex_date"], pay_date=r.get("pay_date"),
                cash_per_share=per_share, raw_amount=Decimal(raw_amount),
                raw_unit=raw_unit, raw_text=r.get("raw_text"),
                share_conversion_factor=r.get("share_conversion_factor"),
                source=source,
                source_record_id=f"{source}:{code}:{r['ex_date']}:{ph[:16]}",
                raw_payload_hash=ph, fetched_at=observed_at,
                available_at=observed_at, available_at_basis="FIRST_OBSERVED",
                basis_level="A", quality_status="PASS"))
            out["inserted"] += 1
        if commit: db.commit()
        return out
    except Exception:
        db.rollback()
        raise


def total_return_series(nav_rows: list, dividends: list, *,
                        events_complete: bool) -> dict:
    """Dividend-reinvestment total return ONLY when events are proven
    complete; otherwise UNIT_NAV (accumulated NAV never auto TOTAL_RETURN).
    nav_rows: [(date, unit_nav)] sorted; dividends: objects/dicts with
    ex_date, cash_per_share, optional share_conversion_factor."""
    if not events_complete:
        return {"return_basis": "UNIT_NAV", "series": [],
                "reason": "dividend events not proven complete"}
    divs = {}
    for d in dividends:
        ex = d.ex_date if hasattr(d, "ex_date") else d["ex_date"]
        cash = d.cash_per_share if hasattr(d, "cash_per_share") else d["cash_per_share"]
        factor = (getattr(d, "share_conversion_factor", None) if hasattr(d, "ex_date")
                  else d.get("share_conversion_factor"))
        divs.setdefault(ex, []).append((Decimal(cash), factor))
    shares, series, prev = Decimal(1), [], None
    for nav_date, unit in nav_rows:
        unit = Decimal(unit)
        for cash, factor in divs.get(nav_date, []):
            if factor:  # share conversion/split on ex-date
                shares *= Decimal(factor)
            if unit > 0:
                shares *= (1 + cash / unit)  # reinvest at ex-date unit NAV
        value = shares * unit
        series.append({"date": nav_date, "total_return_index": value,
                       "period_return": (value / prev - 1) if prev else None})
        prev = value
    return {"return_basis": "TOTAL_RETURN_REINVESTED", "series": series}


# --- A6 fee tiers --------------------------------------------------------------
_AMOUNT_RE = re.compile(r"(小于|大于等于|大于|小于等于)?\s*([\d,.]+)\s*(万|亿)?元?")
_DAYS_RE = re.compile(r"(小于|大于等于|大于|小于等于)?\s*(\d+)\s*天")
_PCT_RE = re.compile(r"([\d.]+)\s*%")


def parse_fee_tier_text(fee_type: str, scope_text: str, rate_text: str) -> dict | None:
    """Parse upstream tier text; None = unparseable -> quarantine, no guess."""
    scope, rate = (scope_text or "").strip(), (rate_text or "").strip()
    out = {"fee_type": fee_type, "amount_min_cny": None, "amount_max_cny": None,
           "holding_days_min": None, "holding_days_max": None,
           "rate_pct": None, "fixed_fee_cny": None,
           "original_rate_pct": None, "discounted_rate_pct": None,
           "raw_text": f"{scope} | {rate}"}
    parts = [p.strip() for p in re.split(r"[，,]", scope) if p.strip()]
    matched = False
    for part in parts:
        if fee_type == "SUBSCRIPTION":
            m = _AMOUNT_RE.search(part)
            if not m: continue
            val = Decimal(m.group(2).replace(",", "")) * (
                Decimal(10) ** 4 if m.group(3) == "万" else
                Decimal(10) ** 8 if m.group(3) == "亿" else Decimal(1))
            if m.group(1) in ("小于", "小于等于"): out["amount_max_cny"] = val
            elif m.group(1) in ("大于等于", "大于"): out["amount_min_cny"] = val
            else: continue
            matched = True
        else:
            m = _DAYS_RE.search(part)
            if not m: continue
            val = int(m.group(2))
            if m.group(1) in ("小于", "小于等于"): out["holding_days_max"] = val
            elif m.group(1) in ("大于等于", "大于"): out["holding_days_min"] = val
            else: continue
            matched = True
    if not matched:
        return None
    fixed = re.search(r"每笔\s*([\d,.]+)\s*元", rate)
    pcts = _PCT_RE.findall(rate)
    if fixed:
        out["fixed_fee_cny"] = Decimal(fixed.group(1).replace(",", ""))
    elif len(pcts) >= 2:
        out["original_rate_pct"] = Decimal(pcts[0])
        out["discounted_rate_pct"] = Decimal(pcts[1])
        out["rate_pct"] = Decimal(pcts[1])
    elif len(pcts) == 1:
        out["rate_pct"] = Decimal(pcts[0])
        out["original_rate_pct"] = Decimal(pcts[0])
    else:
        return None
    return out


def ingest_fee_tiers(db: Session, code: str, tiers: list[dict | None], *,
                     source: str, observed_at: datetime,
                     raw_rows: list | None = None, commit: bool = True) -> dict:
    """Versioned tiers: new observation closes prior current set (same
    fee_type) only when payload changed; identical re-observe is idempotent.
    Parse failures quarantined; cost marker retained."""
    observed_at = _aware(observed_at)
    obs_date = observed_at.astimezone(SHANGHAI).date()
    out = {"inserted": 0, "deduped": 0, "quarantined": 0}
    try:
        parsed = [t for t in tiers if t is not None]
        out["quarantined"] = len(tiers) - len(parsed)
        payload_hash = _hash([{k: str(v) for k, v in t.items()} for t in parsed])
        for fee_type in {t["fee_type"] for t in parsed}:
            current = db.scalars(select(Quant2FundFeeTier).where(
                Quant2FundFeeTier.fund_code == code,
                Quant2FundFeeTier.fee_type == fee_type,
                Quant2FundFeeTier.valid_to.is_(None),
                Quant2FundFeeTier.quality_status == "PASS")).all()
            if current and all(c.raw_payload_hash == payload_hash for c in current):
                out["deduped"] += len([t for t in parsed if t["fee_type"] == fee_type])
                parsed = [t for t in parsed if t["fee_type"] != fee_type]
                continue
            for c in current:
                if obs_date > c.valid_from:
                    c.valid_to = obs_date
                else:  # same-day change: quarantine new, keep current
                    out["quarantined"] += len([t for t in parsed
                                                if t["fee_type"] == fee_type])
                    parsed = [t for t in parsed if t["fee_type"] != fee_type]
                    break
        for t in parsed:
            db.add(Quant2FundFeeTier(
                fund_code=code, valid_from=obs_date, valid_from_basis="OBSERVED",
                source=source, raw_payload_hash=payload_hash,
                fetched_at=observed_at, available_at=observed_at,
                available_at_basis="FIRST_OBSERVED", basis_level="A",
                quality_status="PASS", **t))
            out["inserted"] += 1
        if commit: db.commit()
        out["cost_status"] = COST_MARKER if out["quarantined"] else "TIERS_OBSERVED"
        return out
    except Exception:
        db.rollback()
        raise


# --- A7 coverage ----------------------------------------------------------------
def _subject_key(fund: Quant2Fund, version) -> str:
    base = re.sub(r"([A-Za-z])\s*$", "", fund.name or "").strip()
    return f"{fund.company or ''}|{base}"


def coverage_report(db: Session, *, min_points: int = 252,
                    max_stale_days: int = 14) -> dict:
    """Distinguish profiles / collected / qualified / real-observed PIT /
    assumed PIT subjects. Duplicate share classes count once."""
    funds = db.scalars(select(Quant2Fund)).all()
    versions = {v.fund_code: v for v in db.scalars(select(Quant2FundProfileVersion)
                .where(Quant2FundProfileVersion.valid_to.is_(None))).all()}
    nav_counts = dict(db.execute(select(Quant2FundNavVersion.fund_code,
                                        func.count(func.distinct(Quant2FundNavVersion.nav_date)))
                                 .group_by(Quant2FundNavVersion.fund_code)).all())
    nav_latest = dict(db.execute(select(Quant2FundNavVersion.fund_code,
                                        func.max(Quant2FundNavVersion.nav_date))
                                 .group_by(Quant2FundNavVersion.fund_code)).all())
    real_codes = {c for (c,) in db.execute(select(Quant2FundNavVersion.fund_code)
                  .where(Quant2FundNavVersion.basis_level.in_(("A", "B"))).distinct())}
    assumed_codes = {c for (c,) in db.execute(select(Quant2FundNavVersion.fund_code)
                     .where(Quant2FundNavVersion.assumed_available_at.is_not(None)).distinct())}
    global_latest = max(nav_latest.values()) if nav_latest else None
    cats: dict[str, dict] = {}
    seen_subjects: dict[str, set] = {}
    for f in funds:
        v = versions.get(f.code)
        cat = v.canonical_category if v else canonicalize_fund_type(f.fund_type, f.name)["canonical_category"]
        bucket = cats.setdefault(cat, {"profiles": 0, "collected_subjects": 0,
                                       "qualified_subjects": 0, "real_pit_subjects": 0,
                                       "assumed_pit_subjects": 0})
        bucket["profiles"] += 1
        subj = _subject_key(f, v)
        seen = seen_subjects.setdefault(cat, set())
        if subj in seen:
            continue
        seen.add(subj)
        if nav_counts.get(f.code, 0) > 0:
            bucket["collected_subjects"] += 1
        stale = (global_latest - nav_latest[f.code]).days if f.code in nav_latest and global_latest else 9999
        if nav_counts.get(f.code, 0) >= min_points and stale <= max_stale_days:
            bucket["qualified_subjects"] += 1
        if f.code in real_codes:
            bucket["real_pit_subjects"] += 1
        if f.code in assumed_codes:
            bucket["assumed_pit_subjects"] += 1
    targets = {c: (20 if c == "ETF" else 50) for c in cats}
    gate = "PASS" if cats and all(cats[c]["qualified_subjects"] >= targets[c]
                                   for c in cats if c != "UNKNOWN") else "BLOCKED"
    if any(cats[c]["qualified_subjects"] > 0 for c in cats) and gate != "PASS":
        gate = "PARTIAL"
    return {"categories": cats, "targets": targets, "min_points": min_points,
            "max_stale_days": max_stale_days, "DATA_COVERAGE_GATE": gate,
            "survivorship": SURVIVORSHIP_MARKER}
