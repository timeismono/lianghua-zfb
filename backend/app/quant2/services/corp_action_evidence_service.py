"""C06 corporate-action official-original registration / admission
framework.

Binds one B04 corporate-action event version to one piece of
announcement evidence: announcement number, source institution,
exact-domain-whitelisted URL, server-computed original SHA256,
publication time, trusted server first-observation time, the
four-way evidence typing shared with OriginalEvidenceStore
(ORIGINAL_DOCUMENT / STRUCTURED_TRANSCRIPTION /
DYNAMIC_PAGE_SNAPSHOT / THIRD_PARTY_REFERENCE), and a
PENDING -> VERIFIED/REJECTED review state machine with
submitter/reviewer separation.

Trust rules (never relaxed here):
- first_observed_at and reviewed_at come only from the trusted
  server clock; a caller-declared observation time is stored as an
  untrusted claim and never backdates availability.
- available_at is None until VERIFIED, then
  max(first_observed_at, reviewed_at). Publication time must be
  <= first observation, so it can never precede availability.
- A hash string alone proves nothing: registration with bytes is
  hashed server-side (a declared hash that disagrees is tampering
  and rejected); hash-only registration stays PENDING and review
  VERIFIED requires re-presenting bytes whose SHA256 matches.
- Transcription / third-party evidence is never official-source
  bound and never becomes official by being reviewed; claiming an
  official institution identity for such evidence is rejected.
- admissible / formal_research_eligible are always False at this
  layer (DB CHECK-locked). Admission requires a D01-style formal
  flow that does not exist for corporate actions yet; formal
  research stays BLOCKED with weight 0. This module never
  self-reviews and never self-grants VERIFIED: VERIFIED only
  records that a distinct authenticated reviewer checked the
  binding, it is not authority admission.
- Append-only payload versions: identical re-registration against
  the latest version is idempotent; any change needs revision_of
  pointing at the current latest (A->B->A retained as 3 rows).

OriginalEvidenceStore itself is calendar-scoped (venue markets,
coverage ranges, file store), so C06 reuses its primitives
(evidence types, AuthenticatedPrincipal, principal normalisation,
trusted clock) and persists bindings in the DB next to the B04
event versions they bind. No original bytes are stored in the DB;
only their server-computed hash and length.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (Quant2CorpActionEvidenceBinding,
                        Quant2CorporateActionVersion)
from app.quant2.services.calendar_governance_service import (
    EVIDENCE_TYPES, OFFICIAL_EVIDENCE_TYPES, AuthenticatedPrincipal,
    _server_now_utc, normalize_principal_id)
from app.quant2.services.stock_adjustment_service import (
    parse_stock_identity)

UTC = timezone.utc
RULE_VERSION = "c06-corp-action-evidence-v1"
MAX_ORIGINAL_BYTES = 64 * 1024 * 1024
_SHA256 = re.compile(r"^[0-9a-f]{64}$")

# Official institutions per mainland market. Exact host match only
# (no substring, no lookalike, no userinfo), HTTPS only. CNINFO
# (巨潮资讯, the CSRC-designated disclosure platform operated by
# Shenzhen Securities Information) carries announcements for all
# three markets; the listing exchange is the other official route.
INSTITUTIONS = {
    "SSE": {"name": "上海证券交易所", "markets": ("CN_SH",),
            "domains": {"sse.com.cn", "www.sse.com.cn"}},
    "SZSE": {"name": "深圳证券交易所", "markets": ("CN_SZ",),
             "domains": {"szse.cn", "www.szse.cn"}},
    "BSE": {"name": "北京证券交易所", "markets": ("CN_BJ",),
            "domains": {"bse.cn", "www.bse.cn"}},
    "CNINFO": {"name": "巨潮资讯", "markets": ("CN_SH", "CN_SZ", "CN_BJ"),
               "domains": {"cninfo.com.cn", "www.cninfo.com.cn"}},
}
_OFFICIAL_NAMES = {v["name"] for v in INSTITUTIONS.values()}

# B04 three-sample known state (D02-B04-FACTOR-VERIFICATION-REPORT,
# probe 2026-12-18). The official originals were NOT obtained in
# that round (secondary aggregator only), so announcement numbers
# and hashes stay None here -- never fabricated. 300750 numeric
# deviation 2.34e-5 is retained FAIL; tolerance is not widened.
SAMPLES = (
    {"security_id": "CN_SH:600519", "ex_date": "2026-06-26",
     "announcement_date": "2026-06-22", "event": "10派280.2423",
     "numeric_status": "PASS", "numeric_rel_diff": "3.9e-12"},
    {"security_id": "CN_SZ:000001", "ex_date": "2026-09-24",
     "announcement_date": "2026-09-17", "event": "10派2.49",
     "numeric_status": "PASS", "numeric_rel_diff": "2.7e-13"},
    {"security_id": "CN_SZ:300750", "ex_date": "2026-08-10",
     "announcement_date": "2026-08-04", "event": "10派14.11",
     "numeric_status": "FAIL", "numeric_rel_diff": "2.34e-5"},
)


class C06Disabled(ValueError):
    pass


def _enabled(enabled: bool | None) -> bool:
    if enabled is not None:
        return bool(enabled)
    from app.config import settings
    return bool(settings.quant2_corp_action_evidence_enabled)


def _require_enabled(enabled: bool | None) -> None:
    if not _enabled(enabled):
        raise C06Disabled(
            "c06_disabled: QUANT2_CORP_ACTION_EVIDENCE_ENABLED=false")


def _aware_input(value, field: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, datetime) or value.tzinfo is None \
            or value.utcoffset() is None:
        raise ValueError(f"{field}_naive:timezone_aware_required")
    return value.astimezone(UTC)


def _aware_stored(value) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:  # SQLite drops tzinfo; stored as UTC
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _server_now(_clock) -> datetime:
    """_clock is a test seam for the server clock only (C04/C07
    pattern); production callers must not pass it."""
    now = _clock() if _clock else _server_now_utc()
    return _aware_input(now, "server_clock")


_MAX_LEN = {"source_url": 1000, "announcement_no": 120,
            "institution_code": 20, "institution_name": 120,
            "published_evidence": 500, "review_note": 500}


def _text(value, field: str, *, required: bool = True) -> str | None:
    if value is None:
        if required:
            raise ValueError(f"{field}_missing")
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field}_invalid")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
        raise ValueError(f"{field}_control_character")
    value = value.strip()
    if len(value) > _MAX_LEN.get(field, 1000):
        raise ValueError(f"{field}_too_long")
    return value


def _validate_url(source_url: str) -> tuple[str, str]:
    parsed = urlparse(source_url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or parsed.username or parsed.password \
            or not host:
        raise ValueError("source_url_not_exact_https_host")
    return source_url, host


def _hash_bytes(data, declared_sha256) -> tuple[str, int | None, bool]:
    """Server-computed hash; declared-hash disagreement = tamper."""
    declared = None
    if declared_sha256 is not None:
        if not isinstance(declared_sha256, str) \
                or not _SHA256.match(declared_sha256.strip().lower()):
            raise ValueError("declared_sha256_invalid")
        declared = declared_sha256.strip().lower()
    if data is None:
        if declared is None:
            raise ValueError(
                "original_bytes_or_declared_sha256_required")
        return declared, None, False
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise ValueError("original_bytes_missing")
    if len(data) > MAX_ORIGINAL_BYTES:
        raise ValueError("original_bytes_too_large")
    digest = hashlib.sha256(bytes(data)).hexdigest()
    if declared is not None and declared != digest:
        raise ValueError("original_sha256_mismatch_tampered")
    return digest, len(data), True


def _canonical_hash(payload: dict) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _binding_key(corp_action_version_id, institution_code,
                 announcement_no, evidence_type, source_url) -> str:
    anchor = announcement_no if announcement_no else source_url
    return _canonical_hash({
        "corp_action_version_id": corp_action_version_id,
        "institution_code": institution_code,
        "anchor": anchor, "evidence_type": evidence_type})


def _latest(db: Session, binding_key: str):
    rows = db.execute(
        select(Quant2CorpActionEvidenceBinding).where(
            Quant2CorpActionEvidenceBinding.binding_key == binding_key)
        .order_by(Quant2CorpActionEvidenceBinding.version_seq)
    ).scalars().all()
    return rows[-1] if rows else None, rows


def register_binding(db: Session, *, corp_action_version_id: str,
                     evidence_type: str, institution_code: str,
                     institution_name: str | None = None,
                     announcement_no: str | None = None,
                     source_url: str,
                     original_bytes: bytes | None = None,
                     declared_sha256: str | None = None,
                     published_at: datetime | None = None,
                     published_evidence: str | None = None,
                     claimed_first_observed_at: datetime | None = None,
                     revision_of_id: str | None = None,
                     submitter_context: AuthenticatedPrincipal | None = None,
                     enabled: bool | None = None, _clock=None) -> dict:
    """Register one evidence binding (PENDING). Never grants
    admission; official-source binding is structural (institution +
    exact domain + official evidence type), not a review outcome."""
    _require_enabled(enabled)
    if not isinstance(submitter_context, AuthenticatedPrincipal):
        raise ValueError("submitter_not_authenticated")
    submitter_context.require_authenticated()
    submitted_by = submitter_context.principal_id
    if evidence_type not in EVIDENCE_TYPES:
        raise ValueError("evidence_type_unregistered")
    event = db.get(Quant2CorporateActionVersion,
                   corp_action_version_id or "")
    if event is None:
        raise ValueError("corp_action_version_not_found")
    market, code = parse_stock_identity(event.security_id)
    if market not in ("CN_SH", "CN_SZ", "CN_BJ"):
        raise ValueError("c06_market_unsupported")
    source_url = _text(source_url, "source_url")
    source_url, host = _validate_url(source_url)
    announcement_no = _text(announcement_no, "announcement_no",
                            required=False)
    if evidence_type == "ORIGINAL_DOCUMENT" and not announcement_no:
        raise ValueError("original_document_announcement_no_required")
    official = evidence_type in OFFICIAL_EVIDENCE_TYPES
    if official:
        inst = INSTITUTIONS.get(institution_code or "")
        if inst is None:
            raise ValueError("institution_not_official_registered")
        if market not in inst["markets"]:
            raise ValueError("institution_market_mismatch")
        if host not in inst["domains"]:
            raise ValueError("url_not_exact_official_domain")
        if institution_name is not None \
                and institution_name.strip() != inst["name"]:
            raise ValueError("institution_name_mismatch")
        institution_name = inst["name"]
    else:
        # Transcription / third-party: never official, and may not
        # borrow an official institution identity to look official.
        if institution_code in INSTITUTIONS:
            raise ValueError(
                "non_official_evidence_cannot_claim_official_institution")
        institution_code = _text(institution_code, "institution_code")
        institution_name = _text(institution_name, "institution_name")
        if institution_name in _OFFICIAL_NAMES:
            raise ValueError(
                "non_official_evidence_cannot_claim_official_institution")
    published_at = _aware_input(published_at, "published_at")
    claimed = _aware_input(claimed_first_observed_at,
                           "claimed_first_observed_at")
    if evidence_type == "DYNAMIC_PAGE_SNAPSHOT" \
            and published_at is not None:
        raise ValueError(
            "dynamic_snapshot_published_at_must_be_unknown")
    if published_at is not None:
        published_evidence = _text(published_evidence,
                                   "published_evidence")
    else:
        published_evidence = _text(published_evidence,
                                   "published_evidence",
                                   required=False)
    sha, byte_length, bytes_present = _hash_bytes(
        original_bytes, declared_sha256)
    now = _server_now(_clock)
    if published_at is not None and published_at > now:
        raise ValueError("published_at_in_future")
    if claimed is not None and claimed > now:
        raise ValueError("claimed_first_observed_in_future")
    if published_at is not None and claimed is not None \
            and claimed < published_at:
        raise ValueError("claimed_first_observed_before_published")
    key = _binding_key(event.id, institution_code, announcement_no,
                       evidence_type, source_url)
    payload = {
        "binding_key": key, "corp_action_version_id": event.id,
        "security_id": event.security_id,
        "event_source_record_id": event.source_record_id,
        "event_raw_payload_hash": event.raw_payload_hash,
        "evidence_type": evidence_type,
        "institution_code": institution_code,
        "institution_name": institution_name,
        "announcement_no": announcement_no,
        "source_url": source_url, "source_host": host,
        "original_sha256": sha,
        "official_source_bound": official,
        "published_at": published_at.isoformat() if published_at else None,
        "published_evidence": published_evidence}
    payload_hash = _canonical_hash(payload)
    latest, rows = _latest(db, key)
    if latest is not None and latest.payload_hash == payload_hash:
        return {**binding_out(latest), "created": False}
    if latest is None:
        if revision_of_id is not None:
            raise ValueError("revision_predecessor_missing")
        seq = 1
    else:
        if revision_of_id != latest.id:
            raise ValueError(
                "binding_revision_required:point_revision_of_at_latest")
        seq = latest.version_seq + 1
    row = Quant2CorpActionEvidenceBinding(
        binding_key=key, version_seq=seq,
        revision_of_id=revision_of_id,
        corp_action_version_id=event.id,
        security_id=event.security_id, market=market, code=code,
        event_source_record_id=event.source_record_id,
        event_raw_payload_hash=event.raw_payload_hash,
        evidence_type=evidence_type,
        institution_code=institution_code,
        institution_name=institution_name,
        announcement_no=announcement_no, source_url=source_url,
        source_host=host, original_sha256=sha,
        original_byte_length=byte_length, bytes_present=bytes_present,
        official_source_bound=official, published_at=published_at,
        published_evidence=published_evidence,
        claimed_first_observed_at=claimed, first_observed_at=now,
        submitted_by=submitted_by, review_status="PENDING",
        available_at=None, admissible=False,
        formal_research_eligible=False, payload_hash=payload_hash,
        detail={"rule_version": RULE_VERSION,
                "authenticity": "ORIGINAL_BYTES_MATCH" if bytes_present
                else "UNVERIFIED_HASH_STRING_ONLY"})
    db.add(row)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ValueError("binding_concurrent_conflict_retry") from None
    except Exception:
        db.rollback()
        raise
    return {**binding_out(row), "created": True}


def review_binding(db: Session, binding_id: str, *, decision: str,
                   original_bytes: bytes | None = None,
                   note: str | None = None,
                   reviewer_context: AuthenticatedPrincipal | None = None,
                   enabled: bool | None = None, _clock=None) -> dict:
    """PENDING -> VERIFIED/REJECTED by a distinct reviewer.

    VERIFIED requires re-presented bytes matching the registered
    SHA256 (tamper check); it records review only -- admissible
    stays False and transcription/third-party never gains official
    binding. Repeat of the same decision by the same reviewer is
    idempotent; any other second decision conflicts."""
    _require_enabled(enabled)
    if decision not in ("VERIFIED", "REJECTED"):
        raise ValueError("review_decision_invalid")
    if not isinstance(reviewer_context, AuthenticatedPrincipal):
        raise ValueError(
            "reviewer_context_must_be_authenticated_principal")
    reviewer_context.require_reviewer()
    reviewed_by = reviewer_context.principal_id
    row = db.get(Quant2CorpActionEvidenceBinding, binding_id or "")
    if row is None:
        raise ValueError("binding_not_found")
    if normalize_principal_id(reviewed_by) == \
            normalize_principal_id(row.submitted_by):
        raise ValueError("reviewer_must_differ_from_submitter")
    if row.review_status != "PENDING":
        if row.review_status == decision \
                and row.reviewed_by == reviewed_by:
            return {**binding_out(row), "created": False}
        raise ValueError("evidence_review_conflict")
    if decision == "VERIFIED":
        if original_bytes is None:
            raise ValueError(
                "review_verified_requires_original_bytes")
        digest, byte_length, _ = _hash_bytes(
            original_bytes, row.original_sha256)
        if row.original_byte_length is not None \
                and byte_length != row.original_byte_length:
            raise ValueError("original_byte_length_mismatch_tampered")
        row.bytes_present = True
        if row.original_byte_length is None:
            row.original_byte_length = byte_length
        row.detail = {**(row.detail or {}),
                      "authenticity": "ORIGINAL_BYTES_MATCH"}
    now = _server_now(_clock)
    first = _aware_stored(row.first_observed_at)
    if now < first:
        raise ValueError("reviewed_before_first_observed")
    row.review_status = decision
    row.reviewed_by = reviewed_by
    row.reviewed_at = now
    row.review_note = _text(note, "review_note", required=False)
    row.available_at = max(first, now) if decision == "VERIFIED" else None
    # Admission is never granted at this layer, whatever the review.
    row.admissible = False
    row.formal_research_eligible = False
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ValueError("binding_concurrent_conflict_retry") from None
    except Exception:
        db.rollback()
        raise
    return {**binding_out(row), "created": True}


def _metadata_ok(row) -> bool:
    """Re-validate a stored row (direct-SQL forgery must not read
    back as metadata-valid / official-bound)."""
    if row.evidence_type not in EVIDENCE_TYPES:
        return False
    if not _SHA256.match(row.original_sha256 or ""):
        return False
    try:
        _, host = _validate_url(row.source_url or "")
    except ValueError:
        return False
    if host != row.source_host:
        return False
    if row.evidence_type in OFFICIAL_EVIDENCE_TYPES:
        inst = INSTITUTIONS.get(row.institution_code or "")
        return bool(inst and row.market in inst["markets"]
                    and host in inst["domains"]
                    and row.institution_name == inst["name"]
                    and row.official_source_bound)
    return not row.official_source_bound \
        and row.institution_code not in INSTITUTIONS \
        and row.institution_name not in _OFFICIAL_NAMES


def binding_out(row: Quant2CorpActionEvidenceBinding) -> dict:
    avail = _aware_stored(row.available_at)
    return {
        "id": row.id, "binding_key": row.binding_key,
        "version_seq": row.version_seq,
        "revision_of_id": row.revision_of_id,
        "corp_action_version_id": row.corp_action_version_id,
        "security_id": row.security_id,
        "event_source_record_id": row.event_source_record_id,
        "event_raw_payload_hash": row.event_raw_payload_hash,
        "evidence_type": row.evidence_type,
        "institution_code": row.institution_code,
        "institution_name": row.institution_name,
        "announcement_no": row.announcement_no,
        "source_url": row.source_url, "source_host": row.source_host,
        "original_sha256": row.original_sha256,
        "original_byte_length": row.original_byte_length,
        "bytes_present": bool(row.bytes_present),
        "official_source_bound": bool(row.official_source_bound) and _metadata_ok(row),
        "published_at": _aware_stored(row.published_at).isoformat()
        if row.published_at else None,
        "published_evidence": row.published_evidence,
        "claimed_first_observed_at":
            _aware_stored(row.claimed_first_observed_at).isoformat()
            if row.claimed_first_observed_at else None,
        "first_observed_at":
            _aware_stored(row.first_observed_at).isoformat(),
        "submitted_by": row.submitted_by,
        "review_status": row.review_status,
        "reviewed_by": row.reviewed_by,
        "reviewed_at": _aware_stored(row.reviewed_at).isoformat()
        if row.reviewed_at else None,
        "available_at": avail.isoformat() if avail else None,
        "admissible": False, "formal_research_eligible": False,
        "authority_admitted": False,
        "qualification": {
            "METADATA_VALID": _metadata_ok(row),
            "OFFICIAL_SOURCE_BOUND": bool(row.official_source_bound)
            and _metadata_ok(row),
            "REVIEW_RECORDED": row.review_status in
            ("VERIFIED", "REJECTED"),
            "AUTHORITY_ADMITTED": False,
            "FORMAL_RESEARCH_ELIGIBLE": False},
        "payload_hash": row.payload_hash,
        "rule_version": RULE_VERSION}


def list_bindings(db: Session, security_id: str, *,
                  cutoff: datetime | None = None,
                  enabled: bool | None = None) -> dict:
    """Bindings for one security. With a cutoff, PIT visibility is
    strict: only VERIFIED bindings with available_at < cutoff (and
    first_observed_at < cutoff) are visible; PENDING/REJECTED and
    future-reviewed bindings never leak into a historical view."""
    if not _enabled(enabled):
        return {"status": "BLOCKED", "reason": "c06_disabled",
                "security_id": security_id, "items": [],
                "admissible": False, "formal_research_eligible": False}
    _market, _code = parse_stock_identity(security_id)
    security_id = f"{_market}:{_code}"
    rows = db.execute(
        select(Quant2CorpActionEvidenceBinding).where(
            Quant2CorpActionEvidenceBinding.security_id == security_id)
        .order_by(Quant2CorpActionEvidenceBinding.binding_key,
                  Quant2CorpActionEvidenceBinding.version_seq)
    ).scalars().all()
    if cutoff is not None:
        cutoff = _aware_input(cutoff, "cutoff")
        visible = [r for r in rows
                   if r.review_status == "VERIFIED" and _metadata_ok(r)
                   and _aware_stored(r.available_at) is not None
                   and _aware_stored(r.available_at) < cutoff
                   and _aware_stored(r.first_observed_at) < cutoff]
        # PIT selection: per binding chain only the highest version
        # visible at the cutoff; superseded versions stay in the
        # audit list (no cutoff) but never compete in a PIT view.
        best: dict[str, object] = {}
        for r in visible:
            if r.binding_key not in best or \
                    r.version_seq > best[r.binding_key].version_seq:
                best[r.binding_key] = r
        rows = [best[k] for k in sorted(best)]
    return {"status": "OK", "security_id": security_id,
            "items": [binding_out(r) for r in rows],
            "admissible": False, "formal_research_eligible": False,
            "rule_version": RULE_VERSION}


def sample_status(db: Session, *, enabled: bool | None = None) -> dict:
    """Three-sample framework state. No official original has been
    obtained for any sample yet, so each stays PENDING/BLOCKED with
    announcement_no / sha256 None unless a real binding row exists
    in this database. Nothing is seeded or fabricated."""
    items = []
    for sample in SAMPLES:
        rows = []
        if _enabled(enabled):
            rows = db.execute(
                select(Quant2CorpActionEvidenceBinding).where(
                    Quant2CorpActionEvidenceBinding.security_id
                    == sample["security_id"])).scalars().all()
        verified_official = [r for r in rows
                             if r.review_status == "VERIFIED" and _metadata_ok(r)
                             and r.official_source_bound and _metadata_ok(r)]
        items.append({
            **sample,
            "official_original_status":
                "REVIEW_VERIFIED_PENDING_ADMISSION"
                if verified_official else "PENDING",
            "admission_status": "BLOCKED",
            "announcement_no": verified_official[0].announcement_no
            if verified_official else None,
            "original_sha256": verified_official[0].original_sha256
            if verified_official else None,
            "binding_count": len(rows),
            "admissible": False, "formal_research_eligible": False})
    return {"status": "PARTIAL" if _enabled(enabled) else "BLOCKED",
            "c06_enabled": _enabled(enabled), "items": items,
            "admissible": False, "formal_research_eligible": False,
            "formal_research_status": "BLOCKED", "model_weight": 0,
            "rule_version": RULE_VERSION}
