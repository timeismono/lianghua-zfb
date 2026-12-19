"""D02-B06 data-quality gates & coverage governance.

Reuses quant2_data_quality for issues (A02 F.1), B04 corporate-action /
factor verification and B05 tolerance/conflict evidence by reference;
never rewrites raw rows, never fills NULL with zero, never lets a
manual adjudication grant formal-research eligibility. Historical
evaluation always uses the supplied cutoff, never wall-clock now.
Leakage (available_at >= cutoff, equality included) or backfill rows
claimed into a historical research section fail the whole batch.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Quant2CorporateActionVersion, Quant2CrossSourceEvidence,
    Quant2DataQuality, Quant2EtfDailyVersion, Quant2FundNavVersion,
    Quant2IndexDailyVersion, Quant2QualityAdjudication,
    Quant2QualityRuleVersion, Quant2QualityRun, Quant2StockAdjustFactor,
    Quant2StockDailyVersion,
)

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


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(
        obj, sort_keys=True, default=str).encode()).hexdigest()


def validate_config(cfg: dict) -> dict:
    out = dict(DEFAULT_CONFIG)
    for k, v in (cfg or {}).items():
        if k not in DEFAULT_CONFIG:
            raise ValueError(f"unknown quality config key: {k}")
        out[k] = v
    if out["stale_days"] is not None and int(out["stale_days"]) < 0:
        raise ValueError("stale_days must be >= 0")
    for k in ("change_pct_limit", "scale_jump_ratio"):
        if Decimal(str(out[k])) <= 0:
            raise ValueError(f"{k} must be > 0")
    for k in ("backfill_ratio_limit", "missing_ratio_limit"):
        if not (Decimal(0) <= Decimal(str(out[k])) <= Decimal(1)):
            raise ValueError(f"{k} must be within [0,1]")
    return out


def _aware(dt):
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _issue(cat, key, status, detail, **extra):
    return {"category": cat, "entity_key": str(key), "status": status,
            "detail": detail, **extra}


def check_records(domain: str, records: list[dict], cutoff: datetime,
                  expected_keys: list[str] | None = None,
                  expected_reasons: dict | None = None,
                  config: dict | None = None) -> dict:
    """Six check families over normalized records. Pure/deterministic."""
    if domain not in DOMAINS:
        raise ValueError(f"unknown data domain: {domain}")
    cfg = validate_config(config or {})
    cutoff = _aware(cutoff)
    stale_days = cfg["stale_days"]
    if stale_days is None:
        stale_days = DOMAINS[domain][4]
    issues: list[dict] = []
    required = DOMAINS[domain][3]
    price_fields = DOMAINS[domain][5]

    # 1 missing: expected/actual/valid + field nulls; NULL never zero.
    actual_keys = [r["entity_key"] for r in records]
    expected = list(expected_keys) if expected_keys is not None else None
    missing_keys, explainable, unknown_missing = [], 0, 0
    if expected is not None:
        for k in expected:
            if k not in actual_keys:
                missing_keys.append(k)
                reason = (expected_reasons or {}).get(k, "UNKNOWN")
                if reason in EXPLAINABLE_MISSING:
                    explainable += 1
                    issues.append(_issue("missing", k, "WARNING",
                                         f"missing explainable: {reason}",
                                         reason=reason))
                else:
                    unknown_missing += 1
                    issues.append(_issue("missing", k, "INVALID",
                                         "missing unknown reason",
                                         reason="UNKNOWN"))
    for r in records:
        for f in required:
            if r.get(f) is None:
                issues.append(_issue("missing", r["entity_key"], "INVALID",
                                     f"required field null: {f}", field=f))

    # 2 anomaly: prices/OHLC/volume/currency/unit/jump/scale.
    by_subject: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        by_subject[r.get("subject", "")].append(r)
        for f in price_fields:
            v = r.get(f)
            if v is not None and Decimal(str(v)) <= 0:
                issues.append(_issue("anomaly", r["entity_key"], "INVALID",
                                     f"non-positive price {f}={v}"))
        o, h, lo, c = (r.get(x) for x in ("open", "high", "low", "close"))
        if None not in (o, h, lo, c) and not (
                Decimal(str(lo)) <= Decimal(str(o)) <= Decimal(str(h))
                and Decimal(str(lo)) <= Decimal(str(c)) <= Decimal(str(h))):
            issues.append(_issue("anomaly", r["entity_key"], "INVALID",
                                 "OHLC relationship violated"))
        if r.get("volume") is not None and Decimal(str(r["volume"])) < 0:
            issues.append(_issue("anomaly", r["entity_key"], "INVALID",
                                 "negative volume"))
        cur = r.get("currency")
        if cur is not None and len(str(cur)) != 3:
            issues.append(_issue("anomaly", r["entity_key"], "INVALID",
                                 f"currency anomaly: {cur}"))
        for uf in ("volume_unit", "amount_unit"):
            if r.get(uf) == "UNKNOWN" and r.get(uf[:-5]) is not None:
                issues.append(_issue("anomaly", r["entity_key"], "WARNING",
                                     f"{uf} UNKNOWN with value present"))
        cp = r.get("change_pct")
        if cp is not None and abs(Decimal(str(cp))) > Decimal(
                str(cfg["change_pct_limit"])) and not r.get(
                "corporate_action_explained"):
            issues.append(_issue("anomaly", r["entity_key"], "WARNING",
                                 f"abnormal change_pct {cp} unexplained "
                                 "by corporate action (B04 evidence req.)"))
    for subj, rows in by_subject.items():
        rows = sorted([r for r in rows if r.get("close") is not None
                       and r.get("business_date")],
                      key=lambda r: r["business_date"])
        for prev, cur_r in zip(rows, rows[1:]):
            p, c = Decimal(str(prev["close"])), Decimal(str(cur_r["close"]))
            if p > 0 and (c / p > Decimal(str(cfg["scale_jump_ratio"]))
                          or p / c > Decimal(str(cfg["scale_jump_ratio"]))) \
                    and not cur_r.get("corporate_action_explained"):
                issues.append(_issue("anomaly", cur_r["entity_key"],
                                     "WARNING", "scale jump unexplained"))

    # 3 stale: evaluated at cutoff (historical), never wall-clock.
    stale_subjects = []
    for subj, rows in by_subject.items():
        dates = [r["business_date"] for r in rows if r.get("business_date")]
        if dates and max(dates) < cutoff.date() - timedelta(days=int(stale_days)):
            stale_subjects.append(subj)
            issues.append(_issue("stale", subj, "STALE",
                                 f"latest {max(dates)} older than "
                                 f"{stale_days}d at cutoff {cutoff.date()}"))

    # 4 duplicate: identity+version+hash; same payload != revision.
    seen: dict[tuple, dict] = {}
    dup_payload = revisions = 0
    for r in records:
        ident = (r.get("source"), r.get("source_record_id"), r.get("version"))
        if not r.get("source_record_id"):
            issues.append(_issue("duplicate", r["entity_key"], "WARNING",
                                 "weak identity: source_record_id missing; "
                                 "never merged (B05 strong identity)"))
            continue
        if ident in seen:
            if seen[ident].get("raw_payload_hash") == r.get("raw_payload_hash"):
                dup_payload += 1
                issues.append(_issue("duplicate", r["entity_key"], "WARNING",
                                     "duplicate payload; excluded from "
                                     "aggregation/coverage/research"))
            else:
                revisions += 1
                issues.append(_issue("duplicate", r["entity_key"], "WARNING",
                                     "same identity different payload = "
                                     "revision/conflict, originals retained"))
        else:
            seen[ident] = r

    # 5 leakage + 6 backfill: batch-failing when claimed into research.
    leakage = backfill_claimed = 0
    basis_dist, evidence_dist = Counter(), Counter()
    for r in records:
        basis_dist[r.get("basis_level") or "UNKNOWN"] += 1
        evidence_dist[r.get("evidence_class") or "UNKNOWN"] += 1
        avail = _aware(r.get("available_at"))
        claimed = bool(r.get("in_research_section"))
        bad = None
        if avail is not None and avail >= cutoff:
            bad = "available_at >= cutoff (equality is leakage)"
        elif claimed and avail is None:
            bad = "NULL available_at in research section"
        elif claimed and (r.get("basis_level") == "D"
                          or r.get("quality_status") in
                          ("INVALID", "QUARANTINED")):
            bad = "D/INVALID/QUARANTINED in research section"
        elif claimed and _aware(r.get("evidence_available_at")) is not None \
                and _aware(r["evidence_available_at"]) >= cutoff:
            bad = "validation evidence not visible at cutoff"
        if bad:
            leakage += 1
            issues.append(_issue("leakage", r["entity_key"], "INVALID", bad))
        if r.get("evidence_class") == "BACKFILL_UNVERIFIED":
            if claimed:
                backfill_claimed += 1
                issues.append(_issue(
                    "backfill", r["entity_key"], "INVALID",
                    "backfill row claimed into historical section; "
                    "current consistency cannot prove historical"))
            else:
                issues.append(_issue("backfill", r["entity_key"], "WARNING",
                                     "backfill/unverified basis retained"))
    total = len(records)
    backfill_n = evidence_dist.get("BACKFILL_UNVERIFIED", 0)
    if total and Decimal(backfill_n) / Decimal(total) > Decimal(
            str(cfg["backfill_ratio_limit"])):
        issues.append(_issue("backfill", domain, "WARNING",
                             f"backfill ratio {backfill_n}/{total} over limit"))
    batch_failed = leakage > 0 or backfill_claimed > 0
    valid = sum(1 for r in records
                if _aware(r.get("available_at")) is not None
                and _aware(r["available_at"]) < cutoff
                and r.get("basis_level") != "D"
                and r.get("quality_status") not in ("INVALID", "QUARANTINED"))
    summary = {
        "domain": domain, "cutoff": cutoff.isoformat(),
        "expected": len(expected) if expected is not None else None,
        "denominator_basis": ("EXPLICIT_EXPECTED" if expected is not None
                              else "UNKNOWN_AUTHORITATIVE_CALENDAR"),
        "actual": total, "valid_at_cutoff": valid,
        "missing": len(missing_keys), "missing_explainable": explainable,
        "missing_unknown": unknown_missing,
        "stale_subjects": sorted(stale_subjects),
        "duplicate_payloads": dup_payload, "revisions": revisions,
        "leakage": leakage, "backfill_claimed": backfill_claimed,
        "backfill_ratio": (backfill_n / total) if total else None,
        "basis_distribution": dict(basis_dist),
        "evidence_distribution": dict(evidence_dist),
        "issue_counts": dict(Counter(i["category"] for i in issues)),
        "batch_failed": batch_failed,
        "formal_research_eligible": False,
    }
    status = "FAIL" if batch_failed else (
        "WARNING" if issues else "PASS")
    return {"status": status, "issues": issues, "summary": summary,
            "input_hash": _hash([domain, cutoff.isoformat(), cfg,
                                 sorted(actual_keys),
                                 [r.get("raw_payload_hash") for r in records]])}


def _normalize(domain: str, row) -> dict:
    model, subj_attr, date_attr, required, _, prices = DOMAINS[domain]
    d = {"entity_key": f"{getattr(row, subj_attr)}:"
                       f"{getattr(row, date_attr) if date_attr else row.id}",
         "subject": str(getattr(row, subj_attr)),
         "business_date": getattr(row, date_attr) if date_attr else None,
         "source": getattr(row, "source", None),
         "source_record_id": getattr(row, "source_record_id", None),
         "version": getattr(row, "version", None),
         "raw_payload_hash": getattr(row, "raw_payload_hash", None),
         "available_at": getattr(row, "available_at", None),
         "basis_level": getattr(row, "basis_level", None),
         "evidence_class": getattr(row, "evidence_class", None),
         "quality_status": getattr(row, "quality_status", None),
         "fetched_at": getattr(row, "fetched_at", None),
         "currency": getattr(row, "currency", None),
         "volume": getattr(row, "volume", None),
         "volume_unit": getattr(row, "volume_unit", None),
         "amount": getattr(row, "amount", None),
         "amount_unit": getattr(row, "amount_unit", None),
         "change_pct": getattr(row, "change_pct", None)}
    for f in set(required) | set(prices):
        d[f] = getattr(row, f, None)
    if domain == "cross_source_evidence":
        d.update(source=row.left_source,
                 source_record_id=row.left_source_record_id,
                 version=row.left_version,
                 raw_payload_hash=row.evidence_hash,
                 basis_level=None, evidence_class=row.result_status,
                 quality_status=("QUARANTINED" if row.result_status
                                 in ("CONFLICT", "UNRESOLVED") else None),
                 result_status=row.result_status)
    return d


def register_rule_version(db: Session, domain: str, config: dict,
                          actor: str, now: datetime,
                          rule_version: str = RULE_VERSION):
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


def run_quality(db: Session, domain: str, cutoff: datetime, actor: str,
                now: datetime, config: dict | None = None,
                rule_version: str = RULE_VERSION,
                expected_keys=None, expected_reasons=None) -> dict:
    """Persist run + issues (quant2_data_quality). Idempotent on
    (domain, rule_version, cutoff, input_hash); rollback on failure."""
    model = DOMAINS[domain][0]
    records = [_normalize(domain, r) for r in db.scalars(select(model))]
    result = check_records(domain, records, cutoff, expected_keys,
                           expected_reasons, config)
    existing = db.scalar(select(Quant2QualityRun).where(
        Quant2QualityRun.data_domain == domain,
        Quant2QualityRun.rule_version == rule_version,
        Quant2QualityRun.cutoff == _aware(cutoff),
        Quant2QualityRun.input_hash == result["input_hash"]))
    if existing:
        return {"run_id": existing.id, "status": existing.status,
                "summary": existing.summary, "idempotent_replay": True}
    try:
        register_rule_version(db, domain, config or {}, actor, now,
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
                detail=json.dumps({"run_id": run.id, **i}, default=str),
                source=rule_version, checked_at=_aware(now)))
        db.commit()
    except Exception:
        db.rollback()
        # concurrent identical run: unique constraint -> replay winner
        winner = db.scalar(select(Quant2QualityRun).where(
            Quant2QualityRun.data_domain == domain,
            Quant2QualityRun.rule_version == rule_version,
            Quant2QualityRun.cutoff == _aware(cutoff),
            Quant2QualityRun.input_hash == result["input_hash"]))
        if winner:
            return {"run_id": winner.id, "status": winner.status,
                    "summary": winner.summary, "idempotent_replay": True}
        raise
    return {"run_id": run.id, "status": run.status,
            "summary": run.summary, "idempotent_replay": False,
            "issues": result["issues"]}


def adjudicate(db: Session, issue_id: str, decision: str, basis: str,
               actor: str, now: datetime, run_id: str | None = None,
               grant_formal: bool = False) -> Quant2QualityAdjudication:
    if grant_formal:
        raise ValueError("adjudication can never grant formal-research "
                         "eligibility or bypass PIT/independence gates")
    issue = db.get(Quant2DataQuality, issue_id)
    if issue is None:
        raise ValueError("quality issue not found")
    detail = {}
    try:
        detail = json.loads(issue.detail or "{}")
    except ValueError:
        pass
    if decision == "EXPLAINED_MISSING" and detail.get("category") != "missing":
        raise ValueError("EXPLAINED_MISSING only for missing issues")
    prev = db.scalar(select(Quant2QualityAdjudication).where(
        Quant2QualityAdjudication.issue_id == issue_id).order_by(
        Quant2QualityAdjudication.available_at.desc()))
    row = Quant2QualityAdjudication(
        issue_id=issue_id, run_id=run_id or detail.get("run_id"),
        decision=decision, basis=basis, actor=actor,
        formal_research_eligible=False, observed_at=_aware(now),
        available_at=_aware(now),
        prev_adjudication_id=prev.id if prev else None,
        adjudication_hash=_hash([issue_id, decision, basis, actor,
                                 _aware(now).isoformat(),
                                 prev.id if prev else None]),
        detail={"issue_category": detail.get("category"),
                "issue_status": issue.status})
    db.add(row)
    db.commit()
    return row


def coverage_report(db: Session, cutoff: datetime | None = None) -> dict:
    """Real-row coverage per domain; expected stays UNKNOWN while the
    authoritative calendar is unproven. No simulated data."""
    cutoff = _aware(cutoff) if cutoff else datetime.now(timezone.utc)
    out = {}
    for domain, (model, subj, date_attr, *_rest) in DOMAINS.items():
        rows = [_normalize(domain, r) for r in db.scalars(select(model))]
        dates = [r["business_date"] for r in rows if r["business_date"]]
        hashes = Counter(r["raw_payload_hash"] for r in rows
                         if r["raw_payload_hash"])
        visible = [r for r in rows if _aware(r["available_at"]) is not None
                   and _aware(r["available_at"]) < cutoff]
        out[domain] = {
            "subjects": len({r["subject"] for r in rows}),
            "date_range": [str(min(dates)), str(max(dates))] if dates else None,
            "expected": None,
            "denominator_basis": "UNKNOWN_AUTHORITATIVE_CALENDAR",
            "actual": len(rows),
            "valid_at_cutoff": sum(
                1 for r in visible if r["basis_level"] != "D"
                and r["quality_status"] not in ("INVALID", "QUARANTINED")),
            "current_visible": len(rows), "historical_visible": len(visible),
            "missing": None, "missing_explainable": None,
            "missing_unknown": None,
            "anomaly_invalid": sum(1 for r in rows
                                   if r["quality_status"] == "INVALID"),
            "quarantined": sum(1 for r in rows
                               if r["quality_status"] == "QUARANTINED"),
            "duplicate_payload_rows": sum(v - 1 for v in hashes.values()
                                          if v > 1),
            "basis_distribution": dict(Counter(
                r["basis_level"] or "UNKNOWN" for r in rows)),
            "evidence_distribution": dict(Counter(
                r["evidence_class"] or "UNKNOWN" for r in rows)),
            "sources": sorted({r["source"] for r in rows if r["source"]}),
            "status": "MISSING" if not rows else "PARTIAL",
            "formal_research_eligible": False,
        }
        if domain == "cross_source_evidence":
            out[domain]["cross_source_status"] = dict(Counter(
                r["result_status"] for r in rows))
    for domain, status in UNBUILT_DOMAINS.items():
        out[domain] = {"status": status, "actual": 0, "expected": None,
                       "formal_research_eligible": False}
    return {"cutoff": cutoff.isoformat(), "domains": out,
            "authoritative_calendar": "UNKNOWN",
            "formal_research_gate": "BLOCKED"}


def historical_quality(db: Session, cutoff: datetime) -> dict:
    """Runs/adjudications visible strictly before cutoff only."""
    cutoff = _aware(cutoff)
    runs = db.scalars(select(Quant2QualityRun).where(
        Quant2QualityRun.available_at < cutoff).order_by(
        Quant2QualityRun.available_at)).all()
    adjs = db.scalars(select(Quant2QualityAdjudication).where(
        Quant2QualityAdjudication.available_at < cutoff)).all()
    return {"cutoff": cutoff.isoformat(),
            "runs": [{"id": r.id, "domain": r.data_domain,
                      "status": r.status, "summary": r.summary,
                      "available_at": r.available_at.isoformat()}
                     for r in runs],
            "adjudications_visible": len(adjs)}
