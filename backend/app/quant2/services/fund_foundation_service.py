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

from app.models import (Quant2Fund, Quant2FundDividend,
                        Quant2FundDividendCollectionRun, Quant2FundFeeTier,
                        Quant2FundNav, Quant2FundNavVersion,
                        Quant2FundProfileObservation, Quant2FundProfileVersion)
from app.quant2.services.calendar_service import (decode_source_record_id,
                                                  encode_source_record_id)

__all__ = ["encode_source_record_id", "decode_source_record_id"]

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


VALID_QUALITY = ("PASS", "WARNING")  # INVALID/QUARANTINED/UNKNOWN never PIT-selected
NAV_CONFLICT_TOLERANCE = Decimal("0.000001")
# Registered cross-source field alignment rules (R1.1): every consumed NAV
# field has its own tolerance; unit_nav agreement alone never proves the
# whole record agrees. Missing-vs-present is a conflict, not agreement.
NAV_FIELD_TOLERANCES = {"unit_nav": Decimal("0.000001"),
                        "accumulated_nav": Decimal("0.000001"),
                        "daily_growth_pct": Decimal("0.0001")}
DIVIDEND_FIELD_TOLERANCES = {"cash_per_share": Decimal("0.00000001"),
                             "share_conversion_factor": Decimal("0.00000001")}
# Registered source priorities per domain. Empty = no priority registered:
# cross-source disagreement isolates as DATA_SOURCE_CONFLICT and a later
# low-authority observation never overwrites a verified primary source.
SOURCE_PRIORITIES: dict[str, dict[str, int]] = {}
COVERAGE_CATEGORIES = ("EQUITY", "MIXED", "BOND", "INDEX", "ETF", "ETF_LINK",
                       "QDII", "MONEY_MARKET", "FOF", "COMMODITY", "OTHER")


def _canon(value):
    """Frozen canonicalisation for raw_payload_hash: sorted keys, compact
    separators, UTF-8, Decimal/date/datetime normalised so 1.0 == 1.000."""
    if isinstance(value, Decimal):
        return format(value.normalize(), "f") if value else "0"
    if isinstance(value, datetime):
        return _aware(value).astimezone(timezone.utc).isoformat(timespec="microseconds")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _canon(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canon(v) for v in value]
    return value


def _hash(payload) -> str:
    raw = json.dumps(_canon(payload), sort_keys=True, ensure_ascii=False,
                     separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()  # full SHA256


# --- stable logical identity (D01 length-prefix encoding, freeze case I) -----
# source_record_id identifies the logical source record ONLY; it never
# contains payload hash, so a revision cannot masquerade as a new record.
# `version` independently carries the revision sequence within the identity.
def profile_record_id(code: str) -> str:
    return encode_source_record_id(["fund_profile", code])


def nav_record_id(code: str, nav_date: date) -> str:
    return encode_source_record_id(["fund_nav", code, nav_date.isoformat()])


def dividend_record_id(code: str, ex_date: date) -> str:
    return encode_source_record_id(["fund_dividend", code, ex_date.isoformat()])


def fee_tier_record_id(code: str, fee_type: str) -> str:
    return encode_source_record_id(["fund_fee_tiers", code, fee_type])


def _next_version(existing_versions) -> str:
    seq = []
    for v in existing_versions:
        m = re.fullmatch(r"v(\d+)", v or "")
        if m:
            seq.append(int(m.group(1)))
    return f"v{max(seq, default=0) + 1}"


def assert_not_legacy_nav_for_formal(source_table: str) -> None:
    """Legacy quant2_fund_nav is a current materialisation without PIT
    governance; it must never feed formal factor/prediction paths."""
    if source_table == Quant2FundNav.__tablename__:
        raise ValueError(
            "quant2_fund_nav is legacy current materialisation (no PIT "
            "governance); formal paths must use quant2_fund_nav_versions "
            "via nav_pit/nav_pit_detailed")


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
                    source_priorities: dict | None = None,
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
        if cur is not None and source != cur.source and vf > cur.valid_from \
                and cur.raw_payload_hash != payload_hash:
            # Cross-source attribute change: only a registered strictly
            # higher priority may supersede; otherwise quarantine, however
            # much later the observation arrives.
            prio = source_priorities if source_priorities is not None \
                else SOURCE_PRIORITIES.get("fund_profile", {})
            if not (prio.get(source, 0) > prio.get(cur.source, 0)
                    and source in prio and cur.source in prio):
                obs.outcome = "CROSS_SOURCE_CONFLICT"
                obs.detail = (f"source {source} disagrees with current source "
                              f"{cur.source}; no registered priority, "
                              "quarantined, current version untouched")
                db.add(obs)
                if commit: db.commit()
                return {"outcome": obs.outcome, "version_id": cur.id}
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
        prior_versions = db.scalars(select(Quant2FundProfileVersion.version).where(
            Quant2FundProfileVersion.fund_code == code,
            Quant2FundProfileVersion.source == source)).all()
        detail = {}
        if rec.get("subject_id"):
            # Auditable share-class subject identity (evidence-backed only;
            # never inferred from fund name for coverage dedup).
            detail = {"subject_id": str(rec["subject_id"]),
                      "subject_id_source": rec.get("subject_id_source") or source}
        new = Quant2FundProfileVersion(
            fund_code=code, valid_from=vf, valid_to=None,
            valid_from_basis=valid_from_basis, source=source,
            source_record_id=profile_record_id(code),
            version=_next_version(prior_versions), detail=detail,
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
    """PIT profile by knowledge state at cutoff: only A/B, quality-valid
    versions with available_at STRICTLY before cutoff. A later-disclosed
    valid_from change must not rewrite what was known earlier: closing a
    version (valid_to) only takes PIT effect once the successor version
    itself is available before cutoff. Missing returns None."""
    cutoff = _aware(cutoff)
    rows = [r for r in db.scalars(select(Quant2FundProfileVersion).where(
        Quant2FundProfileVersion.fund_code == code)).all()
        if r.quality_status in VALID_QUALITY and r.basis_level in ("A", "B")
        and r.available_at is not None and _aware(r.available_at) < cutoff]
    known_successor_starts = {r.valid_from for r in rows}
    candidates = [r for r in rows if r.valid_from <= as_of]
    if not candidates:
        return None
    # Deterministic: latest valid_from, then latest available, then id.
    candidates.sort(key=lambda r: (r.valid_from, _aware(r.available_at), r.id),
                    reverse=True)
    top = candidates[0]
    # Same valid_from + same available_at + different payload: unorderable
    # conflict -> missing, never a silent pick.
    tied = [r for r in candidates if r.valid_from == top.valid_from
            and _aware(r.available_at) == _aware(top.available_at)
            and r.raw_payload_hash != top.raw_payload_hash]
    if tied:
        return None
    if top.valid_to is not None and top.valid_to <= as_of \
            and top.valid_to in known_successor_starts:
        return None  # known-ended interval (gap), no fallback to earlier
    return top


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
            payload = {"fund_code": code, "nav_date": nav_date,
                       "unit_nav": Decimal(unit),
                       "accumulated_nav": Decimal(accum) if accum is not None else None,
                       "daily_growth_pct": Decimal(growth) if growth is not None else None}
            ph = _hash(payload)
            rid = nav_record_id(code, nav_date)
            existing = db.scalars(select(Quant2FundNavVersion).where(
                Quant2FundNavVersion.fund_code == code,
                Quant2FundNavVersion.nav_date == nav_date)).all()
            same_source = [e for e in existing if e.source == source]
            # Dedup ONLY against the latest version of this source identity:
            # A->B->A is a real third revision, never discarded because an
            # earlier version carried the same payload (case C/H).
            latest = max(same_source, key=lambda e: (
                _aware(e.fetched_at), e.version or "", e.id), default=None)
            if latest is not None and latest.raw_payload_hash == ph:
                out["deduped"] += 1  # same-payload re-collection, not revision
                continue
            is_revision = len(same_source) > 0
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
            row = Quant2FundNavVersion(
                fund_code=code, nav_date=nav_date, unit_nav=unit,
                accumulated_nav=accum, daily_growth_pct=growth, source=source,
                source_record_id=rid,
                version=_next_version([e.version for e in same_source]),
                raw_payload_hash=ph, disclosed_at=disclosed_at,
                disclosed_on=disclosed_on, fetched_at=observed_at,
                available_at=available, available_at_basis=basis,
                basis_level=BASIS_LEVEL[basis], assumed_available_at=assumed,
                assumed_n=assumed_n,
                assumed_calendar_basis="weekday_only_holidays_not_configured",
                is_revision=is_revision, quality_status="PASS")
            db.add(row); db.flush()  # batch rows see each other (A->B->A in one batch)
            out["inserted"] += 1
        if commit: db.commit()
        return out
    except Exception:
        db.rollback()
        raise


def _fields_agree(winners, fields_of, tolerances) -> bool:
    """All registered consumed fields must agree within their own
    tolerance across sources; missing-vs-present never agrees."""
    for field, tol in tolerances.items():
        vals = [fields_of(r).get(field) for _, r in winners]
        if any(v is None for v in vals):
            if not all(v is None for v in vals):
                return False
            continue
        vals = [Decimal(v) for v in vals]
        if max(vals) - min(vals) > tol:
            return False
    return True


def _select_versions(candidates, fields_of, tolerances):
    """Frozen version selection shared by NAV/dividend PIT.
    candidates: [(avail, row)] already quality/basis/cutoff filtered.
    Per source: latest avail wins; same-avail different payload = conflict.
    Cross-source: NO registered priority for fund domains, so disagreement
    beyond any registered field tolerance isolates as missing --
    fetched_at/available_at never auto-decides. Agreement on ALL consumed
    fields dedupes deterministically (case H).
    Returns (selected_row_or_None, conflict_bool)."""
    by_source: dict[str, list] = {}
    for avail, r in candidates:
        by_source.setdefault(r.source, []).append((avail, r))
    winners = []
    for source in sorted(by_source):
        items = by_source[source]
        top_avail = max(a for a, _ in items)
        top = [r for a, r in items if a == top_avail]
        if len({r.raw_payload_hash for r in top}) > 1:
            return None, True  # same-time unorderable versions
        winners.append((top_avail, sorted(top, key=lambda r: r.id)[0]))
    if not _fields_agree(winners, fields_of, tolerances):
        return None, True  # cross-source conflict, no priority registered
    winners.sort(key=lambda t: (t[1].source, t[1].id))
    return winners[0][1], False


def nav_pit_detailed(db: Session, code: str, cutoff: datetime, *,
                     mode: str = "production",
                     assumed_n: int | None = None) -> dict:
    """PIT NAV with effective-basis disclosure. Production: A/B only.
    Assumed research: effective basis is C (ASSUMED_T_PLUS_N) with N,
    assumed available_at and calendar basis -- never labelled A/B.
    INVALID/QUARANTINED/D excluded in both modes; strict < cutoff."""
    if mode not in ("production", "assumed_research"):
        raise ValueError("mode must be production or assumed_research")
    cutoff = _aware(cutoff)
    rows = db.scalars(select(Quant2FundNavVersion).where(
        Quant2FundNavVersion.fund_code == code)).all()
    by_date: dict[date, list] = {}
    for r in rows:
        if r.quality_status not in VALID_QUALITY or r.basis_level == "D":
            continue
        if mode == "production":
            if r.basis_level not in ("A", "B") or r.available_at is None:
                continue
            avail = _aware(r.available_at)
        else:
            if assumed_n is not None and not r.is_revision:
                avail = assumed_available(r.nav_date, assumed_n)
            elif r.assumed_available_at is not None:
                avail = _aware(r.assumed_available_at)
            else:
                continue
        if avail < cutoff:  # strict; equal = leakage
            by_date.setdefault(r.nav_date, []).append((avail, r))
    items, conflicts = [], []
    for nav_date in sorted(by_date):
        row, conflict = _select_versions(
            by_date[nav_date],
            lambda r: {"unit_nav": r.unit_nav,
                       "accumulated_nav": r.accumulated_nav,
                       "daily_growth_pct": r.daily_growth_pct},
            NAV_FIELD_TOLERANCES)
        if conflict:
            conflicts.append({"nav_date": str(nav_date),
                              "reason": "DATA_SOURCE_CONFLICT",
                              "sources": sorted({r.source for _, r in by_date[nav_date]})})
            continue
        avail = next(a for a, r in by_date[nav_date] if r is row)
        if mode == "production":
            eff = {"effective_basis_level": row.basis_level,
                   "effective_basis": row.available_at_basis,
                   "effective_available_at": avail}
        else:
            eff = {"effective_basis_level": "C",
                   "effective_basis": "ASSUMED_T_PLUS_N",
                   "effective_available_at": avail,
                   "assumed_n": assumed_n if (assumed_n is not None
                                              and not row.is_revision)
                   else row.assumed_n,
                   "assumed_calendar_basis": row.assumed_calendar_basis}
        items.append({"row": row, **eff})
    return {"mode": mode, "items": items, "conflicts": conflicts}


def nav_pit(db: Session, code: str, cutoff: datetime, *,
            mode: str = "production", assumed_n: int | None = None) -> list:
    """Rows only (compat); effective basis attached as transient attrs so
    assumed research rows are never mistaken for A/B production data."""
    out = nav_pit_detailed(db, code, cutoff, mode=mode, assumed_n=assumed_n)
    rows = []
    for item in out["items"]:
        row = item["row"]
        row._effective_basis_level = item["effective_basis_level"]
        row._effective_basis = item["effective_basis"]
        row._effective_available_at = item["effective_available_at"]
        rows.append(row)
    return rows


# --- A5 dividends / return basis ---------------------------------------------
def _dividend_raw_hash(code: str, r: dict, per_share) -> str:
    return _hash({"fund_code": code, "record_date": r.get("record_date"),
                  "ex_date": r["ex_date"], "pay_date": r.get("pay_date"),
                  "cash_per_share": per_share,
                  "raw_amount": Decimal(r["raw_amount"]),
                  "raw_unit": r.get("raw_unit", "PER_10_SHARES"),
                  "raw_text": r.get("raw_text"),
                  "share_conversion_factor": (
                      Decimal(r["share_conversion_factor"])
                      if r.get("share_conversion_factor") is not None else None)})


def record_dividend_fetch_failure(db: Session, code: str, *, source: str,
                                  observed_at: datetime, error: str,
                                  coverage_from: date | None = None,
                                  coverage_to: date | None = None,
                                  commit: bool = True) -> dict:
    """Persist a failed collection attempt; completeness stays
    FETCH_FAILED, never silently empty."""
    observed_at = _aware(observed_at)
    run = Quant2FundDividendCollectionRun(
        fund_code=code, source=source, coverage_from=coverage_from,
        coverage_to=coverage_to, status="FETCH_FAILED", raw_result_count=0,
        raw_result_hash=_hash([]), error=str(error)[:500],
        started_at=observed_at, completed_at=observed_at, detail={})
    db.add(run)
    if commit: db.commit()
    return {"collection_run_id": run.id, "status": "FETCH_FAILED"}


def ingest_dividends(db: Session, code: str, rows: list[dict], *, source: str,
                     observed_at: datetime,
                     coverage_from: date | None = None,
                     coverage_to: date | None = None,
                     fetch_status: str = "SUCCESS",
                     commit: bool = True) -> dict:
    """Ingest dividend rows AND record the actual collection run (source,
    coverage window, raw count/hash, success state). Without an explicit
    coverage window the run proves nothing about completeness (UNKNOWN);
    quarantined rows downgrade the run to PARTIAL."""
    if fetch_status not in ("SUCCESS", "PARTIAL"):
        raise ValueError("fetch_status must be SUCCESS or PARTIAL "
                         "(failures via record_dividend_fetch_failure)")
    observed_at = _aware(observed_at)
    out = {"inserted": 0, "deduped": 0, "quarantined": 0}
    raw_events = []
    try:
        run = Quant2FundDividendCollectionRun(
            fund_code=code, source=source, coverage_from=coverage_from,
            coverage_to=coverage_to, status=fetch_status,
            raw_result_count=len(rows), raw_result_hash=_hash([]),
            started_at=observed_at, completed_at=observed_at, detail={})
        db.add(run); db.flush()
        out["collection_run_id"] = run.id
        for r in rows:
            raw_amount, raw_unit = r.get("raw_amount"), r.get("raw_unit", "PER_10_SHARES")
            if raw_amount is None or r.get("ex_date") is None:
                out["quarantined"] += 1
                continue
            per_share = (Decimal(raw_amount) / 10 if raw_unit == "PER_10_SHARES"
                         else Decimal(raw_amount))
            # Full-field hash: every event field participates, so a pay_date
            # or conversion-factor revision is a new version, not a dedup.
            ph = _dividend_raw_hash(code, r, per_share)
            raw_events.append({"ex_date": str(r["ex_date"]), "hash": ph})
            rid = dividend_record_id(code, r["ex_date"])
            same_source = db.scalars(select(Quant2FundDividend).where(
                Quant2FundDividend.fund_code == code,
                Quant2FundDividend.ex_date == r["ex_date"],
                Quant2FundDividend.source == source)).all()
            latest = max(same_source, key=lambda e: (
                _aware(e.fetched_at), e.version or "", e.id), default=None)
            if latest is not None and latest.raw_payload_hash == ph:
                out["deduped"] += 1  # A->B->A third version still inserts
                continue
            if same_source:
                out["revisions"] = out.get("revisions", 0) + 1
            db.add(Quant2FundDividend(
                fund_code=code, record_date=r.get("record_date"),
                ex_date=r["ex_date"], pay_date=r.get("pay_date"),
                cash_per_share=per_share, raw_amount=Decimal(raw_amount),
                raw_unit=raw_unit, raw_text=r.get("raw_text"),
                share_conversion_factor=r.get("share_conversion_factor"),
                source=source, source_record_id=rid,
                version=_next_version([e.version for e in same_source]),
                raw_payload_hash=ph, fetched_at=observed_at,
                available_at=observed_at, available_at_basis="FIRST_OBSERVED",
                basis_level="A", quality_status="PASS",
                collection_run_id=run.id))
            db.flush()
            out["inserted"] += 1
        run.quarantined_count = out["quarantined"]
        if out["quarantined"]:
            run.status = "PARTIAL"
        run.raw_result_hash = _hash(sorted(raw_events,
                                           key=lambda e: (e["ex_date"], e["hash"])))
        run.detail = {"raw_events": sorted(raw_events,
                                           key=lambda e: (e["ex_date"], e["hash"])),
                      "inserted": out["inserted"], "deduped": out["deduped"]}
        out["collection_status"] = run.status
        if commit: db.commit()
        return out
    except Exception:
        db.rollback()
        raise


def dividends_pit(db: Session, code: str, cutoff: datetime, *,
                  mode: str = "production") -> dict:
    """Dividend PIT: production A/B quality-valid, strict < cutoff,
    cross-source conflict isolates. No approved assumed rule exists for
    dividends, so assumed_research returns missing (never fabricated)."""
    if mode not in ("production", "assumed_research"):
        raise ValueError("mode must be production or assumed_research")
    cutoff = _aware(cutoff)
    if mode == "assumed_research":
        return {"mode": mode, "items": [], "conflicts": [],
                "reason": "no approved ASSUMED rule for dividend events"}
    rows = [r for r in db.scalars(select(Quant2FundDividend).where(
        Quant2FundDividend.fund_code == code)).all()
        if r.quality_status in VALID_QUALITY and r.basis_level in ("A", "B")
        and r.available_at is not None and _aware(r.available_at) < cutoff]
    by_ex: dict[date, list] = {}
    for r in rows:
        by_ex.setdefault(r.ex_date, []).append((_aware(r.available_at), r))
    items, conflicts = [], []
    for ex in sorted(by_ex):
        row, conflict = _select_versions(
            by_ex[ex],
            lambda r: {"cash_per_share": r.cash_per_share,
                       "share_conversion_factor": r.share_conversion_factor},
            DIVIDEND_FIELD_TOLERANCES)
        if conflict:
            conflicts.append({"ex_date": str(ex),
                              "reason": "DATA_SOURCE_CONFLICT"})
        else:
            items.append(row)
    return {"mode": mode, "items": items, "conflicts": conflicts}


def _seal_evidence(ev: dict) -> dict:
    ev = dict(ev)
    ev["evidence_hash"] = _hash({k: v for k, v in ev.items()
                                 if k != "evidence_hash"})
    return ev


def dividend_completeness_evidence(db: Session, code: str, *,
                                   coverage_from: date, coverage_to: date,
                                   cutoff: datetime, source: str) -> dict:
    """Completeness from an ACTUAL collection run only (R1.1).

    States: VERIFIED_EMPTY / VERIFIED_COMPLETE (successful run covering the
    whole window, PIT events exactly matching the run's raw result),
    PARTIAL (partial/quarantined/sub-window run or event mismatch),
    FETCH_FAILED (latest covering attempt failed), UNKNOWN (no covering
    run known before cutoff). Caller dates + stored counts never suffice;
    an empty database is UNKNOWN, not verified-empty."""
    cutoff = _aware(cutoff)
    base = {"fund_code": code, "source": source,
            "coverage_from": coverage_from, "coverage_to": coverage_to,
            "cutoff": cutoff, "event_count": 0, "conflicts": [],
            "events_hash": _hash([]), "collection_run_id": None,
            "raw_result_count": None, "raw_result_hash": None,
            "run_completed_at": None, "status": "UNKNOWN"}
    runs = [r for r in db.scalars(select(Quant2FundDividendCollectionRun).where(
        Quant2FundDividendCollectionRun.fund_code == code,
        Quant2FundDividendCollectionRun.source == source)).all()
        if _aware(r.completed_at) < cutoff]  # strict: not yet known at cutoff
    if not runs:
        return _seal_evidence(base)
    runs.sort(key=lambda r: (_aware(r.completed_at), r.id))
    covering = [r for r in runs if r.coverage_from is not None
                and r.coverage_to is not None
                and r.coverage_from <= coverage_from
                and r.coverage_to >= coverage_to]
    if not covering:
        # A run exists but does not cover the window (or coverage unknown):
        # partial knowledge, never verified.
        latest = runs[-1]
        base.update({"status": "FETCH_FAILED" if latest.status == "FETCH_FAILED"
                     else "PARTIAL",
                     "collection_run_id": latest.id,
                     "raw_result_count": latest.raw_result_count,
                     "raw_result_hash": latest.raw_result_hash,
                     "run_completed_at": _aware(latest.completed_at)})
        return _seal_evidence(base)
    run = covering[-1]
    base.update({"collection_run_id": run.id,
                 "raw_result_count": run.raw_result_count,
                 "raw_result_hash": run.raw_result_hash,
                 "run_completed_at": _aware(run.completed_at)})
    if run.status == "FETCH_FAILED":
        base["status"] = "FETCH_FAILED"
        return _seal_evidence(base)
    pit = dividends_pit(db, code, cutoff)
    events = [r for r in pit["items"] if r.source == source
              and coverage_from <= r.ex_date <= coverage_to]
    base["conflicts"] = pit["conflicts"]
    base["event_count"] = len(events)
    base["events_hash"] = _hash([{"ex_date": r.ex_date,
                                  "hash": r.raw_payload_hash,
                                  "version": r.version} for r in events])
    raw_in_window = [e for e in (run.detail or {}).get("raw_events", [])
                     if str(coverage_from) <= e["ex_date"] <= str(coverage_to)]
    # PIT-selected events must exactly match this run's raw result in the
    # window; a later revision from elsewhere breaks verification.
    if sorted(e["hash"] for e in raw_in_window) != sorted(
            r.raw_payload_hash for r in events) or pit["conflicts"]:
        base["status"] = "PARTIAL"
        return _seal_evidence(base)
    if run.status != "SUCCESS" or run.quarantined_count:
        base["status"] = "PARTIAL"
        return _seal_evidence(base)
    base["status"] = "VERIFIED_EMPTY" if not events else "VERIFIED_COMPLETE"
    return _seal_evidence(base)


def total_return_series(nav_rows: list, dividends: list, *,
                        events_complete: bool = False,
                        completeness_evidence: dict | None = None,
                        fund_code: str | None = None) -> dict:
    """Dividend-reinvestment total return ONLY with sealed VERIFIED_EMPTY /
    VERIFIED_COMPLETE collection evidence covering the NAV window, matching
    fund, event count and hash chain. Empty/partial/failed/unknown or
    tampered evidence stays UNIT_NAV; a caller boolean never suffices."""
    ev = completeness_evidence
    if not ev or not nav_rows:
        return {"return_basis": "UNIT_NAV", "series": [],
                "reason": "dividend completeness evidence missing"}
    seal = _hash({k: v for k, v in ev.items() if k != "evidence_hash"})
    nav_from, nav_to = nav_rows[0][0], nav_rows[-1][0]
    in_window = []
    for d in dividends:
        ex = d.ex_date if hasattr(d, "ex_date") else d["ex_date"]
        if ev["coverage_from"] <= ex <= ev["coverage_to"]:
            in_window.append(d)
    ev_hash = _hash([{"ex_date": (d.ex_date if hasattr(d, "ex_date") else d["ex_date"]),
                      "hash": getattr(d, "raw_payload_hash", None),
                      "version": getattr(d, "version", None)} for d in in_window])
    if ev.get("status") not in ("VERIFIED_EMPTY", "VERIFIED_COMPLETE") \
            or not ev.get("collection_run_id") \
            or ev.get("evidence_hash") != seal \
            or (fund_code is not None and ev.get("fund_code") != fund_code) \
            or ev.get("conflicts") or ev["coverage_from"] > nav_from \
            or ev["coverage_to"] < nav_to \
            or ev["event_count"] != len(in_window) \
            or ev["events_hash"] != ev_hash:
        return {"return_basis": "UNIT_NAV", "series": [],
                "reason": "completeness evidence not verified for this window"}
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
    return {"return_basis": "TOTAL_RETURN_REINVESTED", "series": series,
            "completeness_status": ev["status"],
            "collection_run_id": ev["collection_run_id"]}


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


def _fee_set_hash(tiers: list[dict]) -> str:
    return _hash(sorted([{k: v for k, v in t.items()} for t in tiers],
                        key=lambda t: json.dumps(_canon(t), sort_keys=True)))


def ingest_fee_tiers(db: Session, code: str, tiers: list[dict | None], *,
                     source: str, observed_at: datetime,
                     raw_rows: list | None = None, commit: bool = True) -> dict:
    """Versioned tier sets per fee_type. Parse failures are STORED as
    QUARANTINED rows retaining raw text + reason (never dropped, never
    guessed); partial success keeps COST_DATA_INCOMPLETE on re-query."""
    observed_at = _aware(observed_at)
    obs_date = observed_at.astimezone(SHANGHAI).date()
    out = {"inserted": 0, "deduped": 0, "quarantined": 0}
    try:
        # --- quarantine parse failures with raw evidence ---
        for i, t in enumerate(tiers):
            if t is not None:
                continue
            raw = raw_rows[i] if raw_rows and i < len(raw_rows) else None
            if isinstance(raw, (list, tuple)) and len(raw) == 3:
                fee_type, raw_text = raw[0], f"{raw[1]} | {raw[2]}"
            elif isinstance(raw, dict):
                fee_type = raw.get("fee_type", "UNKNOWN")
                raw_text = raw.get("raw_text") or str(raw)
            else:
                fee_type, raw_text = "UNKNOWN", "RAW_TEXT_NOT_PROVIDED"
            if fee_type not in ("SUBSCRIPTION", "REDEMPTION"):
                fee_type = "UNKNOWN"
            db.add(Quant2FundFeeTier(
                fund_code=code, fee_type=fee_type, raw_text=raw_text[:300],
                valid_from=obs_date, valid_from_basis="OBSERVED", source=source,
                source_record_id=fee_tier_record_id(code, fee_type),
                version="quarantine",
                raw_payload_hash=_hash({"raw_text": raw_text, "fee_type": fee_type}),
                fetched_at=observed_at, available_at=None,
                available_at_basis="UNKNOWN", basis_level="D",
                quality_status="QUARANTINED",
                detail={"parse_failure_reason": "unparseable fee tier text",
                        "raw_text": raw_text}))
            out["quarantined"] += 1
        parsed = [t for t in tiers if t is not None]
        for fee_type in sorted({t["fee_type"] for t in parsed}):
            group = [t for t in parsed if t["fee_type"] == fee_type]
            set_hash = _fee_set_hash(group)
            current = db.scalars(select(Quant2FundFeeTier).where(
                Quant2FundFeeTier.fund_code == code,
                Quant2FundFeeTier.fee_type == fee_type,
                Quant2FundFeeTier.valid_to.is_(None),
                Quant2FundFeeTier.quality_status == "PASS")).all()
            if current and all(c.raw_payload_hash == set_hash for c in current):
                out["deduped"] += len(group)
                continue
            if current and {c.source for c in current} != {source}:
                # Cross-source fee change without registered priority:
                # quarantine the incoming set, keep the verified current
                # set; later observation never auto-overwrites.
                for t in group:
                    db.add(Quant2FundFeeTier(
                        fund_code=code, valid_from=obs_date,
                        valid_from_basis="OBSERVED", source=source,
                        source_record_id=fee_tier_record_id(code, fee_type),
                        version="quarantine", raw_payload_hash=set_hash,
                        fetched_at=observed_at, available_at=None,
                        available_at_basis="UNKNOWN", basis_level="D",
                        quality_status="QUARANTINED",
                        detail={"parse_failure_reason":
                                "DATA_SOURCE_CONFLICT cross-source fee set"},
                        **t))
                    out["quarantined"] += 1
                continue
            if current and obs_date <= max(c.valid_from for c in current):
                for t in group:  # same-day change quarantined, current kept
                    db.add(Quant2FundFeeTier(
                        fund_code=code, valid_from=obs_date,
                        valid_from_basis="OBSERVED", source=source,
                        source_record_id=fee_tier_record_id(code, fee_type),
                        version="quarantine", raw_payload_hash=set_hash,
                        fetched_at=observed_at, available_at=None,
                        available_at_basis="UNKNOWN", basis_level="D",
                        quality_status="QUARANTINED",
                        detail={"parse_failure_reason": "same-day fee change conflict"},
                        **t))
                    out["quarantined"] += 1
                continue
            for c in current:
                c.valid_to = obs_date
            prior = db.scalars(select(Quant2FundFeeTier.version).where(
                Quant2FundFeeTier.fund_code == code,
                Quant2FundFeeTier.fee_type == fee_type,
                Quant2FundFeeTier.source == source)).all()
            version = _next_version(prior)
            for idx, t in enumerate(group):
                db.add(Quant2FundFeeTier(
                    fund_code=code, valid_from=obs_date,
                    valid_from_basis="OBSERVED", source=source,
                    source_record_id=fee_tier_record_id(code, fee_type),
                    version=version, raw_payload_hash=set_hash,
                    fetched_at=observed_at, available_at=observed_at,
                    available_at_basis="FIRST_OBSERVED", basis_level="A",
                    quality_status="PASS", detail={"tier_index": idx}, **t))
                out["inserted"] += 1
        if commit: db.commit()
        out["cost_status"] = (COST_MARKER if out["quarantined"]
                              else fee_cost_status(db, code, cutoff=None))
        return out
    except Exception:
        db.rollback()
        raise


def fee_tiers_pit(db: Session, code: str, cutoff: datetime, *,
                  as_of: date | None = None) -> dict:
    """Fee PIT: A/B quality-valid sets available strictly before cutoff and
    valid at as_of; latest set version per fee_type. Any quarantine visible
    by cutoff (or no tiers) -> COST_DATA_INCOMPLETE, even if some tiers
    parsed successfully."""
    cutoff = _aware(cutoff)
    as_of = as_of or cutoff.astimezone(SHANGHAI).date()
    rows = db.scalars(select(Quant2FundFeeTier).where(
        Quant2FundFeeTier.fund_code == code)).all()
    quarantined = [r for r in rows if r.quality_status == "QUARANTINED"
                   and _aware(r.fetched_at) < cutoff]
    valid = [r for r in rows if r.quality_status in VALID_QUALITY
             and r.basis_level in ("A", "B") and r.available_at is not None
             and _aware(r.available_at) < cutoff
             and r.valid_from <= as_of
             and (r.valid_to is None or r.valid_to > as_of)]
    # Cross-source set conflict: same fee_type, different set hash, no
    # registered priority -> isolate that fee_type as incomplete.
    conflicts = []
    items = []
    for fee_type in sorted({r.fee_type for r in valid}):
        group = [r for r in valid if r.fee_type == fee_type]
        hashes = {r.raw_payload_hash for r in group}
        sources = {r.source for r in group}
        if len(sources) > 1 and len(hashes) > 1:
            conflicts.append({"fee_type": fee_type,
                              "reason": "DATA_SOURCE_CONFLICT",
                              "sources": sorted(sources)})
            continue
        latest_avail = max(_aware(r.available_at) for r in group)
        items.extend(sorted([r for r in group
                             if _aware(r.available_at) == latest_avail],
                            key=lambda r: ((r.detail or {}).get("tier_index", 0),
                                           r.id)))
    incomplete = bool(quarantined) or bool(conflicts) or not items
    return {"items": items, "conflicts": conflicts,
            "quarantined_count": len(quarantined),
            "cost_status": COST_MARKER if incomplete else "TIERS_OBSERVED"}


def fee_cost_status(db: Session, code: str, cutoff: datetime | None) -> str:
    if cutoff is None:
        cutoff = datetime.now(timezone.utc) + timedelta(seconds=1)
    return fee_tiers_pit(db, code, cutoff)["cost_status"]


# --- A7 coverage ----------------------------------------------------------------
def _subject_key(fund: Quant2Fund, version) -> str:
    """Auditable subject identity ONLY: explicit subject_id evidence stored
    on the profile version. Without it each fund code is its own subject --
    share classes are never merged by name inference."""
    detail = (version.detail or {}) if version is not None else {}
    if detail.get("subject_id"):
        return f"subject:{detail['subject_id']}"
    return f"code:{fund.code}"


def coverage_report(db: Session, *, min_points: int = 252,
                    max_stale_days: int = 14,
                    as_of: date | None = None) -> dict:
    """Coverage gate consistent with actual PIT queries (R1.1).

    Qualified dates come from nav_pit_detailed version selection +
    conflict adjudication (conflict-missing dates never count), not raw
    row presence. Counts distinguish fund codes, candidate subjects and
    evidence-verified independent subjects (subject_id evidence only;
    without share-class evidence a code is a candidate, never a verified
    independent subject). Complete-history subjects additionally need a
    PIT-visible profile version at the qualified window start. Fixed
    categories (missing=0), trusted as_of, 50/20 targets unchanged."""
    as_of = as_of or datetime.now(SHANGHAI).date()
    cutoff = datetime.combine(as_of + timedelta(days=1), time(0, 0),
                              tzinfo=SHANGHAI).astimezone(timezone.utc)
    funds = db.scalars(select(Quant2Fund).order_by(Quant2Fund.code)).all()
    versions = {v.fund_code: v for v in db.scalars(select(Quant2FundProfileVersion)
                .where(Quant2FundProfileVersion.valid_to.is_(None))).all()}
    profiles: dict[str, int] = {}
    subjects: dict[str, dict] = {}
    for f in funds:
        v = versions.get(f.code)
        cat = v.canonical_category if v else canonicalize_fund_type(
            f.fund_type, f.name)["canonical_category"]
        profiles[cat] = profiles.get(cat, 0) + 1
        detail = (v.detail or {}) if v is not None else {}
        verified = bool(detail.get("subject_id"))
        subj = subjects.setdefault(_subject_key(f, v), {
            "category": cat, "codes": set(), "verified": verified,
            "collected": set(), "real": set(), "assumed": set(),
            "conflict_dates": set()})
        subj["codes"].add(f.code)
        subj["verified"] = subj["verified"] or verified
    for key, subj in subjects.items():
        for code in sorted(subj["codes"]):
            for mode, bucket in (("production", "real"),
                                 ("assumed_research", "assumed")):
                out = nav_pit_detailed(db, code, cutoff, mode=mode)
                for item in out["items"]:
                    d = item["row"].nav_date
                    if d <= as_of:
                        subj[bucket].add(d)
                        subj["collected"].add(d)
                for c in out["conflicts"]:
                    subj["conflict_dates"].add(c["nav_date"])
            # collected evidence also includes conflict-isolated dates
            # (collected but not qualified), never qualified dates.
    for subj in subjects.values():
        subj["collected"] |= {date.fromisoformat(d)
                              for d in subj["conflict_dates"]
                              if date.fromisoformat(d) <= as_of}

    def _qualified(dates: set) -> bool:
        if len(dates) < min_points or (as_of - max(dates)).days > max_stale_days:
            return False
        window = sorted(dates)[-min_points:]
        if (window[-1] - window[0]).days > 550:
            return False
        return all((b - a).days <= 31 for a, b in zip(window, window[1:]))

    def _complete_history(subj) -> bool:
        if not _qualified(subj["real"]):
            return False
        window_start = sorted(subj["real"])[-min_points]
        return any(profile_as_of(db, code, window_start, cutoff) is not None
                   for code in subj["codes"])

    cats: dict[str, dict] = {}
    for cat in COVERAGE_CATEGORIES + ("UNKNOWN",):
        cats[cat] = {"profiles": profiles.get(cat, 0), "code_count": 0,
                     "candidate_subjects": 0,
                     "verified_independent_subjects": 0,
                     "collected_subjects": 0,
                     "candidate_qualified_subjects": 0,
                     "qualified_subjects": 0, "real_pit_subjects": 0,
                     "assumed_pit_subjects": 0,
                     "complete_history_subjects": 0,
                     "conflict_dates": 0}
    for subj in subjects.values():
        bucket = cats.setdefault(subj["category"], {
            "profiles": profiles.get(subj["category"], 0), "code_count": 0,
            "candidate_subjects": 0, "verified_independent_subjects": 0,
            "collected_subjects": 0, "candidate_qualified_subjects": 0,
            "qualified_subjects": 0, "real_pit_subjects": 0,
            "assumed_pit_subjects": 0, "complete_history_subjects": 0,
            "conflict_dates": 0})
        bucket["code_count"] += len(subj["codes"])
        bucket["candidate_subjects"] += 1
        bucket["conflict_dates"] += len(subj["conflict_dates"])
        if subj["verified"]:
            bucket["verified_independent_subjects"] += 1
        if subj["collected"]:
            bucket["collected_subjects"] += 1
        if _qualified(subj["real"]):
            bucket["candidate_qualified_subjects"] += 1
            if subj["verified"]:
                # Only evidence-verified independent subjects count as
                # formal research subjects; unverified codes never
                # inflate the sample.
                bucket["qualified_subjects"] += 1
                bucket["real_pit_subjects"] += 1
                if _complete_history(subj):
                    bucket["complete_history_subjects"] += 1
        if _qualified(subj["assumed"]) and subj["verified"]:
            bucket["assumed_pit_subjects"] += 1
    targets = {c: (20 if c == "ETF" else 50) for c in COVERAGE_CATEGORIES}
    if all(cats[c]["complete_history_subjects"] >= targets[c]
           for c in COVERAGE_CATEGORIES):
        gate = "PASS"
    elif any(cats[c]["qualified_subjects"] > 0
             or cats[c]["candidate_qualified_subjects"] > 0
             for c in COVERAGE_CATEGORIES):
        gate = "PARTIAL"
    else:
        gate = "BLOCKED"  # empty / UNKNOWN-only / stale-only: never PASS
    return {"categories": cats, "targets": targets, "min_points": min_points,
            "max_stale_days": max_stale_days, "as_of": str(as_of),
            "DATA_COVERAGE_GATE": gate, "survivorship": SURVIVORSHIP_MARKER}
