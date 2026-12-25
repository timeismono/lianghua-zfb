"""D02-B-C02 authoritative-calendar governance (no new tables).

Layers on D01 calendar_service PIT rows; never redefines R1-R6 owner
decisions (ruled A 2026-12-25 -> safe defaults kept), never infers trading status
from weekday/holiday, never upgrades B-level backfill to A, and never
lets a local calendar PASS widen to other markets/years/funds.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (Quant2CalendarAnnouncement,
                        Quant2CalendarSnapshot, Quant2FundCalendarPolicy,
                        Quant2TradingCalendar)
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
EVIDENCE_TYPES = ("ORIGINAL_DOCUMENT", "STRUCTURED_TRANSCRIPTION",
                  "DYNAMIC_PAGE_SNAPSHOT", "THIRD_PARTY_REFERENCE")
MAX_COVERAGE_SPAN_DAYS = 3662
UNKNOWN_DAYS_RESPONSE_CAP = 366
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
    # R1: evidence typing. fetched_at is OUR first observation time;
    # for a dynamic page it is never the original publication time.
    evidence_type: str = "STRUCTURED_TRANSCRIPTION"
    dynamic_page: bool = False
    announcement_id: str | None = None


def validate_source_evidence(ev: SourceEvidence, *,
                             original_bytes: bytes | None = None) -> list[str]:
    """METADATA format validation only (R1): a well-formed hash string
    proves nothing about the original. Authenticity is decided by
    evidence_verdict(), which requires the actual bytes."""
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
    if ev.evidence_type not in EVIDENCE_TYPES:
        problems.append("evidence_type_unregistered")
    if ev.dynamic_page and ev.published_at is not None and \
            ev.published_evidence and "first_observed" in \
            ev.published_evidence:
        problems.append("dynamic_first_observed_is_not_publication")
    return problems


def evidence_verdict(ev: SourceEvidence, *,
                     original_bytes: bytes | None = None,
                     transcription_bytes: bytes | None = None,
                     db: Session | None = None,
                     source_id: str | None = None,
                     announcement_pk: str | None = None) -> dict:
    """Separate metadata validation from original authenticity.

    R1-P1: caller-supplied domain, bytes and hash can NEVER by
    themselves yield verified=True. VERIFIED additionally requires
    binding to a D01-registered VERIFIED_OFFICIAL source and a
    reviewed (VERIFIED) announcement row in the database whose
    market, exact official URL and server-computed
    source_document_sha256 all match this evidence. Without that
    binding the verdict stays unverified however well-formed the
    caller's own claim is; formal admission still goes through
    D01 authority_admission."""
    problems = validate_source_evidence(ev)
    if original_bytes is not None:
        authenticity = ("ORIGINAL_BYTES_MATCH" if
                        hashlib.sha256(original_bytes).hexdigest()
                        == ev.original_sha256 else
                        "ORIGINAL_BYTES_MISMATCH_TAMPERED")
    elif transcription_bytes is not None:
        authenticity = ("TRANSCRIPTION_HASH_MATCH" if
                        hashlib.sha256(transcription_bytes).hexdigest()
                        == ev.original_sha256 else
                        "TRANSCRIPTION_HASH_MISMATCH")
    else:
        authenticity = "UNVERIFIED_HASH_STRING_ONLY"
    binding_problems: list[str] = []
    ann = None
    if db is None or not source_id or not announcement_pk:
        binding_problems.append("registered_source_announcement_binding_missing")
    else:
        if cal.SOURCE_REGISTRY.get((ev.market, source_id)) != \
                "VERIFIED_OFFICIAL":
            binding_problems.append("source_not_registered_verified_official")
        ann = db.get(Quant2CalendarAnnouncement, announcement_pk)
        if ann is None:
            binding_problems.append("announcement_not_found")
        else:
            if ann.market != ev.market or ann.exchange != ev.market:
                binding_problems.append("announcement_market_mismatch")
            if ann.verification_status != "VERIFIED" \
                    or ann.verified_at is None:
                binding_problems.append("announcement_not_reviewed_verified")
            if ann.source_url != ev.source_url:
                binding_problems.append("announcement_url_mismatch")
            if ev.announcement_id and ev.announcement_id not in (
                    ann.announcement_id, ann.announcement_number):
                binding_problems.append("announcement_id_mismatch")
            if ev.notice_no and ev.notice_no not in (
                    ann.announcement_id, ann.announcement_number):
                binding_problems.append("announcement_notice_no_mismatch")
            if not ann.source_document_sha256:
                binding_problems.append(
                    "announcement_original_document_hash_missing")
            elif ann.source_document_sha256 != ev.original_sha256:
                binding_problems.append(
                    "announcement_original_document_hash_mismatch")
    verified = (not problems and not binding_problems
                and authenticity == "ORIGINAL_BYTES_MATCH"
                and ev.evidence_type == "ORIGINAL_DOCUMENT")
    admitted, reasons = cal.authority_admission(
        market=ev.market, source_id=source_id if verified else None,
        authority_level=cal.AUTHORITY_OFFICIAL_VERIFIED
        if verified else cal.AUTHORITY_UNKNOWN,
        verification_status="VERIFIED" if verified else "PENDING",
        announcement=ann if verified else None,
        available_at=ev.fetched_at)
    return {"market": ev.market,
            "metadata_problems": problems,
            "metadata_ok": not problems,
            "authenticity": authenticity,
            "evidence_type": ev.evidence_type,
            "binding_problems": binding_problems,
            "bound_source_id": source_id if verified else None,
            "bound_announcement_pk": ann.id if verified and ann else None,
            "verified": verified,
            "formal_admission": admitted,
            "formal_admission_reasons": reasons,
            "first_observed_at": ev.fetched_at.isoformat(),
            "published_at": ev.published_at.isoformat()
            if ev.published_at else None,
            "notice_no": ev.notice_no,
            "announcement_id": ev.announcement_id}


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
        if cur is None or (cal._as_utc(r.available_at), r.version, r.id) > \
                (cal._as_utc(cur.available_at), cur.version, cur.id):
            out[r.trade_date] = r
    return out


def _source_version_conflicts(db, market, year, source, cutoff):
    """Same source, same available_at instant, differing payload for a
    date: unorderable conflict, never silently picked (R1)."""
    rows = db.scalars(select(Quant2TradingCalendar).where(
        Quant2TradingCalendar.market == market,
        Quant2TradingCalendar.source == source,
        Quant2TradingCalendar.trade_date >= date(year, 1, 1),
        Quant2TradingCalendar.trade_date <= date(year, 12, 31),
        Quant2TradingCalendar.available_at.is_not(None),
        Quant2TradingCalendar.available_at < cutoff,
        Quant2TradingCalendar.quality_status.in_(cal.VALID_QUALITY),
        Quant2TradingCalendar.verification_status != "REJECTED")).all()
    by_date: dict[date, list] = {}
    for r in rows:
        by_date.setdefault(r.trade_date, []).append(r)
    conflicts = set()
    for d, rs in by_date.items():
        latest = max(cal._as_utc(r.available_at) for r in rs)
        top = [r for r in rs if cal._as_utc(r.available_at) == latest]
        payloads = {(r.is_open, r.session_type, r.raw_payload_hash)
                    for r in top}
        if len(top) > 1 and len(payloads) > 1:
            conflicts.add(d)
    return conflicts


def _qualified_official_dates(db, market, rows_by_date):
    """Only dates whose row passes D01 authority_admission with its
    linked announcement count as confirmed official dates (R1).
    Unreviewed official-named rows and third-party rows never count."""
    qualified = {}
    for d, r in rows_by_date.items():
        ann = None
        if r.snapshot_id:
            snap = db.get(Quant2CalendarSnapshot, r.snapshot_id)
            if snap is not None and snap.announcement_id:
                ann = db.get(Quant2CalendarAnnouncement,
                             snap.announcement_id)
        admitted, _reasons = cal.authority_admission(
            market=market, source_id=r.source,
            authority_level=r.authority_level,
            verification_status=r.verification_status,
            announcement=ann, available_at=r.available_at,
            basis_level=r.basis_level)
        if admitted:
            qualified[d] = r
    return qualified


def _calendar_lineage_marked(db, assessment) -> bool:
    from app.models import Quant2SourceLineageVersion
    detail = assessment.get("detail") or {}
    for side in ("left_lineage", "right_lineage"):
        bound = detail.get(side) or {}
        row = db.get(Quant2SourceLineageVersion, bound.get("id")) \
            if bound.get("id") else None
        if row is None or (row.detail or {}).get(
                "calendar_domain") != "TRADING_CALENDAR":
            return False
    return True


def register_calendar_lineage(db, *, provider_id, upstream_source_id,
                              evidenced=False, evidence_ref=None,
                              observed_at=None):
    """Calendar lineage registration is BLOCKED (R1-P1).

    B05's lineage domain enum has no TRADING_CALENDAR value and
    this stage adds no migration. Registering under UNKNOWN with
    a detail marker polluted the UNKNOWN domain, and an
    evidenced=True caller flag manufactured INDEPENDENT_EVIDENCED
    independence. Until a formal TRADING_CALENDAR domain migration
    is approved, nothing is written and independence stays
    unproven."""
    return {"status": "BLOCKED",
            "reason": "trading_calendar_domain_not_migrated",
            "provider_id": provider_id,
            "upstream_source_id": upstream_source_id,
            "independence_status": "UNKNOWN",
            "written": False}


def dual_source_reconciliation(db: Session, *, market: str, year: int,
                               official_source: str, second_source: str,
                               official_upstream: str = "",
                               second_upstream: str = "",
                               as_of_cutoff: datetime) -> dict:
    """Per market-year reconciliation (R1).

    Independence comes ONLY from B05 lineage evidence visible at the
    cutoff (cross_source.independence_assessment, domain
    TRADING_CALENDAR-marked lineage); caller strings are ignored
    and can never manufacture independence. Only authority-admitted
    official dates count as confirmed; unreviewed official-named,
    same-source-alias and same-instant conflicting versions are
    counted separately as unknown, never as confirmed. Confirmed /
    agree / conflict / unknown / missing are distinct buckets."""
    from app.quant2.services import cross_source_service as xs
    cutoff = cal._aware(as_of_cutoff)
    total = (date(year, 12, 31) - date(year, 1, 1)).days + 1
    # B05 lineage domain enum has no TRADING_CALENDAR value and this
    # stage adds no migration: calendar lineage is registered under
    # UNKNOWN with an explicit detail marker, and independence is
    # honoured only when BOTH bound lineage versions carry it.
    assessment = xs.independence_assessment(
        db, official_source, second_source, "UNKNOWN", cutoff)
    # R1-P1: no TRADING_CALENDAR lineage domain exists, so
    # independence can never be honoured from UNKNOWN-domain rows.
    independent = False
    official_all = _source_rows(db, market, year, official_source, cutoff)
    second_all = _source_rows(db, market, year, second_source, cutoff) \
        if independent else {}
    off_vconf = _source_version_conflicts(
        db, market, year, official_source, cutoff)
    sec_vconf = _source_version_conflicts(
        db, market, year, second_source, cutoff) if independent else set()
    official = _qualified_official_dates(db, market, official_all)
    for d in off_vconf:
        official.pop(d, None)
    second = {d: r for d, r in second_all.items()
              if d not in sec_vconf}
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
    confirmed_dates = set(official)
    evidenced_dates = set(official_all) | set(second_all)
    unknown_dates = evidenced_dates - confirmed_dates
    missing = total - len(evidenced_dates)
    pit = cal.pit_query(db, market=market, start=date(year, 1, 1),
                        end=date(year, 12, 31), as_of_cutoff=cutoff) \
        if market in cal.MARKETS else []
    return {
        "market": market, "year": year, "natural_days": total,
        "official_confirmed": len(official),
        "second_confirmed": len(second),
        "confirmed": len(confirmed_dates),
        "agree": agree, "conflict": conflict, "conflicts": conflicts,
        "unknown": len(unknown_dates),
        "missing": missing,
        "unqualified_official_dates":
            len(set(official_all) - set(official)),
        "version_conflict_dates":
            sorted(d.isoformat() for d in off_vconf | sec_vconf),
        "evidence_coverage": round(len(confirmed_dates) / total, 6),
        "historical_pit_qualified": sum(1 for d in pit if d.formal_use_allowed),
        "independent_second_source": independent,
        "independence_status": "UNKNOWN",
        "independence_reason": (assessment.get("detail") or {}).get("reason"),
        "caller_upstream_ignored": True,
        "second_source_rejected_reason":
        "trading_calendar_domain_not_migrated_independence_blocked",
        "adjudication_required": conflict > 0,
        # R2a: unproven independence means reconciliation was NOT
        # executed; agree=0/conflict=0 must never read as agreement.
        "reconciliation_executed": independent,
        "reconciliation_status": "EXECUTED" if independent
        else "NOT_EXECUTED_INDEPENDENCE_UNPROVEN",
        "second_observed_dates": len(_source_rows(
            db, market, year, second_source, cutoff)),
    }


# --- R1-R6: owner ruled 2026-12-25, all option A (safe default +
# per-fund policy override). Ruling records the choice; it never
# upgrades data evidence: original admission / NYSE body / lineage
# migration remain independently BLOCKED. ---
RULES = {
    "R1": {"product": "otc_fund_cn_a", "default": "BLOCKED",
           "ruling": "A", "ruled_at": "2026-12-25", "ruled_by": "owner",
           "basis": "default SSE+SZSE+BSE intersection stays BLOCKED; "
                    "evidenced per-fund policy overrides the default"},
    "R2": {"product": "qdii_hk", "default": "BLOCKED",
           "ruling": "A", "ruled_at": "2026-12-25", "ruled_by": "owner",
           "basis": "no category inference; QDII without evidenced "
                    "per-fund policy is BLOCKED"},
    "R3": {"product": "hk_fund", "default": "CONDITIONAL",
           "ruling": "A", "ruled_at": "2026-12-25", "ruled_by": "owner",
           "basis": "HKEX open is necessary, not sufficient; "
                    "CONDITIONAL research-only, never formal execution"},
    "R4": {"product": "bse_stock", "default": "BLOCKED",
           "ruling": "A", "ruled_at": "2026-12-25", "ruled_by": "owner",
           "basis": "authority stays BLOCKED until original admission; "
                    "transcription usable only non-authoritative+WARNING"},
    "R5": {"product": "fund_calendar_policy", "default": "EXECUTED",
           "ruling": "A", "ruled_at": "2026-12-24", "ruled_by": "owner",
           "basis": "policy table migration 0026 implemented and "
                    "accepted isolated; business DB not upgraded"},
    "R6": {"product": "contract_sampling", "default": "EXECUTED",
           "ruling": "A", "ruled_at": "2026-12-24", "ruled_by": "owner",
           "basis": "16-fund sampling executed; 10/16 official "
                    "originals ingested isolated, 6 BLOCKED"},
}


def rule_decision(rule: str, *, owner_ruling: str | None = None) -> dict:
    """No ruling on record -> safe default. A ruling string alone never
    upgrades data evidence; it only records the owner's choice."""
    if rule not in RULES:
        raise ValueError(f"unknown rule {rule!r}")
    r = RULES[rule]
    ruling = owner_ruling or r.get("ruling")
    return {"rule": rule, "product": r["product"], "basis": r["basis"],
            "owner_ruling": ruling, "ruled_at": r.get("ruled_at"),
            "ruled_by": r.get("ruled_by"),
            # Ruled A keeps the safe default status; evidence gates
            # (admission/NYSE/lineage) are unchanged by the ruling.
            "status": r["default"],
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


POLICY_EVIDENCED_SOURCES = {"fund_contract", "manager_announcement",
                            "custodian_notice"}
POLICY_CATEGORIES = {"OTC", "ETF", "QDII", "MULTI_MARKET", "SPECIAL"}
# R2a-R1 P1-02: ONE fund-code rule everywhere in this service:
# exactly six ASCII digits, fullmatch. Whitespace, trailing
# newline, full-width digits and non-strings are all invalid;
# codes are never stripped/normalised into validity.
_FUND_CODE = re.compile(r"[0-9]{6}")


def is_valid_fund_code(code) -> bool:
    return isinstance(code, str) and _FUND_CODE.fullmatch(code) is not None


def policy_problems(policy: FundCalendarPolicy, *, on: date,
                    as_of_cutoff: datetime,
                    fund_code: str | None = None) -> list[str]:
    """Every disqualifier, checked at decision time (R1/R1-P1):
    identity binding, field validity, effectiveness, PIT
    visibility, formal evidence, non-empty evidenced required
    markets. Callers cannot pre-filter their way around this."""
    cutoff = cal._aware(as_of_cutoff)
    problems = []
    if not is_valid_fund_code(policy.fund_code):
        problems.append("policy_fund_code_invalid")
    if fund_code is not None and not is_valid_fund_code(fund_code):
        problems.append("target_fund_code_invalid")
    elif fund_code is not None and policy.fund_code != fund_code:
        problems.append("policy_fund_code_mismatch")
    if isinstance(policy.version, bool) \
            or not isinstance(policy.version, int) or policy.version <= 0:
        problems.append("policy_version_invalid")
    if policy.category not in POLICY_CATEGORIES:
        problems.append("policy_category_invalid")
    if not policy.contract_clause_ref \
            or not str(policy.contract_clause_ref).strip():
        problems.append("policy_formal_evidence_missing")
    if policy.disclosure_cycle is not None \
            and not str(policy.disclosure_cycle).strip():
        problems.append("policy_disclosure_cycle_invalid")
    if policy.effective_to is not None \
            and policy.effective_to < policy.effective_from:
        problems.append("policy_effective_range_invalid")
    if on < policy.effective_from:
        problems.append("policy_not_yet_effective")
    if policy.effective_to is not None and on > policy.effective_to:
        problems.append("policy_expired")
    if policy.published_at is None:
        problems.append("policy_published_at_unknown")
    elif policy.published_at.tzinfo is None:
        problems.append("policy_published_at_naive")
    if policy.available_at is None:
        problems.append("policy_available_at_unknown")
    elif policy.available_at.tzinfo is None:
        problems.append("policy_available_at_naive")
    elif cal._as_utc(policy.available_at) >= cutoff:
        problems.append("policy_not_visible_at_cutoff")
    if policy.published_at is not None \
            and policy.published_at.tzinfo is not None \
            and policy.available_at is not None \
            and policy.available_at.tzinfo is not None \
            and cal._as_utc(policy.published_at) \
            > cal._as_utc(policy.available_at):
        problems.append("policy_published_after_available")
    if not policy.exchanges_required:
        problems.append("policy_required_markets_empty")
    if any(m not in ALL_VENUES for m in policy.exchanges_required):
        problems.append("policy_required_market_unknown")
    if policy.source not in POLICY_EVIDENCED_SOURCES:
        problems.append("policy_source_not_evidenced")
    return problems


def select_fund_policy(policies, *, fund_code: str, on: date,
                       as_of_cutoff: datetime) -> FundCalendarPolicy | None:
    """PIT version selection with full policy validation (R1):
    strict available_at < cutoff, effective window, formal evidence,
    non-empty evidenced required markets; category alone UNKNOWN."""
    if not is_valid_fund_code(fund_code):
        return None
    cands = [p for p in policies if p.fund_code == fund_code
             and not policy_problems(p, on=on, as_of_cutoff=as_of_cutoff,
                                    fund_code=fund_code)]
    if not cands:
        return None
    # Deterministic, order-independent selection (R2a): highest
    # available_at, then highest version. Same instant + same
    # version + differing content is an unorderable conflict:
    # reject all of them, never pick by input order.
    top_key = max((cal._as_utc(p.available_at), p.version) for p in cands)
    top = [p for p in cands
           if (cal._as_utc(p.available_at), p.version) == top_key]
    if len({repr(sorted(p.__dict__.items())) for p in top}) > 1:
        return None
    return top[0]


# --- R5: persisted per-fund policies (append-only table, 0026). ---
def _policy_row_to_dataclass(row: Quant2FundCalendarPolicy) -> FundCalendarPolicy:
    pauses = []
    for ev in row.pause_events or []:
        if not isinstance(ev, dict):
            continue
        try:
            start = date.fromisoformat(str(ev["start"]))
            end = date.fromisoformat(str(ev["end"]))
            avail_raw = ev.get("announced_available_at")
            avail = (datetime.fromisoformat(str(avail_raw))
                     if avail_raw else None)
        except (KeyError, ValueError):
            continue
        pauses.append((start, end, avail))
    def _utc(dt):
        # timestamptz columns store UTC; SQLite returns naive.
        return dt.replace(tzinfo=timezone.utc) \
            if dt is not None and dt.tzinfo is None else dt
    return FundCalendarPolicy(
        fund_code=row.fund_code, version=row.version,
        category=row.category,
        exchanges_required=tuple(row.exchanges_required or ()),
        effective_from=row.effective_from,
        effective_to=row.effective_to,
        published_at=_utc(row.published_at),
        available_at=_utc(row.available_at),
        contract_clause_ref=row.contract_clause_ref,
        disclosure_cycle=row.disclosure_cycle, source=row.source,
        pause_events=tuple(pauses))


def append_fund_policy(db: Session, policy: FundCalendarPolicy, *,
                       evidence_announcement_id: str | None = None,
                       raw_payload_hash: str) -> Quant2FundCalendarPolicy:
    """Append one policy version. Structural validation only:
    D-level rows (available_at NULL) may be stored but stay
    PIT-invisible forever. Duplicate (fund_code, version) is a
    conflict, never an overwrite."""
    problems = []
    if not is_valid_fund_code(policy.fund_code):
        problems.append("policy_fund_code_invalid")
    if isinstance(policy.version, bool) \
            or not isinstance(policy.version, int) or policy.version <= 0:
        problems.append("policy_version_invalid")
    if policy.category not in POLICY_CATEGORIES:
        problems.append("policy_category_invalid")
    if not policy.exchanges_required:
        problems.append("policy_required_markets_empty")
    if any(m not in ALL_VENUES for m in policy.exchanges_required):
        problems.append("policy_required_market_unknown")
    if not policy.contract_clause_ref \
            or not str(policy.contract_clause_ref).strip():
        problems.append("policy_formal_evidence_missing")
    if policy.source not in POLICY_EVIDENCED_SOURCES:
        problems.append("policy_source_not_evidenced")
    if policy.effective_to is not None \
            and policy.effective_to < policy.effective_from:
        problems.append("policy_effective_range_invalid")
    if not _SHA256.fullmatch(raw_payload_hash or ""):
        problems.append("policy_raw_payload_hash_invalid")
    if problems:
        raise ValueError(";".join(problems))
    existing = db.scalar(select(Quant2FundCalendarPolicy).where(
        Quant2FundCalendarPolicy.fund_code == policy.fund_code,
        Quant2FundCalendarPolicy.version == policy.version))
    if existing is not None:
        raise ValueError("policy_version_conflict_append_only")
    row = Quant2FundCalendarPolicy(
        fund_code=policy.fund_code, version=policy.version,
        category=policy.category,
        exchanges_required=list(policy.exchanges_required),
        effective_from=policy.effective_from,
        effective_to=policy.effective_to,
        published_at=policy.published_at,
        available_at=policy.available_at,
        contract_clause_ref=policy.contract_clause_ref,
        disclosure_cycle=policy.disclosure_cycle, source=policy.source,
        pause_events=[{"start": s.isoformat(), "end": e.isoformat(),
                       "announced_available_at":
                           a.isoformat() if a else None}
                      for s, e, a in policy.pause_events],
        evidence_announcement_id=evidence_announcement_id,
        raw_payload_hash=raw_payload_hash)
    db.add(row)
    db.flush()
    return row


def update_fund_policy(*args, **kwargs):
    raise RuntimeError("fund calendar policies are append-only")


def delete_fund_policy(*args, **kwargs):
    raise RuntimeError("fund calendar policies are append-only")


def select_fund_policy_from_db(db: Session, *, fund_code: str,
                               on: date, as_of_cutoff: datetime
                               ) -> FundCalendarPolicy | None:
    """Read-table PIT selection (R5): strict available_at < cutoff
    in SQL, NULL never visible, effective window and full
    policy_problems revalidation unchanged, and a set
    evidence_announcement_id must be VERIFIED to participate."""
    if not is_valid_fund_code(fund_code):
        return None
    cutoff = cal._aware(as_of_cutoff)
    rows = db.scalars(select(Quant2FundCalendarPolicy).where(
        Quant2FundCalendarPolicy.fund_code == fund_code,
        Quant2FundCalendarPolicy.available_at.is_not(None),
        Quant2FundCalendarPolicy.available_at < cutoff)).all()
    policies = []
    for row in rows:
        if row.evidence_announcement_id:
            ann = db.get(Quant2CalendarAnnouncement,
                         row.evidence_announcement_id)
            if ann is None or ann.verification_status != "VERIFIED":
                continue
        policies.append(_policy_row_to_dataclass(row))
    return select_fund_policy(policies, fund_code=fund_code, on=on,
                              as_of_cutoff=as_of_cutoff)


def fund_open_decision(db: Session, *, policy: FundCalendarPolicy | None,
                       day: date, as_of_cutoff: datetime,
                       fund_code: str) -> dict:
    """Fund open day != underlying market day != NAV date != disclosure.
    R2a-R1 P1-02: the target fund_code is mandatory and explicit;
    it is never inferred from the policy, so a policy bound to a
    different fund can never decide this fund. Without an
    evidenced policy the answer stays UNKNOWN/BLOCKED."""
    if not is_valid_fund_code(fund_code):
        return {"status": "UNKNOWN", "is_open": None,
                "reason": "target_fund_code_invalid",
                "fund_code": fund_code,
                "disclosure_cycle": None}
    if policy is None:
        return {"status": "UNKNOWN", "is_open": None,
                "reason": "no_evidenced_fund_policy",
                "fund_code": fund_code,
                "disclosure_cycle": None}
    problems = policy_problems(policy, on=day,
                               as_of_cutoff=as_of_cutoff,
                               fund_code=fund_code)
    if problems:
        # A directly-passed policy is revalidated here; pre-filtering
        # by the caller never substitutes for PIT/evidence checks.
        return {"status": "UNKNOWN", "is_open": None,
                "reason": "policy_not_qualified",
                "policy_problems": problems,
                "disclosure_cycle": None}
    # R2a: identity existence + historical validity at decision
    # point; a policy alone never evidences the fund itself.
    # R2a-R1 P0-01: identity is judged at the SAME knowledge
    # cutoff as the policy/calendar decision; a profile version
    # only collected later can never evidence a historical day.
    identity = fund_identity_status(db, fund_code=fund_code,
                                    on=day,
                                    as_of_cutoff=as_of_cutoff)
    if identity["status"] != "EVIDENCED":
        return {"status": "UNKNOWN", "is_open": None,
                "reason": "fund_identity_not_evidenced",
                "fund_code": policy.fund_code,
                "identity": identity,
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
        # R1-P1: only authority-admitted PIT rows may decide.
        # An unadmitted (third-party / unreviewed / BSE) row can
        # never judge the fund OPEN (or closed).
        d = cal.pit_query(db, market=m, start=day, end=day,
                          as_of_cutoff=as_of_cutoff,
                          authoritative_only=True)[0]
        states[m] = d.is_open if d.status == "OK" \
            and d.formal_use_allowed else None
    if any(v is None for v in states.values()):
        return {"status": "UNKNOWN", "is_open": None,
                "reason": "underlying_calendar_unknown_or_not_authority_admitted",
                    "markets": states,
                "disclosure_cycle": policy.disclosure_cycle}
    return {"status": "OK", "is_open": all(states.values()),
            "markets": states,
            "disclosure_cycle": policy.disclosure_cycle,
            "policy_version": policy.version}


def coverage_denominator(db: Session, *, market: str, start: date,
                         end: date, as_of_cutoff: datetime) -> dict:
    """B06 denominator: only authoritative PIT days prove the expected
    set. Any UNKNOWN day -> denominator UNKNOWN, no fake PASS."""
    if start is None or end is None or start > end:
        return {"market": market, "denominator_status": "UNKNOWN",
                "expected_open_days": None,
                "reason": "invalid_date_range",
                "global_quality_pass": False,
                "formal_research_gate": "BLOCKED"}
    if (end - start).days > MAX_COVERAGE_SPAN_DAYS:
        return {"market": market, "denominator_status": "UNKNOWN",
                "expected_open_days": None,
                "reason": "date_range_too_large",
                "max_span_days": MAX_COVERAGE_SPAN_DAYS,
                "global_quality_pass": False,
                "formal_research_gate": "BLOCKED"}
    if market not in cal.MARKETS:
        return {"market": market, "denominator_status": "UNKNOWN",
                "expected_open_days": None,
                "reason": "venue_not_registered_or_blocked",
                "global_quality_pass": False,
                "formal_research_gate": "BLOCKED"}
    days = cal.pit_query(db, market=market, start=start, end=end,
                         as_of_cutoff=as_of_cutoff, authoritative_only=True)
    unknown = [d.trade_date.isoformat() for d in days if d.status != "OK"]
    scope = {"market": market, "start": start.isoformat(),
             "end": end.isoformat(),
             "as_of_cutoff": cal._aware(as_of_cutoff).isoformat(),
             "evidence_source": "D01 authority_admission PIT rows "
                                "(authoritative_only)"}
    if unknown:
        return {"market": market, "denominator_status": "UNKNOWN",
                "expected_open_days": None,
                "unknown_days": unknown[:UNKNOWN_DAYS_RESPONSE_CAP],
                "unknown_days_count": len(unknown),
                "unknown_days_truncated":
                    len(unknown) > UNKNOWN_DAYS_RESPONSE_CAP,
                "reason": "authoritative_calendar_incomplete",
                "scope": scope, "global_quality_pass": False,
                "formal_research_gate": "BLOCKED"}
    return {"market": market, "denominator_status": "PROVEN",
            "expected_open_days": sum(1 for d in days if d.is_open),
            "expected_keys": [d.trade_date.isoformat()
                              for d in days if d.is_open],
            "scope": scope,
            "partial_denominator_only": True,
            "global_quality_pass": False,
            "formal_research_gate": "BLOCKED"}


# --- R2a: controlled original-evidence store (no new tables). ---
# Content-addressed, immutable, filesystem-backed; reuses D01
# announcement review semantics. Registration/review/upgrade to
# VERIFIED remains an owner-approved act: this store never
# self-reviews and never grants formal admission by itself.
VENUE_ADMISSION_DESIGN = {
    "BSE": {"institution": "北京证券交易所",
            "domains": ["bse.cn", "www.bse.cn"],
            "registry_status": "UNVERIFIED_OFFICIAL",
            "plan": "2026 official notice original bytes + owner "
                    "reviewer approval, then registry upgrade PR",
            "pending_approvals": ["real_collection",
                                  "reviewer_roster",
                                  "registry_upgrade"]},
    "NASDAQ": {"institution": "Nasdaq Stock Market",
               "domains": ["nasdaq.com", "www.nasdaq.com"],
               "registry_status": "BLOCKED_NOT_REGISTERED",
               "plan": "dynamic holiday page = DYNAMIC_PAGE_SNAPSHOT "
                       "(first_observed only); formal notice/PDF "
                       "preferred for ORIGINAL_DOCUMENT",
               "pending_approvals": ["real_collection",
                                     "reviewer_roster",
                                     "registry_upgrade",
                                     "us_market_scope"]},
    "NYSE": {"institution": "New York Stock Exchange",
             "domains": ["nyse.com", "www.nyse.com"],
             "registry_status": "BLOCKED_NOT_REGISTERED",
             "plan": "locate official annual calendar body/PDF; "
                     "observed page shell is not evidence of dates",
             "pending_approvals": ["real_collection",
                                   "reviewer_roster",
                                   "registry_upgrade",
                                   "us_market_scope"]},
}


REVIEWER_ROLE = "evidence_reviewer"
TRUSTED_AUTH_METHODS = ("session", "oidc", "mtls", "owner_console")
# R2a-R1-P2 P1-01: source classification. Only the first two can
# ever be OFFICIAL_SOURCE_BOUND (market + institution + exact
# official domain); transcription / third-party records may be
# stored, but stay explicitly non-official however they review.
SOURCE_CLASS_BY_TYPE = {
    "ORIGINAL_DOCUMENT": "OFFICIAL_ORIGINAL",
    "DYNAMIC_PAGE_SNAPSHOT": "OFFICIAL_DYNAMIC_SNAPSHOT",
    "STRUCTURED_TRANSCRIPTION": "STRUCTURED_TRANSCRIPTION",
    "THIRD_PARTY_REFERENCE": "THIRD_PARTY_REFERENCE",
}
TRUST_LEVEL_BY_TYPE = {
    "ORIGINAL_DOCUMENT": "OFFICIAL",
    "DYNAMIC_PAGE_SNAPSHOT": "OFFICIAL_DYNAMIC",
    "STRUCTURED_TRANSCRIPTION": "NON_OFFICIAL_TRANSCRIPTION",
    "THIRD_PARTY_REFERENCE": "THIRD_PARTY",
}
OFFICIAL_EVIDENCE_TYPES = ("ORIGINAL_DOCUMENT",
                           "DYNAMIC_PAGE_SNAPSHOT")


def _server_now_utc() -> datetime:
    """Trusted server clock (R2a-R1-P2 P1-02).

    Production code takes first-observation and review times
    ONLY from here; no public API accepts a caller clock or
    caller timestamp as trusted time. Tests isolate time by
    monkeypatching this module function -- that is a test-only
    mechanism, never a production parameter."""
    return datetime.now(timezone.utc)


def normalize_principal_id(value) -> str:
    """One identity normalisation rule (P1-03, hardened P2.2):
    the stable unique principal id, stripped and case-folded.
    Anything that is not a non-blank string without internal
    whitespace is not an identity. NUL, newline and every other
    C0/C1/DEL control character anywhere in the raw value --
    including the edges strip() would otherwise silently
    remove -- and Unicode format characters (category Cf,
    e.g. zero-width space / BOM, which make distinct ids look
    identical) are rejected outright, never normalised away.
    Separation comparisons always use this normalised form, so
    trailing-space / case variants cannot self-review."""
    if not isinstance(value, str):
        raise ValueError("principal_id_not_string")
    if any(ord(ch) < 0x20 or 0x7F <= ord(ch) <= 0x9F
           or unicodedata.category(ch) == "Cf" for ch in value):
        raise ValueError("principal_id_control_character")
    normalized = value.strip().casefold()
    if not normalized or any(ch.isspace() for ch in normalized):
        raise ValueError("principal_id_invalid")
    return normalized


# -- P2.2 evidence field type contract ------------------------
# One shared validation contract for the online put() path and
# index replay (_record_from_payload): a value the online path
# accepts must persist and reload with identical type and
# value, and a hand-written index event must satisfy exactly
# the same field semantics. Before P2.2 a coverage datetime
# was accepted online, serialised with a time component and
# then refused by date.fromisoformat on restart -- a legal API
# call poisoned its own index; wrong-typed notice_no /
# license_scope persisted and reloaded with type drift; empty
# published/claimed strings silently replayed as None. Every
# rejection below names the field and the reason and happens
# before any original file or index event is written.
#
# Field contract:
#   coverage_start/coverage_end: plain datetime.date exactly
#     (datetime is a date subclass and is rejected, as are
#     str/int/float/list/tuple/dict/None/bool); start <= end.
#   notice_no: str or None (None = no notice number recorded;
#     "" is a recorded empty string, kept verbatim, never
#     silently converted to None or vice versa).
#   license_scope: str, never implicitly stringified;
#     "" is the contract default meaning "unspecified" and is
#     recorded verbatim; None is not a license scope.
#   published_at / claimed_first_observed_at: timezone-aware
#     datetime or None (None = unknown); naive datetimes,
#     empty/plain strings and every other type are rejected.
def _field_error(field: str, reason: str, value) -> ValueError:
    return ValueError(
        f"{field}_{reason}:got_{type(value).__name__}")


def validate_coverage_date(field: str, value) -> date:
    if type(value) is not date:
        raise _field_error(
            field, "invalid_type_expected_date", value)
    return value


def validate_coverage_range(start, end):
    validate_coverage_date("coverage_start", start)
    validate_coverage_date("coverage_end", end)
    if end < start:
        raise ValueError(
            "coverage_range_invalid:"
            "coverage_end_before_coverage_start")
    return start, end


def validate_notice_no(value):
    if value is not None and not isinstance(value, str):
        raise _field_error(
            "notice_no", "invalid_type_expected_str_or_none",
            value)
    return value


def validate_license_scope(value) -> str:
    if not isinstance(value, str):
        raise _field_error(
            "license_scope", "invalid_type_expected_str", value)
    return value


def validate_optional_aware_datetime(field: str, value):
    if value is None:
        return None
    if not isinstance(value, datetime):
        raise _field_error(
            field,
            "invalid_type_expected_datetime_or_none", value)
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(
            f"{field}_naive:timezone_aware_required")
    return value


def validate_evidence_record_fields(*, coverage_start,
                                    coverage_end, notice_no,
                                    license_scope, published_at,
                                    claimed_first_observed_at):
    """The shared online/replay field contract (P2.2)."""
    validate_coverage_range(coverage_start, coverage_end)
    validate_notice_no(notice_no)
    validate_license_scope(license_scope)
    validate_optional_aware_datetime("published_at", published_at)
    validate_optional_aware_datetime(
        "claimed_first_observed_at", claimed_first_observed_at)


_COVERAGE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_coverage_date(field: str, value) -> date:
    """Replay form of validate_coverage_date: the index stores
    coverage as a canonical YYYY-MM-DD string (date.isoformat);
    anything else -- datetime strings, numbers, null, lists,
    non-canonical or impossible calendar dates -- quarantines
    the load with the field named."""
    if not isinstance(value, str) \
            or not _COVERAGE_DATE_RE.match(value):
        raise _field_error(
            field, "invalid_type_expected_iso_date_string",
            value)
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(
            f"{field}_invalid_date:{value}") from None


def parse_optional_aware_datetime(field: str, value):
    """Replay form of validate_optional_aware_datetime: None
    stays None; a string must parse to a timezone-aware
    datetime. An empty string is an error, never a silent
    None (the pre-P2.2 _dt() falsy shortcut)."""
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise _field_error(
            field,
            "invalid_type_expected_iso_datetime_string_or_none",
            value)
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(
            f"{field}_invalid_datetime") from None
    return validate_optional_aware_datetime(field, parsed)


def parse_required_aware_datetime(field: str, value):
    if value is None:
        raise _field_error(
            field, "missing_expected_iso_datetime_string", value)
    return parse_optional_aware_datetime(field, value)


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    """Trusted authentication context (R2a-R1-P1 P1-01, runtime
    type enforcement R2a-R1-P2 P1-03).

    Constructed ONLY at the authentication boundary (session /
    OIDC / mTLS / owner console) after credential verification;
    service code must never build one from caller-supplied
    strings, and a business request may not self-declare roles.
    Construction itself validates runtime types: principal_id
    is a normalised stable unique id, authenticated is a strict
    bool, roles is a real set/frozenset of role strings (a bare
    string can never impersonate a role set via substring)."""
    principal_id: str
    authenticated: bool
    auth_method: str
    roles: frozenset = frozenset()

    def __post_init__(self):
        object.__setattr__(
            self, "principal_id",
            normalize_principal_id(self.principal_id))
        if not isinstance(self.authenticated, bool):
            raise ValueError("principal_authenticated_not_bool")
        if not isinstance(self.auth_method, str) \
                or not self.auth_method.strip():
            raise ValueError("principal_auth_method_invalid")
        if isinstance(self.roles, (str, bytes)) \
                or not isinstance(self.roles, (set, frozenset)):
            raise ValueError("principal_roles_not_a_set")
        roles = frozenset(self.roles)
        if any(not isinstance(r, str) or not r.strip()
               or r != r.strip() for r in roles):
            raise ValueError("principal_role_invalid")
        object.__setattr__(self, "roles", roles)

    def require_authenticated(self) -> None:
        if self.authenticated is not True:
            raise ValueError("principal_not_authenticated")
        if self.auth_method not in TRUSTED_AUTH_METHODS:
            raise ValueError("principal_auth_method_untrusted")

    def require_reviewer(self) -> None:
        self.require_authenticated()
        if REVIEWER_ROLE not in self.roles:
            raise ValueError("reviewer_role_missing")


@dataclass(frozen=True)
class OriginalEvidenceRecord:
    sha256: str
    evidence_type: str
    market: str
    institution: str
    source_url: str
    notice_no: str | None
    coverage_start: date
    coverage_end: date
    published_at: datetime | None
    first_observed_at: datetime
    review_status: str = "PENDING"      # PENDING/VERIFIED/REJECTED
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    revision_of: str | None = None      # sha256 of predecessor
    parser_version: str = PARSER_VERSION
    license_scope: str = ""
    submitted_by: str | None = None  # normalised authenticated id
    # R2a-R1-P2 P1-02: first_observed_at is the TRUSTED server
    # observation time stamped by put(); a caller-declared
    # observation time is kept separately and never counts as
    # trusted historical availability. Legacy index records
    # written before this split carry LEGACY_UNPROVEN and have
    # no available_at until a separately approved migration
    # with independent time proof (never silently upgraded).
    claimed_first_observed_at: datetime | None = None
    time_proof_status: str = "SERVER_OBSERVED"

    @property
    def source_class(self) -> str:
        return SOURCE_CLASS_BY_TYPE.get(
            self.evidence_type, "UNKNOWN")

    @property
    def trust_level(self) -> str:
        return TRUST_LEVEL_BY_TYPE.get(self.evidence_type, "UNKNOWN")

    @property
    def available_at(self) -> datetime | None:
        """PIT availability (P1-02): never before the trusted
        server first observation, the trusted review time, or a
        stated publication time; unreviewed/rejected and
        legacy-unproven records have none (UNKNOWN, not a
        backdated guess)."""
        if self.review_status != "VERIFIED" \
                or self.reviewed_at is None \
                or self.time_proof_status != "SERVER_OBSERVED":
            return None
        stamps = [cal._as_utc(self.first_observed_at),
                  cal._as_utc(self.reviewed_at)]
        if self.published_at is not None:
            stamps.append(cal._as_utc(self.published_at))
        return max(stamps)

    def available_before(self, cutoff: datetime) -> bool:
        """Strict PIT visibility: available_at == cutoff is NOT
        visible at that cutoff."""
        avail = self.available_at
        return avail is not None and avail < cal._aware(cutoff)


class OriginalEvidenceStore:
    """Immutable content-addressed store, persistent index.

    R2a-R1-P1 trust boundary (honest scope): the append-only
    hash-chained index is tamper-EVIDENT against accidental
    corruption and naive edits, NOT tamper-proof. Anyone with
    write access to the root can rewrite the whole chain or
    truncate the tail and recompute hashes; there is no
    signature and no independent anchor in this round, so
    evidence integrity stays PARTIAL and this store NEVER
    grants AUTHORITY_ADMITTED / FORMAL_RESEARCH_ELIGIBLE /
    admissible=True. Formal admission is D01 only. Production
    hardening (DB/object-store with WORM retention, KMS-backed
    signing via mature libraries, independent audit anchoring,
    ACLs, backup/restore drills) is design-only, unapproved.

    Crash recovery (P0-01): a complete, hash-valid final line
    missing only its trailing newline is KEPT and the boundary
    is repaired (newline appended, flush+fsync) -- never lost,
    never glued to the next append. An incomplete final line
    (interrupted append) is truncated+fsynced and counted.
    Corruption on any non-final line, or a newline-terminated
    corrupt final line, refuses to load: never silently ignored.

    Single-writer enforcement (P1-03): every mutation runs
    under a cross-process advisory file lock (flock/msvcrt)
    with a bounded wait, and re-reads the on-disk index under
    that lock before writing, so a stale second instance is
    refreshed/serialised instead of forking the hash chain.
    """

    INDEX_NAME = "index.jsonl"
    LOCK_NAME = ".writer.lock"

    def __init__(self, root, *, writer_lock_timeout: float = 5.0):
        import json
        import threading
        from pathlib import Path
        self._json = json
        self._lock = threading.Lock()
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._writer_lock_timeout = writer_lock_timeout
        self._records: dict[str, OriginalEvidenceRecord] = {}
        self._last_event_hash = ""
        self._index_fingerprint = None
        self.recovery_report = {"events_replayed": 0,
                                "torn_tail_lines_ignored": 0,
                                "boundary_repaired_missing_newline": 0,
                                "orphan_originals": []}
        with self._writer_lock():
            self._replay_index()
            self._scan_orphans()

    # -- cross-process single-writer lock ----------------------
    def _writer_lock(self):
        import contextlib
        import os
        import time

        @contextlib.contextmanager
        def _held():
            fh = open(self.root / self.LOCK_NAME, "a+b")
            try:
                deadline = time.monotonic() + \
                    self._writer_lock_timeout
                while True:
                    try:
                        if os.name == "nt":
                            import msvcrt
                            fh.seek(0)
                            msvcrt.locking(fh.fileno(),
                                           msvcrt.LK_NBLCK, 1)
                        else:
                            import fcntl
                            fcntl.flock(fh.fileno(),
                                        fcntl.LOCK_EX
                                        | fcntl.LOCK_NB)
                        break
                    except OSError:
                        if time.monotonic() >= deadline:
                            raise ValueError(
                                "evidence_store_writer_lock_timeout"
                                "_second_writer_rejected")
                        time.sleep(0.02)
                try:
                    yield
                finally:
                    try:
                        if os.name == "nt":
                            import msvcrt
                            fh.seek(0)
                            msvcrt.locking(fh.fileno(),
                                           msvcrt.LK_UNLCK, 1)
                        else:
                            import fcntl
                            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                    except OSError:
                        pass
            finally:
                fh.close()
        return _held()

    def _fsync_dir(self) -> str:
        """Directory-entry durability (R2a-R1-P2 P1-05).

        Linux: fsync the directory fd. Windows has no equivalent
        directory fsync through this API, so rename/new-file
        directory-entry durability there is UNVERIFIED -- file
        contents are flushed+fsynced on a writable handle, but
        power-loss recovery of directory entries on Windows has
        not been actually verified and is never claimed."""
        import os
        if os.name == "nt":
            return "WINDOWS_DIRECTORY_FSYNC_UNAVAILABLE_UNVERIFIED"
        fd = os.open(str(self.root), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return "DIRECTORY_FSYNCED"

    @property
    def directory_durability(self) -> str:
        import os
        return ("WINDOWS_DIRECTORY_FSYNC_UNAVAILABLE_UNVERIFIED"
                if os.name == "nt" else "DIRECTORY_FSYNCED")

    def _refresh_locked(self) -> None:
        """Under the writer lock: if another instance/process
        changed the index since we loaded it, reload fully so
        this (stale) instance serialises on current disk state
        instead of forking the chain."""
        raw = (self._index_path.read_bytes()
               if self._index_path.exists() else b"")
        fp = (len(raw), hashlib.sha256(raw).hexdigest())
        if fp == self._index_fingerprint:
            return
        self._records = {}
        self._last_event_hash = ""
        self.recovery_report = {"events_replayed": 0,
                                "torn_tail_lines_ignored": 0,
                                "boundary_repaired_missing_newline": 0,
                                "orphan_originals": []}
        self._replay_index()
        self._scan_orphans()

    # -- index persistence -------------------------------------
    @property
    def _index_path(self):
        return self.root / self.INDEX_NAME

    @staticmethod
    def _canonical(payload: dict) -> str:
        import json
        return json.dumps(payload, sort_keys=True,
                          ensure_ascii=False, separators=(",", ":"))

    def _append_event(self, payload: dict) -> None:
        """Caller must hold the writer lock and have refreshed."""
        import os
        if self._index_path.exists():
            raw = self._index_path.read_bytes()
            if raw and not raw.endswith(b"\n"):
                # Defensive: replay repairs this; if it somehow
                # persists, restore the record boundary before
                # appending so events never glue together.
                with open(self._index_path, "ab") as fh:
                    fh.write(b"\n")
                    fh.flush()
                    os.fsync(fh.fileno())
        payload = dict(payload)
        payload["prev"] = self._last_event_hash
        payload["record_hash"] = hashlib.sha256(
            self._canonical(payload).encode("utf-8")).hexdigest()
        line = self._canonical(payload) + "\n"
        with open(self._index_path, "a", encoding="utf-8") as fh:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())
        self._fsync_dir()
        self._last_event_hash = payload["record_hash"]
        raw = self._index_path.read_bytes()
        self._index_fingerprint = (
            len(raw), hashlib.sha256(raw).hexdigest())

    @staticmethod
    def _record_payload(rec: OriginalEvidenceRecord) -> dict:
        # Last gate before serialisation (P2.2): even a record
        # constructed outside put() cannot write an index event
        # that replay would refuse or reload with type drift.
        validate_evidence_record_fields(
            coverage_start=rec.coverage_start,
            coverage_end=rec.coverage_end,
            notice_no=rec.notice_no,
            license_scope=rec.license_scope,
            published_at=rec.published_at,
            claimed_first_observed_at=(
                rec.claimed_first_observed_at))
        if not isinstance(rec.first_observed_at, datetime) \
                or rec.first_observed_at.tzinfo is None \
                or rec.first_observed_at.utcoffset() is None:
            raise ValueError(
                "first_observed_at_naive_or_missing")
        return {"event": "PUT", "sha256": rec.sha256,
                "evidence_type": rec.evidence_type,
                "market": rec.market, "institution": rec.institution,
                "source_url": rec.source_url,
                "notice_no": rec.notice_no,
                "coverage_start": rec.coverage_start.isoformat(),
                "coverage_end": rec.coverage_end.isoformat(),
                "published_at": rec.published_at.isoformat()
                if rec.published_at is not None else None,
                "first_observed_at":
                    cal._as_utc(rec.first_observed_at).isoformat(),
                "claimed_first_observed_at":
                    cal._as_utc(rec.claimed_first_observed_at)
                    .isoformat()
                    if rec.claimed_first_observed_at is not None
                    else None,
                "time_proof_status": rec.time_proof_status,
                "revision_of": rec.revision_of,
                "parser_version": rec.parser_version,
                "license_scope": rec.license_scope,
                "submitted_by": rec.submitted_by}

    @staticmethod
    def _record_from_payload(pl: dict) -> OriginalEvidenceRecord:
        # Replay enforces the identical P2.2 field contract as
        # online put() (shared validators above): wrong-typed
        # coverage/notice/license/published/claimed values --
        # including empty strings that the pre-P2.2 falsy _dt()
        # silently turned into None -- quarantine the load with
        # the field named, never reload with type drift.
        # Pre-P2 payloads have no claimed/time-proof fields:
        # their first_observed_at was caller-declared, so the
        # record is LEGACY_UNPROVEN (quarantined from PIT
        # availability), never silently upgraded to trusted.
        legacy = "time_proof_status" not in pl
        try:
            coverage_start = parse_coverage_date(
                "coverage_start", pl["coverage_start"])
            coverage_end = parse_coverage_date(
                "coverage_end", pl["coverage_end"])
            notice_no = validate_notice_no(pl["notice_no"])
            license_scope = validate_license_scope(
                pl["license_scope"])
            published_at = parse_optional_aware_datetime(
                "published_at", pl["published_at"])
            claimed = parse_optional_aware_datetime(
                "claimed_first_observed_at",
                pl.get("claimed_first_observed_at"))
            first_observed_at = parse_required_aware_datetime(
                "first_observed_at", pl["first_observed_at"])
            validate_evidence_record_fields(
                coverage_start=coverage_start,
                coverage_end=coverage_end, notice_no=notice_no,
                license_scope=license_scope,
                published_at=published_at,
                claimed_first_observed_at=claimed)
            return OriginalEvidenceRecord(
                sha256=pl["sha256"],
                evidence_type=pl["evidence_type"],
                market=pl["market"],
                institution=pl["institution"],
                source_url=pl["source_url"], notice_no=notice_no,
                coverage_start=coverage_start,
                coverage_end=coverage_end,
                published_at=published_at,
                first_observed_at=first_observed_at,
                revision_of=pl["revision_of"],
                parser_version=pl["parser_version"],
                license_scope=license_scope,
                submitted_by=pl.get("submitted_by"),
                claimed_first_observed_at=claimed,
                time_proof_status=("LEGACY_UNPROVEN" if legacy
                                   else pl["time_proof_status"]))
        except KeyError as exc:
            raise ValueError(
                "evidence_index_quarantine_missing_field:"
                + str(exc.args[0])) from None
        except ValueError as exc:
            raise ValueError(
                "evidence_index_quarantine_" + str(exc)) from None

    def _replay_index(self) -> None:
        import os
        if not self._index_path.exists():
            self._index_fingerprint = (0, hashlib.sha256(b"").hexdigest())
            return
        raw = self._index_path.read_bytes()
        if not raw:
            self._index_fingerprint = (0, hashlib.sha256(b"").hexdigest())
            return
        terminated = raw.endswith(b"\n")
        lines = raw.split(b"\n")
        if lines and lines[-1] == b"":
            lines.pop()
        offset = 0
        for i, blob in enumerate(lines):
            is_last = i == len(lines) - 1
            try:
                pl = self._json.loads(blob.decode("utf-8"))
                if not isinstance(pl, dict):
                    raise ValueError("index_event_not_object")
                claimed = pl.pop("record_hash")
                actual = hashlib.sha256(
                    self._canonical(pl).encode("utf-8")).hexdigest()
                if claimed != actual:
                    raise ValueError("record_hash_mismatch")
                if pl.get("prev") != self._last_event_hash:
                    raise ValueError("index_hash_chain_broken")
            except Exception:
                if is_last and not terminated:
                    # Incomplete final line: interrupted append,
                    # the event never completed. Truncate the
                    # torn tail (flush+fsync) so later appends
                    # stay well-formed. Non-final corruption and
                    # newline-terminated corruption fall through
                    # to refusal below -- never silently ignored.
                    with open(self._index_path, "r+b") as fh:
                        fh.truncate(offset)
                        fh.flush()
                        os.fsync(fh.fileno())
                    self._fsync_dir()
                    self.recovery_report[
                        "torn_tail_lines_ignored"] += 1
                    break
                raise ValueError(
                    "evidence_index_corrupt_or_tampered_line_%d" % i)
            # Semantic errors (conflicting PUT, review without
            # PUT) refuse even on an unterminated final line:
            # a hash-valid event is complete, not torn.
            self._apply_event(pl)
            self._last_event_hash = claimed
            self.recovery_report["events_replayed"] += 1
            offset += len(blob) + 1
            if is_last and not terminated:
                # Complete valid JSON, only the newline was lost
                # to the interruption: KEEP the event and
                # persist the correct record boundary.
                with open(self._index_path, "ab") as fh:
                    fh.write(b"\n")
                    fh.flush()
                    os.fsync(fh.fileno())
                self._fsync_dir()
                self.recovery_report[
                    "boundary_repaired_missing_newline"] += 1
        raw = (self._index_path.read_bytes()
               if self._index_path.exists() else b"")
        self._index_fingerprint = (
            len(raw), hashlib.sha256(raw).hexdigest())

    def _semantic_problems(self, rec) -> list[str]:
        """Online-write semantic rules, reused on replay
        (R2a-R1-P2 P1-04): a hash-consistent hand-written index
        must not smuggle in what put()/review() would refuse."""
        problems = list(self._metadata_problems(rec))
        if not isinstance(rec.sha256, str) \
                or not _SHA256.match(rec.sha256):
            problems.append("sha256_invalid")
        if not isinstance(rec.first_observed_at, datetime) \
                or rec.first_observed_at.tzinfo is None \
                or rec.first_observed_at.utcoffset() is None:
            problems.append("first_observed_at_naive_or_missing")
            return problems
        trusted = cal._as_utc(rec.first_observed_at)
        # P2.2: wrong-typed published/claimed values are field
        # problems, never AttributeError/TypeError escapes and
        # never silently treated as unknown.
        published_ok = True
        try:
            validate_optional_aware_datetime(
                "published_at", rec.published_at)
        except ValueError as exc:
            problems.append(str(exc))
            published_ok = False
        if published_ok and rec.published_at is not None \
                and cal._as_utc(rec.published_at) > trusted:
            problems.append("published_after_first_observed")
        if rec.evidence_type == "DYNAMIC_PAGE_SNAPSHOT" \
                and rec.published_at is not None:
            problems.append(
                "dynamic_snapshot_published_at_must_be_unknown")
        claimed_ok = True
        try:
            validate_optional_aware_datetime(
                "claimed_first_observed_at",
                rec.claimed_first_observed_at)
        except ValueError as exc:
            problems.append(str(exc))
            claimed_ok = False
        if claimed_ok \
                and rec.claimed_first_observed_at is not None:
            claimed = rec.claimed_first_observed_at
            if cal._as_utc(claimed) > trusted:
                problems.append(
                    "claimed_first_observed_in_future")
            if published_ok and rec.published_at is not None \
                    and cal._as_utc(claimed) < cal._as_utc(
                        rec.published_at):
                problems.append(
                    "claimed_first_observed_before_published")
        if rec.time_proof_status not in (
                "SERVER_OBSERVED", "LEGACY_UNPROVEN"):
            problems.append("time_proof_status_invalid")
        if rec.submitted_by is not None:
            try:
                if normalize_principal_id(rec.submitted_by) \
                        != rec.submitted_by:
                    problems.append("submitted_by_not_normalized")
            except ValueError:
                problems.append("submitted_by_invalid")
        if rec.revision_of is not None:
            if not isinstance(rec.revision_of, str) \
                    or not _SHA256.match(rec.revision_of):
                problems.append("revision_of_invalid")
            else:
                pred = self._records.get(rec.revision_of)
                if pred is None:
                    problems.append("revision_predecessor_missing")
                elif pred.market != rec.market \
                        or pred.institution != rec.institution:
                    problems.append(
                        "revision_predecessor_market_mismatch")
        return problems

    def _apply_event(self, pl: dict) -> None:
        """Replay with the same semantic validation as the
        online path (P1-04). Non-conforming historical events
        refuse the load (explicit quarantine): they are never
        silently upgraded, repaired into validity, or counted
        as reviewed/available. Legacy pre-P2 records load as
        LEGACY_UNPROVEN with no available_at (see
        _record_from_payload) pending an approved migration."""
        try:
            if pl.get("event") == "PUT":
                rec = self._record_from_payload(pl)
                if "time_proof_status" in pl \
                        and "claimed_first_observed_at" not in pl:
                    raise ValueError(
                        "evidence_index_quarantine_"
                        "claimed_time_field_missing")
                problems = self._semantic_problems(rec)
                if problems:
                    raise ValueError(
                        "evidence_index_quarantine_" + problems[0])
                prior = self._records.get(rec.sha256)
                if prior is not None:
                    from dataclasses import replace
                    prior_put = replace(
                        prior, review_status="PENDING",
                        reviewed_by=None, reviewed_at=None)
                    if prior_put != rec:
                        raise ValueError(
                            "evidence_index_conflicting_put")
                    return  # duplicate PUT: idempotent, keep review
                self._records[rec.sha256] = rec
            elif pl.get("event") == "REVIEW":
                rec = self._records.get(pl["sha256"])
                if rec is None:
                    raise ValueError(
                        "evidence_index_review_without_put")
                decision = pl["decision"]
                if decision not in ("VERIFIED", "REJECTED"):
                    raise ValueError(
                        "evidence_index_quarantine_"
                        "review_decision_invalid")
                reviewed_by = pl["reviewed_by"]
                if normalize_principal_id(reviewed_by) \
                        != reviewed_by:
                    raise ValueError(
                        "evidence_index_quarantine_"
                        "reviewed_by_not_normalized")
                if not rec.submitted_by:
                    raise ValueError(
                        "evidence_index_quarantine_"
                        "review_submitter_unknown")
                if reviewed_by == rec.submitted_by:
                    raise ValueError(
                        "evidence_index_quarantine_self_review")
                # P2.1: a REVIEW event is only replayable with
                # a trusted authentication method recorded.
                # Missing / None / non-string / untrusted values
                # quarantine the load (fail-closed): a legacy or
                # hand-written review without auth proof must
                # never silently acquire reviewed status or PIT
                # availability on restart. Recovery of such a
                # historical index requires a separately
                # approved migration with independent proof.
                auth_method = pl.get("auth_method")
                if not isinstance(auth_method, str) \
                        or auth_method \
                        not in TRUSTED_AUTH_METHODS:
                    raise ValueError(
                        "evidence_index_quarantine_"
                        "review_auth_method_missing_or_untrusted")
                try:
                    reviewed_at = parse_required_aware_datetime(
                        "reviewed_at", pl["reviewed_at"])
                except KeyError:
                    raise ValueError(
                        "evidence_index_quarantine_"
                        "missing_field:reviewed_at") from None
                except ValueError as exc:
                    raise ValueError(
                        "evidence_index_quarantine_"
                        + str(exc)) from None
                if cal._as_utc(reviewed_at) < cal._as_utc(
                        rec.first_observed_at):
                    raise ValueError(
                        "evidence_index_quarantine_"
                        "reviewed_before_first_observed")
                if rec.published_at is not None \
                        and cal._as_utc(reviewed_at) < cal._as_utc(
                            rec.published_at):
                    raise ValueError(
                        "evidence_index_quarantine_"
                        "reviewed_before_published")
                problems = self._metadata_problems(rec)
                if problems:
                    raise ValueError(
                        "evidence_index_quarantine_" + problems[0])
                self._records[rec.sha256] = self._with_review(
                    rec, decision, reviewed_by, reviewed_at)
            else:
                raise ValueError("evidence_index_unknown_event")
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(
                "evidence_index_quarantine_malformed_event"
            ) from exc

    @staticmethod
    def _with_review(rec, decision, reviewed_by, reviewed_at):
        from dataclasses import replace
        if rec.review_status != "PENDING":
            if (rec.review_status, rec.reviewed_by,
                    cal._as_utc(rec.reviewed_at)) == (
                    decision, reviewed_by, cal._as_utc(reviewed_at)):
                return rec  # idempotent replay
            raise ValueError("evidence_review_conflict")
        return replace(rec, review_status=decision,
                       reviewed_by=reviewed_by,
                       reviewed_at=reviewed_at)

    def _scan_orphans(self) -> None:
        orphans = []
        for sub in sorted(self.root.iterdir()):
            if not sub.is_dir() or len(sub.name) != 2:
                continue
            for f in sorted(sub.iterdir()):
                if f.name not in self._records:
                    orphans.append(f.name)
        self.recovery_report["orphan_originals"] = orphans

    def _path(self, sha: str):
        return self.root / sha[:2] / sha

    def get(self, sha: str):
        return self._records.get(sha)

    @staticmethod
    def _identity(evidence_type, market, institution, source_url,
                  notice_no, coverage_start, coverage_end,
                  published_at, revision_of, license_scope,
                  parser_version, submitted_by=None,
                  claimed_first_observed_at=None):
        return (evidence_type, market, institution, source_url,
                notice_no, coverage_start, coverage_end,
                cal._as_utc(published_at)
                if published_at is not None else None,
                revision_of, license_scope, parser_version,
                submitted_by,
                cal._as_utc(claimed_first_observed_at)
                if claimed_first_observed_at is not None else None)

    def _metadata_problems(self, rec) -> list[str]:
        """Class-aware metadata validation (P1-01).

        ORIGINAL_DOCUMENT / DYNAMIC_PAGE_SNAPSHOT must bind
        market + institution + exact official domain.
        STRUCTURED_TRANSCRIPTION / THIRD_PARTY_REFERENCE may be
        stored from a non-official https host, but that only
        makes their metadata well-formed for their class: they
        are never OFFICIAL_SOURCE_BOUND and an internal review
        never grants them official qualification."""
        problems = []
        if rec.evidence_type not in EVIDENCE_TYPES:
            problems.append("evidence_type_unregistered")
        if not isinstance(rec.market, str) \
                or rec.market not in ALL_VENUES:
            problems.append("unknown_market")
            return problems
        if rec.institution != ALL_VENUES[rec.market]["name"]:
            problems.append("institution_market_mismatch")
        if not isinstance(rec.source_url, str):
            problems.append("source_url_invalid_type")
        else:
            parsed = urlparse(rec.source_url)
            host = (parsed.hostname or "").lower()
            if parsed.scheme != "https" or parsed.username \
                    or parsed.password or not host:
                problems.append("source_url_not_https")
            elif rec.evidence_type in OFFICIAL_EVIDENCE_TYPES \
                    and host not in OFFICIAL_DOMAINS_C02[
                        rec.market]:
                problems.append("url_not_exact_official_domain")
        # P2.2 field contract, reported as problems (never a
        # comparison TypeError) so replay/review/verify all
        # fail closed on wrong-typed coverage/notice/license.
        for check in (
                lambda: validate_coverage_range(
                    rec.coverage_start, rec.coverage_end),
                lambda: validate_notice_no(rec.notice_no),
                lambda: validate_license_scope(
                    rec.license_scope)):
            try:
                check()
            except ValueError as exc:
                problems.append(str(exc))
        if rec.parser_version != PARSER_VERSION:
            problems.append("parser_version_unregistered")
        return problems

    def _official_source_bound(self, rec) -> bool:
        return rec.evidence_type in OFFICIAL_EVIDENCE_TYPES \
            and not self._metadata_problems(rec)

    def put(self, data: bytes, *, evidence_type: str, market: str,
            institution: str, source_url: str, notice_no,
            coverage_start: date, coverage_end: date,
            published_at, claimed_first_observed_at=None,
            revision_of=None, license_scope: str = "",
            parser_version: str = PARSER_VERSION,
            submitter_context: AuthenticatedPrincipal | None = None,
            **legacy):
        """Store evidence bytes; stamp trusted server time.

        R2a-R1-P2 P1-02: first_observed_at on the record is the
        trusted server time (_server_now_utc) at ingestion. A
        caller-declared observation time (claimed_..., or the
        legacy first_observed_at keyword) is stored separately
        as an untrusted claim and never backdates availability;
        historical imports therefore need independent source /
        review / time proof before any historical qualification,
        which this store does not grant."""
        import os
        if set(legacy) - {"first_observed_at"}:
            raise ValueError("put_unknown_argument")
        if "first_observed_at" in legacy:
            if claimed_first_observed_at is not None and \
                    legacy["first_observed_at"] != \
                    claimed_first_observed_at:
                raise ValueError("claimed_first_observed_conflict")
            claimed_first_observed_at = legacy["first_observed_at"]
        if evidence_type not in EVIDENCE_TYPES:
            raise ValueError("evidence_type_unregistered")
        if not isinstance(market, str) \
                or market not in ALL_VENUES:
            raise ValueError("unknown_market")
        if not isinstance(data, (bytes, bytearray)) or not data:
            raise ValueError("original_bytes_missing")
        data = bytes(data)
        if institution != ALL_VENUES[market]["name"]:
            raise ValueError("institution_market_mismatch")
        # P2.2: the full field type contract is enforced here,
        # before the trusted-time comparisons below and before
        # any original file, temp file or index event exists,
        # so an illegal call can neither poison the index nor
        # leave an orphan original behind. The same validators
        # run on replay (see _record_from_payload).
        validate_evidence_record_fields(
            coverage_start=coverage_start,
            coverage_end=coverage_end, notice_no=notice_no,
            license_scope=license_scope,
            published_at=published_at,
            claimed_first_observed_at=claimed_first_observed_at)
        if parser_version != PARSER_VERSION:
            raise ValueError("parser_version_unregistered")
        if evidence_type == "DYNAMIC_PAGE_SNAPSHOT" \
                and published_at is not None:
            raise ValueError(
                "dynamic_snapshot_published_at_must_be_unknown")
        submitted_by = None
        if submitter_context is not None:
            if not isinstance(submitter_context,
                              AuthenticatedPrincipal):
                raise ValueError("submitter_not_authenticated")
            submitter_context.require_authenticated()
            submitted_by = submitter_context.principal_id
        trusted_now = _server_now_utc()
        if trusted_now.tzinfo is None:
            raise ValueError("server_clock_naive")
        if claimed_first_observed_at is not None and \
                cal._as_utc(claimed_first_observed_at) > \
                cal._as_utc(trusted_now):
            raise ValueError("claimed_first_observed_in_future")
        if published_at is not None and \
                cal._as_utc(published_at) > cal._as_utc(trusted_now):
            raise ValueError("published_at_in_future")
        if published_at is not None and \
                claimed_first_observed_at is not None and \
                cal._as_utc(claimed_first_observed_at) < \
                cal._as_utc(published_at):
            raise ValueError(
                "claimed_first_observed_before_published")
        probe = OriginalEvidenceRecord(
            sha256="0" * 64, evidence_type=evidence_type,
            market=market, institution=institution,
            source_url=source_url, notice_no=notice_no,
            coverage_start=coverage_start, coverage_end=coverage_end,
            published_at=published_at,
            first_observed_at=trusted_now,
            revision_of=revision_of, license_scope=license_scope,
            parser_version=parser_version, submitted_by=submitted_by,
            claimed_first_observed_at=claimed_first_observed_at)
        problems = self._metadata_problems(probe)
        if problems:
            raise ValueError(problems[0])
        if revision_of is not None and (
                not isinstance(revision_of, str)
                or not _SHA256.match(revision_of)):
            raise ValueError("revision_of_invalid")
        sha = hashlib.sha256(data).hexdigest()  # server-computed
        with self._lock, self._writer_lock():
            self._refresh_locked()
            if revision_of is not None:
                pred = self._records.get(revision_of)
                if pred is None:
                    raise ValueError("revision_predecessor_missing")
                if pred.market != market \
                        or pred.institution != institution:
                    raise ValueError(
                        "revision_predecessor_market_mismatch")
            existing = self._records.get(sha)
            if existing is not None:
                if self._identity(
                        existing.evidence_type, existing.market,
                        existing.institution, existing.source_url,
                        existing.notice_no, existing.coverage_start,
                        existing.coverage_end, existing.published_at,
                        existing.revision_of, existing.license_scope,
                        existing.parser_version,
                        existing.submitted_by,
                        existing.claimed_first_observed_at) != \
                        self._identity(
                        evidence_type, market, institution, source_url,
                        notice_no, coverage_start, coverage_end,
                        published_at, revision_of, license_scope,
                        parser_version, submitted_by,
                        claimed_first_observed_at):
                    raise ValueError("same_bytes_identity_conflict")
                return existing, False       # dedupe, immutable
            path = self._path(sha)
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                    raise ValueError("stored_original_tampered")
            else:
                # P1-05: write+flush+fsync on a WRITABLE handle
                # (Windows FlushFileBuffers rejects read-only
                # handles), then atomic replace; clean the tmp
                # file up on any failure.
                tmp = path.with_name(path.name + ".tmp")
                try:
                    with open(tmp, "wb") as fh:
                        fh.write(data)
                        fh.flush()
                        os.fsync(fh.fileno())
                    tmp.replace(path)
                except BaseException:
                    try:
                        tmp.unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise
                try:
                    path.chmod(0o444)
                except OSError:
                    pass  # read-only bit is defence-in-depth only
                self._fsync_dir()
            rec = OriginalEvidenceRecord(
                sha256=sha, evidence_type=evidence_type, market=market,
                institution=institution, source_url=source_url,
                notice_no=notice_no, coverage_start=coverage_start,
                coverage_end=coverage_end, published_at=published_at,
                first_observed_at=trusted_now,
                revision_of=revision_of, license_scope=license_scope,
                parser_version=parser_version,
                submitted_by=submitted_by,
                claimed_first_observed_at=claimed_first_observed_at,
                time_proof_status="SERVER_OBSERVED")
            self._append_event(self._record_payload(rec))
            self._records[sha] = rec
            if sha in self.recovery_report["orphan_originals"]:
                self.recovery_report["orphan_originals"].remove(sha)
            return rec, True

    def review(self, sha: str, *, decision: str,
               reviewer_context: AuthenticatedPrincipal | None = None,
               **legacy):
        """Record a review decision; never grant admission.

        Identity comes ONLY from a trusted AuthenticatedPrincipal
        constructed by the authentication layer (bare strings,
        self-declared roles and caller timestamps are rejected),
        the normalised reviewer must differ from the normalised
        submitter, and the review time is trusted server time --
        there is deliberately no clock parameter (P1-02/P1-03).
        The outcome is REVIEW_RECORDED at most: without a formal
        authenticated consumer / D01 admission flow a review
        record never auto-grants AUTHORITY_ADMITTED,
        FORMAL_RESEARCH_ELIGIBLE or admissible=True, and a
        transcription/third-party record never gains official
        qualification by being reviewed."""
        if legacy:
            raise ValueError(
                "reviewer_identity_and_time_must_come_from_"
                "authenticated_context_and_server_clock")
        if decision not in ("VERIFIED", "REJECTED"):
            raise ValueError("review_decision_invalid")
        if not isinstance(reviewer_context, AuthenticatedPrincipal):
            raise ValueError(
                "reviewer_context_must_be_authenticated_principal")
        reviewer_context.require_reviewer()
        reviewed_by = reviewer_context.principal_id
        reviewed_at = _server_now_utc()
        if reviewed_at.tzinfo is None:
            raise ValueError("server_clock_naive")
        with self._lock, self._writer_lock():
            self._refresh_locked()
            rec = self._records.get(sha)
            if rec is None:
                raise ValueError("review_missing_record")
            if not rec.submitted_by:
                raise ValueError(
                    "review_submitter_unknown_separation_unprovable")
            if normalize_principal_id(reviewed_by) == \
                    normalize_principal_id(rec.submitted_by):
                raise ValueError(
                    "reviewer_must_differ_from_submitter")
            problems = self._metadata_problems(rec)
            if problems:
                raise ValueError(problems[0])
            if cal._as_utc(reviewed_at) < cal._as_utc(
                    rec.first_observed_at):
                raise ValueError("reviewed_before_first_observed")
            if rec.published_at is not None and \
                    cal._as_utc(reviewed_at) < cal._as_utc(
                        rec.published_at):
                raise ValueError("reviewed_before_published")
            path = self._path(sha)
            if not path.exists():
                raise ValueError("review_missing_original")
            if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
                raise ValueError("review_tampered_original")
            if rec.review_status != "PENDING":
                if rec.review_status == decision \
                        and rec.reviewed_by == reviewed_by:
                    return rec, False  # idempotent repeat
                raise ValueError("evidence_review_conflict")
            updated = self._with_review(rec, decision, reviewed_by,
                                        reviewed_at)
            self._append_event(
                {"event": "REVIEW", "sha256": sha,
                 "decision": decision, "reviewed_by": reviewed_by,
                 "reviewed_at": cal._as_utc(reviewed_at).isoformat(),
                 "auth_method": reviewer_context.auth_method})
            self._records[sha] = updated
            return updated, True

    def verify(self, sha: str) -> dict:
        """Separated qualification states (P1-01).

        BYTES_INTACT / METADATA_VALID / OFFICIAL_SOURCE_BOUND /
        REVIEW_RECORDED are observable here; AUTHORITY_ADMITTED
        (D01) and FORMAL_RESEARCH_ELIGIBLE (research gate) are
        always False from this layer, hence admissible is always
        False and integrity stays PARTIAL (no independent
        anchor/signature this round). METADATA_VALID only means
        well-formed for its source class: a third-party record
        can be metadata-valid and reviewed yet is never
        OFFICIAL_SOURCE_BOUND."""
        base = {"sha256": sha, "admissible": False,
                "integrity_level": "PARTIAL",
                "directory_durability": self.directory_durability,
                "qualification": {
                    "BYTES_INTACT": False,
                    "METADATA_VALID": False,
                    "OFFICIAL_SOURCE_BOUND": False,
                    "REVIEW_RECORDED": False,
                    "AUTHORITY_ADMITTED": False,
                    "FORMAL_RESEARCH_ELIGIBLE": False}}
        rec = self._records.get(sha)
        if rec is None:
            return {**base, "status": "MISSING_RECORD"}
        rec_fields = {
            "evidence_type": rec.evidence_type,
            "source_class": rec.source_class,
            "trust_level": rec.trust_level,
            "review_status": rec.review_status,
            "time_proof_status": rec.time_proof_status,
            "available_at": rec.available_at.isoformat()
            if rec.available_at else None}
        path = self._path(sha)
        if not path.exists():
            return {**base, **rec_fields,
                    "status": "MISSING_ORIGINAL"}
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
            return {**base, **rec_fields, "status": "TAMPERED"}
        problems = self._metadata_problems(rec)
        qualification = {
            "BYTES_INTACT": True,
            "METADATA_VALID": not problems,
            "OFFICIAL_SOURCE_BOUND":
                self._official_source_bound(rec),
            "REVIEW_RECORDED": rec.review_status in (
                "VERIFIED", "REJECTED"),
            "AUTHORITY_ADMITTED": False,
            "FORMAL_RESEARCH_ELIGIBLE": False}
        return {**base, "status": "INTACT",
                "qualification": qualification,
                "metadata_problems": problems,
                "evidence_type": rec.evidence_type,
                "source_class": rec.source_class,
                "trust_level": rec.trust_level,
                "review_status": rec.review_status,
                "submitted_by": rec.submitted_by,
                "reviewed_by": rec.reviewed_by,
                "reviewed_at": cal._as_utc(rec.reviewed_at).isoformat()
                if rec.reviewed_at else None,
                "first_observed_at":
                    cal._as_utc(rec.first_observed_at).isoformat(),
                "claimed_first_observed_at":
                    cal._as_utc(rec.claimed_first_observed_at)
                    .isoformat()
                    if rec.claimed_first_observed_at else None,
                "time_proof_status": rec.time_proof_status,
                "available_at": rec.available_at.isoformat()
                if rec.available_at else None,
                "reason": "store_layer_never_grants_authority_"
                          "admission_d01_required"}

    def version_chain(self, sha: str) -> list[str]:
        chain, seen, cur = [], set(), sha
        while cur and cur in self._records and cur not in seen:
            seen.add(cur)
            chain.append(cur)
            cur = self._records[cur].revision_of
        return chain


def calendar_lineage_migration_audit() -> dict:
    """R2a necessity judgement: TRADING_CALENDAR is absent from
    B05 DATA_DOMAINS/EVIDENCE_DOMAINS and from the DB CHECK
    ck_q2_lineage_domain / ck_q2_xsrc_domain, so a service-layer
    enum alone cannot persist it. A migration (CHECK extension)
    is required and awaits owner approval; until then lineage
    registration stays BLOCKED with zero writes."""
    from app.quant2.services import cross_source_service as xs
    return {
        "data_domains": list(xs.DATA_DOMAINS),
        "evidence_domains": list(xs.EVIDENCE_DOMAINS),
        "trading_calendar_in_data_domains":
            "TRADING_CALENDAR" in xs.DATA_DOMAINS,
        "db_check_constraints": ["ck_q2_lineage_domain",
                                 "ck_q2_xsrc_domain"],
        "migration_required": True,
        "migration_scope": "extend domain CHECKs + service enums; "
                           "no new table strictly required",
        "status": "BLOCKED_PENDING_OWNER_MIGRATION_APPROVAL",
        "unknown_domain_pollution": False,
    }


def assess_calendar_independence(*, left_provider: str,
                                 right_provider: str,
                                 left_upstream: str | None,
                                 right_upstream: str | None,
                                 authorization_left: str = "UNKNOWN",
                                 authorization_right: str = "UNKNOWN",
                                 evidenced: bool = False) -> dict:
    """Independence is never manufactured by a caller flag, alias
    or authorization state; without the formal domain + verifiable
    lineage evidence it stays UNKNOWN (R2a)."""
    reasons = ["trading_calendar_domain_not_migrated"]
    if left_provider == right_provider:
        reasons.append("same_provider_alias")
    if left_upstream and left_upstream == right_upstream:
        reasons.append("same_upstream")
    if not left_upstream or not right_upstream:
        reasons.append("upstream_unproven")
    return {"independence_status": "UNKNOWN",
            "independent": False, "reasons": reasons,
            "caller_evidenced_ignored": True,
            "authorization": {"left": authorization_left,
                              "right": authorization_right},
            "authorization_is_not_independence": True}


def fund_identity_status(db: Session, *, fund_code: str,
                         on: date, as_of_cutoff: datetime) -> dict:
    """Historical fund identity at a knowledge cutoff (R2a-R1 P0-01).

    Reuses the D02-A profile PIT selection (fund_foundation_service
    .profile_as_of): only quality-valid A/B profile versions with
    available_at STRICTLY before as_of_cutoff are visible; NULL /
    unknown / D-level versions have no historical qualification,
    and a later backfill can never cross into an earlier cutoff.
    The selected version must also cover `on` in its business
    validity interval [valid_from, valid_to). Mere current
    existence of a Quant2Fund row proves nothing historically.
    Same-instant conflicting versions stay unresolved (never
    silently picked). Every non-EVIDENCED outcome is fail-closed
    with an explicit reason."""
    from app.models import Quant2Fund, Quant2FundProfileVersion
    from app.quant2.services import fund_foundation_service as ffs
    if not is_valid_fund_code(fund_code):
        return {"status": "INVALID_CODE", "fund_code": fund_code,
                "evidenced": False}
    cutoff = cal._aware(as_of_cutoff)  # naive cutoff: ValueError
    base = {"fund_code": fund_code, "on": on.isoformat(),
            "as_of_cutoff": cutoff.isoformat(), "evidenced": False}
    selected = ffs.profile_as_of(db, fund_code, on, cutoff)
    if selected is not None and selected.valid_from <= on and (
            selected.valid_to is None or on < selected.valid_to):
        return {**base, "status": "EVIDENCED", "evidenced": True,
                "profile_version_id": selected.id,
                "valid_from": selected.valid_from.isoformat(),
                "valid_to": selected.valid_to.isoformat()
                if selected.valid_to else None,
                "available_at": cal._as_utc(
                    selected.available_at).isoformat(),
                "basis_level": selected.basis_level,
                "quality_status": selected.quality_status,
                "profile_status": selected.status}
    # Diagnose without granting: classify why nothing qualified.
    versions = db.scalars(select(Quant2FundProfileVersion).where(
        Quant2FundProfileVersion.fund_code == fund_code)).all()
    fund_exists = db.get(Quant2Fund, fund_code) is not None
    base["fund_row_exists_current"] = fund_exists
    base["profile_versions_total"] = len(versions)
    if not versions:
        return {**base,
                "status": "EXISTS_NO_PROFILE_VERSION_ON_DATE"
                if fund_exists else "UNKNOWN_NOT_EVIDENCED",
                "reason": "no_profile_versions"}
    visible = [v for v in versions
               if v.quality_status in ffs.VALID_QUALITY
               and v.basis_level in ("A", "B")
               and v.available_at is not None
               and cal._as_utc(v.available_at) < cutoff]
    base["profile_versions_visible_at_cutoff"] = len(visible)
    if not visible:
        if any(v.available_at is not None
               and cal._as_utc(v.available_at) == cutoff
               for v in versions):
            reason = "available_at_equal_cutoff_excluded"
        elif any(v.available_at is not None
                 and cal._as_utc(v.available_at) > cutoff
                 and v.valid_from <= on for v in versions):
            # Historical day covered only by later backfill:
            # future collection must not cross the cutoff.
            reason = "only_future_backfill_not_visible_at_cutoff"
        elif all(v.available_at is None or v.basis_level == "D"
                 for v in versions):
            reason = "available_at_unknown_or_d_level"
        else:
            reason = "no_quality_valid_version_visible_at_cutoff"
        return {**base, "status": "UNKNOWN_NOT_EVIDENCED",
                "reason": reason}
    covering = [v for v in visible if v.valid_from <= on]
    if not covering:
        return {**base,
                "status": "EXISTS_NO_PROFILE_VERSION_ON_DATE",
                "reason": "no_visible_version_valid_from_on_or_before_date"}
    # Conflict check mirrors profile_as_of tie rule.
    covering.sort(key=lambda r: (r.valid_from,
                                 cal._as_utc(r.available_at), r.id),
                  reverse=True)
    top = covering[0]
    tied = [r for r in covering if r.valid_from == top.valid_from
            and cal._as_utc(r.available_at)
            == cal._as_utc(top.available_at)
            and r.raw_payload_hash != top.raw_payload_hash]
    if tied:
        return {**base, "status": "CONFLICT_UNRESOLVED",
                "reason": "same_instant_conflicting_profile_versions"}
    # Visible version exists but its business interval ended on or
    # before `on` (expired / known-ended gap): not evidenced.
    return {**base, "status": "EXISTS_NO_PROFILE_VERSION_ON_DATE",
            "reason": "visible_version_expired_before_date",
            "valid_from": top.valid_from.isoformat(),
            "valid_to": top.valid_to.isoformat()
            if top.valid_to else None}
