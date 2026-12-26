"""D02-B01 index profile + broad-index PIT market foundation.

Frozen A02 rules (see docs/quant/d02/D02-B01-PIT-ALIGNMENT.md):
- MARKET_CLOSE is basis A: mainland daily bars are rule-available at
  trade_date 16:00 Asia/Shanghai, conservative, movable later only.
  Overseas / night-session / special sessions never reuse 16:00.
- Four evidence classes for historical bars: ORIGINAL_RULE (timely
  observation only; current dual-source agreement is recorded evidence
  but never proves the historical version, so it cannot upgrade
  backfill), BACKFILL_UNVERIFIED (backfill indistinguishable from a
  pre-observation revision -> first-observed B, never backfilled to
  16:00), REVISION (later changed payload, own available_at), and
  D_UNKNOWN / BACKCALC_PRE_LAUNCH (D level, available_at NULL).
- Append-only versions; A->B->A revisions all retained; identical
  re-collection is idempotent against the latest version only.
- PIT strict available_at < cutoff; production A/B only; missing stays
  MISSING (no fallback to a future version, no zero fill).
- Cross-source disagreement beyond registered field tolerances isolates
  as DATA_SOURCE_CONFLICT unless an approved, effective priority row
  exists. Candidate labels confer no authority; fetched_at never decides.
- No valid index profile -> no formal market rows. Legacy
  quant2_indices / quant2_index_daily are never upgraded to PIT data.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (Quant2IndexCollectionRun, Quant2IndexDailyVersion,
                        Quant2IndexProfile, Quant2IndexProviderAlias,
                        Quant2IndexSourcePriority)
from app.quant2.services.calendar_service import (encode_source_record_id,
                                                 pit_query)
from app.quant2.services.fund_foundation_service import _canon, _hash

SHANGHAI = ZoneInfo("Asia/Shanghai")
VALID_QUALITY = ("PASS", "WARNING")
INDEX_TYPES = ("BROAD", "INDUSTRY", "STYLE", "THEME")
# Registered field alignment tolerances (B01-4). Prices are index points
# quoted to 2dp by both candidates; volume/amount compare relatively and
# only when units match -- different units are never compared directly.
PRICE_TOLERANCE = Decimal("0.01")
CHANGE_PCT_TOLERANCE = Decimal("0.01")
VOLUME_REL_TOLERANCE = Decimal("0.001")
AMOUNT_REL_TOLERANCE = Decimal("0.001")
FIELD_TOLERANCES = {"open": PRICE_TOLERANCE, "high": PRICE_TOLERANCE,
                    "low": PRICE_TOLERANCE, "close": PRICE_TOLERANCE,
                    "change_pct": CHANGE_PCT_TOLERANCE}
# Timely observation window: fetched after the 16:00 rule moment and
# before trade_date+2 00:00 Shanghai still evidences the original bar.
TIMELY_WINDOW_DAYS = 2

# Seed registry (B01-1). Attributes are seed claims pending publisher
# verification (quality WARNING, evidence recorded); no fund-tracking or
# other relation is asserted. Provider codes verified by probe 2026-12-18
# for sina; eastmoney codes are the bare index codes (probe rate-limited).
SEED_INDICES = [
    {"index_id": "SSE:000001", "index_code": "000001", "publisher": "上海证券交易所",
     "publisher_namespace": "SSE", "market": "CN_SH", "name": "上证指数",
     "short_name": "上证指数", "base_date": date(1990, 12, 19),
     "base_point": Decimal("100"), "launch_date": date(1991, 7, 15),
     "sina": "sh000001", "em": "000001"},
    {"index_id": "SZSE:399001", "index_code": "399001", "publisher": "深圳证券交易所",
     "publisher_namespace": "SZSE", "market": "CN_SZ", "name": "深证成指",
     "short_name": "深证成指", "base_date": date(1994, 7, 20),
     "base_point": Decimal("1000"), "launch_date": date(1995, 1, 23),
     "sina": "sz399001", "em": "399001"},
    {"index_id": "CSI:000300", "index_code": "000300", "publisher": "中证指数有限公司",
     "publisher_namespace": "CSI", "market": "CN", "name": "沪深300",
     "short_name": "沪深300", "base_date": date(2004, 12, 31),
     "base_point": Decimal("1000"), "launch_date": date(2005, 4, 8),
     "sina": "sh000300", "em": "000300"},
    {"index_id": "CSI:000905", "index_code": "000905", "publisher": "中证指数有限公司",
     "publisher_namespace": "CSI", "market": "CN", "name": "中证500",
     "short_name": "中证500", "base_date": date(2004, 12, 31),
     "base_point": Decimal("1000"), "launch_date": date(2007, 1, 15),
     "sina": "sh000905", "em": "000905"},
    {"index_id": "CSI:000852", "index_code": "000852", "publisher": "中证指数有限公司",
     "publisher_namespace": "CSI", "market": "CN", "name": "中证1000",
     "short_name": "中证1000", "base_date": date(2004, 12, 31),
     "base_point": Decimal("1000"), "launch_date": date(2014, 10, 17),
     "sina": "sh000852", "em": "000852"},
    {"index_id": "SZSE:399006", "index_code": "399006", "publisher": "深圳证券交易所",
     "publisher_namespace": "SZSE", "market": "CN_SZ", "name": "创业板指",
     "short_name": "创业板指", "base_date": date(2010, 5, 31),
     "base_point": Decimal("1000"), "launch_date": date(2010, 6, 1),
     "sina": "sz399006", "em": "399006"},
    {"index_id": "SSE:000016", "index_code": "000016", "publisher": "上海证券交易所",
     "publisher_namespace": "SSE", "market": "CN_SH", "name": "上证50",
     "short_name": "上证50", "base_date": date(2003, 12, 31),
     "base_point": Decimal("1000"), "launch_date": date(2004, 1, 2),
     "sina": "sh000016", "em": "000016"},
    {"index_id": "SSE:000688", "index_code": "000688", "publisher": "上海证券交易所",
     "publisher_namespace": "SSE", "market": "CN_SH", "name": "科创50",
     "short_name": "科创50", "base_date": date(2019, 12, 31),
     "base_point": Decimal("1000"), "launch_date": date(2020, 7, 23),
     "sina": "sh000688", "em": "000688"},
]

SOURCE_INTERFACES = {
    "akshare_sina": {"interface": "index_zh_daily_sina", "provider": "sina",
                     "fields": "date/open/high/low/close/volume",
                     "volume_unit": "UNKNOWN", "amount_unit": "UNKNOWN",
                     "upstream_authorisation": "UNVERIFIED"},
    # C17: lineage provider_id for the same sina interface in the
    # INDEX_DAILY domain (cross_source_service.SOURCE_LINEAGE).
    "akshare_sina_index": {"interface": "index_zh_daily_sina",
                           "provider": "sina",
                           "fields": "date/open/high/low/close/volume",
                           "volume_unit": "UNKNOWN",
                           "amount_unit": "UNKNOWN",
                           "upstream_authorisation": "UNVERIFIED"},
    "akshare_em": {"interface": "index_zh_hist_em", "provider": "em",
                   "fields": "日期/开盘/收盘/最高/最低/成交量/成交额/涨跌幅",
                   "volume_unit": "UNKNOWN", "amount_unit": "UNKNOWN",
                   "upstream_authorisation": "UNVERIFIED"},
    # C17 publisher-site candidates: registered for lineage /
    # small-sample comparison only. No collection wiring, no
    # priority row, formal admission needs owner approval; units
    # undeclared upstream stay UNKNOWN (magnitude != declaration).
    "akshare_csindex": {"interface": "index_hist_csindex",
                        "provider": "csindex",
                        "fields": "日期/开盘/最高/最低/收盘/涨跌/涨跌幅/"
                                  "成交量/成交金额",
                        "volume_unit": "UNKNOWN",
                        "amount_unit": "UNKNOWN",
                        "upstream_authorisation": "UNVERIFIED"},
    "akshare_cni": {"interface": "index_hist_cni", "provider": "cni",
                    "fields": "日期/开盘价/最高价/最低价/收盘价/涨跌幅/"
                              "成交量/成交额",
                    "volume_unit": "UNKNOWN", "amount_unit": "UNKNOWN",
                    "upstream_authorisation": "UNVERIFIED"},
}

# Provider label != independent upstream. Two labels fed by the same
# upstream (e.g. akshare_sina and sina) are ONE source for cross-source
# evidence. Unregistered sources have unverified independence and can
# never count as dual-source agreement (R1.1 P1-01).
SOURCE_UPSTREAMS = {
    "akshare_sina": "sina", "sina": "sina",
    "akshare_sina_index": "sina",
    "akshare_em": "eastmoney", "em": "eastmoney",
    "eastmoney": "eastmoney",
    "akshare_csindex": "csindex", "csindex": "csindex",
    "akshare_cni": "cni", "cni": "cni",
}


def upstream_of(source: str) -> str | None:
    return SOURCE_UPSTREAMS.get(source)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def market_close_available(trade_date: date) -> datetime:
    """Frozen MARKET_CLOSE: trade_date 16:00 Asia/Shanghai (basis A)."""
    return datetime.combine(trade_date, time(16, 0),
                            tzinfo=SHANGHAI).astimezone(timezone.utc)


def profile_record_id(index_id: str) -> str:
    return encode_source_record_id(["index_profile", index_id])


def daily_record_id(index_id: str, trade_date: date, return_basis: str) -> str:
    return encode_source_record_id(
        ["index_daily", index_id, trade_date.isoformat(), return_basis])


def _next_version(existing) -> str:
    seq = [int(m.group(1)) for v in existing
           if (m := re.fullmatch(r"v(\d+)", v or ""))]
    return f"v{max(seq, default=0) + 1}"


# --- B01-1 profiles and aliases ---------------------------------------------
def current_profile(db: Session, index_id: str) -> Quant2IndexProfile | None:
    return db.scalar(select(Quant2IndexProfile).where(
        Quant2IndexProfile.index_id == index_id,
        Quant2IndexProfile.valid_to.is_(None)))


def register_profile(db: Session, rec: dict, *, source: str,
                     observed_at: datetime) -> dict:
    """Create/close-open a profile version. Identity must carry publisher
    namespace + code; bare-code registration is rejected. Unchanged
    re-observation is idempotent."""
    index_id = rec.get("index_id") or ""
    if ":" not in index_id or not rec.get("publisher_namespace") \
            or not rec.get("index_code"):
        raise ValueError("index identity requires publisher namespace + code")
    if index_id != f"{rec['publisher_namespace']}:{rec['index_code']}":
        raise ValueError("index_id must equal <publisher_namespace>:<index_code>")
    if rec.get("index_type", "BROAD") not in INDEX_TYPES:
        raise ValueError(f"index_type must be one of {INDEX_TYPES}")
    observed_at = _aware(observed_at)
    payload = {k: rec.get(k) for k in (
        "index_id", "index_code", "publisher", "publisher_namespace",
        "market", "name", "short_name", "index_type", "currency",
        "return_basis", "base_date", "base_point", "launch_date", "status")}
    ph = _hash(payload)
    cur = current_profile(db, index_id)
    if cur is not None and cur.raw_payload_hash == ph:
        return {"outcome": "UNCHANGED", "index_id": index_id,
                "version": cur.version}
    versions = db.scalars(select(Quant2IndexProfile.version).where(
        Quant2IndexProfile.index_id == index_id)).all()
    valid_from = observed_at.astimezone(SHANGHAI).date()
    if cur is not None:
        if valid_from <= cur.valid_from:
            raise ValueError("same-day profile change cannot be ordered by "
                             "date interval; quarantined by caller")
        cur.valid_to = valid_from
        db.flush()
    row = Quant2IndexProfile(
        index_id=index_id, index_code=rec["index_code"],
        publisher=rec["publisher"],
        publisher_namespace=rec["publisher_namespace"],
        market=rec.get("market", "CN"), name=rec["name"],
        short_name=rec.get("short_name"),
        index_type=rec.get("index_type", "BROAD"),
        currency=rec.get("currency", "CNY"),
        return_basis=rec.get("return_basis", "PRICE"),
        base_date=rec.get("base_date"), base_point=rec.get("base_point"),
        launch_date=rec.get("launch_date"),
        status=rec.get("status", "ACTIVE"),
        valid_from=valid_from, source=source,
        source_record_id=profile_record_id(index_id),
        version=_next_version(versions), raw_payload_hash=ph,
        fetched_at=observed_at, available_at=observed_at,
        available_at_basis="FIRST_OBSERVED", basis_level="A",
        quality_status=rec.get("quality_status", "WARNING"),
        detail=rec.get("detail", {}))
    db.add(row)
    db.commit()
    return {"outcome": "NEW_VERSION", "index_id": index_id,
            "version": row.version}


def register_alias(db: Session, index_id: str, provider: str,
                   provider_code: str, *, role: str, source: str,
                   observed_at: datetime, evidence: str | None = None) -> dict:
    """Alias mapping with collision guard: one current provider_code may
    not identify two indices; one index has one current code per provider."""
    if current_profile(db, index_id) is None:
        raise ValueError(f"no index profile for {index_id}")
    clash = db.scalar(select(Quant2IndexProviderAlias).where(
        Quant2IndexProviderAlias.provider == provider,
        Quant2IndexProviderAlias.provider_code == provider_code,
        Quant2IndexProviderAlias.valid_to.is_(None)))
    if clash is not None:
        if clash.index_id == index_id:
            return {"outcome": "UNCHANGED", "index_id": index_id}
        raise ValueError(
            f"alias collision: {provider}:{provider_code} already maps to "
            f"{clash.index_id}, refusing {index_id}")
    mine = db.scalar(select(Quant2IndexProviderAlias).where(
        Quant2IndexProviderAlias.index_id == index_id,
        Quant2IndexProviderAlias.provider == provider,
        Quant2IndexProviderAlias.valid_to.is_(None)))
    valid_from = _aware(observed_at).astimezone(SHANGHAI).date()
    if mine is not None:
        if valid_from <= mine.valid_from:
            raise ValueError("same-day alias change cannot be ordered")
        mine.valid_to = valid_from
        db.flush()
    db.add(Quant2IndexProviderAlias(
        index_id=index_id, provider=provider, provider_code=provider_code,
        role=role, valid_from=valid_from, source=source, evidence=evidence))
    db.commit()
    return {"outcome": "NEW_ALIAS", "index_id": index_id}


def resolve_alias(db: Session, provider: str,
                  provider_code: str) -> str | None:
    row = db.scalar(select(Quant2IndexProviderAlias).where(
        Quant2IndexProviderAlias.provider == provider,
        Quant2IndexProviderAlias.provider_code == provider_code,
        Quant2IndexProviderAlias.valid_to.is_(None)))
    return row.index_id if row else None


def seed_profiles(db: Session, *, observed_at: datetime) -> dict:
    out = []
    for seed in SEED_INDICES:
        rec = {k: seed[k] for k in (
            "index_id", "index_code", "publisher", "publisher_namespace",
            "market", "name", "short_name", "base_date", "base_point",
            "launch_date")}
        rec.update(index_type="BROAD", currency="CNY", return_basis="PRICE",
                   status="ACTIVE", quality_status="WARNING",
                   detail={"seed": True,
                           "attribute_evidence": "seed_registry_unverified",
                           "note": "base/launch pending publisher verification"})
        r = register_profile(db, rec, source="seed_registry",
                             observed_at=observed_at)
        register_alias(db, seed["index_id"], "sina", seed["sina"],
                       role="PRIMARY_CANDIDATE", source="seed_registry",
                       observed_at=observed_at,
                       evidence="probe 2026-12-18 index_zh_daily_sina OK")
        register_alias(db, seed["index_id"], "em", seed["em"],
                       role="SECONDARY_CANDIDATE", source="seed_registry",
                       observed_at=observed_at,
                       evidence="probe 2026-12-18 rate-limited, code unverified")
        out.append(r)
    return {"seeded": out}


# --- B01-2 daily versions -----------------------------------------------------
def _bar_payload(index_id, r, return_basis):
    return {"index_id": index_id, "trade_date": r["trade_date"],
            "open": r.get("open"), "high": r.get("high"),
            "low": r.get("low"), "close": r.get("close"),
            "volume": r.get("volume"), "amount": r.get("amount"),
            "change_pct": r.get("change_pct"),
            "return_basis": return_basis}


def _ohlc_valid(r) -> str | None:
    vals = [r.get(k) for k in ("open", "high", "low", "close")]
    if any(v is None for v in vals):
        return "missing OHLC field"
    o, h, lo, c = (Decimal(v) for v in vals)
    if min(o, h, lo, c) <= 0:
        return "non-positive price"
    if h < max(o, c, lo) or lo > min(o, c, h):
        return "OHLC ordering violated"
    if r.get("volume") is not None and Decimal(r["volume"]) < 0:
        return "negative volume"
    if r.get("amount") is not None and Decimal(r["amount"]) < 0:
        return "negative amount"
    return None


def ingest_index_daily(db: Session, index_id: str, rows: list[dict], *,
                       source: str, fetched_at: datetime | None,
                       return_basis: str = "PRICE",
                       volume_unit: str = "UNKNOWN",
                       amount_unit: str = "UNKNOWN",
                       cross_verified_dates: set | None = None,
                       collection_run_id: str | None = None) -> dict:
    """Append-only ingest with evidence classification.

    cross_verified_dates: trade_dates where an independent second source
    currently agrees. Recorded in detail only: present-day agreement
    does not prove which version was available historically, so it
    never upgrades backfill to A/MARKET_CLOSE (R1.2). Historical
    backfill stays B-level first-observed. A changed payload is a
    REVISION with its own
    available_at; it never inherits the original 16:00.
    Time leakage (final bar fetched before its market close) fails the
    whole batch: nothing is written."""
    profile = current_profile(db, index_id)
    if profile is None:
        raise ValueError(f"no index profile for {index_id}; formal market "
                         "rows refused (no placeholder profiles)")
    if return_basis != profile.return_basis:
        raise ValueError(
            f"return basis {return_basis} != profile basis "
            f"{profile.return_basis}; price/total/net series never mix")
    fetched = _aware(fetched_at) if fetched_at else None
    # Leakage pre-check over the whole batch before any write.
    if fetched is not None:
        for r in rows:
            if fetched < market_close_available(r["trade_date"]):
                raise ValueError(
                    "time leakage: final daily bar fetched before market "
                    f"close for {r['trade_date']}; whole batch rejected")
    stats = {"inserted": 0, "duplicates": 0, "revisions": 0,
             "quarantined": 0, "invalid": 0, "by_evidence": {}}
    cross = cross_verified_dates or set()
    for r in rows:
        td = r["trade_date"]
        ph = _hash(_bar_payload(index_id, r, return_basis))
        srid = daily_record_id(index_id, td, return_basis)
        existing = db.scalars(select(Quant2IndexDailyVersion).where(
            Quant2IndexDailyVersion.source == source,
            Quant2IndexDailyVersion.source_record_id == srid)
            .order_by(Quant2IndexDailyVersion.created_at,
                      Quant2IndexDailyVersion.id)).all()
        latest = existing[-1] if existing else None
        if latest is not None and latest.raw_payload_hash == ph:
            stats["duplicates"] += 1
            continue
        is_revision = latest is not None
        problem = _ohlc_valid(r)
        if profile.launch_date is not None and td < profile.launch_date:
            evidence, basis, level, avail, quality = (
                "BACKCALC_PRE_LAUNCH", "UNKNOWN", "D", None, "QUARANTINED")
            detail = {"reason": "pre-launch back-calculated series; not "
                                "contemporaneously available"}
        elif fetched is None or source in ("", "unknown"):
            evidence, basis, level, avail, quality = (
                "D_UNKNOWN", "UNKNOWN", "D", None, "QUARANTINED")
            detail = {"reason": "no source/observation-time evidence"}
        elif is_revision:
            evidence, basis, level, avail, quality = (
                "REVISION", "FIRST_OBSERVED", "A", fetched, "WARNING")
            detail = {"reason": "changed payload after first observation"}
        elif fetched < datetime.combine(
                td + timedelta(days=TIMELY_WINDOW_DAYS), time(0, 0),
                tzinfo=SHANGHAI).astimezone(timezone.utc):
            evidence, basis, level, avail, quality = (
                "ORIGINAL_RULE", "MARKET_CLOSE", "A",
                market_close_available(td), "PASS")
            detail = {"stability_evidence": "timely_observation"}
        else:
            evidence, basis, level, avail, quality = (
                "BACKFILL_UNVERIFIED", "BACKFILL_FIRST_OBSERVED", "B",
                fetched, "WARNING")
            detail = {"reason": "backfill; original vs pre-observation "
                                "revision indistinguishable",
                      "cross_source_current_agreement": td in cross,
                      "basis_upgrade": "NONE_CURRENT_AGREEMENT_NOT_"
                                       "HISTORICAL_EVIDENCE"}
        if problem:
            quality = "INVALID"
            detail = {**detail, "ohlc_problem": problem}
            stats["invalid"] += 1
        if quality == "QUARANTINED":
            stats["quarantined"] += 1
        if is_revision:
            stats["revisions"] += 1
        stats["by_evidence"][evidence] = stats["by_evidence"].get(evidence, 0) + 1
        db.add(Quant2IndexDailyVersion(
            index_id=index_id, trade_date=td,
            open=r.get("open"), high=r.get("high"), low=r.get("low"),
            close=r.get("close"), volume=r.get("volume"),
            volume_unit=volume_unit, amount=r.get("amount"),
            amount_unit=amount_unit, change_pct=r.get("change_pct"),
            currency=profile.currency, return_basis=return_basis,
            source=source, source_record_id=srid,
            version=_next_version([e.version for e in existing]),
            raw_payload_hash=ph, fetched_at=fetched, available_at=avail,
            available_at_basis=basis, basis_level=level,
            evidence_class=evidence, is_revision=is_revision,
            quality_status=quality,
            quality_detail=problem, collection_run_id=collection_run_id,
            detail=detail))
        stats["inserted"] += 1
        db.flush()
    db.commit()
    return stats


def _rel_agree(a, b, rel) -> bool:
    a, b = Decimal(a), Decimal(b)
    if a == b:
        return True
    denom = max(abs(a), abs(b))
    return denom > 0 and abs(a - b) / denom <= rel


def bars_agreement_detail(rows: list) -> dict:
    """Field-level agreement detail (R1.1 P1-01).

    FULL only when every registered field (OHLC, change_pct, volume,
    amount) was actually compared within tolerance under identical
    known units. Missing fields or unknown units are PARTIAL at best
    -- never silently counted as agreeing, and never upgraded to a
    complete-bar claim. Present-but-different known units, missing
    OHLC, or any beyond-tolerance field is CONFLICT."""
    compared, incomparable, conflict = [], [], []
    for field, tol in FIELD_TOLERANCES.items():
        vals = [getattr(r, field) for r in rows]
        if any(v is None for v in vals):
            if field in ("open", "high", "low", "close"):
                conflict.append(field)
            else:
                incomparable.append(field)
            continue
        compared.append(field)
        if max(vals) - min(vals) > tol:
            conflict.append(field)
    for field, unit_field, rel in (("volume", "volume_unit", VOLUME_REL_TOLERANCE),
                                   ("amount", "amount_unit", AMOUNT_REL_TOLERANCE)):
        vals = [(getattr(r, field), getattr(r, unit_field)) for r in rows]
        present = [(v, u) for v, u in vals if v is not None]
        if len(present) < len(vals) or len(present) < 2:
            incomparable.append(field)
            continue
        units = {u for _, u in present}
        if len(units) > 1:
            conflict.append(field)  # different known units never compared
            continue
        if present[0][1] == "UNKNOWN":
            incomparable.append(field)  # unverified unit: not agreement
            continue
        compared.append(field)
        base = present[0][0]
        if any(not _rel_agree(base, v, rel) for v, _ in present[1:]):
            conflict.append(field)
    if conflict:
        status = "CONFLICT"
    elif incomparable:
        status = "PARTIAL_FIELDS_AGREED"
    else:
        status = "FULL_FIELDS_AGREED"
    return {"status": status, "compared_fields": compared,
            "incomparable_fields": incomparable,
            "conflict_fields": conflict}


def bars_agree(rows: list) -> bool:
    """No field-level conflict (partial agreement is not a conflict,
    but it is also not complete-bar agreement; see detail)."""
    return bars_agreement_detail(rows)["status"] != "CONFLICT"


def _approved_priorities(db: Session, on: date) -> dict[str, int]:
    rows = db.scalars(select(Quant2IndexSourcePriority).where(
        Quant2IndexSourcePriority.domain == "index_daily",
        Quant2IndexSourcePriority.status == "APPROVED",
        Quant2IndexSourcePriority.effective_from <= on)).all()
    out = {}
    for r in rows:
        if r.effective_to is None or on < r.effective_to:
            out[r.source] = r.priority
    return out


def _select_date(db: Session, td: date, rows: list) -> dict:
    """Select one trade_date from rows already PIT-filtered for a
    cutoff. Returns {"item": ...} or {"conflict": ...}. Cross-source
    agreement requires >=2 distinct registered independent upstreams
    and identical index/date/return-basis; partial-field agreement is
    labelled partial and never counts as complete-bar agreement."""
    by_source: dict[str, list] = {}
    for r in rows:
        by_source.setdefault(r.source, []).append(r)
    winners = []
    for source in sorted(by_source):
        items_s = by_source[source]
        top_avail = max(_aware(r.available_at) for r in items_s)
        top = [r for r in items_s if _aware(r.available_at) == top_avail]
        if len({r.raw_payload_hash for r in top}) > 1:
            return {"conflict": {"trade_date": str(td),
                                 "reason": "DATA_SOURCE_CONFLICT",
                                 "detail": "same-time differing versions",
                                 "sources": sorted(by_source)}}
        winners.append(sorted(top, key=lambda r: r.id)[0])
    if len({w.return_basis for w in winners}) > 1 or \
            len({w.index_id for w in winners}) > 1:
        return {"conflict": {"trade_date": str(td),
                             "reason": "DATA_SOURCE_CONFLICT",
                             "detail": "index/return-basis mismatch",
                             "sources": sorted(w.source for w in winners)}}
    detail = bars_agreement_detail(winners) if len(winners) > 1 else {
        "status": "SINGLE_SOURCE", "compared_fields": [],
        "incomparable_fields": [], "conflict_fields": []}
    upstreams = [upstream_of(w.source) for w in winners]
    independent = len({u for u in upstreams if u}) >= 2 and \
        all(u is not None for u in upstreams)
    if len(winners) > 1 and detail["status"] == "CONFLICT":
        priorities = _approved_priorities(db, td)
        if all(w.source in priorities for w in winners):
            winners.sort(key=lambda w: (priorities[w.source], w.source, w.id))
            return {"item": {"row": winners[0],
                             "conflict_resolved_by_priority": True,
                             "sources": sorted(w.source for w in winners),
                             "upstreams": sorted({u for u in upstreams if u}),
                             "cross_source_status": "CONFLICT_RESOLVED_BY_PRIORITY",
                             "cross_source_agreed": False,
                             "cross_source_partial_agreed": False,
                             "compared_fields": detail["compared_fields"],
                             "incomparable_fields": detail["incomparable_fields"],
                             "conflict_fields": detail["conflict_fields"]}}
        return {"conflict": {"trade_date": str(td),
                             "reason": "DATA_SOURCE_CONFLICT",
                             "sources": sorted(w.source for w in winners),
                             "conflict_fields": detail["conflict_fields"]}}
    if len(winners) == 1:
        status = "SINGLE_SOURCE"
    elif not independent:
        status = ("SINGLE_UPSTREAM_MULTIPLE_PROVIDERS"
                  if len({u for u in upstreams if u}) == 1
                  and all(u is not None for u in upstreams)
                  else "INDEPENDENCE_UNVERIFIED")
    else:
        status = detail["status"]
    winners.sort(key=lambda w: (w.source, w.id))
    return {"item": {"row": winners[0],
                     "sources": sorted(w.source for w in winners),
                     "upstreams": sorted({u for u in upstreams if u}),
                     "cross_source_status": status,
                     "cross_source_agreed": status == "FULL_FIELDS_AGREED",
                     "cross_source_partial_agreed":
                         status == "PARTIAL_FIELDS_AGREED",
                     "compared_fields": detail["compared_fields"],
                     "incomparable_fields": detail["incomparable_fields"],
                     "conflict_fields": detail["conflict_fields"]}}


def index_pit(db: Session, index_id: str, cutoff: datetime, *,
              start: date | None = None, end: date | None = None) -> dict:
    """Production PIT selection: A/B, valid quality, strict < cutoff.
    Per source the latest available version wins (same-avail differing
    payload = conflict); cross-source disagreement isolates as missing
    unless an approved priority covers every disagreeing source."""
    cutoff = _aware(cutoff)
    q = select(Quant2IndexDailyVersion).where(
        Quant2IndexDailyVersion.index_id == index_id)
    if start:
        q = q.where(Quant2IndexDailyVersion.trade_date >= start)
    if end:
        q = q.where(Quant2IndexDailyVersion.trade_date <= end)
    by_date: dict[date, list] = {}
    for r in db.scalars(q).all():
        if r.quality_status not in VALID_QUALITY or r.basis_level not in ("A", "B"):
            continue
        if r.available_at is None or not _aware(r.available_at) < cutoff:
            continue
        by_date.setdefault(r.trade_date, []).append(r)
    items, conflicts = [], []
    for td in sorted(by_date):
        out = _select_date(db, td, by_date[td])
        if "item" in out:
            items.append(out["item"])
        else:
            conflicts.append(out["conflict"])
    return {"index_id": index_id, "cutoff": cutoff.isoformat(),
            "items": items, "conflicts": conflicts,
            "research_eligible": bool(items) and not conflicts}


def assert_no_leakage(rows, cutoff: datetime) -> None:
    """Whole-batch leakage gate: any selected row available at/after the
    cutoff fails the batch (never silently downgraded)."""
    cutoff = _aware(cutoff)
    for r in rows:
        if r.available_at is None or not _aware(r.available_at) < cutoff:
            raise ValueError(
                f"time leakage: {r.index_id} {r.trade_date} available_at "
                f"{r.available_at} not < cutoff {cutoff}")


INDEX_CALENDAR_MARKETS = {
    "CN_SH": ("SSE",), "CN_SZ": ("SZSE",), "CN": ("SSE", "SZSE"),
}


def calendar_reconciliation(db: Session, profile, collected_dates: set,
                            start: date, end: date,
                            cutoff: datetime) -> dict:
    """Reconcile collected index dates against D01.2 authoritative PIT
    calendar evidence only. A date is an expected trading day only when
    every required exchange has formal (official-verified, admitted)
    evidence and all agree it is open; likewise closed. Missing,
    conflicted, third-party-only, or disagreeing evidence is UNKNOWN --
    never filled from weekdays and never treated as zero return."""
    markets = INDEX_CALENDAR_MARKETS.get(profile.market, ())
    total_days = (end - start).days + 1 if end >= start else 0
    if not markets or total_days == 0:
        return {"status": "UNKNOWN", "markets": list(markets),
                "total_calendar_days": total_days, "evidenced_days": 0,
                "expected_trading_days": 0, "closed_days": 0,
                "unknown_days": total_days, "missing_dates": [],
                "missing_count": 0, "expected_trading_dates": [],
                "collected_on_closed_count": 0,
                "collected_on_unknown_count": len(
                    [d for d in collected_dates if start <= d <= end]),
                "basis": "authoritative_calendar_unavailable"}
    per_market = {
        m: {d.trade_date: d for d in pit_query(
            db, market=m, start=start, end=end, as_of_cutoff=cutoff,
            authoritative_only=True)}
        for m in markets}
    expected, closed, unknown = set(), set(), set()
    cur = start
    while cur <= end:
        days = [per_market[m][cur] for m in markets]
        if all(d.formal_use_allowed for d in days) and \
                len({d.is_open for d in days}) == 1:
            (expected if days[0].is_open else closed).add(cur)
        else:
            unknown.add(cur)
        cur += timedelta(days=1)
    missing = sorted(expected - collected_dates)
    return {
        "status": "AUTHORITATIVE" if not unknown else "PARTIAL_UNKNOWN",
        "markets": list(markets), "total_calendar_days": total_days,
        "evidenced_days": len(expected) + len(closed),
        "expected_trading_days": len(expected),
        "expected_trading_dates": [str(d) for d in sorted(expected)],
        "closed_days": len(closed), "unknown_days": len(unknown),
        "missing_dates": [str(d) for d in missing[:1000]],
        "missing_dates_truncated": len(missing) > 1000,
        "missing_count": len(missing),
        "collected_on_closed_count": len(collected_dates & closed),
        "collected_on_unknown_count": len(collected_dates & unknown),
        "basis": "d01_2_authoritative_pit_calendar_strict_before_cutoff",
    }


def cross_source_evidence(primary_rows: list[dict],
                          secondary_rows: list[dict], *,
                          primary_source: str,
                          secondary_source: str,
                          index_id: str | None = None,
                          return_basis: str | None = None) -> dict:
    """Field-level evidence over the actual common scope only (R1.1).

    Independence is by registered upstream, not provider label: the
    same upstream on both sides is never dual-source evidence, and
    unregistered sources are INDEPENDENCE_UNVERIFIED. Identity
    (index_id / return_basis, when carried) must match; duplicate
    same-date rows that disagree are isolated as conflicts, never
    silently overwritten. FULL agreement requires every registered
    field compared under identical known units; anything less is
    PARTIAL. This records evidence; it never upgrades a historical
    row's basis level by itself."""
    up_p, up_s = upstream_of(primary_source), upstream_of(secondary_source)
    independent = bool(up_p and up_s and up_p != up_s)
    independence = ("INDEPENDENT_UPSTREAMS" if independent else
                    "SAME_UPSTREAM" if up_p and up_p == up_s
                    else "INDEPENDENCE_UNVERIFIED")

    def _index(rows, side):
        by_date, dup_conflicts, identity_conflicts = {}, [], []
        for r in rows:
            if index_id is not None and r.get("index_id") not in (None, index_id):
                identity_conflicts.append({"trade_date": str(r["trade_date"]),
                                           "side": side, "field": "index_id"})
                continue
            if return_basis is not None and r.get("return_basis") not in (None, return_basis):
                identity_conflicts.append({"trade_date": str(r["trade_date"]),
                                           "side": side, "field": "return_basis"})
                continue
            td = r["trade_date"]
            if td in by_date:
                prev = by_date[td]
                if prev is None:
                    # Already isolated by an earlier duplicate conflict:
                    # stays isolated, never re-admitted, no .get on None.
                    dup_conflicts.append({"trade_date": str(td),
                                          "side": side})
                    continue
                keys = ("open", "high", "low", "close", "volume", "amount",
                        "change_pct")
                if any(prev.get(k) != r.get(k) for k in keys):
                    dup_conflicts.append({"trade_date": str(td), "side": side})
                    by_date[td] = None  # isolated, never overwritten
                continue
            by_date[td] = r
        return by_date, dup_conflicts, identity_conflicts

    primary, dup_p, id_p = _index(primary_rows, "primary")
    secondary, dup_s, id_s = _index(secondary_rows, "secondary")
    dup_conflicts = dup_p + dup_s
    identity_conflicts = id_p + id_s
    common = sorted(td for td in set(primary) & set(secondary)
                    if primary[td] is not None and secondary[td] is not None)
    full, partial, conflicts, incomparable = [], [], [], []
    fields_compared: dict[str, int] = {}
    for td in common:
        a, b = primary[td], secondary[td]
        if a.get("index_id") and b.get("index_id") and a["index_id"] != b["index_id"]:
            identity_conflicts.append({"trade_date": str(td), "field": "index_id"})
            continue
        if a.get("return_basis") and b.get("return_basis") and a["return_basis"] != b["return_basis"]:
            identity_conflicts.append({"trade_date": str(td), "field": "return_basis"})
            continue
        bad, compared, incomp = [], 0, []
        for field, tol in FIELD_TOLERANCES.items():
            if a.get(field) is None or b.get(field) is None:
                if field in ("open", "high", "low", "close"):
                    bad.append(field)
                else:
                    incomp.append(field)
                continue
            compared += 1
            fields_compared[field] = fields_compared.get(field, 0) + 1
            if abs(Decimal(a[field]) - Decimal(b[field])) > tol:
                bad.append(field)
        for field, unit_field, rel in (
                ("volume", "volume_unit", VOLUME_REL_TOLERANCE),
                ("amount", "amount_unit", AMOUNT_REL_TOLERANCE)):
            if a.get(field) is None or b.get(field) is None:
                incomp.append(field)
                continue
            ua, ub = a.get(unit_field, "UNKNOWN"), b.get(unit_field, "UNKNOWN")
            if ua != ub and "UNKNOWN" not in (ua, ub):
                bad.append(field)  # different known units: conflict
                continue
            if ua == "UNKNOWN" or ub == "UNKNOWN":
                incomparable.append({"trade_date": str(td), "field": field,
                                     "primary_unit": ua, "secondary_unit": ub})
                incomp.append(field)
                continue
            compared += 1
            fields_compared[field] = fields_compared.get(field, 0) + 1
            if not _rel_agree(a[field], b[field], rel):
                bad.append(field)
        if bad:
            conflicts.append({"trade_date": str(td), "fields": bad})
        elif not independent:
            pass  # same/unverified upstream: compared, never agreed
        elif incomp:
            partial.append(td)
        elif compared:
            full.append(td)
    agreed = full + partial
    return {
        "primary_source": primary_source,
        "secondary_source": secondary_source,
        "primary_upstream": up_p,
        "secondary_upstream": up_s,
        "independence_status": independence,
        "common_dates": len(common),
        "agreed_dates": len(agreed),
        "full_agreed_dates": len(full),
        "partial_agreed_dates": len(partial),
        "agreement_status": ("FULL_FIELDS_AGREED" if full and not partial
                             else "PARTIAL_FIELDS_AGREED" if agreed
                             else "NO_AGREEMENT"),
        "conflict_dates": len(conflicts),
        "conflicts": conflicts,
        "duplicate_conflicts": dup_conflicts,
        "identity_conflicts": identity_conflicts,
        "conflict_rate": (len(conflicts) / len(common)) if common else None,
        "fields_compared": fields_compared,
        "incomparable_field_observations": len(incomparable),
        "incomparable": incomparable,
        "scope_from": str(common[0]) if common else None,
        "scope_to": str(common[-1]) if common else None,
        "basis_upgrade": "NONE_AUTOMATIC",
    }


def coverage_report(db: Session, *, cutoff: datetime | None = None) -> dict:
    """Five coverage bases kept strictly separate (collected / current
    visible / historical PIT / authoritative calendar / cross-source
    verified). Weekday missing estimate remains a labelled estimate;
    authoritative reconciliation uses D01.2 formal calendar evidence
    only, unknown ranges stay UNKNOWN, missing is never zero return."""
    cutoff = _aware(cutoff) if cutoff else datetime.now(timezone.utc)
    profiles = db.scalars(select(Quant2IndexProfile).where(
        Quant2IndexProfile.valid_to.is_(None))
        .order_by(Quant2IndexProfile.index_id)).all()
    out = []
    for p in profiles:
        rows = db.scalars(select(Quant2IndexDailyVersion).where(
            Quant2IndexDailyVersion.index_id == p.index_id)).all()
        pit = index_pit(db, p.index_id, cutoff)
        qualified_dates = {i["row"].trade_date for i in pit["items"]}
        collected_dates = {r.trade_date for r in rows}
        by_evidence, by_basis, by_quality = {}, {}, {}
        for r in rows:
            by_evidence[r.evidence_class] = by_evidence.get(r.evidence_class, 0) + 1
            by_basis[r.basis_level] = by_basis.get(r.basis_level, 0) + 1
            by_quality[r.quality_status] = by_quality.get(r.quality_status, 0) + 1
        sources = sorted({r.source for r in rows})
        field_complete = {}
        for f in ("open", "high", "low", "close", "volume", "amount",
                  "change_pct"):
            field_complete[f] = sum(1 for r in rows if getattr(r, f) is not None)
        weekday_missing = None
        if qualified_dates:
            lo, hi = min(qualified_dates), max(qualified_dates)
            weekdays = {lo + timedelta(days=i)
                        for i in range((hi - lo).days + 1)
                        if (lo + timedelta(days=i)).weekday() < 5}
            weekday_missing = len(weekdays - qualified_dates)
        ten_years = bool(qualified_dates) and (
            max(qualified_dates) - min(qualified_dates)).days >= 3650
        # Five coverage bases, never conflated (R1 P1): B-level backfill
        # is current-visible only; historical PIT requires an A-level
        # ORIGINAL_RULE row available by its own market-close rule moment.
        # Historical PIT (R1.1 P1-02): evaluate each trade_date at its
        # own historical cutoff (just after the 16:00 rule moment),
        # selecting among versions legally available then -- NOT the
        # current latest version. A later revision therefore cannot
        # erase originally-valid historical coverage, and B-level
        # backfill (available at first observation, long after the
        # historical cutoff) never counts.
        rows_by_date: dict[date, list] = {}
        for r in rows:
            rows_by_date.setdefault(r.trade_date, []).append(r)
        historical_dates = set()
        for td, day_rows in rows_by_date.items():
            hist_cutoff = market_close_available(td) + timedelta(microseconds=1)
            if hist_cutoff > cutoff:
                continue
            eligible = [r for r in day_rows
                        if r.quality_status in VALID_QUALITY
                        and r.basis_level in ("A", "B")
                        and r.available_at is not None
                        and _aware(r.available_at) < hist_cutoff]
            if not eligible:
                continue
            sel = _select_date(db, td, eligible)
            if "item" not in sel:
                continue
            w = sel["item"]["row"]
            if (w.basis_level == "A"
                    and w.evidence_class == "ORIGINAL_RULE"
                    and _aware(w.available_at) <= market_close_available(td)):
                historical_dates.add(td)
        cross_dates = {i["row"].trade_date for i in pit["items"]
                       if i.get("cross_source_agreed")}
        cross_partial_dates = {i["row"].trade_date for i in pit["items"]
                               if i.get("cross_source_partial_agreed")}
        cal_start = min(qualified_dates) if qualified_dates else (
            min(collected_dates) if collected_dates else None)
        cal_end = max(qualified_dates) if qualified_dates else (
            max(collected_dates) if collected_dates else None)
        calendar = (calendar_reconciliation(
            db, p, collected_dates, cal_start, cal_end, cutoff)
            if cal_start is not None else {
                "status": "UNKNOWN", "markets": list(
                    INDEX_CALENDAR_MARKETS.get(p.market, ())),
                "total_calendar_days": 0, "evidenced_days": 0,
                "expected_trading_days": 0, "closed_days": 0,
                "unknown_days": 0, "missing_dates": [], "missing_count": 0,
                "collected_on_closed_count": 0,
                "collected_on_unknown_count": 0,
                "basis": "no_collected_range"})

        def _metric(dates, denominator, basis):
            return {"dates": dates, "denominator": denominator,
                    "ratio": (dates / denominator) if denominator else None,
                    "basis": basis}

        coverage_bases = {
            "COLLECTED_COVERAGE": {
                **_metric(len(collected_dates), len(collected_dates),
                          "distinct_collected_trade_dates_all_versions"),
                "rows": len(rows)},
            "CURRENT_VISIBLE_COVERAGE": _metric(
                len(qualified_dates), len(collected_dates),
                "production_pit_selected_at_cutoff_including_b_backfill"),
            "HISTORICAL_PIT_COVERAGE": {
                **_metric(len(historical_dates), len(qualified_dates),
                          "a_original_rule_selected_at_historical_cutoff"),
                # Collected-share and authoritative-calendar completeness
                # are different denominators, reported separately; the
                # calendar ratio stays None (UNKNOWN) without formal
                # expected-trading-day evidence.
                "collected_denominator": len(collected_dates),
                "collected_ratio": (len(historical_dates) / len(collected_dates)
                                    if collected_dates else None),
                "authoritative_expected_trading_days":
                    calendar["expected_trading_days"],
                # Numerator is the intersection with authoritative
                # confirmed trading days in the same range; partial
                # calendar evidence is PARTIAL and ratio can never
                # exceed 100% (R1.2).
                "authoritative_numerator": len(historical_dates & {
                    date.fromisoformat(d) for d in
                    calendar.get("expected_trading_dates", [])}),
                "authoritative_ratio": (
                    len(historical_dates & {
                        date.fromisoformat(d) for d in
                        calendar.get("expected_trading_dates", [])})
                    / calendar["expected_trading_days"]
                    if calendar["expected_trading_days"] else None),
                "authoritative_coverage_status": (
                    "UNKNOWN" if not calendar["expected_trading_days"]
                    else "PARTIAL" if calendar["unknown_days"]
                    else "AUTHORITATIVE"),
                "calendar_status": calendar["status"]},
            "AUTHORITATIVE_CALENDAR_COVERAGE": _metric(
                calendar["evidenced_days"], calendar["total_calendar_days"],
                calendar["basis"]),
            "CROSS_SOURCE_VERIFIED_COVERAGE": {
                **_metric(len(cross_dates), len(qualified_dates),
                          "pit_dates_full_field_agreement_independent_upstreams"),
                "partial_field_dates": len(cross_partial_dates),
                "partial_basis": "partial_fields_agreed_not_complete_bar"},
        }
        if qualified_dates and len(cross_dates) == len(qualified_dates):
            cross_validation = "DUAL_SOURCE_VERIFIED"
        elif cross_dates or cross_partial_dates:
            cross_validation = "PARTIAL_DUAL_SOURCE"
        else:
            cross_validation = "INSUFFICIENT_SINGLE_SOURCE"
        out.append({
            "index_id": p.index_id, "name": p.name,
            "launch_date": str(p.launch_date) if p.launch_date else None,
            "collected_rows": len(rows),
            "collected_dates": len(collected_dates),
            "qualified_pit_dates": len(qualified_dates),
            "qualified_from": str(min(qualified_dates)) if qualified_dates else None,
            "qualified_to": str(max(qualified_dates)) if qualified_dates else None,
            "ten_year_qualified_span": ten_years,
            "sources": sources,
            "coverage_bases": coverage_bases,
            "historical_pit_dates": len(historical_dates),
            "cross_source_verified_dates": len(cross_dates),
            "cross_source_partial_dates": len(cross_partial_dates),
            "cross_source_verified": bool(cross_dates),
            "cross_validation": cross_validation,
            "calendar_reconciliation": calendar,
            "conflict_dates": len(pit["conflicts"]),
            "by_evidence": by_evidence, "by_basis": by_basis,
            "by_quality": by_quality, "field_complete": field_complete,
            "weekday_missing_estimate": weekday_missing,
            "weekday_missing_basis": "weekday_estimate_not_authoritative_calendar",
        })
    return {"cutoff": cutoff.isoformat(), "indices": out,
            "gate": "PARTIAL" if out else "BLOCKED"}


def quality_audit(db: Session, index_id: str) -> dict:
    rows = db.scalars(select(Quant2IndexDailyVersion).where(
        Quant2IndexDailyVersion.index_id == index_id)).all()
    pit = index_pit(db, index_id, datetime.now(timezone.utc))
    return {"index_id": index_id, "total_versions": len(rows),
            "invalid": sum(1 for r in rows if r.quality_status == "INVALID"),
            "quarantined": sum(1 for r in rows
                               if r.quality_status == "QUARANTINED"),
            "revisions": sum(1 for r in rows if r.is_revision),
            "d_level": sum(1 for r in rows if r.basis_level == "D"),
            "conflicts": pit["conflicts"],
            "priorities_registered": _approved_priorities(
                db, date.today())}


def collect_index(db: Session, provider, index_id: str, *,
                  source_kind: str = "akshare_sina",
                  cross_rows: list[dict] | None = None,
                  cross_source: str | None = None) -> dict:
    """One low-frequency collection attempt with a recorded run.
    Cross-source rows are recorded as current-agreement evidence only;
    they never upgrade historical backfill to A (R1.2)."""
    if source_kind not in SOURCE_INTERFACES:
        raise ValueError(f"unknown source_kind {source_kind}")
    meta = SOURCE_INTERFACES[source_kind]
    alias = db.scalar(select(Quant2IndexProviderAlias).where(
        Quant2IndexProviderAlias.index_id == index_id,
        Quant2IndexProviderAlias.provider == meta["provider"],
        Quant2IndexProviderAlias.valid_to.is_(None)))
    if alias is None:
        raise ValueError(f"no {meta['provider']} alias for {index_id}")
    started = datetime.now(timezone.utc)
    run = Quant2IndexCollectionRun(
        index_id=index_id, source=source_kind, interface=meta["interface"],
        provider_code=alias.provider_code, status="FETCH_FAILED",
        started_at=started, completed_at=started,
        detail={"akshare_library_licence": "personal_research_authorised",
                "upstream_authorisation": meta["upstream_authorisation"],
                "fields": meta["fields"]})
    db.add(run)
    db.flush()
    try:
        if source_kind == "akshare_sina":
            rows = provider.get_index_daily_sina(alias.provider_code)
        else:
            bars = provider.get_index_daily(
                alias.provider_code, date(1990, 1, 1), date.today())
            rows = [{"trade_date": b.trade_date, "open": b.open,
                     "high": b.high, "low": b.low, "close": b.close,
                     "volume": b.volume, "amount": b.amount_cny,
                     "change_pct": b.change_pct} for b in bars]
    except Exception as e:  # recorded, never faked, no violent retry here
        run.error = f"{type(e).__name__}: {e}"[:500]
        run.completed_at = datetime.now(timezone.utc)
        db.commit()
        return {"status": "FETCH_FAILED", "run_id": run.id,
                "error": run.error}
    fetched = datetime.now(timezone.utc)
    cross_dates = set()
    cross_evidence = None
    if cross_rows and cross_source:
        # Same-upstream or unverified-independence rows can never earn
        # ORIGINAL_RULE for historical backfill (R1.1 P1-01).
        cross_evidence = cross_source_evidence(
            [{**r, "volume_unit": meta["volume_unit"],
              "amount_unit": meta["amount_unit"]} for r in rows],
            cross_rows, primary_source=source_kind,
            secondary_source=cross_source, index_id=index_id,
            return_basis="PRICE")
        # Current agreement is evidence for the record only, never an
        # A-level admission list; ingest keeps historical rows B-level.
        cross_dates = set()
    stats = ingest_index_daily(
        db, index_id, rows, source=source_kind, fetched_at=fetched,
        volume_unit=meta["volume_unit"], amount_unit=meta["amount_unit"],
        cross_verified_dates=cross_dates, collection_run_id=run.id)
    run.status = "SUCCESS"
    run.raw_result_count = len(rows)
    run.raw_result_hash = hashlib.sha256(json.dumps(
        _canon(rows), sort_keys=True, ensure_ascii=False,
        separators=(",", ":")).encode("utf-8")).hexdigest()
    if rows:
        run.range_from = min(r["trade_date"] for r in rows)
        run.range_to = max(r["trade_date"] for r in rows)
    run.completed_at = datetime.now(timezone.utc)
    run.detail = {**run.detail, "ingest": stats,
                  "cross_source": cross_source,
                  "cross_verified_dates": 0,
                  "cross_current_agreement_dates":
                      cross_evidence["agreed_dates"] if cross_evidence else 0,
                  "cross_evidence": cross_evidence}
    db.commit()
    return {"status": "SUCCESS", "run_id": run.id, "rows": len(rows),
            "ingest": stats}
