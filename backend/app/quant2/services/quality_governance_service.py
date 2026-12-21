"""D02-B06 data-quality gates & coverage governance (R1 rework).

One unified evaluation (`evaluate_records`) is the single consumer
mechanism for quality checks AND coverage reporting, so a record can
never be "valid" in one place and invalid in the other. Three modes
are strictly separated (P0-3):

- ``census``  : whole-table quality census. Future versions merely
  existing in storage are counted, never treated as leakage.
- ``pit``     : quality check at a historical cutoff. Versions are
  first selected with strict ``available_at < cutoff``; future rows
  cannot influence missing/stale/anomaly/duplicate/coverage results.
- ``section`` : leakage audit of an actual research input section.
  Any ineligible row claimed into the section fails the whole batch.

Raw rows are never rewritten, NULL is never zero-filled, and a manual
adjudication can never grant formal-research eligibility.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Quant2CorporateActionVersion, Quant2CrossSourceEvidence,
    Quant2DataQuality, Quant2EtfDailyVersion,
    Quant2FundDividend, Quant2FundDividendCollectionRun,
    Quant2FundNavVersion,
    Quant2IndexDailyVersion,
    Quant2QualityAdjudication, Quant2QualityRuleVersion,
    Quant2QualityRun, Quant2StockAdjustFactor,
    Quant2StockDailyVersion, Quant2SyncRun, Quant2TradingCalendar,
)

from app.quant2.services import calendar_service as _calendar
from app.quant2.services import corporate_action_service as _corp
from app.quant2.services import cross_source_service as _b05
from app.quant2.services import fund_foundation_service as _fund

RULE_VERSION = "b06-v1"
EXPLAINABLE_MISSING = {"SUSPENDED", "NOT_LISTED", "NOT_DISCLOSED",
                       "COLLECTION_FAILED", "NON_TRADING_DAY"}
# domain -> (model, subject attr, business-date attr, required fields,
#            default stale days, price fields)
DOMAINS = {
    "fund_nav": (Quant2FundNavVersion, "fund_code", "nav_date",
                 ("unit_nav",), 14, ("unit_nav",)),
    "index_daily": (Quant2IndexDailyVersion, "index_id", "trade_date",
                    ("close",), 7, ("open", "high", "low", "close")),
    "etf_daily": (Quant2EtfDailyVersion, "etf_security_id", "trade_date",
                  ("close",), 7, ("open", "high", "low", "close")),
    "stock_daily": (Quant2StockDailyVersion, "security_id", "trade_date",
                    ("close",), 7, ("open", "high", "low", "close")),
    "adjust_factor": (Quant2StockAdjustFactor, "security_id",
                      "effective_date", ("factor",), 400, ()),
    "corporate_action": (Quant2CorporateActionVersion, "security_id",
                         "ex_date", ("event_type",), 400, ()),
    "cross_source_evidence": (Quant2CrossSourceEvidence, "security_id",
                              None, ("result_status",), 30, ()),
}
UNBUILT_DOMAINS = {"commodity_contract": "MISSING",
                   "industry_index": "BLOCKED",
                   "historical_constituents": "PARTIAL"}
DEFAULT_CONFIG = {"stale_days": None, "change_pct_limit": "30",
                  "scale_jump_ratio": "3", "backfill_ratio_limit": "0.5",
                  "missing_ratio_limit": "0.2"}
# Frozen A02 rule: fund daily growth beyond 20% must be checked
# against corporate actions / dividend splits, whatever the config.
FUND_GROWTH_CHECK_PCT = Decimal("20")
NUMERIC_FIELDS = ("open", "high", "low", "close", "unit_nav",
                  "accumulated_nav", "daily_growth_pct", "change_pct",
                  "volume", "amount", "factor", "cash_amount",
                  "bonus_ratio", "capitalization_ratio", "split_ratio",
                  "rights_ratio", "rights_price")
NONNEGATIVE_FIELDS = ("volume", "amount", "cash_amount", "bonus_ratio",
                      "capitalization_ratio", "split_ratio",
                      "rights_ratio")
VERIFIED_RESULTS = ("VERIFIED_CURRENT", "VERIFIED_HISTORICAL_PIT")
UNVERIFIED_RESULTS = ("CONFLICTED", "UNRESOLVED", "PENDING_VERIFICATION",
                      "SUPERSEDED")
MODES = ("census", "pit", "section")
_SENTINEL = object()


# ------------------------------------------------------------------
# canonical hashing / config
# ------------------------------------------------------------------
def _canon(obj):
    """Deterministic canonical form (A02 frozen serialization rules):
    sorted keys, Decimal as normalized plain string, datetimes as
    UTC ISO with microseconds, length-safe JSON separators."""
    if obj is None or isinstance(obj, (bool, int, str)):
        return obj
    if isinstance(obj, Decimal):
        if not obj.is_finite():
            return f"Decimal({obj})"
        return format(obj.normalize(), "f") if obj else "0"
    if isinstance(obj, float):
        return repr(obj)
    if isinstance(obj, datetime):
        dt = obj if obj.tzinfo else obj.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): _canon(obj[k]) for k in sorted(obj, key=str)}
    if isinstance(obj, (list, tuple)):
        return [_canon(v) for v in obj]
    return str(obj)


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(
        _canon(obj), sort_keys=True, separators=(",", ":"),
        ensure_ascii=True).encode()).hexdigest()


def _decimal_config(key, value) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{key} must be a finite number")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{key} must be finite")
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError):
        raise ValueError(f"{key} must be a finite number") from None
    if not d.is_finite():
        raise ValueError(f"{key} must be finite")
    return d


def validate_config(cfg: dict) -> dict:
    """Strict type / finiteness / range validation. Returns the
    canonical config (Decimal values as normalized strings) so equal
    configs always hash identically."""
    if cfg is None:
        cfg = {}
    if not isinstance(cfg, dict):
        raise ValueError("quality config must be an object")
    out = dict(DEFAULT_CONFIG)
    for k, v in cfg.items():
        if k not in DEFAULT_CONFIG:
            raise ValueError(f"unknown quality config key: {k}")
        out[k] = v
    sd = out["stale_days"]
    if sd is not None:
        if isinstance(sd, bool) or not isinstance(sd, int):
            raise ValueError("stale_days must be an integer")
        if not 0 <= sd <= 3650:
            raise ValueError("stale_days must be within [0,3650]")
    limits = {"change_pct_limit": (Decimal(0), Decimal(10000), False),
              "scale_jump_ratio": (Decimal(1), Decimal(1000), False),
              "backfill_ratio_limit": (Decimal(0), Decimal(1), True),
              "missing_ratio_limit": (Decimal(0), Decimal(1), True)}
    for k, (lo, hi, inclusive_lo) in limits.items():
        d = _decimal_config(k, out[k])
        if d > hi or d < lo or (d == lo and not inclusive_lo):
            raise ValueError(f"{k} out of range ({lo},{hi}]")
        out[k] = format(d.normalize(), "f") if d else "0"
    return out


def _aware(dt):
    if dt is None:
        return None
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _safe_decimal(value):
    """(Decimal|None, error|None). Never raises: NaN/Infinity/bool/
    unparseable inputs are quality issues, not crashes (P0-6)."""
    if value is None:
        return None, None
    if isinstance(value, bool):
        return None, "boolean is not numeric"
    if isinstance(value, float) and not math.isfinite(value):
        return None, "non-finite float"
    try:
        d = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None, "unparseable numeric"
    if not d.is_finite():
        return None, "non-finite Decimal (NaN/Infinity)"
    return d, None


def _issue(cat, key, status, detail, scope="domain", **extra):
    # scope separates whole-table (domain/unclaimed) quality problems
    # from problems of the actually claimed research section; only
    # the latter may fail a section audit (R3-P1 gate consistency).
    return {"category": cat, "entity_key": str(key), "status": status,
            "detail": detail, "scope": scope, **extra}


# ------------------------------------------------------------------
# unified evaluation
# ------------------------------------------------------------------
def _logical_key(domain, r):
    if r.get("logical_key"):
        return str(r["logical_key"])
    return str(r.get("entity_key") or "")


def _identity(r):
    return (r.get("source"), r.get("source_record_id"),
            "" if r.get("version") is None else str(r.get("version")))


def _record_content_hash(r):
    return _hash({k: v for k, v in r.items()
                  if not k.startswith("_") and k != "record_id"})


def _record_sort_key(r):
    avail = _aware(r.get("available_at"))
    return (_logical_key("", r), str(r.get("source") or ""),
            str(r.get("source_record_id") or ""),
            str(r.get("version") or ""), str(r.get("record_id") or ""),
            str(r.get("raw_payload_hash") or ""),
            avail.isoformat() if avail else "",
            _record_content_hash(r))


_HEX64 = re.compile(r"^[0-9a-f]{64}$")


# An event explains an anomaly only when the theoretical ex-event
# move is numerically comparable to the observed move. Market drift
# on the same day is tolerated up to this many percentage points;
# a token dividend/split can never explain a 25% jump, and an event
# implying -90% cannot explain -25% either.
EXPLANATION_TOLERANCE_PP = Decimal("10")


def _explanation_valid(r, cutoff) -> bool:
    """An anomaly is explained ONLY by structured, verifiable
    evidence bound to this record's identity, business date and PIT
    cutoff (R3 P0-4, R3-P1): the DB adapter attaches this object
    only from the PIT-selected effective version (dividends_pit /
    events_pit), never from the first matching row, a superseded
    version, a CANCELLED/unimplemented event, or a boolean/free-text
    claim. The theoretical event move must numerically correspond
    to the observed move; anything less stays pending/isolated."""
    ev = r.get("anomaly_explanation")
    if not isinstance(ev, dict):
        return False
    if ev.get("kind") not in ("FUND_DIVIDEND", "CORPORATE_ACTION"):
        return False
    if str(ev.get("subject")) != str(r.get("subject")):
        return False
    ev_date = ev.get("business_date")
    if isinstance(ev_date, str):
        try:
            ev_date = date.fromisoformat(ev_date)
        except ValueError:
            return False
    if ev_date is None or ev_date != r.get("business_date"):
        return False
    avail = _aware(ev.get("available_at"))
    if avail is None or avail >= cutoff:
        return False
    if ev.get("basis_level") not in ("A", "B"):
        return False
    if ev.get("verification_status") != "VERIFIED":
        return False
    if ev.get("quality_status") not in ("PASS", "WARNING"):
        return False
    if ev.get("event_status") != "IMPLEMENTED":
        return False
    if not ev.get("record_id") or not ev.get("source") \
            or not ev.get("source_record_id") \
            or not ev.get("version") or not ev.get("selection_basis"):
        return False
    if not _HEX64.match(str(ev.get("raw_payload_hash") or "")):
        return False
    actual_raw = r.get("daily_growth_pct") \
        if ev["kind"] == "FUND_DIVIDEND" else r.get("change_pct")
    actual, err = _safe_decimal(actual_raw)
    claimed_actual, err2 = _safe_decimal(ev.get("actual_change_pct"))
    theoretical, err3 = _safe_decimal(ev.get("theoretical_change_pct"))
    if actual is None or err or claimed_actual is None or err2 \
            or theoretical is None or err3:
        return False
    if abs(claimed_actual - actual) > Decimal("0.0001"):
        return False
    # R3-P2: the prior price must be an INDEPENDENT PIT-effective
    # record (identity/version/hash/time bound), never back-derived
    # from the very change_pct under verification
    # (prev = current / (1 + change) is self-proof). The theoretical
    # move is recomputed here from that prior price and the event
    # terms; a merely claimed theoretical value proves nothing.
    # Without a reliable prior baseline the anomaly stays pending.
    prior_date = ev.get("prior_business_date")
    if isinstance(prior_date, str):
        try:
            prior_date = date.fromisoformat(prior_date)
        except ValueError:
            return False
    prior_avail = _aware(ev.get("prior_available_at"))
    prior_price, perr = _safe_decimal(ev.get("prior_price"))
    current_price, cerr = _safe_decimal(
        r.get("unit_nav") if ev["kind"] == "FUND_DIVIDEND"
        else r.get("close"))
    claimed_current, cerr2 = _safe_decimal(ev.get("current_price"))
    if prior_date is None or prior_date >= r.get("business_date") \
            or prior_avail is None or prior_avail >= cutoff \
            or prior_price is None or perr or prior_price <= 0 \
            or current_price is None or cerr or current_price <= 0 \
            or claimed_current is None or cerr2 \
            or abs(claimed_current - current_price) > Decimal("0.000001") \
            or ev.get("prior_basis_level") not in ("A", "B") \
            or ev.get("prior_quality_status") not in ("PASS", "WARNING") \
            or not ev.get("prior_record_id") \
            or not ev.get("prior_source") \
            or not ev.get("prior_source_record_id") \
            or not ev.get("prior_version") \
            or not ev.get("price_basis") \
            or not _HEX64.match(str(
                ev.get("prior_raw_payload_hash") or "")):
        return False
    # Observed price return on the stated basis must correspond to
    # the reported percentage; otherwise the percentage and the
    # prices disagree and neither can certify the other.
    observed = (current_price / prior_price - 1) * 100
    if abs(actual - observed) > EXPLANATION_TOLERANCE_PP:
        return False
    cash, cash_err = _safe_decimal(ev.get("cash_per_share"))
    if cash is None or cash_err or cash < 0:
        return False
    if ev["kind"] == "FUND_DIVIDEND":
        factor, ferr = _safe_decimal(ev.get("share_conversion_factor"))
        if factor is None or ferr or factor <= 0:
            return False
        recomputed = ((prior_price - cash) / factor / prior_price
                      - 1) * 100
    else:
        share, serr = _safe_decimal(ev.get("share_ratio"))
        if share is None or serr or share < 0:
            return False
        rights_q, qerr = _safe_decimal(ev.get("rights_ratio"))
        rights_k, kerr = _safe_decimal(ev.get("rights_price"))
        if (rights_q is None) != (rights_k is None) or qerr or kerr:
            return False
        if rights_q is not None and (rights_q < 0 or rights_k < 0):
            return False
        denom = 1 + share + (rights_q or Decimal(0))
        if denom <= 0:
            return False
        ref_price = (prior_price - cash
                     + (rights_k or Decimal(0))
                     * (rights_q or Decimal(0))) / denom
        if ref_price < 0:
            return False
        recomputed = (ref_price / prior_price - 1) * 100
    if abs(theoretical - recomputed) > Decimal("0.0001"):
        return False
    return abs(actual - recomputed) <= EXPLANATION_TOLERANCE_PP


# Each missing reason admits exactly one evidence kind; an unrelated
# evidence type can never explain another reason (R3-P1).
_MISSING_REASON_KIND = {
    "NON_TRADING_DAY": "TRADING_CALENDAR",
    "SUSPENDED": "SUSPENSION",
    "COLLECTION_FAILED": "COLLECTION",
    "NOT_DISCLOSED": "DISCLOSURE",
    "NOT_LISTED": "LISTING",
}


def _missing_evidence_valid(key, reason, ev, cutoff) -> bool:
    """Explainable missing needs structured evidence of the exact
    kind for the reason, bound to the exact subject + business date
    segments of the expected key (never substring matching),
    PIT-visible and verified. DB entry points additionally replace
    the claim with the canonical DB-verified evidence (or an
    invalid_claim marker); unsupported reasons stay UNKNOWN."""
    if not isinstance(ev, dict) or reason not in EXPLAINABLE_MISSING:
        return False
    if reason == "NOT_LISTED":
        # R3-P2: no independent inception/listing-date evidence with
        # PIT version/hash exists in this system (profile valid_from
        # is an SCD effective date, quant2_funds.established_on has
        # no PIT identity); automatic verification is closed and the
        # reason stays UNKNOWN, never inferred.
        return False
    if ev.get("kind") != _MISSING_REASON_KIND[reason]:
        return False
    if str(ev.get("entity_key")) != str(key):
        return False
    if ev.get("reason") != reason:
        return False
    subject = ev.get("subject")
    ev_date = ev.get("business_date")
    if isinstance(ev_date, str):
        try:
            ev_date = date.fromisoformat(ev_date)
        except ValueError:
            return False
    if not subject or ev_date is None:
        return False
    exact = f"{subject}:{ev_date.isoformat()}"
    if str(key) != exact and not str(key).startswith(exact + ":"):
        return False
    avail = _aware(ev.get("available_at"))
    if avail is None or avail >= cutoff:
        return False
    if ev.get("basis_level") not in ("A", "B"):
        return False
    if ev.get("verification_status") != "VERIFIED":
        return False
    if ev.get("quality_status") not in ("PASS", "WARNING"):
        return False
    if not ev.get("record_id") or not ev.get("source") \
            or not ev.get("source_record_id") \
            or not ev.get("selection_basis"):
        return False
    return bool(_HEX64.match(str(ev.get("raw_payload_hash") or "")))


# Quality-relevant metadata: two same-instant rows with identical
# payload hash but differing values here are a metadata conflict,
# never an order-dependent representative pick (R3 P0-5).
_METADATA_FIELDS = (
    "quality_status", "basis_level", "evidence_class",
    "verification_status", "result_status", "currency",
    "volume_unit", "amount_unit", "cash_unit", "ratio_unit",
    "event_type", "available_at_basis", "b05_validation",
    "anomaly_explanation") + NUMERIC_FIELDS


def _metadata_fingerprint(r):
    return _hash({f: r.get(f) for f in _METADATA_FIELDS if f in r})


def evaluate_records(domain: str, records: list[dict], cutoff: datetime,
                     expected_keys: list[str] | None = None,
                     expected_reasons: dict | None = None,
                     config: dict | None = None, mode: str = "pit",
                     rule_version: str = RULE_VERSION,
                     expected_reason_evidence: dict | None = None,
                     audit_claims: dict | None = None) -> dict:
    """Single quality-judgement mechanism. Returns status, issues,
    summary, input_hash and per-record classifications; coverage and
    checks both consume exactly this result."""
    if domain not in DOMAINS:
        raise ValueError(f"unknown data domain: {domain}")
    if mode not in MODES:
        raise ValueError(f"unknown evaluation mode: {mode}")
    cfg = validate_config(config or {})
    cutoff = _aware(cutoff)
    stale_days = cfg["stale_days"]
    if stale_days is None:
        stale_days = DOMAINS[domain][4]
    required = DOMAINS[domain][3]
    price_fields = DOMAINS[domain][5]
    records = [dict(r) for r in records]
    for i, r in enumerate(records):
        # No temporary sequence identity: a missing record_id stays
        # None and ordering/hashing fall back to the content hash,
        # so input order can never change identity or input_hash.
        r.setdefault("record_id", None)
        r["logical_key"] = _logical_key(domain, r)
        r["entity_key"] = r["logical_key"]
        r["_idx"] = i
    # expected_keys: normalized, de-duplicated, identity-validated;
    # duplicates can never change the denominator (R2 P1).
    expected = None
    if expected_keys is not None:
        expected = []
        for k in expected_keys:
            if not isinstance(k, str) or not k.strip():
                raise ValueError("expected_keys must be non-empty "
                                 "business identity strings")
            nk = k.strip()
            if nk not in expected:
                expected.append(nk)

    # --- PIT visibility: strict available_at < cutoff (P0-3) ---
    def visible(r):
        avail = _aware(r.get("available_at"))
        return avail is not None and avail < cutoff

    future = [r for r in records
              if _aware(r.get("available_at")) is not None
              and _aware(r["available_at"]) >= cutoff]
    null_avail = [r for r in records if r.get("available_at") is None]
    claimed = [r for r in records if r.get("in_research_section")]
    claimed_idx = {r["_idx"] for r in claimed}

    def _scope(r=None):
        """Issue scope: in section mode only claimed-record issues
        belong to the section; everything else is an unclaimed
        whole-table problem and must not block a legal section."""
        if mode != "section":
            return "domain"
        return "section" if r is not None and r["_idx"] in claimed_idx \
            else "unclaimed"
    if mode == "census":
        # Whole-storage census (R3 P0-2): future/NULL rows count as
        # raw storage only. Version selection runs on the PIT-visible
        # pool exactly as in pit mode, so a future revision can never
        # cover the historical valid version and census/PIT agree on
        # the historical qualified set at the same cutoff.
        scope = list(records)
        pool = [r for r in records if visible(r)]
    elif mode == "section":
        scope = claimed
        # Selection legitimacy is judged against ALL PIT-visible
        # versions, so claiming a superseded version fails even if
        # the newer version was not itself claimed.
        pool = [r for r in records if visible(r)] + [
            r for r in claimed if not visible(r)]
    else:
        scope = [r for r in records if visible(r)]
        pool = scope

    # --- version selection per (logical_key, source) (P0-5 / H) ---
    # Latest available_at wins; same-instant different payloads are a
    # conflict (none qualifies); same payload repeats are duplicates
    # (kept as raw rows, counted once). Different logical identities
    # are never merged, even with identical payloads. Weak identity
    # (no source_record_id) is never merged and never qualifies.
    # Corporate-action identity resolution (B05-R3): explicit
    # logical_event_id groups first within (subject, source); a
    # plain source_record_id group joins an explicit group only
    # when exactly one explicit identity carries that record id;
    # bridging two explicit ids or sharing only the weak
    # announcement+subtype key is identity-uncertain, never merged.
    if domain == "corporate_action":
        for r in records:
            eid = r.get("explicit_logical_event_id")
            r["logical_key"] = (
                f"corporate_action:{r.get('subject', '')}:"
                f"{r.get('source') or ''}:"
                + (f"explicit:{eid}" if eid else
                   f"srid:{r.get('source_record_id') or ''}"))
            r["entity_key"] = r["logical_key"]
    if domain == "cross_source_evidence":
        for r in records:
            if r.get("subject") and r.get("evidence_data_domain"):
                r["logical_key"] = (
                    f"cross_source_evidence:{r['subject']}:"
                    f"{r['evidence_data_domain']}:{r['logical_key']}")
                r["entity_key"] = r["logical_key"]
    corp_uncertain: dict[int, str] = {}
    corp_group_key: dict[int, tuple] = {}
    if domain == "corporate_action":
        explicit_by_srid: dict[tuple, set] = defaultdict(set)
        for r in pool:
            eid = r.get("explicit_logical_event_id")
            if eid:
                explicit_by_srid[(str(r.get("subject", "")),
                                  str(r.get("source") or ""),
                                  str(r.get("source_record_id") or "")
                                  )].add(str(eid))
        for r in pool:
            subj, src = str(r.get("subject", "")), str(r.get("source") or "")
            eid = r.get("explicit_logical_event_id")
            if r.get("invalid_logical_event_id"):
                corp_uncertain[r["_idx"]] = "INVALID_LOGICAL_EVENT_ID"
            if eid:
                corp_group_key[r["_idx"]] = (subj, src, "explicit", str(eid))
            else:
                ids = explicit_by_srid.get(
                    (subj, src, str(r.get("source_record_id") or "")), set())
                if len(ids) == 1:
                    corp_group_key[r["_idx"]] = (
                        subj, src, "explicit", next(iter(ids)))
                else:
                    corp_group_key[r["_idx"]] = (
                        subj, src, "plain",
                        str(r.get("source_record_id") or ""))
                    if len(ids) > 1:
                        corp_uncertain[r["_idx"]] = \
                            "UNIDENTIFIED_BRIDGE_BETWEEN_EXPLICIT_IDS"
        weak_groups: dict[tuple, set] = defaultdict(set)
        for r in pool:
            wk = r.get("weak_identity_key")
            if wk:
                weak_groups[(str(r.get("subject", "")),
                             str(r.get("source") or ""), str(wk))].add(
                                 corp_group_key[r["_idx"]])
        for gkeys in weak_groups.values():
            if len(gkeys) > 1 and not all(g[2] == "explicit"
                                           for g in gkeys):
                for r in pool:
                    if corp_group_key[r["_idx"]] in gkeys:
                        corp_uncertain.setdefault(
                            r["_idx"], "WEAK_IDENTITY_AMBIGUITY")
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in pool:
        if domain == "corporate_action" and r.get("source_record_id"):
            groups[corp_group_key[r["_idx"]]].append(r)
        elif not r.get("source_record_id"):
            # weak identity: grouped by content, never merged with a
            # different payload, never qualified
            groups[("__weak__", _record_content_hash(r))].append(r)
        else:
            groups[(r["logical_key"], str(r.get("source") or ""))].append(r)
    if domain == "corporate_action":
        # Canonical logical identity per resolved group: a plain
        # old version joining an explicit identity is ONE logical
        # record, not two.
        for gkey, rows in groups.items():
            if len(gkey) == 4:
                canon = (f"corporate_action:{gkey[0]}:{gkey[1]}:"
                         f"{gkey[2]}:{gkey[3]}")
                for r in rows:
                    r["logical_key"] = canon
                    r["entity_key"] = canon
    selected, superseded, duplicates, conflicts = [], [], [], []
    revisions = 0
    invalid_evidence_excluded = 0
    evidence_superseded = 0
    if domain == "cross_source_evidence":
        # R3 P0-1: B05 partition semantics, never generic latest-
        # version selection. Binding-invalid / PIT-invisible evidence
        # is excluded BEFORE aggregation, so it cannot cover valid
        # evidence, create or erase a conflict, or supersede anything.
        # CURRENT and HISTORICAL_PIT evidence for the same business
        # identity are independent scopes and both stay selected;
        # only B05's own supersedes verdict retires a row. This
        # mirrors status_at_cutoff's effective-result counting.
        seen_evidence = set()
        for r in sorted(pool, key=_record_sort_key):
            val = r.get("b05_validation")
            if not isinstance(val, dict) or not val.get("binding_valid") \
                    or not val.get("visible_at_cutoff"):
                invalid_evidence_excluded += 1
                continue
            if val.get("effective_result_status") == "SUPERSEDED":
                evidence_superseded += 1
                superseded.append(r)
                continue
            dedupe_key = (r["logical_key"],
                          val.get("effective_result_status"),
                          r.get("evidence_hash")
                          or r.get("raw_payload_hash"))
            if dedupe_key in seen_evidence:
                duplicates.append(r)
                continue
            seen_evidence.add(dedupe_key)
            selected.append(r)
    else:
        for key in sorted(groups, key=str):
            rows = groups[key]
            rows_sorted = sorted(
                rows, key=lambda r: (
                    _aware(r.get("available_at"))
                    or datetime.min.replace(tzinfo=timezone.utc),
                    str(r.get("version") or ""),
                    str(r.get("record_id")),
                    _record_content_hash(r)))
            # revision / duplicate sequence over visible versions
            prev_payload = _SENTINEL
            for r in rows_sorted:
                payload = r.get("raw_payload_hash")
                if payload == prev_payload:
                    duplicates.append(r)
                elif prev_payload is not _SENTINEL \
                        and payload is not None:
                    revisions += 1
                if payload is not None:
                    prev_payload = payload
            latest_avail = max(
                (_aware(r.get("available_at")) for r in rows_sorted
                 if r.get("available_at") is not None), default=None)
            latest = [r for r in rows_sorted
                      if _aware(r.get("available_at")) == latest_avail] \
                if latest_avail is not None else list(rows_sorted)
            payloads = {r.get("raw_payload_hash") for r in latest}
            # R3 P0-5: identical payload but conflicting quality
            # metadata at the same instant is a conflict; picking a
            # representative by input order is forbidden.
            metadata = {_metadata_fingerprint(r) for r in latest}
            if len(latest) > 1 and (len(payloads) > 1
                                    or len(metadata) > 1):
                conflicts.extend(latest)
                superseded.extend(
                    r for r in rows_sorted if r not in latest)
            else:
                rep = sorted(latest, key=lambda r: (
                    str(r.get("version") or ""),
                    str(r.get("record_id")),
                    _record_content_hash(r)))[0]
                selected.append(rep)
                superseded.extend(
                    r for r in rows_sorted if r is not rep)
    selected_ids = {r["_idx"] for r in selected}
    duplicate_ids = {r["_idx"] for r in duplicates}
    conflict_ids = {r["_idx"] for r in conflicts}

    issues: list[dict] = []

    # --- duplicate / revision / weak-identity issues ---
    for r in scope:
        if not r.get("source_record_id"):
            issues.append(_issue(
                "duplicate", r["logical_key"], "WARNING",
                "weak identity: source_record_id missing; never merged "
                "and never counted valid (B05 strong identity)",
                scope=_scope(r)))
    for r in duplicates:
        issues.append(_issue(
            "duplicate", r["logical_key"], "WARNING",
            "duplicate payload for same business identity; raw row "
            "retained, excluded from valid coverage/calculation",
            scope=_scope(r)))
    for r in conflicts:
        issues.append(_issue(
            "duplicate", r["logical_key"], "INVALID",
            "same-instant conflicting payloads or quality metadata "
            "for same business identity; none qualifies until "
            "governed (representative is never picked by input "
            "order)", scope=_scope(r)))
    if invalid_evidence_excluded:
        issues.append(_issue(
            "anomaly", domain, "WARNING",
            f"{invalid_evidence_excluded} binding-invalid / "
            "PIT-invisible evidence rows excluded before aggregation "
            "(B05 partition); they affect no valid, conflict or "
            "superseded state", scope=_scope()))

    # --- per-selected-record validity (P0-2 / P0-6) ---
    def record_reasons(r):
        reasons = []
        for f in required:
            if r.get(f) is None:
                reasons.append(f"required field null: {f}")
        for f in NUMERIC_FIELDS:
            if f in r and r.get(f) is not None:
                d, err = _safe_decimal(r.get(f))
                if err:
                    reasons.append(f"illegal numeric {f}: {err}")
                elif f in price_fields and d <= 0:
                    reasons.append(f"non-positive price {f}={r.get(f)}")
                elif f == "factor" and d <= 0:
                    reasons.append(f"non-positive factor={r.get(f)}")
                elif f in NONNEGATIVE_FIELDS and d < 0:
                    reasons.append(f"negative {f}={r.get(f)}")
                elif f == "rights_price" and d < 0:
                    reasons.append(f"negative rights_price={r.get(f)}")
        if r.get("quality_status") in ("INVALID", "QUARANTINED"):
            reasons.append(f"quality_status={r['quality_status']}")
        if domain != "cross_source_evidence":
            if r.get("basis_level") not in ("A", "B"):
                reasons.append(
                    f"basis_level={r.get('basis_level') or 'UNKNOWN'} "
                    "not in trusted A/B")
            if r.get("evidence_class") in ("D_UNKNOWN",
                                           "BACKCALC_PRE_LAUNCH"):
                reasons.append(f"evidence_class={r['evidence_class']}")
            if mode == "section" and r["_idx"] in claimed_idx and \
                    r.get("evidence_class") == "BACKFILL_UNVERIFIED":
                # R3 P0-3: unverified backfill never enters the
                # historical qualified set of a claimed section.
                reasons.append("BACKFILL_UNVERIFIED claimed into "
                               "historical research section")
        if not r.get("source_record_id"):
            reasons.append("weak identity")
        if domain == "adjust_factor" and \
                r.get("verification_status") != "VERIFIED":
            reasons.append("adjustment factor not VERIFIED "
                           f"({r.get('verification_status') or 'UNKNOWN'})")
        if domain == "corporate_action":
            if r.get("event_type") in (None, "UNKNOWN"):
                reasons.append("corporate action event_type UNKNOWN")
            if r.get("verification_status") not in (None, "VERIFIED"):
                reasons.append("corporate action not VERIFIED "
                               f"({r.get('verification_status')})")
        if domain == "cross_source_evidence":
            # B06 never grants evidence validity from status strings.
            # Only the sealed B05 complete validation (binding of
            # every record/version/hash/basis/PIT, lineage, B04
            # proof, manifest + evidence hash, supersedes and
            # governance timing) attached by the DB adapter counts;
            # a record without it fails closed.
            val = r.get("b05_validation")
            if not isinstance(val, dict):
                reasons.append("B05 complete evidence validation not "
                               "performed; status strings never grant "
                               "validity")
            else:
                if not val.get("binding_valid"):
                    reasons.append(
                        "B05 binding validation failed: "
                        + "; ".join(val.get("binding_problems") or
                                    ["unknown"]))
                if not val.get("visible_at_cutoff"):
                    reasons.append("B05 evidence not PIT-visible at "
                                   "cutoff")
                eff = val.get("effective_result_status")
                if eff not in VERIFIED_RESULTS:
                    reasons.append(f"B05 effective result {eff} is not "
                                   "valid verification evidence")
                elif mode == "section" and r["_idx"] in claimed_idx \
                        and eff != "VERIFIED_HISTORICAL_PIT":
                    # R3 P0-3: CURRENT evidence can never satisfy a
                    # historical research section.
                    reasons.append("VERIFIED_CURRENT cannot satisfy "
                                   "historical research section")
        if domain == "corporate_action" and r["_idx"] in corp_uncertain:
            reasons.append("corporate-action identity uncertain: "
                           + corp_uncertain[r["_idx"]])
        for uf in ("volume_unit", "amount_unit", "cash_unit",
                   "ratio_unit"):
            if r.get(uf) == "UNKNOWN" and \
                    r.get(uf[:-5]) is not None:
                reasons.append(f"unknown unit isolates field "
                               f"{uf[:-5]} ({uf}=UNKNOWN)")
        # bound evidence / lineage / governance visibility (B05)
        for field in ("evidence_available_at", "lineage_available_at",
                      "governance_available_at"):
            bound = _aware(r.get(field))
            if bound is not None and bound >= cutoff:
                reasons.append(f"{field} not visible at cutoff")
        return reasons

    reasons_by_idx = {r["_idx"]: record_reasons(r) for r in selected}
    pending_by_idx: dict[int, list[str]] = defaultdict(list)

    # --- anomaly issues on selected records (safe numerics) ---
    claimed_ids = {r["_idx"] for r in claimed}
    if mode == "section":
        # R3-P2: claimed records are validated with the necessary
        # PIT historical context -- selected, PIT-visible, unclaimed
        # records of the claimed subjects. Narrowing the declaration
        # to a single day can therefore never bypass the price/NAV
        # scale-jump check against the prior day. Context records
        # are validation context only: their own issues stay
        # scope=unclaimed, they never enter qualified/research
        # input, and a context-only anomaly cannot fail the section.
        claimed_subjects = {str(r.get("subject", "")) for r in claimed}
        context_records = [r for r in selected
                           if r["_idx"] not in claimed_ids
                           and visible(r)
                           and str(r.get("subject", ""))
                           in claimed_subjects]
        anomaly_scope = [r for r in selected
                         if r["_idx"] in claimed_ids] + context_records
    else:
        context_records = []
        anomaly_scope = list(selected)
    by_subject: dict[str, list[dict]] = defaultdict(list)
    for r in anomaly_scope:
        by_subject[str(r.get("subject", ""))].append(r)
        o, h, lo, c = (_safe_decimal(r.get(x))[0]
                       for x in ("open", "high", "low", "close"))
        if None not in (o, h, lo, c) and min(o, h, lo, c) > 0 and not (
                lo <= o <= h and lo <= c <= h):
            issues.append(_issue("anomaly", r["logical_key"], "INVALID",
                                 "OHLC relationship violated",
                                 scope=_scope(r)))
            reasons_by_idx[r["_idx"]].append("OHLC relationship violated")
        cur = r.get("currency")
        if cur is not None and len(str(cur)) != 3:
            issues.append(_issue("anomaly", r["logical_key"], "INVALID",
                                 f"currency anomaly: {cur}",
                                 scope=_scope(r)))
            reasons_by_idx[r["_idx"]].append(f"currency anomaly: {cur}")
        # R3 P0-4: boolean/free-text explanation claims are ignored;
        # only identity/date/PIT-bound verified evidence explains.
        explained = _explanation_valid(r, cutoff)
        if domain == "fund_nav":
            growth, err = _safe_decimal(r.get("daily_growth_pct"))
            if growth is not None and abs(growth) > FUND_GROWTH_CHECK_PCT \
                    and not explained:
                # Frozen 20% line with unverified corporate action:
                # pending adjudication, never fully qualified.
                pending_by_idx[r["_idx"]].append(
                    "fund daily_growth_pct exceeds 20% without "
                    "verified corporate action / dividend split")
                issues.append(_issue(
                    "anomaly", r["logical_key"], "INVALID",
                    f"fund daily_growth_pct {growth} exceeds 20%; "
                    "corporate action / dividend split check required "
                    "(A02 F.1 anomaly isolation); pending adjudication",
                    scope=_scope(r)))
        cp, _ = _safe_decimal(r.get("change_pct"))
        if cp is not None and abs(cp) > Decimal(cfg["change_pct_limit"]) \
                and not explained:
            pending_by_idx[r["_idx"]].append(
                "abnormal change_pct unexplained by implemented, "
                "numerically corresponding corporate action")
            issues.append(_issue(
                "anomaly", r["logical_key"], "INVALID",
                f"abnormal change_pct {cp} unexplained by corporate "
                "action (A02 F.1 anomaly isolation; B04 evidence "
                "required)", scope=_scope(r)))
    # Scale-jump series: same subject AND source (price basis must
    # match), PIT-visible only, close for market domains and
    # unit_nav for fund NAV. In section mode the prior element may
    # be an unclaimed context record; only a jump INTO a claimed
    # record is a section issue.
    series: dict[tuple, list[dict]] = defaultdict(list)
    for r in anomaly_scope:
        if visible(r):
            series[(str(r.get("subject", "")),
                    str(r.get("source") or ""))].append(r)
    for rows in series.values():
        dated = []
        for r in rows:
            price, _ = _safe_decimal(
                r.get("close") if r.get("close") is not None
                else r.get("unit_nav"))
            if price is not None and price > 0 \
                    and r.get("business_date"):
                dated.append((r["business_date"], price, r))
        dated.sort(key=lambda t: (t[0], _record_sort_key(t[2])))
        for (_, p, _), (_, c, cur_r) in zip(dated, dated[1:]):
            # both prices proven positive finite: ratio is safe
            if (c / p > Decimal(cfg["scale_jump_ratio"])
                    or p / c > Decimal(cfg["scale_jump_ratio"])) \
                    and not _explanation_valid(cur_r, cutoff):
                pending_by_idx[cur_r["_idx"]].append(
                    "scale jump unexplained by implemented, "
                    "numerically corresponding corporate action")
                issues.append(_issue(
                    "anomaly", cur_r["logical_key"], "INVALID",
                    "scale jump unexplained (A02 F.1 anomaly "
                    "isolation)", scope=_scope(cur_r)))
    for r in selected:
        for reason in reasons_by_idx[r["_idx"]]:
            cat = "missing" if reason.startswith("required field") \
                else "anomaly"
            issues.append(_issue(cat, r["logical_key"], "INVALID",
                                 reason, scope=_scope(r)))

    # --- stale (P0-4): latest OBSERVED and latest QUALIFIED dates
    # are tracked separately. Recent INVALID / QUARANTINED /
    # unavailable / unverified / conflicted rows never refresh the
    # timeliness of valid coverage; only a record that is itself
    # reason-free, pending-free and PIT-visible at cutoff counts.
    def _ref(r):
        return r.get("stale_ref_date") or r.get("business_date")
    latest_observed: dict[str, object] = {}
    latest_qualified: dict[str, object] = {}
    for subj, rows in by_subject.items():
        obs = [d for d in (_ref(r) for r in rows) if d]
        if obs:
            latest_observed[subj] = max(obs)
        qual = [d for d in (_ref(r) for r in rows
                            if not reasons_by_idx[r["_idx"]]
                            and not pending_by_idx[r["_idx"]]
                            and visible(r)) if d]
        if qual:
            latest_qualified[subj] = max(qual)
    stale_subjects = []
    for subj in by_subject:
        lq = latest_qualified.get(subj)
        if lq is not None and lq < cutoff.date() - timedelta(
                days=int(stale_days)):
            stale_subjects.append(subj)
            issues.append(_issue(
                "stale", subj, "STALE",
                f"latest qualified {lq} older than {stale_days}d at "
                f"cutoff {cutoff.date()} (latest observed "
                f"{latest_observed.get(subj)} does not refresh "
                "valid timeliness)",
                scope="section" if mode == "section" else "domain"))
    stale_set = set(stale_subjects)

    # Qualified = selected, reason-free, not pending adjudication,
    # not stale, and PIT-visible at cutoff in EVERY mode: census
    # future/NULL rows are raw storage only, never valid_at_cutoff.
    qualified = [r for r in selected
                 if not reasons_by_idx[r["_idx"]]
                 and not pending_by_idx[r["_idx"]]
                 and visible(r)
                 and str(r.get("subject", "")) not in stale_set
                 and (mode != "section" or r["_idx"] in claimed_ids)]
    qualified_logical = {r["logical_key"] for r in qualified}

    # --- missing vs expected (future rows cannot fill) ---
    selected_logical = {r["logical_key"] for r in selected
                        if visible(r)}
    missing_keys, explainable, unknown_missing = [], 0, 0
    if expected is not None:
        for k in expected:
            if k not in selected_logical:
                missing_keys.append(k)
                reason = (expected_reasons or {}).get(k, "UNKNOWN")
                ev = (expected_reason_evidence or {}).get(k) or {}
                ev_ok = _missing_evidence_valid(k, reason, ev, cutoff)
                if reason in EXPLAINABLE_MISSING and ev_ok:
                    explainable += 1
                    issues.append(_issue(
                        "missing", k, "WARNING",
                        f"missing explainable: {reason} (verified "
                        f"{ev.get('kind')} evidence "
                        f"{ev.get('record_id')})", reason=reason,
                        scope="section" if mode == "section"
                        else "domain"))
                elif reason in EXPLAINABLE_MISSING:
                    unknown_missing += 1
                    issues.append(_issue(
                        "missing", k, "INVALID",
                        f"missing reason {reason} without verifiable "
                        "identity-bound PIT evidence (kind/record/"
                        "source/hash + available_at < cutoff); a "
                        "free-text ref never passes", reason=reason,
                        scope="section" if mode == "section"
                        else "domain"))
                else:
                    unknown_missing += 1
                    issues.append(_issue(
                        "missing", k, "INVALID",
                        "missing unknown reason", reason="UNKNOWN",
                        scope="section" if mode == "section"
                        else "domain"))
    missing_ratio = (Decimal(unknown_missing) / Decimal(len(expected))
                     if expected else None)
    missing_ratio_exceeded = bool(
        missing_ratio is not None
        and missing_ratio > Decimal(cfg["missing_ratio_limit"]))
    if missing_ratio_exceeded:
        issues.append(_issue(
            "missing", domain, "INVALID",
            f"unknown missing ratio {unknown_missing}/{len(expected)} "
            f"exceeds missing_ratio_limit {cfg['missing_ratio_limit']}",
            scope="section" if mode == "section" else "domain"))

    # --- leakage / backfill / section claim audit (R3 P0-3) ---
    leakage = backfill_claimed = 0
    rejection_by_idx: dict[int, list[str]] = defaultdict(list)
    duplicate_claim_ids: list[str] = []
    unknown_claim_ids: list[str] = []
    if mode == "section":
        # Duplicate claimed record IDs are rejected outright, whether
        # they arrive as repeated rows or repeated audit declarations.
        claimed_id_counts = Counter(
            str(r["record_id"]) for r in scope
            if r.get("record_id") is not None)
        declared = [str(i) for i in
                    (audit_claims or {}).get("claimed_record_ids") or []]
        declared_counts = Counter(declared)
        duplicate_claim_ids = sorted(
            {i for i, n in claimed_id_counts.items() if n > 1}
            | {i for i, n in declared_counts.items() if n > 1})
        unknown_claim_ids = sorted({str(i) for i in
            (audit_claims or {}).get("unknown_record_ids") or []})
        for dup_id in duplicate_claim_ids:
            leakage += 1
            issues.append(_issue(
                "leakage", dup_id, "INVALID",
                "duplicate claimed record ID rejected: " + dup_id,
                scope="section"))
            for r in scope:
                if str(r.get("record_id")) == dup_id:
                    rejection_by_idx[r["_idx"]].append(
                        "duplicate claimed record ID")
        for unk_id in unknown_claim_ids:
            leakage += 1
            issues.append(_issue(
                "leakage", unk_id, "INVALID",
                "claimed record ID not found: " + unk_id,
                scope="section"))
        for r in scope:
            bad = None
            avail = _aware(r.get("available_at"))
            val = r.get("b05_validation")
            if avail is None:
                bad = "NULL available_at in research section"
            elif avail >= cutoff:
                bad = "available_at >= cutoff (equality is leakage)"
            elif domain == "cross_source_evidence" and (
                    not isinstance(val, dict)
                    or not val.get("binding_valid")
                    or not val.get("visible_at_cutoff")):
                bad = ("binding-invalid / PIT-invisible evidence in "
                       "research section (B05 partition exclusion)")
            elif domain == "cross_source_evidence" and isinstance(
                    val, dict) and val.get(
                        "effective_result_status") == "SUPERSEDED":
                bad = "superseded evidence in research section"
            elif r["_idx"] in conflict_ids:
                bad = "conflicting version in research section"
            elif r["_idx"] not in selected_ids:
                bad = "superseded/duplicate version in research section"
            elif reasons_by_idx.get(r["_idx"]) or \
                    pending_by_idx.get(r["_idx"]):
                bad = ("ineligible record in research section: "
                       + "; ".join(reasons_by_idx.get(r["_idx"], [])
                                   + pending_by_idx.get(r["_idx"], [])))
            elif str(r.get("subject", "")) in stale_set:
                bad = "stale subject in research section"
            if bad:
                leakage += 1
                rejection_by_idx[r["_idx"]].append(bad)
                issues.append(_issue("leakage", r["logical_key"],
                                     "INVALID", bad, scope="section"))
            if r.get("evidence_class") == "BACKFILL_UNVERIFIED":
                backfill_claimed += 1
                rejection_by_idx[r["_idx"]].append(
                    "BACKFILL_UNVERIFIED in historical section")
                issues.append(_issue(
                    "backfill", r["logical_key"], "INVALID",
                    "backfill row claimed into historical section; "
                    "current consistency cannot prove historical",
                    scope="section"))
    basis_dist = Counter(r.get("basis_level") or "UNKNOWN"
                         for r in selected)
    evidence_dist = Counter(r.get("evidence_class") or "UNKNOWN"
                            for r in selected)
    backfill_n = evidence_dist.get("BACKFILL_UNVERIFIED", 0)
    if selected and Decimal(backfill_n) / Decimal(len(selected)) > \
            Decimal(cfg["backfill_ratio_limit"]):
        issues.append(_issue(
            "backfill", domain, "WARNING",
            f"backfill ratio {backfill_n}/{len(selected)} over limit",
            scope=_scope()))
    elif backfill_n and mode != "section":
        issues.append(_issue("backfill", domain, "WARNING",
                             "backfill/unverified basis retained "
                             f"({backfill_n} selected)", scope=_scope()))

    batch_failed = mode == "section" and (leakage > 0
                                          or backfill_claimed > 0)
    individually_qualified_ids = {r["_idx"] for r in qualified}
    if batch_failed:
        # R3 P0-3: a failed batch is not research input at all --
        # no member counts qualified, however clean it looks alone.
        # Per-record would-be qualification stays in classifications.
        qualified = []
        qualified_logical = set()
    denominator_unknown = expected is None
    # R3-P1: a section audit is judged ONLY by its claimed section.
    # Unclaimed whole-table problems (e.g. an undeclared CURRENT
    # evidence row beside a legal historical section) are reported
    # with scope=unclaimed and never block or fail the section.
    relevant_issues = [i for i in issues if i["scope"] != "unclaimed"]
    if batch_failed or missing_ratio_exceeded or \
            any(i["status"] == "INVALID" for i in relevant_issues):
        status = "FAIL"
    elif mode == "section" and not claimed:
        status = "BLOCKED"  # empty declared section proves nothing
    elif denominator_unknown and not records:
        status = "BLOCKED"  # empty domain, unproven denominator
    elif relevant_issues or (denominator_unknown
                             and mode != "section"):
        status = "WARNING"
    else:
        status = "PASS"
    if mode == "section" and status == "FAIL":
        # Final gate consistency: a FAIL section is never research
        # input, whatever the individual members look like.
        qualified = []
        qualified_logical = set()

    summary = {
        "domain": domain, "mode": mode, "rule_version": rule_version,
        "config": cfg, "cutoff": cutoff.isoformat(),
        "expected": len(expected) if expected is not None else None,
        "denominator_basis": ("EXPLICIT_EXPECTED" if expected is not None
                              else "UNKNOWN_AUTHORITATIVE_CALENDAR"),
        "raw_rows": len(records),
        "version_rows": len(records),
        "logical_records": len({r["logical_key"] for r in records}),
        "pit_visible_versions": sum(1 for r in records if visible(r)),
        "pit_visible_logical": len({r["logical_key"] for r in records
                                    if visible(r)}),
        "future_versions": len(future),
        "null_available_versions": len(null_avail),
        "selected_versions": len(selected),
        "selected_logical": len(selected_logical),
        "qualified_versions": len(qualified),
        "qualified_logical": len(qualified_logical),
        "actual": len(records),
        "valid_at_cutoff": len(qualified_logical),
        "invalid_selected": len(selected) - len(qualified),
        "missing": len(missing_keys),
        "missing_explainable": explainable,
        "missing_unknown": unknown_missing,
        "missing_ratio": (float(missing_ratio)
                          if missing_ratio is not None else None),
        "missing_ratio_limit": cfg["missing_ratio_limit"],
        "missing_ratio_exceeded": missing_ratio_exceeded,
        "stale_subjects": sorted(stale_subjects),
        "duplicate_payloads": len(duplicates),
        "duplicate_rows": len(duplicates),
        "superseded_versions": len(superseded),
        "conflict_versions": len(conflicts),
        "revisions": revisions,
        "leakage": leakage, "backfill_claimed": backfill_claimed,
        "backfill_ratio": (backfill_n / len(selected)) if selected else None,
        "basis_distribution": dict(basis_dist),
        "evidence_distribution": dict(evidence_dist),
        "issue_counts": dict(Counter(
            i["category"] for i in relevant_issues)),
        "section_issue_counts": dict(Counter(
            i["category"] for i in issues
            if i["scope"] == "section")),
        "unclaimed_issue_counts": dict(Counter(
            i["category"] for i in issues
            if i["scope"] == "unclaimed")),
        "batch_failed": batch_failed,
        "formal_research_eligible": False,
        # Six coverage notions, never conflated (P0-2):
        "stored_logical": len({r["logical_key"] for r in records}),
        "current_observed_logical": len({
            r["logical_key"] for r in records
            if _aware(r.get("observed_at")) is not None
            and _aware(r["observed_at"]) < cutoff}),
        "pit_visible_coverage_logical": len({
            r["logical_key"] for r in records if visible(r)}),
        "quality_qualified_logical": len(qualified_logical),
        "verified_historical_logical": len({
            r["logical_key"] for r in qualified
            if isinstance(r.get("b05_validation"), dict)
            and r["b05_validation"].get("verified_historical_pit")}),
        "verified_current_logical": len({
            r["logical_key"] for r in qualified
            if isinstance(r.get("b05_validation"), dict)
            and r["b05_validation"].get("verified_current")}),
        "formal_research_eligible_logical": 0,
        "pending_adjudication_logical": len({
            r["logical_key"] for r in selected
            if pending_by_idx[r["_idx"]]}),
        "latest_observed_date": {k: str(v) for k, v in
                                 sorted(latest_observed.items())},
        "latest_qualified_date": {k: str(v) for k, v in
                                  sorted(latest_qualified.items())},
        "claimed_versions": len(claimed) if mode == "section" else None,
        # PIT context used to validate claimed records; context is
        # never research input (R3-P2).
        "context_versions": len(context_records)
        if mode == "section" else None,
        "identity_uncertain_versions": len(corp_uncertain),
        "invalid_evidence_excluded": invalid_evidence_excluded,
        "evidence_superseded_versions": evidence_superseded,
        "duplicate_claim_ids": duplicate_claim_ids,
        "unknown_claim_ids": unknown_claim_ids,
        # A failed section batch can never enter research compute.
        "research_input_eligible": bool(
            mode == "section" and claimed and not batch_failed
            and status != "FAIL" and qualified),
        "research_input_record_ids": (
            [str(r["record_id"]) for r in qualified]
            if mode == "section" and not batch_failed
            and status != "FAIL" else []),
    }
    if domain == "cross_source_evidence":
        summary["cross_source_status"] = dict(Counter(
            r.get("result_status") for r in selected))
        summary["valid_verification_logical"] = len(qualified_logical)
        summary["valid_verification_current_logical"] = \
            summary["verified_current_logical"]
        summary["valid_verification_historical_logical"] = \
            summary["verified_historical_logical"]
    # Input hash covers every input that can change the conclusion,
    # including the complete section declaration with duplicate and
    # unknown claimed IDs (R3 P0-3/P0-5). Records are sorted by a
    # content-derived key, so input order changes neither the hash
    # nor the conclusion.
    hash_input = {
        "domain": domain, "mode": mode, "rule_version": rule_version,
        "config": cfg, "cutoff": cutoff,
        "expected_keys": sorted(expected) if expected is not None else None,
        "expected_reasons": expected_reasons or {},
        "expected_reason_evidence": expected_reason_evidence or {},
        "audit_claims": audit_claims or {},
        "records": [{k: v for k, v in r.items() if not k.startswith("_")}
                    for r in sorted(records, key=_record_sort_key)],
    }
    issues = sorted(issues, key=lambda i: (
        i["category"], i["entity_key"], i["status"], i["detail"],
        i["scope"]))
    qualified_ids = {r["_idx"] for r in qualified}
    classifications = [
        {"record_id": r.get("record_id"),
         "logical_key": r["logical_key"],
         "identity": list(_identity(r)),
         "selected": r["_idx"] in selected_ids,
         "qualified": r["_idx"] in qualified_ids,
         "individually_qualified":
             r["_idx"] in individually_qualified_ids,
         "rejection_reasons": sorted(set(
             rejection_by_idx.get(r["_idx"], []))),
         "reasons": reasons_by_idx.get(r["_idx"], [])}
        for r in sorted(records, key=_record_sort_key)]
    for unk_id in unknown_claim_ids:
        classifications.append({
            "record_id": unk_id, "logical_key": unk_id,
            "identity": [None, None, ""], "selected": False,
            "qualified": False, "individually_qualified": False,
            "rejection_reasons": ["claimed record ID not found"],
            "reasons": ["claimed record ID not found"]})
    return {"status": status, "issues": issues, "summary": summary,
            "input_hash": _hash(hash_input),
            "classifications": classifications}

def check_records(domain: str, records: list[dict], cutoff: datetime,
                  expected_keys: list[str] | None = None,
                  expected_reasons: dict | None = None,
                  config: dict | None = None, mode: str = "pit",
                  rule_version: str = RULE_VERSION,
                  expected_reason_evidence: dict | None = None) -> dict:
    return evaluate_records(domain, records, cutoff, expected_keys,
                            expected_reasons, config, mode, rule_version,
                            expected_reason_evidence)


def audit_research_section(domain, records, cutoff, config=None,
                           rule_version=RULE_VERSION) -> dict:
    """Leakage audit of an actual claimed research section."""
    claimed = [dict(r, in_research_section=True) for r in records]
    return evaluate_records(domain, claimed, cutoff, None, None,
                            config, "section", rule_version)


def _prior_price_baseline(db: Session, domain: str, subject: str,
                          business_date, cutoff: datetime,
                          source) -> dict | None:
    """Independent PIT-effective prior price (R3-P2): the latest
    business date strictly before the anomaly date, same subject
    AND same source (same price basis), unadjusted, basis A/B,
    quality PASS/WARNING, strict available_at < cutoff; within
    that date the latest visible version wins and a same-instant
    price conflict yields no baseline. Returns None when no
    reliable baseline exists -- the anomaly then stays pending
    adjudication. The prior price is NEVER derived from the
    change percentage under verification."""
    spec = {
        "fund_nav": (Quant2FundNavVersion, "fund_code", "nav_date",
                     "unit_nav"),
        "stock_daily": (Quant2StockDailyVersion, "security_id",
                        "trade_date", "close"),
        "etf_daily": (Quant2EtfDailyVersion, "etf_security_id",
                      "trade_date", "close"),
        "index_daily": (Quant2IndexDailyVersion, "index_id",
                        "trade_date", "close"),
    }.get(domain)
    if spec is None or not business_date or not source:
        return None
    model, subj_attr, date_attr, price_attr = spec
    rows = []
    for r in db.scalars(select(model).where(
            getattr(model, subj_attr) == subject)):
        rdate = getattr(r, date_attr)
        avail = _aware(getattr(r, "available_at", None))
        price, err = _safe_decimal(getattr(r, price_attr))
        if rdate is None or rdate >= business_date \
                or avail is None or avail >= cutoff \
                or getattr(r, "source", None) != source \
                or getattr(r, "basis_level", None) not in ("A", "B") \
                or getattr(r, "quality_status", None) \
                not in ("PASS", "WARNING") \
                or not getattr(r, "source_record_id", None) \
                or price is None or err or price <= 0 \
                or getattr(r, "adjustment", None) not in (None, "NONE"):
            continue
        rows.append((rdate, avail, price, r))
    if not rows:
        return None
    latest_date = max(t[0] for t in rows)
    rows = [t for t in rows if t[0] == latest_date]
    latest_avail = max(t[1] for t in rows)
    rows = [t for t in rows if t[1] == latest_avail]
    if len({t[2] for t in rows}) > 1 \
            or len({t[3].raw_payload_hash for t in rows}) > 1:
        return None  # same-instant conflict: no reliable baseline
    rdate, avail, price, row = sorted(rows, key=lambda t: t[3].id)[0]
    return {"prior_business_date": rdate, "prior_price": price,
            "prior_record_id": row.id, "prior_source": row.source,
            "prior_source_record_id": row.source_record_id,
            "prior_version": row.version,
            "prior_raw_payload_hash": row.raw_payload_hash,
            "prior_available_at": avail,
            "prior_basis_level": row.basis_level,
            "prior_quality_status": row.quality_status}


# ------------------------------------------------------------------
# DB normalization: real identity/time/trust/binding fields (P0-3)
# ------------------------------------------------------------------
def _normalize(domain: str, row, db: Session | None = None,
               cutoff: datetime | None = None) -> dict:
    model, subj_attr, date_attr, required, _, prices = DOMAINS[domain]
    detail = getattr(row, "detail", None) or {}
    if not isinstance(detail, dict):
        detail = {}
    subject = str(getattr(row, subj_attr))
    business_date = getattr(row, date_attr) if date_attr else None
    logical = None
    if domain == "corporate_action":
        # Identity includes domain + security + reliable source +
        # event identity (B05-R3): the same logical_event_id on a
        # different security or source is a different event.
        ident = _b05.corporate_action_identity(row)
        eid = ident["explicit_logical_event_id"]
        logical = (f"corporate_action:{subject}:{row.source}:"
                   + (f"explicit:{eid}" if eid else
                      f"srid:{row.source_record_id}"))
    elif domain == "cross_source_evidence":
        logical = (f"cross_source_evidence:{subject}:"
                   f"{row.data_domain}:{row.logical_key}")
    else:
        extra = getattr(row, "adjustment", None) or \
            getattr(row, "factor_convention", None) or ""
        logical = f"{subject}:{business_date}" + \
            (f":{extra}" if extra else "")
    d = {"record_id": row.id, "logical_key": str(logical),
         "entity_key": str(logical), "subject": subject,
         "business_date": business_date,
         "source": getattr(row, "source", None),
         "source_record_id": getattr(row, "source_record_id", None),
         "version": getattr(row, "version", None),
         "raw_payload_hash": getattr(row, "raw_payload_hash", None),
         "available_at": getattr(row, "available_at", None),
         "available_at_basis": getattr(row, "available_at_basis", None),
         "basis_level": getattr(row, "basis_level", None),
         "evidence_class": getattr(row, "evidence_class", None),
         "quality_status": getattr(row, "quality_status", None),
         "fetched_at": getattr(row, "fetched_at", None),
         "observed_at": getattr(row, "observed_at", None),
         "currency": getattr(row, "currency", None)
         or getattr(row, "cash_currency", None),
         "volume": getattr(row, "volume", None),
         "volume_unit": getattr(row, "volume_unit", None),
         "amount": getattr(row, "amount", None),
         "amount_unit": getattr(row, "amount_unit", None),
         "change_pct": getattr(row, "change_pct", None),
         "daily_growth_pct": getattr(row, "daily_growth_pct", None),
         "verification_status": getattr(row, "verification_status", None),
         "announcement_date": getattr(row, "announcement_date", None),
         "event_subtype": getattr(row, "event_subtype", None),
         "cash_unit": getattr(row, "cash_unit", None),
         "ratio_unit": getattr(row, "ratio_unit", None),
         "event_type": getattr(row, "event_type", None),
         "evidence_available_at": detail.get("evidence_available_at"),
         "evidence_version": detail.get("evidence_version"),
         "lineage_available_at": detail.get("lineage_available_at"),
         "governance_available_at": detail.get("governance_available_at"),
         # R3 P0-4: detail booleans are claims, never evidence.
         "corporate_action_explained": False,
         "dividend_split_explained": False,
         "anomaly_explanation": None}
    for f in set(required) | set(prices) | set(NUMERIC_FIELDS):
        if hasattr(row, f):
            d[f] = getattr(row, f)
    # timeliness reference per domain (P1-4): price/NAV domains age by
    # business date; event/factor/evidence domains age by their own
    # available/observed time, never by a decades-old ex-date.
    if domain in ("adjust_factor", "corporate_action",
                  "cross_source_evidence"):
        ref = _aware(d["available_at"]) or _aware(d["observed_at"])
        d["stale_ref_date"] = ref.date() if ref else None
    else:
        d["stale_ref_date"] = business_date
    if db is not None and cutoff is not None and business_date:
        # Attach anomaly explanation ONLY from the PIT-selected
        # effective version with numeric correspondence (R3-P1):
        # fund dividends via dividends_pit (conflict isolates, a
        # superseded version never explains), corporate actions via
        # events_pit (IMPLEMENTED + VERIFIED only; CANCELLED /
        # PLANNED / ANNOUNCED never explain a price move). The
        # first matching row in storage proves nothing.
        cutoff = _aware(cutoff)
        if domain == "fund_nav":
            growth, _ = _safe_decimal(d.get("daily_growth_pct"))
            unit, _ = _safe_decimal(d.get("unit_nav"))
            if growth is not None and unit is not None and unit > 0 \
                    and abs(growth) > FUND_GROWTH_CHECK_PCT:
                pit = _fund.dividends_pit(db, subject, cutoff)
                conflicted = any(c["ex_date"] == str(business_date)
                                 for c in pit["conflicts"])
                items = [r for r in pit["items"]
                         if r.ex_date == business_date]
                # R3-P2: independent PIT prior unit NAV, same source;
                # never back-derived from daily_growth_pct.
                prior = _prior_price_baseline(
                    db, domain, subject, business_date, cutoff,
                    d.get("source"))
                if items and not conflicted and prior is not None:
                    div = items[0]
                    prev = prior["prior_price"]
                    cash = div.cash_per_share or Decimal(0)
                    factor = div.share_conversion_factor or Decimal(1)
                    if factor > 0 and (cash > 0 or factor != 1):
                        theoretical = ((prev - cash) / factor / prev
                                       - 1) * 100
                        observed = (unit / prev - 1) * 100
                        if abs(growth - theoretical) <= \
                                EXPLANATION_TOLERANCE_PP \
                                and abs(growth - observed) <= \
                                EXPLANATION_TOLERANCE_PP:
                            d["anomaly_explanation"] = {
                                "kind": "FUND_DIVIDEND",
                                "subject": subject,
                                "business_date": business_date,
                                "record_id": div.id,
                                "source": div.source,
                                "source_record_id":
                                    div.source_record_id,
                                "version": div.version,
                                "raw_payload_hash":
                                    div.raw_payload_hash,
                                "available_at":
                                    _aware(div.available_at),
                                "basis_level": div.basis_level,
                                "verification_status": "VERIFIED",
                                "quality_status": div.quality_status,
                                "event_status": "IMPLEMENTED",
                                "actual_change_pct": growth,
                                "theoretical_change_pct": theoretical,
                                "cash_per_share": cash,
                                "share_conversion_factor": factor,
                                "current_price": unit,
                                "price_basis":
                                    "unit_nav (unadjusted) vs prior "
                                    "PIT-effective unit_nav, same "
                                    "source; daily_growth_pct in "
                                    "percent",
                                **prior,
                                "selection_basis":
                                    "fund_foundation.dividends_pit "
                                    "effective version + independent "
                                    "PIT prior unit_nav, strict "
                                    "available_at < cutoff, no "
                                    "cross-source conflict"}
        elif domain in ("stock_daily", "etf_daily"):
            cp, _ = _safe_decimal(d.get("change_pct"))
            close, _ = _safe_decimal(d.get("close"))
            if cp is not None and close is not None and close > 0:
                try:
                    pit = _corp.events_pit(
                        db, subject, cutoff, ex_from=business_date,
                        ex_to=business_date)
                except ValueError:
                    pit = {"items": [], "conflicts": []}
                rows = [i["row"] for i in pit["items"]
                        if i["row"].ex_date == business_date]
                if rows and not pit["conflicts"] and all(
                        r.event_status == "IMPLEMENTED"
                        and r.verification_status == "VERIFIED"
                        and r.quality_status in ("PASS", "WARNING")
                        and r.basis_level in ("A", "B")
                        and r.event_type not in (None, "UNKNOWN")
                        for r in rows):
                    # R3-P2: independent PIT prior close, same
                    # source and unadjusted basis; never
                    # back-derived from change_pct (self-proof).
                    prior = _prior_price_baseline(
                        db, domain, subject, business_date, cutoff,
                        d.get("source"))
                    prev = prior["prior_price"] if prior else None
                    cash = Decimal(0)
                    share = Decimal(0)
                    rights_q = rights_k = None
                    known = prev is not None and prev > 0
                    for r in rows:
                        c = _corp._per_share(r.cash_amount, r.cash_unit) \
                            if r.cash_amount is not None else None
                        if c is None and r.event_type in (
                                "CASH_DIVIDEND", "COMBINED",
                                "RIGHTS_ISSUE"):
                            known = False
                        cash += c or Decimal(0)
                        for v in (r.bonus_ratio,
                                  r.capitalization_ratio,
                                  r.split_ratio):
                            part = _corp._per_share(v, r.ratio_unit) \
                                if v is not None else None
                            if part is None and v is not None:
                                known = False
                            share += part or Decimal(0)
                        if r.rights_ratio is not None or \
                                r.rights_price is not None:
                            q = _corp._per_share(r.rights_ratio,
                                                 r.ratio_unit)
                            k, kerr = _safe_decimal(r.rights_price)
                            if q is None or k is None or kerr:
                                known = False
                            else:
                                rights_q = (rights_q or Decimal(0)) + q
                                rights_k = k
                        elif r.event_type in ("RIGHTS_ISSUE",
                                              "COMBINED"):
                            known = False
                    if known and (cash > 0 or share != 0
                                  or rights_q):
                        ref = _corp.theoretical_ref_price(
                            prev, cash_per_share=cash,
                            share_ratio=share, rights_ratio=rights_q,
                            rights_price=rights_k)
                        if ref["status"] == "OK":
                            theoretical = (ref["ref_price"] / prev
                                           - 1) * 100
                            observed = (close / prev - 1) * 100
                            if abs(cp - theoretical) <= \
                                    EXPLANATION_TOLERANCE_PP \
                                    and abs(cp - observed) <= \
                                    EXPLANATION_TOLERANCE_PP:
                                first = sorted(
                                    rows, key=lambda r: r.id)[0]
                                d["anomaly_explanation"] = {
                                    "kind": "CORPORATE_ACTION",
                                    "subject": subject,
                                    "business_date": business_date,
                                    "record_id": first.id,
                                    "record_ids": sorted(
                                        r.id for r in rows),
                                    "source": "+".join(sorted(
                                        {r.source for r in rows})),
                                    "source_record_id": "+".join(
                                        sorted(r.source_record_id
                                               for r in rows)),
                                    "version": "+".join(sorted(
                                        r.version for r in rows)),
                                    "raw_payload_hash": _hash(sorted(
                                        r.raw_payload_hash
                                        for r in rows)),
                                    "available_at": max(
                                        _aware(r.available_at)
                                        for r in rows),
                                    "basis_level": max(
                                        r.basis_level for r in rows),
                                    "verification_status": "VERIFIED",
                                    "quality_status": "PASS" if all(
                                        r.quality_status == "PASS"
                                        for r in rows) else "WARNING",
                                    "event_status": "IMPLEMENTED",
                                    "actual_change_pct": cp,
                                    "theoretical_change_pct":
                                        theoretical,
                                    "cash_per_share": cash,
                                    "share_ratio": share,
                                    "rights_ratio": rights_q,
                                    "rights_price": rights_k,
                                    "current_price": close,
                                    "price_basis":
                                        "close (adjustment=NONE) vs "
                                        "prior PIT-effective close, "
                                        "same source; change_pct in "
                                        "percent",
                                    **prior,
                                    "selection_basis":
                                        "corporate_action.events_pit "
                                        "effective versions + "
                                        "independent PIT prior close, "
                                        "strict available_at < "
                                        "cutoff, no conflict, "
                                        "IMPLEMENTED only"}
    if domain == "corporate_action":
        ident = _b05.corporate_action_identity(row)
        d.update(explicit_logical_event_id=
                 ident["explicit_logical_event_id"],
                 invalid_logical_event_id=
                 ident["invalid_logical_event_id"],
                 weak_identity_key=(str(ident["weak_key"])
                                    if ident["weak_key"] else None))
    if domain == "cross_source_evidence":
        # Complete sealed B05 validation at the evaluation cutoff;
        # without db/cutoff the record carries no validation and
        # evaluate_records fails it closed.
        if db is not None and cutoff is not None:
            d["b05_validation"] = _b05.validate_evidence_at_cutoff(
                db, row, cutoff)
        d.update(
            source="cross_source_evidence", source_record_id=row.id,
            version=row.rule_version, raw_payload_hash=row.evidence_hash,
            basis_level=None, evidence_class=row.result_status,
            quality_status=("QUARANTINED" if row.result_status
                            in UNVERIFIED_RESULTS else None),
            result_status=row.result_status,
            evidence_data_domain=row.data_domain,
            comparison_scope=row.comparison_scope,
            evidence_hash=row.evidence_hash,
            independence_status=row.independence_status,
            comparability_status=row.comparability_status,
            verification_cutoff=row.verification_cutoff,
            left_source=row.left_source,
            left_source_record_id=row.left_source_record_id,
            left_version=row.left_version,
            left_raw_payload_hash=row.left_raw_payload_hash,
            left_available_at=row.left_available_at,
            right_source=row.right_source,
            right_source_record_id=row.right_source_record_id,
            right_version=row.right_version,
            right_raw_payload_hash=row.right_raw_payload_hash,
            right_available_at=row.right_available_at,
            business_date=row.verification_cutoff.date()
            if row.verification_cutoff else None)
    return d


def audit_section_by_ids(db: Session, domain: str, record_ids: list,
                         cutoff: datetime, config: dict | None = None,
                         rule_version: str = RULE_VERSION) -> dict:
    """Real research-section audit bound to actual record IDs +
    versions: each claimed ID must exist and be the legitimately
    selected PIT-visible version at cutoff; unknown IDs, future /
    NULL / superseded / duplicate / conflicted / ineligible claims
    fail the whole batch. Rule config follows the same registered-
    rule resolution as run_quality / coverage_report."""
    if domain not in DOMAINS:
        raise ValueError(f"unknown data domain: {domain}")
    if not record_ids:
        raise ValueError("record_ids must be non-empty")
    effective = _resolve_rule_config(db, domain, config, rule_version)
    model = DOMAINS[domain][0]
    rows = [_normalize(domain, r, db, _aware(cutoff))
            for r in db.scalars(select(model))]
    by_id = {str(r["record_id"]): r for r in rows}
    unknown = [str(i) for i in record_ids if str(i) not in by_id]
    for r in rows:
        r["in_research_section"] = str(r["record_id"]) in {
            str(i) for i in record_ids}
    # Duplicate and unknown declarations enter the evaluation (and
    # its input hash) itself -- never patched on afterwards.
    result = evaluate_records(
        domain, rows, cutoff, None, None, effective, "section",
        rule_version,
        audit_claims={"claimed_record_ids":
                      [str(i) for i in record_ids],
                      "unknown_record_ids": sorted(set(unknown))})
    result["claimed_record_ids"] = [str(i) for i in record_ids]
    result["unknown_record_ids"] = sorted(set(unknown))
    result["duplicate_record_ids"] = \
        result["summary"]["duplicate_claim_ids"]
    return result


def _resolve_rule_config(db: Session, domain: str,
                         config: dict | None,
                         rule_version: str) -> dict:
    """One rule-resolution path for run / coverage / section audit:
    a registered rule's config is authoritative (a differing caller
    config is rejected); coverage never silently substitutes the
    default config for a registered non-default rule; an
    unregistered custom version fails instead of acquiring default
    semantics."""
    row = db.scalar(select(Quant2QualityRuleVersion).where(
        Quant2QualityRuleVersion.rule_version == rule_version,
        Quant2QualityRuleVersion.data_domain == domain))
    if row is not None:
        if config is not None and \
                _hash(validate_config(config)) != row.config_hash:
            raise ValueError("config differs from registered rule "
                             "version; register a new version")
        return dict(row.config)
    if rule_version != RULE_VERSION:
        raise ValueError(f"rule version not registered: "
                         f"{domain}/{rule_version}")
    return validate_config(config or {})


# ------------------------------------------------------------------
# rule registry / runs / adjudication / coverage / history
# ------------------------------------------------------------------
_RULE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,59}$")


def register_rule_version(db: Session, domain: str, config: dict,
                          actor: str, now: datetime,
                          rule_version: str = RULE_VERSION):
    """Explicit registration. Same name + different config is an
    error, never a silent semantic change."""
    if domain not in DOMAINS:
        raise ValueError(f"unknown data domain: {domain}")
    if not actor or not str(actor).strip():
        raise ValueError("rule registration requires an actor")
    if not _RULE_RE.match(rule_version or ""):
        raise ValueError("invalid rule_version")
    cfg = validate_config(config)
    existing = db.scalar(select(Quant2QualityRuleVersion).where(
        Quant2QualityRuleVersion.rule_version == rule_version,
        Quant2QualityRuleVersion.data_domain == domain))
    if existing:
        if existing.config_hash != _hash(cfg):
            raise ValueError("rule version already registered with "
                             "different config; use a new version")
        return existing
    row = Quant2QualityRuleVersion(
        rule_version=rule_version, data_domain=domain, config=cfg,
        config_hash=_hash(cfg), actor=actor, available_at=_aware(now))
    db.add(row)
    db.flush()
    return row


def select_rule_version(db: Session, domain: str,
                        rule_version: str = RULE_VERSION):
    """Explicit selection of a registered rule; unregistered names
    fail instead of silently falling back to defaults."""
    row = db.scalar(select(Quant2QualityRuleVersion).where(
        Quant2QualityRuleVersion.rule_version == rule_version,
        Quant2QualityRuleVersion.data_domain == domain))
    if row is None:
        raise ValueError(f"rule version not registered: "
                         f"{domain}/{rule_version}")
    return row


def _canonical_missing_evidence(key, reason, kind, subject,
                                business_date, *, record_id, source,
                                source_record_id, version, raw_hash,
                                basis_level, quality_status,
                                available_at, selection_basis, **extra):
    return {"kind": kind, "entity_key": key, "reason": reason,
            "subject": subject, "business_date": business_date,
            "record_id": record_id, "source": source,
            "source_record_id": source_record_id, "version": version,
            "raw_payload_hash": raw_hash, "basis_level": basis_level,
            "verification_status": "VERIFIED",
            "quality_status": quality_status,
            "available_at": _aware(available_at),
            "selection_basis": selection_basis, **extra}


def _verify_missing_evidence(db: Session, domain: str, evidence,
                             reasons, cutoff):
    """DB-verify declared missing-reason evidence (R3-P1). The
    claim is never trusted: each reason is checked through its own
    PIT mechanism with exact subject + business-date identity
    (substring matching is forbidden), and a verified claim is
    replaced by canonical evidence built from the actual selected
    row (version/hash/PIT time/selection basis). Anything else --
    wrong kind for the reason, identity/date mismatch, UNKNOWN /
    QUARANTINED / REJECTED / expired / future evidence, or a reason
    with no verifiable source in this system (SUSPENDED,
    NOT_DISCLOSED) -- becomes an invalid_claim marker that still
    enters the input hash but explains nothing; the missing record
    stays UNKNOWN, never guessed."""
    if not evidence:
        return evidence
    cutoff = _aware(cutoff)
    reasons = reasons or {}
    out = {}
    for key, ev in evidence.items():
        canonical = None
        reason = reasons.get(key)
        if isinstance(ev, dict) and reason in EXPLAINABLE_MISSING \
                and ev.get("kind") == _MISSING_REASON_KIND[reason] \
                and ev.get("reason") == reason \
                and str(ev.get("entity_key")) == str(key):
            subject = ev.get("subject")
            bdate = ev.get("business_date")
            if isinstance(bdate, str):
                try:
                    bdate = date.fromisoformat(bdate)
                except ValueError:
                    bdate = None
            exact = f"{subject}:{bdate.isoformat()}" \
                if subject and bdate else None
            claimed_avail = _aware(ev.get("available_at"))
            if exact and (str(key) == exact
                          or str(key).startswith(exact + ":")) \
                    and claimed_avail is not None \
                    and claimed_avail < cutoff and ev.get("record_id"):
                if reason == "NON_TRADING_DAY" \
                        and subject in _calendar.MARKETS:
                    # D01 PIT calendar: only the selected effective
                    # version counts; a superseded/closed-then-open
                    # revision or a merely existing row proves
                    # nothing. Formal authority stays UNKNOWN --
                    # explainable missing is not formal eligibility.
                    day = _calendar.pit_query(
                        db, market=subject, start=bdate, end=bdate,
                        as_of_cutoff=cutoff)[0]
                    row = db.get(Quant2TradingCalendar,
                                 str(ev["record_id"]))
                    if day.status == "OK" and day.is_open is False \
                            and row is not None \
                            and day.version_row_id == row.id \
                            and row.market == subject \
                            and row.trade_date == bdate \
                            and row.source == ev.get("source") \
                            and row.source_record_id == \
                            ev.get("source_record_id") \
                            and row.version == ev.get("version") \
                            and row.raw_payload_hash == \
                            ev.get("raw_payload_hash") \
                            and row.basis_level in ("A", "B") \
                            and row.quality_status in ("PASS",
                                                       "WARNING") \
                            and row.verification_status == "VERIFIED" \
                            and _aware(row.available_at) == \
                            claimed_avail:
                        canonical = _canonical_missing_evidence(
                            key, reason, "TRADING_CALENDAR", subject,
                            bdate, record_id=row.id, source=row.source,
                            source_record_id=row.source_record_id,
                            version=row.version,
                            raw_hash=row.raw_payload_hash,
                            basis_level=row.basis_level,
                            quality_status=row.quality_status,
                            available_at=row.available_at,
                            selection_basis="calendar_service.pit_query"
                            " selected effective version, strict "
                            "available_at < cutoff",
                            authority_level=row.authority_level,
                            formal_use_allowed=day.formal_use_allowed)
                elif reason == "COLLECTION_FAILED":
                    # A real failed collection run for THIS domain,
                    # subject and date range. Dividend collection
                    # runs prove nothing about NAV/market domains;
                    # a run without an explicit date range cannot
                    # prove this business date.
                    run = db.get(Quant2SyncRun, str(ev["record_id"]))
                    job_for_domain = {"fund_nav": "sync_nav",
                                      "stock_daily": "sync_market",
                                      "etf_daily": "sync_market",
                                      "index_daily": "sync_market"}
                    if run is not None \
                            and job_for_domain.get(domain) == \
                            run.job_type \
                            and run.status == "failed" \
                            and run.error \
                            and run.provider == ev.get("source") \
                            and run.finished_at is not None \
                            and _aware(run.finished_at) == \
                            claimed_avail:
                        params = run.params or {}
                        # The params field must match THIS domain:
                        # an ETF collection failure proves nothing
                        # about a stock/index record (and sync_market
                        # carries no stock subject list at all).
                        field_for_domain = {
                            "fund_nav": "codes",
                            "etf_daily": "etf_codes",
                            "index_daily": "index_codes"}
                        field = field_for_domain.get(domain)
                        subjects = [str(x) for x in
                                    params.get(field) or []] \
                            if field and isinstance(
                                params.get(field), list) else []
                        start_raw = params.get("start") or \
                            params.get("date_from")
                        end_raw = params.get("end") or \
                            params.get("date_to")
                        try:
                            start_d = date.fromisoformat(
                                str(start_raw)) if start_raw else None
                            end_d = date.fromisoformat(
                                str(end_raw)) if end_raw else None
                        except ValueError:
                            start_d = end_d = None
                        if subject in subjects and start_d and end_d \
                                and start_d <= bdate <= end_d:
                            canonical = _canonical_missing_evidence(
                                key, reason, "COLLECTION", subject,
                                bdate, record_id=run.id,
                                source=run.provider,
                                source_record_id=run.id,
                                version=run.job_type,
                                raw_hash=_hash({
                                    "run_id": run.id,
                                    "job_type": run.job_type,
                                    "provider": run.provider,
                                    "params": params,
                                    "error": run.error,
                                    "finished_at":
                                        _aware(run.finished_at)}),
                                basis_level="B",
                                quality_status="PASS",
                                available_at=run.finished_at,
                                selection_basis="quant2_sync_runs "
                                "failed run, exact domain/subject/"
                                "date-range, finished_at < cutoff")
                # SUSPENDED / NOT_DISCLOSED / NOT_LISTED: no
                # verifiable security-level suspension, disclosure-
                # schedule, or independent inception/listing-date
                # source exists in this system (R3-P2: profile
                # valid_from is an SCD effective date and must never
                # be inferred as a listing date); stay UNKNOWN.
        out[key] = canonical if canonical is not None \
            else {"invalid_claim": ev}
    return out


def run_quality(db: Session, domain: str, cutoff: datetime, actor: str,
                now: datetime, config: dict | None = None,
                rule_version: str = RULE_VERSION,
                expected_keys=None, expected_reasons=None,
                mode: str = "pit",
                expected_reason_evidence=None) -> dict:
    """Persist run + issues (quant2_data_quality). Idempotent on
    (domain, rule_version, cutoff, input_hash); rollback on failure.
    A registered rule's config is authoritative: a differing caller
    config is rejected, never silently applied under the same name."""
    if domain not in DOMAINS:
        raise ValueError(f"unknown data domain: {domain}")
    existing_rule = db.scalar(select(Quant2QualityRuleVersion).where(
        Quant2QualityRuleVersion.rule_version == rule_version,
        Quant2QualityRuleVersion.data_domain == domain))
    if existing_rule is not None:
        if config is not None and \
                _hash(validate_config(config)) != existing_rule.config_hash:
            raise ValueError("config differs from registered rule "
                             "version; register a new version")
        effective_config = dict(existing_rule.config)
    elif rule_version != RULE_VERSION and config is None:
        # An unregistered custom rule must never silently acquire
        # default semantics; registration is explicit (actor-audited
        # below when a config is supplied by the operator).
        raise ValueError(f"rule version not registered: "
                         f"{domain}/{rule_version}")
    else:
        effective_config = validate_config(config or {})
    model = DOMAINS[domain][0]
    records = [_normalize(domain, r, db, _aware(cutoff))
               for r in db.scalars(select(model))]
    expected_reason_evidence = _verify_missing_evidence(
        db, domain, expected_reason_evidence, expected_reasons,
        cutoff)
    result = evaluate_records(domain, records, cutoff, expected_keys,
                              expected_reasons, effective_config, mode,
                              rule_version, expected_reason_evidence)
    existing = db.scalar(select(Quant2QualityRun).where(
        Quant2QualityRun.data_domain == domain,
        Quant2QualityRun.rule_version == rule_version,
        Quant2QualityRun.cutoff == _aware(cutoff),
        Quant2QualityRun.input_hash == result["input_hash"]))
    if existing:
        return {"run_id": existing.id, "status": existing.status,
                "summary": existing.summary, "idempotent_replay": True,
                "input_hash": existing.input_hash}
    try:
        register_rule_version(db, domain, effective_config, actor, now,
                              rule_version)
        run = Quant2QualityRun(
            data_domain=domain, rule_version=rule_version,
            cutoff=_aware(cutoff), input_hash=result["input_hash"],
            status=result["status"], summary=result["summary"],
            actor=actor, executed_at=_aware(now),
            available_at=_aware(now))
        db.add(run)
        db.flush()
        for i in result["issues"]:
            db.add(Quant2DataQuality(
                entity_type=domain, entity_key=i["entity_key"][:120],
                check_name=f"b06:{i['category']}"[:60],
                status=i["status"],
                detail=json.dumps(
                    {"run_id": run.id, "rule_version": rule_version,
                     "input_hash": result["input_hash"], **i},
                    default=str),
                source=rule_version, checked_at=_aware(now)))
        db.commit()
    except Exception:
        db.rollback()
        winner = db.scalar(select(Quant2QualityRun).where(
            Quant2QualityRun.data_domain == domain,
            Quant2QualityRun.rule_version == rule_version,
            Quant2QualityRun.cutoff == _aware(cutoff),
            Quant2QualityRun.input_hash == result["input_hash"]))
        if winner:
            return {"run_id": winner.id, "status": winner.status,
                    "summary": winner.summary, "idempotent_replay": True,
                    "input_hash": winner.input_hash}
        raise
    return {"run_id": run.id, "status": run.status,
            "summary": run.summary, "idempotent_replay": False,
            "input_hash": run.input_hash, "issues": result["issues"]}


_DECISIONS = ("ACKNOWLEDGED", "CONFIRMED_ISSUE", "EXPLAINED_MISSING",
              "QUARANTINE_CONFIRMED", "UNRESOLVED_CONFIRMED", "SUPERSEDED")


def adjudicate(db: Session, issue_id: str, decision: str, basis: str,
               actor: str, now: datetime, run_id: str | None = None,
               grant_formal: bool = False) -> Quant2QualityAdjudication:
    """Append-only adjudication bound to a real issue + run + basis.
    Can never grant formal eligibility or bypass PIT/independence."""
    if grant_formal:
        raise ValueError("adjudication can never grant formal-research "
                         "eligibility or bypass PIT/independence gates")
    if decision not in _DECISIONS:
        raise ValueError(f"unknown adjudication decision: {decision}")
    if not basis or not str(basis).strip():
        raise ValueError("adjudication requires a verifiable basis")
    if not actor or not str(actor).strip():
        raise ValueError("adjudication requires an actor")
    issue = db.get(Quant2DataQuality, issue_id)
    if issue is None:
        raise ValueError("quality issue not found")
    detail = {}
    try:
        detail = json.loads(issue.detail or "{}")
    except ValueError:
        pass
    issue_run_id = detail.get("run_id")
    if run_id is not None and issue_run_id is not None \
            and run_id != issue_run_id:
        raise ValueError("run_id does not match the issue's run")
    effective_run_id = run_id or issue_run_id
    run = None
    if effective_run_id:
        run = db.get(Quant2QualityRun, effective_run_id)
        if run is None:
            raise ValueError("adjudication run not found")
    if decision == "EXPLAINED_MISSING" and detail.get("category") != "missing":
        raise ValueError("EXPLAINED_MISSING only for missing issues")
    prev = db.scalar(select(Quant2QualityAdjudication).where(
        Quant2QualityAdjudication.issue_id == issue_id).order_by(
        Quant2QualityAdjudication.available_at.desc()))
    row = Quant2QualityAdjudication(
        issue_id=issue_id, run_id=effective_run_id,
        decision=decision, basis=basis, actor=actor,
        formal_research_eligible=False, observed_at=_aware(now),
        available_at=_aware(now),
        prev_adjudication_id=prev.id if prev else None,
        adjudication_hash=_hash([issue_id, effective_run_id, decision,
                                 basis, actor, _aware(now),
                                 prev.id if prev else None]),
        detail={"issue_category": detail.get("category"),
                "issue_status": issue.status,
                "entity_key": issue.entity_key,
                "rule_version": detail.get("rule_version"),
                "input_hash": detail.get("input_hash")})
    db.add(row)
    db.commit()
    return row


def coverage_report(db: Session, cutoff: datetime | None = None,
                    config: dict | None = None,
                    rule_version: str = RULE_VERSION,
                    calendar_market: str | None = None,
                    calendar_start=None, calendar_end=None) -> dict:
    """Coverage from the SAME unified evaluation as quality checks:
    same rule version, config, cutoff and input snapshot per domain.
    Expected stays UNKNOWN while the calendar is unproven."""
    cutoff = _aware(cutoff) if cutoff else datetime.now(timezone.utc)
    out = {}
    for domain, (model, subj, date_attr, *_rest) in DOMAINS.items():
        registered = db.scalar(select(Quant2QualityRuleVersion).where(
            Quant2QualityRuleVersion.rule_version == rule_version,
            Quant2QualityRuleVersion.data_domain == domain))
        if registered is None and rule_version != RULE_VERSION:
            # Never silently substitute default config for an
            # unregistered custom rule in this domain.
            out[domain] = {"status": "BLOCKED",
                           "rule_not_registered": True,
                           "rule_version": rule_version,
                           "actual": None, "expected": None,
                           "valid_at_cutoff": 0,
                           "formal_research_eligible": False}
            continue
        effective = _resolve_rule_config(db, domain, config,
                                         rule_version)
        rows = [_normalize(domain, r, db, cutoff)
                for r in db.scalars(select(model))]
        result = evaluate_records(domain, rows, cutoff, None, None,
                                  effective, "pit", rule_version)
        s = result["summary"]
        dates = [r["business_date"] for r in rows if r["business_date"]]
        out[domain] = {
            "subjects": len({r["subject"] for r in rows}),
            "date_range": [str(min(dates)), str(max(dates))]
            if dates else None,
            "expected": None,
            "denominator_basis": "UNKNOWN_AUTHORITATIVE_CALENDAR",
            "actual": s["raw_rows"], "raw_rows": s["raw_rows"],
            "version_rows": s["version_rows"],
            "logical_records": s["logical_records"],
            "pit_visible_versions": s["pit_visible_versions"],
            "pit_visible_logical": s["pit_visible_logical"],
            "selected_versions": s["selected_versions"],
            "qualified_versions": s["qualified_versions"],
            "qualified_logical": s["qualified_logical"],
            "valid_at_cutoff": s["valid_at_cutoff"],
            "invalid_selected": s["invalid_selected"],
            "current_visible": s["raw_rows"],
            "historical_visible": s["pit_visible_versions"],
            "stored_logical": s["stored_logical"],
            "current_observed_logical": s["current_observed_logical"],
            "pit_visible_coverage_logical":
                s["pit_visible_coverage_logical"],
            "quality_qualified_logical": s["quality_qualified_logical"],
            "verified_historical_logical":
                s["verified_historical_logical"],
            "verified_current_logical": s["verified_current_logical"],
            "formal_research_eligible_logical": 0,
            "pending_adjudication_logical":
                s["pending_adjudication_logical"],
            "latest_observed_date": s["latest_observed_date"],
            "latest_qualified_date": s["latest_qualified_date"],
            "config": s["config"],
            "future_versions": s["future_versions"],
            "missing": None, "missing_explainable": None,
            "missing_unknown": None,
            "anomaly_invalid": sum(
                1 for i in result["issues"]
                if i["category"] == "anomaly" and i["status"] == "INVALID"),
            "quarantined": sum(1 for r in rows
                               if r["quality_status"] == "QUARANTINED"),
            "duplicate_payload_rows": s["duplicate_payloads"],
            "superseded_versions": s["superseded_versions"],
            "conflict_versions": s["conflict_versions"],
            "stale_subjects": s["stale_subjects"],
            "basis_distribution": s["basis_distribution"],
            "evidence_distribution": s["evidence_distribution"],
            "sources": sorted({r["source"] for r in rows if r["source"]}),
            "rule_version": rule_version, "input_hash": result["input_hash"],
            "quality_status": result["status"],
            "status": "MISSING" if not rows else "PARTIAL",
            "formal_research_eligible": False,
        }
        if domain == "cross_source_evidence":
            out[domain]["cross_source_status"] = \
                s.get("cross_source_status", {})
            out[domain]["valid_verification_logical"] = \
                s.get("valid_verification_logical", 0)
            out[domain]["valid_verification_current_logical"] = \
                s.get("valid_verification_current_logical", 0)
            out[domain]["valid_verification_historical_logical"] = \
                s.get("valid_verification_historical_logical", 0)
            out[domain]["invalid_evidence_excluded"] = \
                s.get("invalid_evidence_excluded", 0)
            out[domain]["evidence_superseded_versions"] = \
                s.get("evidence_superseded_versions", 0)
    for domain, status in UNBUILT_DOMAINS.items():
        out[domain] = {"status": status, "actual": 0, "expected": None,
                       "formal_research_eligible": False}
    # C02-R1: coverage endpoint local wiring only (not system-wide
    # formal research/scoring consumption). A proven denominator is
    # a LOCAL, scoped fact with named evidence provenance; it never
    # widens to global quality or formal-research eligibility, and an
    # incomplete/conflicted/unverified calendar keeps it UNKNOWN.
    # Sample trading-day counts are never extrapolated market-wide.
    # R1-P1: a partial or reversed calendar scope is never
    # silently ignored and never read as an empty denominator.
    _scope_given = [calendar_market is not None,
                    calendar_start is not None,
                    calendar_end is not None]
    if all(_scope_given):
        from app.quant2.services import \
            calendar_governance_service as cal_gov
        denominator = cal_gov.coverage_denominator(
            db, market=calendar_market, start=calendar_start,
            end=calendar_end, as_of_cutoff=cutoff)
    elif any(_scope_given):
        denominator = {"denominator_status": "UNKNOWN",
                       "expected_open_days": None,
                       "reason": "incomplete_calendar_scope",
                       "global_quality_pass": False,
                       "formal_research_gate": "BLOCKED"}
    else:
        denominator = {"denominator_status": "UNKNOWN",
                       "expected_open_days": None,
                       "reason": "calendar_scope_not_specified",
                       "global_quality_pass": False,
                       "formal_research_gate": "BLOCKED"}
    return {"cutoff": cutoff.isoformat(), "domains": out,
            "rule_version": rule_version,
            "authoritative_calendar": "UNKNOWN",
            "authoritative_calendar_denominator": denominator,
            "formal_research_gate": "BLOCKED"}


def historical_quality(db: Session, cutoff: datetime,
                       domain: str | None = None,
                       limit: int = 200) -> dict:
    """Runs, issues and adjudications visible strictly before cutoff,
    with traceable detail (rule, input hash, decision chain)."""
    cutoff = _aware(cutoff)
    q = select(Quant2QualityRun).where(
        Quant2QualityRun.available_at < cutoff)
    if domain:
        q = q.where(Quant2QualityRun.data_domain == domain)
    runs = db.scalars(q.order_by(
        Quant2QualityRun.available_at).limit(limit)).all()
    run_ids = {r.id for r in runs}
    issues = []
    for row in db.scalars(select(Quant2DataQuality).where(
            Quant2DataQuality.check_name.like("b06:%"),
            Quant2DataQuality.checked_at < cutoff)).all():
        try:
            detail = json.loads(row.detail or "{}")
        except ValueError:
            detail = {}
        if detail.get("run_id") in run_ids:
            issues.append({"id": row.id, "domain": row.entity_type,
                           "entity_key": row.entity_key,
                           "check": row.check_name, "status": row.status,
                           "run_id": detail.get("run_id"),
                           "category": detail.get("category"),
                           "detail": detail.get("detail")})
    adjs = db.scalars(select(Quant2QualityAdjudication).where(
        Quant2QualityAdjudication.available_at < cutoff)
        .order_by(Quant2QualityAdjudication.available_at)).all()
    return {"cutoff": cutoff.isoformat(),
            "runs": [{"id": r.id, "domain": r.data_domain,
                      "rule_version": r.rule_version,
                      "input_hash": r.input_hash, "status": r.status,
                      "summary": r.summary,
                      "available_at": r.available_at.isoformat()}
                     for r in runs],
            "issues": issues[:limit],
            "adjudications": [
                {"id": a.id, "issue_id": a.issue_id, "run_id": a.run_id,
                 "decision": a.decision, "basis": a.basis,
                 "actor": a.actor,
                 "formal_research_eligible": False,
                 "prev_adjudication_id": a.prev_adjudication_id,
                 "available_at": a.available_at.isoformat()}
                for a in adjs],
            "adjudications_visible": len(adjs)}
