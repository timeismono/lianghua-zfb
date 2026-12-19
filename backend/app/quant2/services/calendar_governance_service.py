"""D02-B-C02 authoritative-calendar governance (no new tables).

Layers on D01 calendar_service PIT rows; never redefines R1-R6 owner
decisions (still unruled -> safe defaults), never infers trading status
from weekday/holiday, never upgrades B-level backfill to A, and never
lets a local calendar PASS widen to other markets/years/funds.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Quant2TradingCalendar
from app.quant2.services import calendar_service as cal

# US venues are distinct markets, never merged into a generic "US".
US_VENUES = {
    "NYSE": {"name": "New York Stock Exchange", "tz": "America/New_York",
             "domains": {"nyse.com", "www.nyse.com"}, "status": "BLOCKED"},
    "NASDAQ": {"name": "Nasdaq Stock Market", "tz": "America/New_York",
               "domains": {"nasdaq.com", "www.nasdaq.com"},
               "status": "BLOCKED"},
}
ALL_VENUES = {**{m: {**v, "status": "REGISTERED"}
                 for m, v in cal.MARKETS.items()}, **US_VENUES}
OFFICIAL_DOMAINS_C02 = {**cal.OFFICIAL_DOMAINS,
                        **{m: v["domains"] for m, v in US_VENUES.items()}}
PARSER_VERSION = "c02-calendar-evidence-v1"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class SourceEvidence:
    market: str
    institution: str
    source_url: str
    notice_no: str | None
    coverage_start: date
    coverage_end: date
    published_at: datetime | None
    published_evidence: str | None
    fetched_at: datetime
    original_sha256: str
    timezone_name: str
    license_note: str
    parser_version: str = PARSER_VERSION
    upstream: str = ""          # declared upstream identity for independence
    revision_of: str | None = None
    budget_reason: str | None = None


def validate_source_evidence(ev: SourceEvidence, *,
                             original_bytes: bytes | None = None) -> list[str]:
    """Fail-closed evidence binding; tampered hash rejected."""
    problems: list[str] = []
    if ev.market not in ALL_VENUES:
        problems.append("unknown_market")
        return problems
    parsed = urlparse(ev.source_url or "")
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or parsed.username or parsed.password \
            or host not in OFFICIAL_DOMAINS_C02[ev.market]:
        problems.append("url_not_exact_official_domain")
    if not ev.institution.strip():
        problems.append("institution_missing")
    if ev.coverage_end < ev.coverage_start:
        problems.append("coverage_range_invalid")
    if not _SHA256.match(ev.original_sha256 or ""):
        problems.append("original_sha256_invalid")
    elif original_bytes is not None and \
            hashlib.sha256(original_bytes).hexdigest() != ev.original_sha256:
        problems.append("original_sha256_mismatch_tampered")
    if ev.published_at is not None and not ev.published_evidence:
        problems.append("published_at_without_evidence")
    if ev.published_at is not None and ev.fetched_at < ev.published_at:
        problems.append("fetched_before_published")
    try:
        ZoneInfo(ev.timezone_name)
    except Exception:
        problems.append("timezone_invalid")
    if not ev.license_note.strip():
        problems.append("license_note_missing")
    if ev.parser_version != PARSER_VERSION:
        problems.append("parser_version_unregistered")
    return problems


class CollectionBudget:
    """One official notice per exchange per year by default."""

    def __init__(self, per_year: int = 1):
        self.per_year = per_year
        self._used: dict[tuple[str, int], int] = {}

    def claim(self, ev: SourceEvidence) -> None:
        years = range(ev.coverage_start.year, ev.coverage_end.year + 1)
        for y in years:
            used = self._used.get((ev.market, y), 0)
            if used >= self.per_year and not (ev.revision_of
                                              and ev.budget_reason):
                raise ValueError(
                    f"collection budget exceeded {ev.market} {y}: "
                    "revision notice needs revision_of + budget_reason")
        for y in years:
            self._used[(ev.market, y)] = self._used.get((ev.market, y), 0) + 1


def classify_day(pit_day) -> str:
    """Evidence-only classification; missing is UNKNOWN even on weekends
    and makeup-work Saturdays are never assumed trading days."""
    if pit_day is None or pit_day.status != "OK" or pit_day.is_open is None:
        return "UNKNOWN"
    if pit_day.session_type == "HALF_DAY":
        return "HALF_DAY"
    if pit_day.is_open:
        return "SPECIAL_TRADING" if pit_day.trade_date.weekday() >= 5 \
            else "NORMAL_TRADING"
    if pit_day.day_type == "TEMPORARY_CLOSURE":
        return "TEMPORARY_CLOSURE"
    if pit_day.day_type == "WEEKEND":
        return "WEEKEND_CLOSED"
    return "HOLIDAY_CLOSED"


def venue_local_cutoff(market: str, day: date, hour: int = 15) -> datetime:
    """Market-local cutoff with real DST (America/New_York spring/fall)."""
    if market not in ALL_VENUES:
        raise ValueError(f"unknown market {market!r}")
    tz = ZoneInfo(ALL_VENUES[market]["tz"])
    return datetime(day.year, day.month, day.day, hour, tzinfo=tz)


def _source_rows(db: Session, market: str, year: int, source: str,
                 cutoff: datetime) -> dict[date, Quant2TradingCalendar]:
    rows = db.scalars(select(Quant2TradingCalendar).where(
        Quant2TradingCalendar.market == market,
        Quant2TradingCalendar.source == source,
        Quant2TradingCalendar.trade_date >= date(year, 1, 1),
        Quant2TradingCalendar.trade_date <= date(year, 12, 31),
        Quant2TradingCalendar.available_at.is_not(None),
        Quant2TradingCalendar.available_at < cutoff,
        Quant2TradingCalendar.quality_status.in_(cal.VALID_QUALITY),
        Quant2TradingCalendar.verification_status != "REJECTED")).all()
    out: dict[date, Quant2TradingCalendar] = {}
    for r in rows:  # latest visible version per date within the source
        cur = out.get(r.trade_date)
        if cur is None or (r.available_at, r.version, r.id) > \
                (cur.available_at, cur.version, cur.id):
            out[r.trade_date] = r
    return out


def dual_source_reconciliation(db: Session, *, market: str, year: int,
                               official_source: str, second_source: str,
                               official_upstream: str, second_upstream: str,
                               as_of_cutoff: datetime) -> dict:
    """Per market-year day-by-day reconciliation. Pseudo-independent
    second sources (same declared upstream, or undeclared) are rejected;
    conflicts keep both sides for adjudication, never silently picked."""
    cutoff = cal._aware(as_of_cutoff)
    total = (date(year, 12, 31) - date(year, 1, 1)).days + 1
    independent = bool(official_upstream and second_upstream
                       and official_upstream != second_upstream
                       and official_source != second_source)
    official = _source_rows(db, market, year, official_source, cutoff)
    second = _source_rows(db, market, year, second_source, cutoff) \
        if independent else {}
    agree = conflict = 0
    conflicts = []
    for d in sorted(set(official) & set(second)):
        if (official[d].is_open, official[d].session_type) == \
                (second[d].is_open, second[d].session_type):
            agree += 1
        else:
            conflict += 1
            conflicts.append({"date": d.isoformat(),
                              "official_is_open": official[d].is_open,
                              "second_is_open": second[d].is_open,
                              "official_version": official[d].version,
                              "second_version": second[d].version})
    confirmed = set(official) | set(second)
    pit = cal.pit_query(db, market=market, start=date(year, 1, 1),
                        end=date(year, 12, 31), as_of_cutoff=cutoff) \
        if market in cal.MARKETS else []
    return {
        "market": market, "year": year, "natural_days": total,
        "official_confirmed": len(official),
        "second_confirmed": len(second),
        "agree": agree, "conflict": conflict, "conflicts": conflicts,
        "unknown": total - len(confirmed),
        "missing": total - len(confirmed),
        "evidence_coverage": round(len(confirmed) / total, 6),
        "historical_pit_qualified": sum(1 for d in pit if d.formal_use_allowed),
        "independent_second_source": independent,
        "second_source_rejected_reason": None if independent else
        "independence_not_proven",
        "adjudication_required": conflict > 0,
    }


# --- R1-R6: owner decisions, still unruled; safe defaults only. ---
RULES = {
    "R1": {"product": "otc_fund_cn_a", "default": "BLOCKED",
           "basis": "SSE+SZSE+BSE intersection unproven; BSE unverified"},
    "R2": {"product": "qdii_hk", "default": "BLOCKED",
           "basis": "four-market intersection unproven; manager pauses unknown"},
    "R3": {"product": "hk_fund", "default": "CONDITIONAL",
           "basis": "HKEX open is necessary, not sufficient"},
    "R4": {"product": "bse_stock", "default": "BLOCKED",
           "basis": "BSE official source unverified; third-party not authority"},
    "R5": {"product": "fund_calendar_policy", "default": "DESIGN_ONLY",
           "basis": "policy table needs migration approval"},
    "R6": {"product": "contract_sampling", "default": "NOT_APPROVED",
           "basis": "sampling scope not owner-approved"},
}


def rule_decision(rule: str, *, owner_ruling: str | None = None) -> dict:
    """No ruling on record -> safe default. A ruling string alone never
    upgrades data evidence; it only records the owner's choice."""
    if rule not in RULES:
        raise ValueError(f"unknown rule {rule!r}")
    r = RULES[rule]
    return {"rule": rule, "product": r["product"], "basis": r["basis"],
            "owner_ruling": owner_ruling,
            "status": r["default"] if not owner_ruling else "RULED_PENDING_EVIDENCE",
            "formal_use_allowed": False}


# --- Per-fund calendar & disclosure policy (versioned records). ---
@dataclass(frozen=True)
class FundCalendarPolicy:
    fund_code: str
    version: int
    category: str               # OTC / ETF / QDII / MULTI_MARKET / SPECIAL
    exchanges_required: tuple[str, ...]
    effective_from: date
    effective_to: date | None
    published_at: datetime | None
    available_at: datetime | None   # None = D-level, never PIT-visible
    contract_clause_ref: str | None
    disclosure_cycle: str | None    # never inferred from category
    source: str = ""
    pause_events: tuple = ()        # (start, end, announced_available_at)


def select_fund_policy(policies, *, fund_code: str, on: date,
                       as_of_cutoff: datetime) -> FundCalendarPolicy | None:
    """PIT version selection: strict available_at < cutoff, contract
    evidence required; category alone yields UNKNOWN (None)."""
    cutoff = cal._aware(as_of_cutoff)
    cands = [p for p in policies if p.fund_code == fund_code
             and p.contract_clause_ref
             and p.available_at is not None
             and cal._as_utc(p.available_at) < cutoff
             and p.effective_from <= on
             and (p.effective_to is None or on <= p.effective_to)]
    if not cands:
        return None
    return max(cands, key=lambda p: (cal._as_utc(p.available_at), p.version))


def fund_open_decision(db: Session, *, policy: FundCalendarPolicy | None,
                       day: date, as_of_cutoff: datetime) -> dict:
    """Fund open day != underlying market day != NAV date != disclosure.
    Without an evidenced policy the answer stays UNKNOWN/BLOCKED."""
    if policy is None:
        return {"status": "UNKNOWN", "is_open": None,
                "reason": "no_evidenced_fund_policy",
                "disclosure_cycle": None}
    for start, end, avail in policy.pause_events:
        if start <= day <= end and avail is not None \
                and cal._as_utc(avail) < cal._aware(as_of_cutoff):
            return {"status": "PAUSED", "is_open": False,
                    "reason": "manager_pause_evidenced",
                    "disclosure_cycle": policy.disclosure_cycle}
    states = {}
    for m in policy.exchanges_required:
        if m not in cal.MARKETS:
            states[m] = None
            continue
        d = cal.pit_query(db, market=m, start=day, end=day,
                          as_of_cutoff=as_of_cutoff)[0]
        states[m] = d.is_open if d.status == "OK" else None
    if any(v is None for v in states.values()):
        return {"status": "UNKNOWN", "is_open": None,
                "reason": "underlying_calendar_unknown", "markets": states,
                "disclosure_cycle": policy.disclosure_cycle}
    return {"status": "OK", "is_open": all(states.values()),
            "markets": states,
            "disclosure_cycle": policy.disclosure_cycle,
            "policy_version": policy.version}


def coverage_denominator(db: Session, *, market: str, start: date,
                         end: date, as_of_cutoff: datetime) -> dict:
    """B06 denominator: only authoritative PIT days prove the expected
    set. Any UNKNOWN day -> denominator UNKNOWN, no fake PASS."""
    if market not in cal.MARKETS:
        return {"market": market, "denominator_status": "UNKNOWN",
                "expected_open_days": None,
                "reason": "venue_not_registered_or_blocked"}
    days = cal.pit_query(db, market=market, start=start, end=end,
                         as_of_cutoff=as_of_cutoff, authoritative_only=True)
    unknown = [d.trade_date.isoformat() for d in days if d.status != "OK"]
    if unknown:
        return {"market": market, "denominator_status": "UNKNOWN",
                "expected_open_days": None, "unknown_days": unknown,
                "reason": "authoritative_calendar_incomplete"}
    return {"market": market, "denominator_status": "PROVEN",
            "expected_open_days": sum(1 for d in days if d.is_open),
            "expected_keys": [d.trade_date.isoformat()
                              for d in days if d.is_open]}
