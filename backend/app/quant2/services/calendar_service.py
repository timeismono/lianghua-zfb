"""D01 trading-calendar service (S02.4-A, A02 frozen design R1.2).

Append-only calendar versions for SSE / SZSE / BSE / HKEX with point-in-time
(PIT) selection. Rules implemented (A02-PIT-DATA-SPEC sections 2, 2.4, 3.1, 5):

- Original rows are never overwritten; a revision is a new row with its own
  available_at. Revision availability is never backfilled to the original.
- PIT query: per trade_date, only versions with available_at STRICTLY before
  the as_of cutoff are visible (equality is leakage). Within a source the
  latest available valid version wins; INVALID/QUARANTINED revisions do not
  replace an earlier valid version.
- Cross-source: pre-declared versioned priority (SOURCE_PRIORITY below,
  official exchange announcements above third-party republication). The
  latest fetched_at NEVER decides. Same-priority disagreement, or same
  available_at with different payloads that cannot be ordered, yields a
  conflict (missing) instead of a silent pick.
- Identical payloads across versions de-duplicate deterministically in
  query results (freeze supplement H); all version rows stay for audit.
- Missing dates are missing: never default-filled open or closed, and the
  Mon-Fri weekday rule is never substituted for a real calendar here.
- D-level rows (available_at NULL) are never PIT-visible and can never
  become usable through derivation.

available_at derivation for calendar rows (basis):
- published_at provable and fetched_at >= published_at:
  available_at = max(published_at, fetched_at) = fetched_at for our own
  ingest (we cannot claim availability before we observed it), basis
  FIRST_OBSERVED when the covered dates are current/future schedule,
  BACKFILL_FIRST_OBSERVED for historical dates observed after the fact.
  published_at is stored separately as evidence; it does NOT move
  available_at earlier than first observation.
- No provable published_at: same first-observation rule, calendar_basis
  records the unverified source (e.g. sina_calendar_unverified) and
  quality_status stays WARNING until checked against exchange notices.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from urllib.parse import urlparse

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (Quant2CalendarAnnouncement,
                        Quant2CalendarAnnouncementReview,
                        Quant2CalendarSnapshot, Quant2TradingCalendar)
from app.trading_rules import TradingCalendar

MARKETS = {
    "SSE": {"name": "上海证券交易所", "tz": "Asia/Shanghai"},
    "SZSE": {"name": "深圳证券交易所", "tz": "Asia/Shanghai"},
    "BSE": {"name": "北京证券交易所", "tz": "Asia/Shanghai"},
    "HKEX": {"name": "香港交易所", "tz": "Asia/Hong_Kong"},
}

# Pre-declared, versioned source priority per market (A02 matrix 2.8).
# Lower number wins. Unregistered sources share the lowest tier: a
# disagreement between two unregistered/equal-priority sources is a
# conflict, never resolved by fetch time.
SOURCE_PRIORITY_VERSION = "calendar-source-priority-v1"
SOURCE_PRIORITY: dict[str, dict[str, int]] = {
    market: {
        f"{market.lower()}_official_notice": 10,
        "csrc_official_notice": 20,
        "akshare_sina_calendar": 50,
    }
    for market in MARKETS
}
UNREGISTERED_PRIORITY = 90
# D01.1 source verification: only these (market, source) pairs have a
# verified official URL/notice on record (D01 report). An official-named
# source NOT in this registry (e.g. bse_official_notice: bse.cn direct
# announcement URL unverified, site returned 403 on 2026-12-17 recheck,
# only third-party republication found) must NOT receive OFFICIAL top
# priority and is excluded from authoritative queries (MISSING there);
# agreement with SSE/SZSE never upgrades it.
VERIFIED_OFFICIAL_SOURCES = {
    ("SSE", "sse_official_notice"),
    ("SZSE", "szse_official_notice"),
    ("HKEX", "hkex_official_notice"),
}
UNVERIFIED_OFFICIAL_PRIORITY = 80  # below third-party sina (50)

# R4-02 authority levels: completeness (quality_status/coverage) is NOT
# authority. Only OFFICIAL_VERIFIED (reviewed official announcement
# evidence, R4-03) may enter formal/formal-backtest use. A source name,
# market or provider label never proves official status by itself.
AUTHORITY_OFFICIAL_VERIFIED = "OFFICIAL_VERIFIED"
AUTHORITY_THIRD_PARTY_VERIFIED = "THIRD_PARTY_VERIFIED"
AUTHORITY_THIRD_PARTY_UNVERIFIED = "THIRD_PARTY_UNVERIFIED"
AUTHORITY_UNKNOWN = "UNKNOWN"
AUTHORITY_RANK = {AUTHORITY_OFFICIAL_VERIFIED: 0,
                  AUTHORITY_THIRD_PARTY_VERIFIED: 1,
                  AUTHORITY_THIRD_PARTY_UNVERIFIED: 2,
                  AUTHORITY_UNKNOWN: 3}
AUTHORITY_PRIORITY = {AUTHORITY_OFFICIAL_VERIFIED: 10,
                      AUTHORITY_THIRD_PARTY_VERIFIED: 40,
                      AUTHORITY_THIRD_PARTY_UNVERIFIED: 50,
                      AUTHORITY_UNKNOWN: 80}

# R4-03 official domains: exact host match only (no substring, no
# lookalike, no userinfo). No active fetching in this stage, so no
# SSRF surface; URLs are evidence references validated structurally.
OFFICIAL_DOMAINS = {
    "SSE": {"sse.com.cn", "www.sse.com.cn"},
    "SZSE": {"szse.cn", "www.szse.cn"},
    "BSE": {"bse.cn", "www.bse.cn"},
    "HKEX": {"hkex.com.hk", "www.hkex.com.hk", "hkexnews.hk",
             "www.hkexnews.hk"},
}


def validate_official_url(market: str, source_url: str | None) -> str:
    """Exact official-domain HTTPS validation (R4-03). Fail-closed."""
    if market not in OFFICIAL_DOMAINS:
        raise ValueError(f"unknown market {market!r}")
    if not source_url:
        raise ValueError("official announcement requires source_url")
    parsed = urlparse(source_url.strip())
    if parsed.scheme != "https":
        raise ValueError("official announcement source_url must be HTTPS")
    if parsed.username or parsed.password:
        raise ValueError("official announcement source_url must not "
                         "contain userinfo")
    host = (parsed.hostname or "").lower()
    if host not in OFFICIAL_DOMAINS[market]:
        raise ValueError(
            f"source_url host {host!r} is not an exact official domain "
            f"for {market} {sorted(OFFICIAL_DOMAINS[market])}")
    return source_url.strip()

# R4.1.1 authority admission: default-deny. A domain, source name or a
# manual review alone never grants formal research admission. Only a
# REGISTERED verified official source (market, source_id) whose linked
# announcement evidence passes every check below may be formal. BSE is
# deliberately absent: its official source has not completed real
# evidence verification, so BSE data may be stored/reviewed/research-
# marked but never formal, however complete or however similar its
# schedule is to SSE/SZSE. Registering a new source is a code change
# backed by verified evidence, never a runtime/data-driven upgrade.
SOURCE_REGISTRY = {
    ("SSE", "sse_official_notice"): "VERIFIED_OFFICIAL",
    ("SZSE", "szse_official_notice"): "VERIFIED_OFFICIAL",
    ("HKEX", "hkex_official_notice"): "VERIFIED_OFFICIAL",
    ("BSE", "bse_official_notice"): "UNVERIFIED_OFFICIAL",
    ("SSE", "akshare_sina_calendar"): "THIRD_PARTY",
    ("SZSE", "akshare_sina_calendar"): "THIRD_PARTY",
    ("BSE", "akshare_sina_calendar"): "THIRD_PARTY",
    ("HKEX", "akshare_sina_calendar"): "THIRD_PARTY",
}


def authority_admission(*, market: str, source_id: str | None,
                        authority_level: str, verification_status: str,
                        announcement=None, available_at=None,
                        basis_level: str | None = None,
                        evidence_hash: str | None = None,
                        ) -> tuple[bool, list[str]]:
    """Unified formal-admission gate (service/API/PIT/calendar build).

    Default deny: every check must pass. Returns (allowed, reasons);
    reasons name each failed check for audit display. Existing records
    failing admission are isolated by callers, never deleted/rewritten.
    """
    reasons: list[str] = []
    if market not in MARKETS:
        reasons.append("unknown_market")
    if SOURCE_REGISTRY.get((market, source_id)) != "VERIFIED_OFFICIAL":
        reasons.append("source_not_registered_verified_official")
    if authority_level != AUTHORITY_OFFICIAL_VERIFIED:
        reasons.append("authority_not_official_verified")
    if verification_status != "VERIFIED":
        reasons.append("verification_not_verified")
    if announcement is None:
        reasons.append("announcement_evidence_missing")
    else:
        if announcement.market != market or announcement.exchange != market:
            reasons.append("announcement_market_mismatch")
        if not (announcement.announcement_number
                or announcement.announcement_id):
            reasons.append("announcement_id_missing")
        try:
            validate_official_url(market, announcement.source_url)
        except ValueError:
            reasons.append("announcement_url_not_exact_official")
        ann_hash = (announcement.structured_payload_sha256
                    or announcement.document_hash)
        if not ann_hash:
            reasons.append("evidence_hash_missing")
        elif evidence_hash is not None and evidence_hash != ann_hash:
            reasons.append("evidence_hash_mismatch")
        if announcement.verification_status != "VERIFIED":
            reasons.append("announcement_not_verified")
        if announcement.verified_at is None:
            reasons.append("announcement_review_time_missing")
        elif available_at is not None and _as_utc(available_at) < \
                _as_utc(announcement.verified_at):
            # Formal availability cannot precede the review decision:
            # future review evidence must not formalise a past section.
            reasons.append("available_before_review_decision")
    if available_at is None:
        reasons.append("available_at_unknown")
    if basis_level == "D":
        reasons.append("basis_level_d_unknown_time")
    return (not reasons, reasons)


# D01.1 market mapping (docs/quant/s02-4/D01-MARKET-MAPPING.md). A02 frozen
# dictionary markets CN_A/HK/US map onto D01 exchange calendars; exchange
# rows are never merged. US has no source: BLOCKED, never fabricated.
EXCHANGE_TO_A02_MARKET = {"SSE": "CN_A", "SZSE": "CN_A", "BSE": "CN_A",
                          "HKEX": "HK"}
A02_MARKET_EXCHANGES = {"CN_A": ("SSE", "SZSE", "BSE"), "HK": ("HKEX",),
                        "US": ()}  # US BLOCKED
# Product -> exchanges whose evidenced calendar must ALL agree. CN_A OTC
# funds are never represented by SSE alone.
PRODUCT_EXCHANGES = {
    "otc_fund_cn_a": ("SSE", "SZSE", "BSE"),
    "etf_sse": ("SSE",), "etf_szse": ("SZSE",), "bse_stock": ("BSE",),
    "hk_stock": ("HKEX",), "hk_fund": ("HKEX",),
    "qdii_hk": ("SSE", "SZSE", "BSE", "HKEX"),
    "us_stock": (),  # BLOCKED
}


def is_verified_source(market: str, source: str, source_tier: str) -> bool:
    """Legacy registry check. R4-03: a registered source NAME alone no
    longer proves official status for formal use; formal authority
    requires a VERIFIED announcement record (see ingest_snapshot).
    Kept only so historical detail/quality labelling stays readable."""
    if source_tier != "OFFICIAL":
        return False
    return (market, source) in VERIFIED_OFFICIAL_SOURCES

BASIS_LEVEL = {
    "DISCLOSED_AT": "A",
    "DISCLOSED_DATE_ONLY": "A",
    "FIRST_OBSERVED": "A",
    "MARKET_CLOSE": "A",
    "BACKFILL_FIRST_OBSERVED": "B",
    "FIRST_OBSERVED_PUBLISHED_UNKNOWN": "B",
    "ASSUMED_T_PLUS_N": "C",
    "UNKNOWN_DISCLOSED_ON": "D",
    "UNKNOWN": "D",
}

VALID_QUALITY = ("PASS", "WARNING")  # INVALID/QUARANTINED/UNKNOWN never selected


def encode_source_record_id(components: list[str]) -> str:
    """Length-prefix encoding (A02 design D.3.1 / freeze supplement I).

    Logical components (market, trade_date) are NOT colon-joined; the stored
    form is '<utf8-bytes>:<component>' joined by '|', e.g.
    ('SSE', '2026-01-05') -> '3:SSE|10:2026-01-05'.
    """
    return "|".join(f"{len(c.encode('utf-8'))}:{c}" for c in components)


def decode_source_record_id(encoded: str) -> list[str]:
    parts, i = [], 0
    raw = encoded.encode("utf-8")
    while i < len(raw):
        colon = raw.index(b":", i)
        n = int(raw[i:colon])
        start = colon + 1
        parts.append(raw[start:start + n].decode("utf-8"))
        i = start + n
        if i < len(raw):
            assert raw[i:i + 1] == b"|", "malformed source_record_id"
            i += 1
    return parts


def payload_hash(payload: dict) -> str:
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# R4.1 evidence typing: a structured transcription hash is NOT an
# original-document byte hash. Manual review of a transcription proves
# consistency with the official notice as checked by the reviewer, not
# byte-level authenticity of an exchange PDF.
EVIDENCE_STRUCTURED = "STRUCTURED_TRANSCRIPTION"
EVIDENCE_ORIGINAL = "ORIGINAL_DOCUMENT"


def structured_payload_sha256(content: str) -> str:
    """SHA256 of the canonicalised structured transcription.

    JSON content is serialised canonically (sorted keys, compact
    separators, UTF-8); non-JSON transcription text is hashed as-is.
    This hash object is the structured content, never an original file.
    """
    try:
        parsed = json.loads(content)
    except (ValueError, TypeError):
        canonical = content
    else:
        canonical = json.dumps(parsed, sort_keys=True, ensure_ascii=False,
                               separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _aware(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        raise ValueError("timestamps must be timezone-aware (UTC storage)")
    return ts.astimezone(timezone.utc)


def _as_utc(ts: datetime) -> datetime:
    """DB rows: PostgreSQL returns aware, SQLite naive; storage is UTC."""
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)


@dataclass
class CalendarDayInput:
    trade_date: date
    is_open: bool | None          # None = unverified, stored quarantined
    session_type: str = "UNKNOWN"  # FULL / HALF_DAY / CLOSED / UNKNOWN
    day_type: str = "UNKNOWN"
    holiday_name: str | None = None
    detail: dict = field(default_factory=dict)


@dataclass
class IngestResult:
    snapshot_id: str | None
    inserted: int = 0
    skipped_identical: int = 0
    quarantined: int = 0
    duplicate_snapshot: bool = False


def submit_announcement(
    db: Session, *, market: str, announcement_id: str | None,
    source_url: str | None, document_content: str,
    published_at: datetime | None = None, submitted_by: str | None = None,
    client_document_hash: str | None = None,
    observed_at: datetime | None = None,
    evidence_type: str = EVIDENCE_STRUCTURED,
    original_document_bytes: bytes | None = None,
) -> Quant2CalendarAnnouncement:
    """R4-03/R4.1: register official-announcement evidence as PENDING.

    structured_payload_sha256 is computed server-side from the
    canonicalised structured transcription; it is NOT the SHA256 of an
    original exchange document. source_document_sha256 is computed only
    from real original-document bytes supplied to the server (never
    inferred from the URL, never accepted from the client) and stays
    NULL otherwise. A client-supplied hash that disagrees is rejected
    and is never used as proof. Re-submitting the same announcement
    number with different content is a conflict (never overwritten).
    No source_url is ever fetched (no SSRF surface).
    """
    if market not in MARKETS:
        raise ValueError(f"unknown market {market!r}")
    if not announcement_id or not str(announcement_id).strip():
        raise ValueError("announcement_id is required")
    source_url = validate_official_url(market, source_url)
    if not document_content:
        raise ValueError("announcement document_content is required")
    if evidence_type not in (EVIDENCE_STRUCTURED, EVIDENCE_ORIGINAL):
        raise ValueError(f"invalid evidence_type {evidence_type!r}")
    if evidence_type == EVIDENCE_ORIGINAL and not original_document_bytes:
        raise ValueError("ORIGINAL_DOCUMENT evidence requires the real "
                         "original-document bytes; a URL or client hash "
                         "cannot substitute")
    if evidence_type == EVIDENCE_STRUCTURED and original_document_bytes:
        raise ValueError("original-document bytes supplied but "
                         "evidence_type is STRUCTURED_TRANSCRIPTION")
    document_hash = structured_payload_sha256(document_content)
    source_document_hash = (hashlib.sha256(original_document_bytes)
                            .hexdigest() if original_document_bytes else None)
    if client_document_hash and client_document_hash.lower() != document_hash:
        raise ValueError("client document hash does not match "
                         "server-computed structured-payload SHA256")
    existing = db.scalar(select(Quant2CalendarAnnouncement).where(
        Quant2CalendarAnnouncement.market == market,
        Quant2CalendarAnnouncement.announcement_id == str(announcement_id)))
    if existing is not None:
        existing_structured = (existing.structured_payload_sha256
                               or existing.document_hash)
        if existing_structured != document_hash \
                or existing.source_document_sha256 != source_document_hash \
                or existing.evidence_type != evidence_type:
            raise ValueError("announcement already exists with different "
                             "document content; history is not overwritten")
        return existing
    ann = Quant2CalendarAnnouncement(
        market=market, exchange=market,
        announcement_id=str(announcement_id), source_url=source_url,
        published_at=_aware(published_at) if published_at else None,
        observed_at=_aware(observed_at) if observed_at
        else datetime.now(timezone.utc),
        document_content=document_content, document_hash=document_hash,
        verification_status="PENDING", submitted_by=submitted_by,
        evidence_type=evidence_type,
        structured_payload_sha256=document_hash,
        source_document_sha256=source_document_hash,
        announcement_number=str(announcement_id),
        detail={"hash_computed_by": "server",
                "structured_hash_object": "canonicalised structured "
                                          "transcription, not original "
                                          "document bytes"})
    db.add(ann)
    db.flush()
    return ann


def review_announcement(
    db: Session, *, announcement_pk: str, decision: str, reviewer: str,
    reviewer_authorized: bool, note: str | None = None,
    reviewed_at: datetime | None = None,
) -> Quant2CalendarAnnouncement:
    """R4-03/R4.1 review: only an explicitly authorized reviewer may move
    a PENDING announcement to VERIFIED/REJECTED. Concurrency-safe:
    SELECT ... FOR UPDATE on PostgreSQL plus a conditional
    PENDING-only UPDATE and a unique one-decision constraint on the
    append-only review table, all in the caller's transaction. Two
    concurrent decisions therefore yield exactly one terminal state;
    the loser fails and leaves no partial review record (on rollback).
    Terminal states never transition (VERIFIED<->REJECTED forbidden).

    C11 reviewer/submitter separation (fail-closed, service layer):
    the reviewer must differ from ann.submitted_by under
    calendar_governance_service.normalize_principal_id (strip +
    casefold, control/format characters rejected), so case or
    surrounding-whitespace variants cannot self-review. A missing,
    blank or otherwise invalid submitted_by blocks the review --
    separation cannot be proven -- as does an invalid reviewer id.
    Every block raises PermissionError before any state change or
    review row is written. The governance module imports this module
    at top level, so normalize_principal_id is imported lazily here
    to avoid a circular import while reusing the exact same rule."""
    if decision not in ("VERIFIED", "REJECTED"):
        raise ValueError("decision must be VERIFIED or REJECTED")
    if not reviewer_authorized:
        raise PermissionError(
            "BLOCKED: only a designated calendar reviewer may verify "
            "official announcements; ordinary login is not sufficient")
    from app.quant2.services.calendar_governance_service import (
        normalize_principal_id)
    try:
        reviewer_id = normalize_principal_id(reviewer)
    except ValueError:
        raise PermissionError(
            "BLOCKED: reviewer identity is invalid; reviewer/submitter "
            "separation cannot be proven") from None
    stmt = select(Quant2CalendarAnnouncement).where(
        Quant2CalendarAnnouncement.id == announcement_pk)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()
    ann = db.scalar(stmt)
    if ann is None:
        raise ValueError("announcement not found")
    try:
        submitter_id = normalize_principal_id(ann.submitted_by)
    except ValueError:
        raise PermissionError(
            "BLOCKED: announcement submitted_by is missing or invalid; "
            "reviewer/submitter separation cannot be proven") from None
    if reviewer_id == submitter_id:
        raise PermissionError(
            "BLOCKED: reviewer must differ from submitter; "
            "self-review of official announcements is forbidden")
    if ann.verification_status != "PENDING":
        raise ValueError("announcement already decided "
                         f"({ann.verification_status}); review history "
                         "is immutable")
    # Re-validate evidence at review time (fail-closed).
    validate_official_url(ann.market, ann.source_url)
    if structured_payload_sha256(ann.document_content) != \
            (ann.structured_payload_sha256 or ann.document_hash):
        raise ValueError("stored structured-payload hash mismatch; "
                         "cannot verify")
    when = _aware(reviewed_at) if reviewed_at else datetime.now(timezone.utc)
    method = ("MANUAL_ORIGINAL_DOCUMENT_REVIEW"
              if ann.evidence_type == EVIDENCE_ORIGINAL
              else "MANUAL_STRUCTURED_TRANSCRIPTION_REVIEW")
    # Conditional state transition: only a still-PENDING row may move.
    # On PostgreSQL this blocks on the row lock until a concurrent
    # reviewer commits/rolls back, then re-evaluates the predicate.
    result = db.execute(
        update(Quant2CalendarAnnouncement)
        .where(Quant2CalendarAnnouncement.id == ann.id,
               Quant2CalendarAnnouncement.verification_status == "PENDING")
        .values(verification_status=decision, verified_by=reviewer,
                verified_at=when, reviewed_by=reviewer, reviewed_at=when,
                verification_method=method)
        .execution_options(synchronize_session=False))
    if result.rowcount != 1:
        raise ValueError("announcement already decided concurrently; "
                         "exactly one terminal decision is allowed")
    db.add(Quant2CalendarAnnouncementReview(
        announcement_pk=ann.id, decision=decision, reviewer=reviewer,
        reviewed_at=when, note=note))
    db.flush()  # unique(announcement_pk): one terminal decision, ever
    db.expire(ann)
    return ann


def announcement_audit(db: Session, *, announcement_pk: str) -> dict:
    """Reviewer-only audit view (route enforces reviewer permission):
    announcement evidence typing + append-only review history, with
    PENDING/REJECTED explicitly labelled, never as valid data.

    formal_use_allowed is derived from the ACTUAL ingested
    snapshot(s) linked to this announcement, never assumed from
    the market's registered source id: a VERIFIED transcription
    ingested under an unregistered transcription source (BSE/SZSE/
    HKEX owner-ruling flow, snapshot UNKNOWN/PENDING/WARNING) is
    formal=false here exactly as in the snapshot/PIT rows, and a
    VERIFIED announcement with no ingested snapshot is not formal
    data at all. Only a linked snapshot that itself passes
    authority_admission (registered verified-official source,
    OFFICIAL_VERIFIED, VERIFIED, valid quality, evidence hash
    bound, available_at not before the review) reports true."""
    ann = db.get(Quant2CalendarAnnouncement, announcement_pk)
    if ann is None:
        raise ValueError("announcement not found")
    reviews = db.scalars(select(Quant2CalendarAnnouncementReview).where(
        Quant2CalendarAnnouncementReview.announcement_pk == ann.id)
        .order_by(Quant2CalendarAnnouncementReview.reviewed_at,
                  Quant2CalendarAnnouncementReview.id)).all()
    snapshots = db.scalars(select(Quant2CalendarSnapshot).where(
        Quant2CalendarSnapshot.announcement_id == ann.id)
        .order_by(Quant2CalendarSnapshot.created_at,
                  Quant2CalendarSnapshot.id)).all()
    snapshot_audits = []
    for snap in snapshots:
        admitted, reasons = authority_admission(
            market=snap.market, source_id=snap.source,
            authority_level=snap.authority_level,
            verification_status=snap.verification_status,
            announcement=ann, available_at=snap.available_at,
            basis_level=snap.basis_level,
            evidence_hash=(structured_payload_sha256(snap.raw_payload)
                           if snap.raw_payload else None))
        if snap.quality_status not in VALID_QUALITY:
            admitted = False
            reasons = [*reasons, "quality_not_valid"]
        if not snap.raw_payload:
            # No payload bytes -> evidence hash cannot be bound;
            # a legacy row must not audit formal on name alone.
            admitted = False
            if "evidence_hash_missing" not in reasons:
                reasons = [*reasons, "evidence_hash_missing"]
        snapshot_audits.append({
            "snapshot_id": snap.id, "source": snap.source,
            "authority_level": snap.authority_level,
            "verification_status": snap.verification_status,
            "quality_status": snap.quality_status,
            "available_at": snap.available_at.isoformat()
            if snap.available_at else None,
            "formal_use_allowed": admitted,
            "admission_reasons": reasons})
    formal = any(a["formal_use_allowed"] for a in snapshot_audits)
    formal_reasons = ([] if formal else
                      snapshot_audits[-1]["admission_reasons"]
                      if snapshot_audits else
                      ["no_ingested_snapshot_linked"])
    return {
        "announcement_pk": ann.id, "market": ann.market,
        "exchange": ann.exchange,
        "announcement_number": ann.announcement_number or ann.announcement_id,
        "source_url": ann.source_url,
        "published_at": ann.published_at.isoformat()
        if ann.published_at else None,
        "observed_at": _as_utc(ann.observed_at).isoformat(),
        "evidence_type": ann.evidence_type,
        "structured_payload_sha256": ann.structured_payload_sha256
        or ann.document_hash,
        "source_document_sha256": ann.source_document_sha256,
        "verification_status": ann.verification_status,
        "verification_method": ann.verification_method,
        "reviewed_by": ann.reviewed_by or ann.verified_by,
        "reviewed_at": (ann.reviewed_at or ann.verified_at).isoformat()
        if (ann.reviewed_at or ann.verified_at) else None,
        "formal_use_allowed": formal,
        "formal_admission_reasons": formal_reasons,
        "ingested_snapshots": snapshot_audits,
        "reviews": [{"decision": r.decision, "reviewer": r.reviewer,
                     "reviewed_at": _as_utc(r.reviewed_at).isoformat(),
                     "note": r.note} for r in reviews],
    }


def _validate_days(days: list[CalendarDayInput]) -> None:
    """R4-01: validation failure produces NO observation/snapshot."""
    if not days:
        raise ValueError("calendar ingest requires at least one day")
    seen = set()
    for d in days:
        if not isinstance(d.trade_date, date):
            raise ValueError("trade_date must be a date")
        if d.trade_date in seen:
            raise ValueError(f"duplicate trade_date {d.trade_date}")
        seen.add(d.trade_date)
        if d.is_open is not None and not isinstance(d.is_open, bool):
            raise ValueError("is_open must be bool or None")
        if d.session_type not in ("FULL", "HALF_DAY", "CLOSED", "UNKNOWN"):
            raise ValueError(f"invalid session_type {d.session_type!r}")
        if d.is_open is True and d.session_type == "CLOSED":
            raise ValueError("open day cannot have CLOSED session")
        if d.is_open is False and d.session_type in ("FULL", "HALF_DAY"):
            raise ValueError("closed day cannot have open session")


def _ingest_snapshot_once(
    db: Session, *, market: str, source: str, source_tier: str,
    calendar_basis: str, days: list[CalendarDayInput], fetched_at: datetime,
    raw_payload: str, version: str, published_at: datetime | None = None,
    source_url: str | None = None, quality_status: str = "WARNING",
    detail: dict | None = None, notice_no: str | None = None,
    source_verified: bool | None = None,
    request_started_at: datetime | None = None,
    response_received_at: datetime | None = None,
    validated_at: datetime | None = None,
    verified_announcement_pk: str | None = None,
    announcement_pk: str | None = None,
    cross_verified: bool = False,
) -> IngestResult:
    """Append one source snapshot. Never updates existing rows.

    R4-01 timing: available_at = max(fetched_at, response_received_at,
    validated_at) -- never earlier than successful receipt + validation,
    never backdated from trade/announcement dates. Validation failure
    raises before any snapshot/observation row exists.
    R4-02/03 authority: OFFICIAL_VERIFIED only via a VERIFIED
    announcement whose server-computed document hash equals this raw
    payload hash; an official name/URL alone yields UNKNOWN/PENDING
    candidate data. Third-party is never upgraded to official.
    R4-04/R4.1 dedup: snapshot-level idempotency ONLY against the
    current latest snapshot in the (market, source) predecessor chain,
    and per-record only against the current latest valid row version.
    A payload equal to an older version but different from the latest
    (A->B->A) creates a new snapshot + version rows; full-history hash
    de-duplication is forbidden. Snapshot and rows flush in the
    caller's transaction (all-or-nothing on rollback).
    """
    if market not in MARKETS:
        raise ValueError(f"unknown market {market!r}")
    _validate_days(days)  # before any observation is recorded
    fetched_at = _aware(fetched_at)
    published_at = _aware(published_at) if published_at else None
    request_started_at = _aware(request_started_at) if request_started_at else None
    response_received_at = _aware(response_received_at) if response_received_at else None
    validated_at = _aware(validated_at) if validated_at else None
    if request_started_at and response_received_at \
            and response_received_at < request_started_at:
        raise ValueError("response_received_at before request_started_at")
    observed_at = max(t for t in (fetched_at, response_received_at,
                                  validated_at) if t is not None)
    raw_hash = hashlib.sha256(raw_payload.encode("utf-8")).hexdigest()

    # Authority determination (fail-closed).
    announcement = None
    if verified_announcement_pk:
        announcement = db.get(Quant2CalendarAnnouncement,
                              verified_announcement_pk)
        if announcement is None:
            raise ValueError("verified announcement not found")
        if announcement.verification_status != "VERIFIED":
            raise ValueError("announcement is not VERIFIED; candidate "
                             "data cannot enter the formal calendar")
        if announcement.market != market:
            raise ValueError("announcement market mismatch")
        if (announcement.structured_payload_sha256
                or announcement.document_hash) != \
                structured_payload_sha256(raw_payload):
            raise ValueError("announcement structured-payload hash does "
                             "not match ingested raw payload")
        validate_official_url(market, announcement.source_url)
    if source_tier == "OFFICIAL" and announcement is not None:
        authority, verification = AUTHORITY_OFFICIAL_VERIFIED, "VERIFIED"
        verified = True
        # Formal availability cannot precede the review decision.
        if announcement.verified_at is not None:
            observed_at = max(observed_at, _as_utc(announcement.verified_at))
    elif source_tier == "OFFICIAL":
        authority, verification, verified = AUTHORITY_UNKNOWN, "PENDING", False
        if quality_status == "PASS":
            quality_status = "WARNING"  # unreviewed official never PASS
    elif cross_verified and quality_status == "PASS":
        authority = AUTHORITY_THIRD_PARTY_VERIFIED
        verification, verified = "PENDING", False
    else:
        authority = AUTHORITY_THIRD_PARTY_UNVERIFIED
        verification, verified = "PENDING", False

    # R4.1.1: even a VERIFIED announcement does not admit an
    # unregistered source (e.g. BSE) to formal use. Such data stays a
    # research candidate (UNKNOWN/PENDING, WARNING); history rows are
    # preserved and isolated by the same gate at query time.
    admission_reasons: list[str] = []
    if authority == AUTHORITY_OFFICIAL_VERIFIED:
        admitted, admission_reasons = authority_admission(
            market=market, source_id=source, authority_level=authority,
            verification_status=verification, announcement=announcement,
            available_at=observed_at, basis_level="A",
            evidence_hash=structured_payload_sha256(raw_payload))
        if not admitted:
            authority, verification, verified = (
                AUTHORITY_UNKNOWN, "PENDING", False)
            if quality_status == "PASS":
                quality_status = "WARNING"
    linked_announcement_id = (announcement.id if announcement
                              else announcement_pk)
    if announcement_pk and announcement is None:
        candidate = db.get(Quant2CalendarAnnouncement, announcement_pk)
        if candidate is None:
            raise ValueError("linked announcement not found")
        if candidate.verification_status == "REJECTED":
            raise ValueError("REJECTED announcement data cannot enter "
                             "the calendar, even as a research candidate")
    # R4.1 P0: idempotency ONLY against the current latest snapshot.
    latest_snap = _latest_snapshot(db, market=market, source=source)
    if latest_snap is not None \
            and latest_snap.raw_payload_hash == raw_hash \
            and latest_snap.authority_level == authority \
            and latest_snap.verification_status == verification \
            and latest_snap.quality_status == quality_status \
            and latest_snap.announcement_id == linked_announcement_id \
            and latest_snap.record_count == len(days):
        # Idempotent re-observation of the CURRENT version: first
        # observed_at is preserved, never overwritten by a later fetch.
        return IngestResult(snapshot_id=latest_snap.id,
                            duplicate_snapshot=True,
                            skipped_identical=len(days))
    if latest_snap is not None and _is_silent_downgrade(latest_snap, {
            "raw_payload_hash": raw_hash, "authority_level": authority,
            "verification_status": verification}):
        # Same payload, weaker authority: never append a downgrade on
        # top of a stronger head (no silent authority loss).
        return IngestResult(snapshot_id=latest_snap.id,
                            duplicate_snapshot=True,
                            skipped_identical=len(days))
    predecessor_key = (latest_snap.id if latest_snap is not None
                       else f"GENESIS|{market}|{source}")

    detail = dict(detail or {})
    detail["source_verification"] = {
        "verified": verified, "source_url": source_url,
        "notice_no": notice_no or detail.get("notice_no"),
        "fetched_at": fetched_at.isoformat(),
        "raw_payload_hash": raw_hash,
        "authority_level": authority,
        "verification_status": verification,
        "announcement_pk": announcement.id if announcement else None,
        "result": ("VERIFIED_OFFICIAL" if verified else
                   "UNVERIFIED_OFFICIAL_ISOLATED" if source_tier == "OFFICIAL"
                   else "THIRD_PARTY"),
    }
    detail["admission_reasons"] = admission_reasons
    detail["timing"] = {
        "request_started_at": request_started_at.isoformat()
        if request_started_at else None,
        "response_received_at": response_received_at.isoformat()
        if response_received_at else None,
        "validated_at": validated_at.isoformat() if validated_at else None,
        "observed_at": observed_at.isoformat(),
    }
    tz = ZoneInfo(MARKETS[market]["tz"])
    fetched_local_date = observed_at.astimezone(tz).date()
    dates = [d.trade_date for d in days]
    persisted_at = datetime.now(timezone.utc)
    snap = Quant2CalendarSnapshot(
        market=market, source=source, source_tier=source_tier,
        source_url=source_url, calendar_basis=calendar_basis,
        published_at=published_at, fetched_at=fetched_at,
        available_at=observed_at, available_at_basis="FIRST_OBSERVED",
        basis_level="A",
        coverage_start=min(dates) if dates else None,
        coverage_end=max(dates) if dates else None,
        record_count=len(days), raw_payload=raw_payload,
        raw_payload_hash=raw_hash, quality_status=quality_status,
        authority_level=authority, verification_status=verification,
        announcement_id=linked_announcement_id,
        predecessor_key=predecessor_key,
        request_started_at=request_started_at,
        response_received_at=response_received_at,
        validated_at=validated_at, persisted_at=persisted_at,
        observed_at=observed_at,
        detail=detail)
    db.add(snap)
    db.flush()

    # R4-04: current latest valid version per record (same source).
    # Latest = greatest available_at (NULL/quarantined never latest);
    # same-instant differing payloads are conflicted, so a new payload
    # is appended rather than deduped against either.
    record_ids = [encode_source_record_id([market, d.trade_date.isoformat()])
                  for d in days]
    prior = db.scalars(select(Quant2TradingCalendar).where(
        Quant2TradingCalendar.market == market,
        Quant2TradingCalendar.source == source,
        Quant2TradingCalendar.source_record_id.in_(record_ids),
        Quant2TradingCalendar.available_at.is_not(None),
        Quant2TradingCalendar.quality_status.in_(VALID_QUALITY))).all()
    latest_by_record: dict[str, Quant2TradingCalendar | None] = {}
    for rid in record_ids:
        rows = [r for r in prior if r.source_record_id == rid]
        if not rows:
            latest_by_record[rid] = None
            continue
        latest_at = max(_as_utc(r.available_at) for r in rows)
        latest = [r for r in rows if _as_utc(r.available_at) == latest_at]
        latest_by_record[rid] = latest[0] if len(
            {r.raw_payload_hash for r in latest}) == 1 else None
    result = IngestResult(snapshot_id=snap.id)
    for day in days:
        record_id = encode_source_record_id([market, day.trade_date.isoformat()])
        row_payload = {"market": market, "trade_date": day.trade_date.isoformat(),
                       "is_open": day.is_open, "session_type": day.session_type,
                       "day_type": day.day_type, "holiday_name": day.holiday_name}
        row_hash = payload_hash(row_payload)
        latest = latest_by_record.get(record_id)
        if latest is not None and latest.raw_payload_hash == row_hash \
                and latest.authority_level == authority \
                and latest.verification_status == verification:
            result.skipped_identical += 1
            continue
        if day.is_open is None:
            basis, level, available, q_status, q_detail = (
                "UNKNOWN", "D", None, "QUARANTINED", "UNVERIFIED_DATE")
            result.quarantined += 1
        else:
            historical = day.trade_date < fetched_local_date
            basis = "BACKFILL_FIRST_OBSERVED" if historical else "FIRST_OBSERVED"
            level, available = BASIS_LEVEL[basis], observed_at
            q_status, q_detail = quality_status, None
        db.add(Quant2TradingCalendar(
            market=market, trade_date=day.trade_date, is_open=day.is_open,
            session_type=day.session_type, day_type=day.day_type,
            holiday_name=day.holiday_name, source=source,
            source_tier=source_tier, source_record_id=record_id,
            version=version, snapshot_id=snap.id,
            published_at=published_at, fetched_at=fetched_at,
            available_at=available, available_at_basis=basis,
            basis_level=level, calendar_basis=calendar_basis,
            quality_status=q_status, quality_detail=q_detail,
            raw_payload_hash=row_hash,
            authority_level=authority, verification_status=verification,
            observed_at=observed_at if available is not None else None,
            detail={**day.detail, "source_verified": verified,
                    "announcement_pk": linked_announcement_id,
                    "authority_level": authority,
                    "authoritative": authority == AUTHORITY_OFFICIAL_VERIFIED}))
        result.inserted += 1
    db.flush()
    return result


def _latest_snapshot(db: Session, *, market: str,
                     source: str) -> Quant2CalendarSnapshot | None:
    """Current latest snapshot = head of the predecessor chain (no
    successor points at it). Deterministic ordering breaks any legacy
    ties (pre-0014 rows without a chain): available/observed/created
    descending, then id descending -- never bare DB return order."""
    successor = select(Quant2CalendarSnapshot.predecessor_key).where(
        Quant2CalendarSnapshot.market == market,
        Quant2CalendarSnapshot.source == source,
        Quant2CalendarSnapshot.predecessor_key.is_not(None))
    return db.scalar(
        select(Quant2CalendarSnapshot).where(
            Quant2CalendarSnapshot.market == market,
            Quant2CalendarSnapshot.source == source,
            Quant2CalendarSnapshot.id.not_in(successor))
        .order_by(Quant2CalendarSnapshot.available_at.desc(),
                  Quant2CalendarSnapshot.observed_at.desc(),
                  Quant2CalendarSnapshot.created_at.desc(),
                  Quant2CalendarSnapshot.id.desc())
        .limit(1))



def _is_predecessor_conflict(exc: IntegrityError) -> bool:
    """True only for the predecessor_key unique-constraint race.

    PostgreSQL: SQLSTATE 23505 with the exact constraint name.
    SQLite: message naming the predecessor_key column/constraint.
    Every other integrity error must propagate untouched."""
    orig = getattr(exc, "orig", None)
    diag = getattr(orig, "diag", None)
    constraint = getattr(diag, "constraint_name", None)
    if constraint:
        return constraint == "uq_q2_cal_snap_predecessor"
    msg = str(orig or exc)
    return ("uq_q2_cal_snap_predecessor" in msg
            or "quant2_calendar_snapshots.predecessor_key" in msg)


def _intended_semantics(db: Session, kwargs: dict) -> dict:
    """Semantic identity of an ingest request, computed WITHOUT writing:
    raw hash + authority/verification/quality/announcement/record_count
    exactly as _ingest_snapshot_once would derive them (incl. the
    R4.1.1 admission gate). Used to re-run the FULL idempotency check
    after a predecessor race instead of comparing raw hash alone."""
    market, source = kwargs["market"], kwargs["source"]
    raw_payload = kwargs["raw_payload"]
    quality = kwargs.get("quality_status", "WARNING")
    announcement = None
    if kwargs.get("verified_announcement_pk"):
        announcement = db.get(Quant2CalendarAnnouncement,
                              kwargs["verified_announcement_pk"])
    if kwargs.get("source_tier") == "OFFICIAL" and announcement is not None \
            and announcement.verification_status == "VERIFIED":
        authority, verification = AUTHORITY_OFFICIAL_VERIFIED, "VERIFIED"
        admitted, _ = authority_admission(
            market=market, source_id=source, authority_level=authority,
            verification_status=verification, announcement=announcement,
            available_at=announcement.verified_at, basis_level="A",
            evidence_hash=structured_payload_sha256(raw_payload))
        if not admitted:
            authority, verification = AUTHORITY_UNKNOWN, "PENDING"
            if quality == "PASS":
                quality = "WARNING"
    elif kwargs.get("source_tier") == "OFFICIAL":
        authority, verification = AUTHORITY_UNKNOWN, "PENDING"
        if quality == "PASS":
            quality = "WARNING"
    elif kwargs.get("cross_verified") and quality == "PASS":
        authority, verification = AUTHORITY_THIRD_PARTY_VERIFIED, "PENDING"
    else:
        authority = AUTHORITY_THIRD_PARTY_UNVERIFIED
        verification = "PENDING"
    return {
        "raw_payload_hash": hashlib.sha256(
            raw_payload.encode("utf-8")).hexdigest(),
        "authority_level": authority,
        "verification_status": verification,
        "quality_status": quality,
        "announcement_id": (announcement.id if announcement
                            else kwargs.get("announcement_pk")),
        "record_count": len(kwargs["days"]),
    }


def _snapshot_matches(latest, sem: dict) -> bool:
    return (latest.raw_payload_hash == sem["raw_payload_hash"]
            and latest.authority_level == sem["authority_level"]
            and latest.verification_status == sem["verification_status"]
            and latest.quality_status == sem["quality_status"]
            and latest.announcement_id == sem["announcement_id"]
            and latest.record_count == sem["record_count"])


def _is_silent_downgrade(latest, sem: dict) -> bool:
    """Same payload but weaker authority/verification than the current
    head: appending it would silently downgrade the chain head."""
    if latest.raw_payload_hash != sem["raw_payload_hash"]:
        return False
    if AUTHORITY_RANK.get(sem["authority_level"], 3) > \
            AUTHORITY_RANK.get(latest.authority_level, 3):
        return True
    return (latest.verification_status == "VERIFIED"
            and sem["verification_status"] != "VERIFIED")

def ingest_snapshot(db: Session, **kwargs) -> IngestResult:
    """Public ingest with concurrent-duplicate protection (R4.1.1).

    The unique predecessor_key makes the snapshot chain linear: two
    concurrent ingests superseding the same latest snapshot cannot
    both commit. ONLY a predecessor_key unique-constraint race is
    caught (other integrity errors propagate). After the nested
    transaction rolls back, the latest chain head is re-read and the
    FULL semantic idempotency check re-run (raw hash + authority +
    verification + quality + announcement + record_count): identical
    semantics return the persisted winner as duplicate; a weaker
    same-payload request returns the stronger head (no silent
    downgrade); anything else (incl. a legitimate authority upgrade
    with identical raw data) retries against the new head, bounded.
    The caller's session is never expunge_all()-ed."""
    for attempt in range(3):
        try:
            if not db.in_transaction() and db.bind is not None \
                    and db.bind.dialect.name == "sqlite":
                # Force a driver-level BEGIN before SAVEPOINT: on
                # SQLite (pysqlite legacy handling) a leading
                # SAVEPOINT's RELEASE would commit the ingest,
                # breaking caller rollback / all-or-nothing semantics.
                # PostgreSQL needs no such shim.
                db.connection().exec_driver_sql("BEGIN")
            with db.begin_nested():
                return _ingest_snapshot_once(db, **kwargs)
        except IntegrityError as exc:
            if not _is_predecessor_conflict(exc):
                raise
            # Nested rollback already discarded our partial snapshot;
            # expire only identity-map state so the re-read sees the
            # winner committed by the concurrent transaction.
            db.expire_all()
            sem = _intended_semantics(db, kwargs)
            latest = _latest_snapshot(db, market=kwargs["market"],
                                      source=kwargs["source"])
            if latest is not None and (_snapshot_matches(latest, sem)
                                       or _is_silent_downgrade(latest, sem)):
                return IngestResult(
                    snapshot_id=latest.id, duplicate_snapshot=True,
                    skipped_identical=len(kwargs["days"]))
            if attempt == 2:
                raise
    raise AssertionError("unreachable")  # pragma: no cover

@dataclass
class PitDay:
    trade_date: date
    is_open: bool | None            # None = missing or conflict (never filled)
    session_type: str | None = None
    day_type: str | None = None
    holiday_name: str | None = None
    source: str | None = None
    version: str | None = None
    available_at: datetime | None = None
    available_at_basis: str | None = None
    basis_level: str | None = None
    calendar_basis: str | None = None
    quality_status: str | None = None
    authority_level: str = "UNKNOWN"
    verification_status: str | None = None
    status: str = "MISSING"         # OK / MISSING / CONFLICT
    # R4.1.1: version identity of the selected row + admission verdict.
    snapshot_id: str | None = None
    version_row_id: str | None = None
    authority_admitted: bool = False
    admission_reasons: list = field(default_factory=list)

    @property
    def formal_use_allowed(self) -> bool:
        return (self.status == "OK" and self.authority_admitted
                and self.authority_level == AUTHORITY_OFFICIAL_VERIFIED
                and self.verification_status == "VERIFIED")
    participating_sources: list = field(default_factory=list)
    disagreements: list = field(default_factory=list)


def _priority(market: str, source: str, source_tier: str = "",
              authority_level: str = AUTHORITY_UNKNOWN) -> int:
    # R4-02: authority decides first; registered-source priority only
    # breaks ties within the same authority level. An official NAME
    # with UNKNOWN authority ranks below third-party data.
    base = AUTHORITY_PRIORITY.get(authority_level, UNVERIFIED_OFFICIAL_PRIORITY)
    return base * 100 + SOURCE_PRIORITY.get(market, {}).get(
        source, UNREGISTERED_PRIORITY)


def pit_query(db: Session, *, market: str, start: date, end: date,
              as_of_cutoff: datetime, max_basis_level: str = "B",
              authoritative_only: bool = False) -> list[PitDay]:
    """Calendar as known strictly before as_of_cutoff, one entry per date.

    Dates with no visible valid version return status MISSING (is_open
    None); unresolvable conflicts return CONFLICT. Neither is filled.
    """
    if market not in MARKETS:
        raise ValueError(f"unknown market {market!r}")
    cutoff = _aware(as_of_cutoff)
    # R4.1: REJECTED announcement data is isolated from EVERY query
    # layer (formal, PIT, research candidate, TradingCalendar via
    # pit_query): rows carrying REJECTED status, and rows whose linked
    # announcement was REJECTED, never participate. PENDING candidate
    # rows may display as research candidates but formal_use_allowed
    # stays False and authoritative_only excludes them (below).
    joined = db.execute(
        select(Quant2TradingCalendar, Quant2CalendarSnapshot,
               Quant2CalendarAnnouncement)
        .outerjoin(Quant2CalendarSnapshot,
                   Quant2TradingCalendar.snapshot_id
                   == Quant2CalendarSnapshot.id)
        .outerjoin(Quant2CalendarAnnouncement,
                   Quant2CalendarSnapshot.announcement_id
                   == Quant2CalendarAnnouncement.id)
        .where(
        Quant2TradingCalendar.verification_status != "REJECTED",
        or_(Quant2CalendarAnnouncement.id.is_(None),
            Quant2CalendarAnnouncement.verification_status != "REJECTED"),
        Quant2TradingCalendar.market == market,
        Quant2TradingCalendar.trade_date >= start,
        Quant2TradingCalendar.trade_date <= end,
        Quant2TradingCalendar.available_at.is_not(None),
        Quant2TradingCalendar.available_at < cutoff,  # strict: equality leaks
        Quant2TradingCalendar.basis_level <= max_basis_level,
        Quant2TradingCalendar.quality_status.in_(VALID_QUALITY),
    )).all()

    rows = []
    admission: dict[str, tuple[bool, list[str]]] = {}
    for r, snap, ann in joined:
        # R4.1.1 unified admission: registered verified source +
        # announcement evidence + review + time, default deny. This
        # isolates legacy/unregistered (e.g. BSE) OFFICIAL_VERIFIED
        # rows without deleting or rewriting history.
        admitted, reasons = authority_admission(
            market=market, source_id=r.source,
            authority_level=r.authority_level,
            verification_status=r.verification_status,
            announcement=ann, available_at=r.available_at,
            basis_level=r.basis_level,
            evidence_hash=(structured_payload_sha256(snap.raw_payload)
                           if snap is not None and snap.raw_payload
                           else None))
        admission[r.id] = (admitted, reasons)
        rows.append(r)
    if authoritative_only:
        rows = [r for r in rows if admission[r.id][0]]
    by_date: dict[date, list[Quant2TradingCalendar]] = {}
    for r in rows:
        by_date.setdefault(r.trade_date, []).append(r)

    out: list[PitDay] = []
    cur = start
    while cur <= end:
        out.append(_select_day(market, cur, by_date.get(cur, []), admission))
        cur += timedelta(days=1)
    return out


def _select_day(market: str, day: date, rows: list[Quant2TradingCalendar],
                admission: dict | None = None) -> PitDay:
    if not rows:
        return PitDay(trade_date=day, is_open=None, status="MISSING")
    # Latest valid version per source; same available_at + different payload
    # within a source cannot be ordered -> that source is conflicted (C/D).
    per_source: dict[str, Quant2TradingCalendar | None] = {}
    for source in sorted({r.source for r in rows}):
        srows = [r for r in rows if r.source == source]
        latest_at = max(r.available_at for r in srows)
        latest = [r for r in srows if r.available_at == latest_at]
        hashes = {r.raw_payload_hash for r in latest}
        if len(hashes) > 1:
            per_source[source] = None  # DATA_SOURCE_CONFLICT within source
        else:
            # R4.1.1: the selected row is the LATEST version itself.
            # A->B->A must return V3's id/available_at, never reuse
            # V1's (identical payload, different observation). Same-
            # instant identical payloads tie-break deterministically
            # by (version, id); all versions remain for audit.
            # Same-instant identical payloads: highest authority wins
            # (an authority upgrade at the same available_at must not
            # lose to the weaker row by arbitrary id order).
            per_source[source] = sorted(
                latest,
                key=lambda r: (AUTHORITY_RANK.get(r.authority_level, 3),
                               0 if r.verification_status == "VERIFIED"
                               else 1, r.version, r.id))[0]

    usable = {s: r for s, r in per_source.items() if r is not None}
    conflicted = [s for s, r in per_source.items() if r is None]
    if not usable:
        return PitDay(trade_date=day, is_open=None, status="CONFLICT",
                      participating_sources=sorted(per_source),
                      disagreements=[{"source": s, "reason": "DATA_SOURCE_CONFLICT"}
                                     for s in conflicted])
    best_priority = min(_priority(market, s, usable[s].source_tier, usable[s].authority_level) for s in usable)
    winners = {s: r for s, r in usable.items()
               if _priority(market, s, r.source_tier, r.authority_level) == best_priority}
    winner_values = {(r.is_open, r.session_type) for r in winners.values()}
    if len(winner_values) > 1:
        return PitDay(trade_date=day, is_open=None, status="CONFLICT",
                      participating_sources=sorted(per_source),
                      disagreements=[{"source": s, "is_open": r.is_open,
                                      "reason": "EQUAL_PRIORITY_CONFLICT"}
                                     for s, r in sorted(winners.items())])
    # Deterministic winner among equal-priority agreeing sources.
    win_source = sorted(winners)[0]
    win = winners[win_source]
    disagreements = [{"source": s, "is_open": r.is_open,
                      "reason": "LOWER_PRIORITY_DISAGREES"}
                     for s, r in sorted(usable.items())
                     if (r.is_open, r.session_type) != (win.is_open, win.session_type)]
    disagreements += [{"source": s, "reason": "DATA_SOURCE_CONFLICT"}
                      for s in conflicted]
    return PitDay(
        trade_date=day, is_open=win.is_open, session_type=win.session_type,
        day_type=win.day_type, holiday_name=win.holiday_name,
        source=win.source, version=win.version,
        available_at=_as_utc(win.available_at),
        available_at_basis=win.available_at_basis,
        basis_level=win.basis_level, calendar_basis=win.calendar_basis,
        quality_status=win.quality_status,
        authority_level=win.authority_level,
        verification_status=win.verification_status, status="OK",
        snapshot_id=win.snapshot_id, version_row_id=win.id,
        authority_admitted=(admission or {}).get(win.id, (False, []))[0],
        admission_reasons=(admission or {}).get(win.id, (False, []))[1],
        participating_sources=sorted(per_source),
        disagreements=disagreements)


def latest_query(db: Session, *, market: str, start: date, end: date,
                 now: datetime | None = None,
                 max_basis_level: str = "B") -> list[PitDay]:
    """Latest known calendar = PIT query at now. Distinct from historical
    as_of queries; callers must not use this to simulate past information."""
    return pit_query(db, market=market, start=start, end=end,
                     as_of_cutoff=now or datetime.now(timezone.utc),
                     max_basis_level=max_basis_level)


def is_trading_day_pit(db: Session, *, market: str, day: date,
                       as_of_cutoff: datetime,
                       max_basis_level: str = "B") -> bool | None:
    """True/False only on evidence; None when missing/conflicted."""
    result = pit_query(db, market=market, start=day, end=day,
                       as_of_cutoff=as_of_cutoff,
                       max_basis_level=max_basis_level)[0]
    return result.is_open if result.status == "OK" else None


def next_trading_day_pit(db: Session, *, market: str, day: date,
                         as_of_cutoff: datetime, inclusive: bool = False,
                         horizon_days: int = 370,
                         max_basis_level: str = "B") -> date | None:
    """Next evidenced trading day; None if the calendar does not cover it.
    Missing/conflicted dates are skipped over only as unknown, never
    assumed closed-or-open: the scan stops (None) at the first unknown
    date before finding an open day, because that date might be open."""
    start = day if inclusive else day + timedelta(days=1)
    days = pit_query(db, market=market, start=start,
                     end=start + timedelta(days=horizon_days),
                     as_of_cutoff=as_of_cutoff,
                     max_basis_level=max_basis_level)
    for d in days:
        if d.status != "OK":
            return None
        if d.is_open:
            return d.trade_date
    return None


def quality_report(db: Session, *, market: str, start: date, end: date,
                   as_of_cutoff: datetime,
                   max_basis_level: str = "B") -> dict:
    """D01.4 ten quality checks over the PIT-visible calendar."""
    days = pit_query(db, market=market, start=start, end=end,
                     as_of_cutoff=as_of_cutoff, max_basis_level=max_basis_level)
    total = (end - start).days + 1
    ok = [d for d in days if d.status == "OK"]
    _all = db.scalars(
        select(Quant2TradingCalendar)
        .outerjoin(Quant2CalendarSnapshot,
                   Quant2TradingCalendar.snapshot_id
                   == Quant2CalendarSnapshot.id)
        .outerjoin(Quant2CalendarAnnouncement,
                   Quant2CalendarSnapshot.announcement_id
                   == Quant2CalendarAnnouncement.id)
        .where(Quant2TradingCalendar.market == market,
               Quant2TradingCalendar.trade_date >= start,
               Quant2TradingCalendar.trade_date <= end)).all()
    # REJECTED-linked rows are audit history only, not research data.
    rejected_ids = {r.id for r in _all
                    if r.verification_status == "REJECTED"}
    ann_status = {}
    snap_ids = {r.snapshot_id for r in _all if r.snapshot_id}
    if snap_ids:
        for snap in db.scalars(select(Quant2CalendarSnapshot).where(
                Quant2CalendarSnapshot.id.in_(snap_ids))).all():
            if snap.announcement_id:
                ann = db.get(Quant2CalendarAnnouncement,
                             snap.announcement_id)
                ann_status[snap.id] = ann.verification_status if ann else None
    all_rows = [r for r in _all if r.id not in rejected_ids
                and ann_status.get(r.snapshot_id) != "REJECTED"]
    rejected_rows_excluded = len(_all) - len(all_rows)
    visible_rows = [r for r in all_rows
                    if r.available_at is not None
                    and _as_utc(r.available_at) < _aware(as_of_cutoff)]
    by_key: dict[tuple, list] = {}
    for r in all_rows:
        by_key.setdefault((r.source, r.source_record_id), []).append(r)
    return {
        "market": market, "start": start.isoformat(), "end": end.isoformat(),
        "as_of_cutoff": _aware(as_of_cutoff).isoformat(),
        # 1 weekend normally closed / 3 weekend special open
        "weekend_open_days": [d.trade_date.isoformat() for d in ok
                              if d.is_open and d.trade_date.weekday() >= 5],
        "weekend_closed_count": sum(1 for d in ok
                                    if not d.is_open and d.trade_date.weekday() >= 5),
        # 2 weekday closures (holiday/suspension candidates; name only if sourced)
        "weekday_closed_days": [{"date": d.trade_date.isoformat(),
                                 "day_type": d.day_type,
                                 "holiday_name": d.holiday_name}
                                for d in ok if not d.is_open
                                and d.trade_date.weekday() < 5],
        # 4 cross-market difference is computed by caller via compare_markets
        # 5 historical revisions
        "revision_keys": sum(1 for v in by_key.values() if len(v) > 1),
        "version_rows_total": len(all_rows),
        # 6 multi-source conflicts
        "conflict_days": [d.trade_date.isoformat() for d in days
                          if d.status == "CONFLICT"],
        "disagreement_days": [d.trade_date.isoformat() for d in days
                              if d.disagreements],
        # 7 PIT cutoff: no visible row at/after cutoff by construction; count
        # rows that exist but are correctly invisible at this cutoff.
        "rows_invisible_at_cutoff": len(all_rows) - len(visible_rows),
        "leakage_rows": sum(1 for d in ok if d.available_at is not None
                            and _as_utc(d.available_at) >= _aware(as_of_cutoff)),
        # 8 missing dates / 10 completeness
        "missing_days": [d.trade_date.isoformat() for d in days
                         if d.status == "MISSING"],
        "completeness": round(len(ok) / total, 6) if total else None,
        # 9 duplicate versions (same source+key+payload stored more than once)
        "duplicate_payload_rows": len(all_rows) - len({
            (r.source, r.source_record_id, r.raw_payload_hash) for r in all_rows}),
        "rejected_rows_excluded": rejected_rows_excluded,
        "quarantined_rows": sum(1 for r in all_rows
                                if r.quality_status == "QUARANTINED"),
        "basis_distribution": {b: sum(1 for d in ok if d.basis_level == b)
                               for b in "ABCD"},
        "calendar_basis_values": sorted({d.calendar_basis for d in ok
                                         if d.calendar_basis}),
    }


def compare_markets(db: Session, *, markets: list[str], start: date, end: date,
                    as_of_cutoff: datetime,
                    max_basis_level: str = "B") -> dict:
    """Check 4: per-date open/closed differences between markets."""
    per_market = {m: {d.trade_date: d for d in pit_query(
        db, market=m, start=start, end=end, as_of_cutoff=as_of_cutoff,
        max_basis_level=max_basis_level)} for m in markets}
    diffs = []
    cur = start
    while cur <= end:
        states = {m: (per_market[m][cur].is_open
                      if per_market[m][cur].status == "OK" else None)
                  for m in markets}
        known = {v for v in states.values() if v is not None}
        if len(known) > 1:
            diffs.append({"date": cur.isoformat(), "states": states})
        cur += timedelta(days=1)
    return {"markets": markets, "differing_days": diffs,
            "coverage": {m: sum(1 for d in per_market[m].values()
                                 if d.status == "OK") for m in markets}}


def parse_as_of(value: str, *, market: str) -> tuple[datetime, str]:
    """API as_of parsing (D01.1). Datetime must carry a timezone offset.
    Date-only follows A02 as_of_date cutoff: 15:00:00 market-local
    (Asia/Shanghai for SSE/SZSE/BSE, Asia/Hong_Kong for HKEX); PIT
    visibility is available_at strictly before that cutoff."""
    if market not in MARKETS:
        raise ValueError(f"unknown market {market!r}")
    value = value.strip()
    if len(value) == 10:
        d = date.fromisoformat(value)
        tz = ZoneInfo(MARKETS[market]["tz"])
        return datetime(d.year, d.month, d.day, 15, 0, tzinfo=tz), "pit_date"
    ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if ts.tzinfo is None:
        raise ValueError("as_of must carry a timezone offset")
    return ts, "pit"


def build_trading_calendar(db: Session, *, product: str, start: date,
                           end: date, as_of_cutoff: datetime,
                           max_basis_level: str = "B",
                           authoritative_only: bool = True) -> TradingCalendar:
    """Inject evidenced PIT calendar into trading_rules (D01.1).

    All exchanges required by the product must evidence a date and agree;
    missing/conflicted/disagreeing dates stay unknown and BLOCK in
    strict-evidence mode (never weekday fallback, never SSE-for-CN_A).
    Historical execution passes the historical as_of_cutoff, so later
    calendar revisions cannot enter the historical section.
    """
    exchanges = PRODUCT_EXCHANGES.get(product)
    if exchanges is None:
        raise ValueError(f"unknown product {product!r}")
    if not exchanges:
        raise ValueError(f"BLOCKED: no calendar source for product {product!r} "
                         "(US market BLOCKED, not fabricated)")
    per_exchange = {m: {d.trade_date: d for d in pit_query(
        db, market=m, start=start, end=end, as_of_cutoff=as_of_cutoff,
        max_basis_level=max_basis_level,
        authoritative_only=authoritative_only)} for m in exchanges}
    open_days, closed_days, sessions, closes = set(), set(), [], []
    evidenced_authorities: list[str] = []
    evidenced_admitted: list[bool] = []
    cur = start
    while cur <= end:
        days = [per_exchange[m][cur] for m in exchanges]
        if all(d.status == "OK" for d in days) and \
                len({d.is_open for d in days}) == 1:
            (open_days if days[0].is_open else closed_days).add(cur)
            evidenced_authorities.extend(d.authority_level for d in days)
            evidenced_admitted.extend(d.authority_admitted for d in days)
            # HKEX half-day (or any single-exchange session) preserved.
            session = next((d.session_type for d in days
                            if d.session_type == "HALF_DAY"),
                           days[0].session_type)
            if session:
                sessions.append((cur, session))
            # D01.2: half-day close constrains execution. Only HKEX half-day
            # close (12:00 Asia/Hong_Kong, morning session only) is a known
            # exchange session rule here; other markets' half-day close is
            # not assumed -> trading_rules BLOCKS that date in strict mode.
            if session == "HALF_DAY" and exchanges == ("HKEX",):
                closes.append((cur, time(12, 0)))
            elif days[0].is_open and exchanges in (("SSE",), ("SZSE",)):
                # SSE/SZSE trading rules: fund continuous trading
                # 09:30-11:30 / 13:00-15:00 Asia/Shanghai (checked
                # 2026-12-17). exchange_session_close=15:00 here is the
                # EXCHANGE close; coincidentally equal to, but distinct
                # from, the OTC fund product cutoff.
                closes.append((cur, time(15, 0)))
            elif days[0].is_open and exchanges == ("HKEX",):
                # HKEX official trading-hours page (checked 2026-12-17):
                # full-day continuous trading 09:30-12:00 / 13:00-16:00
                # HKT, CAS from 16:00. exchange_session_close=16:00 is
                # the exchange close, NOT a fund cutoff.
                closes.append((cur, time(16, 0)))
        cur += timedelta(days=1)
    a02_market = EXCHANGE_TO_A02_MARKET[exchanges[0]] \
        if len({EXCHANGE_TO_A02_MARKET[m] for m in exchanges}) == 1 else "CN_A+HK"
    basis = (f"pit_calendar:{product}:{'/'.join(exchanges)}"
             f":as_of<{_aware(as_of_cutoff).isoformat()}"
             f":{SOURCE_PRIORITY_VERSION}"
             f"{':authoritative' if authoritative_only else ':non_authoritative'}")
    complete = (len(open_days) + len(closed_days)) == (end - start).days + 1
    # D01.2: product_execution_cutoff is the product's own submission
    # cutoff, distinct from exchange_session_close. Fund products keep
    # the 15:00 local subscription cutoff; exchange-traded products
    # have no fund cutoff (None) and are bounded only by the evidenced
    # exchange session close (unknown close BLOCKS, never 15:00 guess).
    fund_products = {"otc_fund_cn_a", "qdii_hk", "hk_fund"}
    product_cutoff = time(15, 0) if product in fund_products else None
    # R4-02: strict/formal only when EVERY evidenced date is reviewed
    # official evidence. Mixed/third-party evidence stays research-only
    # (CONDITIONAL display), never upgraded by one official source.
    all_official = bool(evidenced_authorities) and all(
        a == AUTHORITY_OFFICIAL_VERIFIED for a in evidenced_authorities) \
        and bool(evidenced_admitted) and all(evidenced_admitted)
    authority = (AUTHORITY_OFFICIAL_VERIFIED if all_official else
                 max(evidenced_authorities,
                     key=lambda a: AUTHORITY_RANK.get(a, 3))
                 if evidenced_authorities else AUTHORITY_UNKNOWN)
    return TradingCalendar(
        basis=basis, evidenced_open=frozenset(open_days),
        evidenced_closed=frozenset(closed_days),
        session_types=tuple(sorted(sessions)),
        session_closes=tuple(sorted(closes)),
        product_execution_cutoff=product_cutoff,
        tz_name="Asia/Hong_Kong" if exchanges == ("HKEX",)
        else "Asia/Shanghai",
        strict_evidence=True,  # unknown dates BLOCK at any authority
        authority_level=authority,
        market=a02_market, product=product,
        status="OK" if complete and all_official else "CONDITIONAL")
