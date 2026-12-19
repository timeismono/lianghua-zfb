"""D02-B-C01 unified server-side research gate (P0 enforcement).

Single contract for every research consumer. Categories:

- RAW_BROWSE / QUALITY_DIAGNOSTIC / HISTORICAL_ARCHIVE: allowed reads.
  They never carry formal eligibility and never feed ranking, factor,
  backtest or model inputs.
- FORMAL_SCREENING_RANKING_FACTOR / FORMAL_BACKTEST_MODEL: BLOCKED.
  Enforcement lives in the service layer (not routes/frontend), so
  direct calls, queued/background jobs, cached or persisted legacy
  results and forged client parameters cannot bypass it. No client
  parameter, boolean, administrator identity, feature switch or cache
  state is consulted when deciding formal eligibility: the global
  formal-research gate is closed until a future owner-approved stage
  reopens it with versioned PIT + B05 evidence + B06 section audit.

``research_input_eligible`` (B06 section audit, local) is distinct
from ``formal_research_eligible`` (global): a locally passing section
never releases the global BLOCKED gate.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone

from app.config import settings

RULE_VERSION = "d02-b-c01-v1"

RAW_BROWSE = "RAW_BROWSE"
QUALITY_DIAGNOSTIC = "QUALITY_DIAGNOSTIC"
HISTORICAL_ARCHIVE = "HISTORICAL_ARCHIVE"
FORMAL_SCREENING_RANKING_FACTOR = "FORMAL_SCREENING_RANKING_FACTOR"
FORMAL_BACKTEST_MODEL = "FORMAL_BACKTEST_MODEL"
FORMAL_CATEGORIES = frozenset(
    {FORMAL_SCREENING_RANKING_FACTOR, FORMAL_BACKTEST_MODEL})
ALLOWED_CATEGORIES = frozenset(
    {RAW_BROWSE, QUALITY_DIAGNOSTIC, HISTORICAL_ARCHIVE})

ARCHIVE_STATUS = "LEGACY_UNVERIFIED"
ARCHIVE_STATUS_ALT = "ARCHIVED_CONDITIONAL"

# Global gate state (owner rulings through D02-B closure audit).
GLOBAL_GATES = {
    "RESEARCH_CHAIN_ENFORCEMENT": "PASS_PENDING_OWNER_ACCEPTANCE",
    "FORMAL_RESEARCH": "BLOCKED",
    "CROSS_SOURCE_VERIFIED": "BLOCKED",
    "FACTOR_HISTORICAL_PIT": "BLOCKED",
    "A03_ML": "BLOCKED",
    "LIVE_TRADING": "BLOCKED",
    "AUTHORITATIVE_CALENDAR": "UNKNOWN",
    "DATA_COVERAGE": "PARTIAL",
}

GLOBAL_REASON_CODES = (
    "FORMAL_RESEARCH_BLOCKED",
    "CROSS_SOURCE_VERIFIED_BLOCKED",
    "FACTOR_HISTORICAL_PIT_BLOCKED",
    "AUTHORITATIVE_CALENDAR_UNKNOWN",
    "DATA_COVERAGE_PARTIAL",
    "LEGACY_PIT_UNVERIFIED",
)


class ResearchGateBlocked(Exception):
    """Formal research consumption refused by the server-side gate."""

    def __init__(self, gate: dict):
        self.gate = gate
        super().__init__(
            "research gate BLOCKED: "
            + ",".join(gate.get("reason_codes") or []))


def _iso(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        aware = value if value.tzinfo else value.replace(
            tzinfo=timezone.utc)
        return aware.astimezone(timezone.utc).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def gate_payload(category: str, *, cutoff=None, reason_codes=(),
                 data_snapshot_hash=None, evidence=None,
                 research_input_eligible=False) -> dict:
    """Uniform gate contract returned by every gated entry point."""
    formal = category in FORMAL_CATEGORIES
    codes = list(dict.fromkeys(
        list(reason_codes)
        + (list(GLOBAL_REASON_CODES) if formal else [])))
    return {
        "gate_status": "BLOCKED" if formal else "ALLOWED_NON_FORMAL",
        "category": category,
        "eligible": False,
        "formal_research_eligible": False,
        "research_input_eligible": bool(research_input_eligible)
        and not formal,
        "reason_codes": codes,
        "data_snapshot_hash": data_snapshot_hash,
        "cutoff": _iso(cutoff),
        "evidence": evidence or {},
        "rule_version": RULE_VERSION,
        "global_gates": dict(GLOBAL_GATES),
    }


def require_formal(category: str, *, cutoff=None, reason_codes=(),
                   data_snapshot_hash=None, evidence=None) -> None:
    """Hard-block a formal entry point. Always raises while the global
    formal gate is BLOCKED; identity/switches/params are never read."""
    if category not in FORMAL_CATEGORIES:
        raise ValueError(f"not a formal category: {category}")
    raise ResearchGateBlocked(gate_payload(
        category, cutoff=cutoff, reason_codes=reason_codes,
        data_snapshot_hash=data_snapshot_hash, evidence=evidence))


def archive_payload(category: str = HISTORICAL_ARCHIVE, *,
                    cutoff=None, run_id=None, kind=None,
                    data_snapshot_hash=None) -> dict:
    """Label for a persisted legacy result: audit metadata only, never
    a formal ranking / model input / research result / forecast."""
    payload = gate_payload(
        category, cutoff=cutoff,
        reason_codes=("LEGACY_RESULT_ARCHIVED",),
        data_snapshot_hash=data_snapshot_hash,
        evidence={"run_id": run_id, "kind": kind})
    payload.update({
        "archive_status": ARCHIVE_STATUS,
        "archive_status_alt": ARCHIVE_STATUS_ALT,
        "formal_use": "PROHIBITED",
    })
    return payload


def snapshot_hash(parts) -> str:
    canonical = json.dumps(parts, sort_keys=True,
                           separators=(",", ":"), ensure_ascii=False,
                           default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def evaluate_section_evidence(db, domain: str, record_ids, cutoff,
                              *, config=None) -> dict:
    """Reuse B06 section audit (+ its B05 evidence validation) and map
    it onto the C01 contract. Local research-input eligibility is
    reported separately and never upgrades formal eligibility."""
    from . import quality_governance_service as quality

    audit = quality.audit_section_by_ids(
        db, domain, list(record_ids), cutoff, config)
    summary = audit.get("summary") or {}
    local = bool(summary.get("research_input_eligible"))
    codes = []
    if audit.get("status") == "FAIL":
        codes.append("SECTION_AUDIT_FAIL")
    if not local:
        codes.append("RESEARCH_INPUT_INELIGIBLE")
    payload = gate_payload(
        FORMAL_SCREENING_RANKING_FACTOR, cutoff=cutoff,
        reason_codes=codes,
        data_snapshot_hash=audit.get("input_hash"),
        evidence={
            "domain": domain,
            "section_status": audit.get("status"),
            "claimed_record_ids": audit.get("claimed_record_ids"),
            "research_input_record_ids":
                summary.get("research_input_record_ids") or [],
            "b06_rule_version": quality.RULE_VERSION,
        })
    # Local B06 result is visible for diagnosis but the formal gate
    # stays BLOCKED even when the section locally passes.
    payload["research_input_eligible"] = local
    payload["section_audit"] = {
        "status": audit.get("status"),
        "summary": summary,
        "issues": audit.get("issues"),
        "classifications": audit.get("classifications"),
        "input_hash": audit.get("input_hash"),
    }
    return payload


# --- operator allowlists (reuse B05/B06; empty = nobody) ------------
def operator_usernames() -> set[str]:
    """Union of the B05/B06 operator allowlists. Fail-closed: an empty
    union authorises nobody, including any administrator account."""
    names: set[str] = set()
    for raw in (settings.cross_source_operator_usernames,
                settings.quality_operator_usernames):
        names.update(u.strip() for u in (raw or "").split(",")
                     if u.strip())
    return names


def is_operator(username: str | None) -> bool:
    return bool(username) and username in operator_usernames()
