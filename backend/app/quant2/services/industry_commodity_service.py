"""C07 industry + C08 commodity governance engineering layer.

C07: versioned industry classification registration (scheme /
version / source / available_at) and historical-constituent PIT
selection. No evidence = UNKNOWN; a CURRENT_SNAPSHOT can never be
backfilled onto historical effective dates; HISTORICAL_EVIDENCE
requires an evidence reference. Strict available_at < cutoff;
NULL available_at (D-grade) is never PIT-visible.

C08: commodity contract registration, rollover (main-contract
switch) evidence, night-session attribution. No registered
contract = explicit MISSING; rollover without evidence is refused
at registration and BLOCKED at query time, never guessed from
volume/open-interest heuristics.

Both switches default off; off = BLOCKED with nothing fabricated.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models import (Quant2CommodityContract, Quant2CommodityRollover,
                        Quant2IndustryClassification,
                        Quant2IndustryConstituent)

UTC = timezone.utc
BASES = ("HISTORICAL_EVIDENCE", "CURRENT_SNAPSHOT")
_DELIVERY_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _industry_enabled(enabled: bool | None) -> bool:
    if enabled is not None:
        return bool(enabled)
    from app.config import settings
    return bool(settings.quant2_industry_enabled)


def _commodity_enabled(enabled: bool | None) -> bool:
    if enabled is not None:
        return bool(enabled)
    from app.config import settings
    return bool(settings.quant2_commodity_enabled)


def _require_text(value: str | None, field: str) -> str:
    text = (value or "").strip()
    if not text:
        raise ValueError(f"{field} must be non-empty")
    return text


# --- C07 industry ---------------------------------------------------

def register_classification(db: Session, *, scheme: str, version: str,
                            source: str, basis: str,
                            effective_from: date,
                            effective_to: date | None = None,
                            published_at: datetime | None = None,
                            available_at: datetime | None = None,
                            evidence_ref: str | None = None,
                            raw_payload_hash: str | None = None,
                            enabled: bool | None = None) -> dict:
    """Register one classification version. Refuses historical
    claims without evidence and current snapshots backdated before
    their observation date (backfill refusal)."""
    if not _industry_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_industry_enabled_is_off"]}
    scheme = _require_text(scheme, "scheme")
    version = _require_text(version, "version")
    source = _require_text(source, "source")
    if basis not in BASES:
        raise ValueError(f"basis must be one of {BASES}")
    if effective_to is not None and effective_to < effective_from:
        raise ValueError("effective_to before effective_from")
    available_at = _aware(available_at)
    if basis == "HISTORICAL_EVIDENCE":
        _require_text(evidence_ref, "evidence_ref")
    if basis == "CURRENT_SNAPSHOT":
        if available_at is None:
            raise ValueError(
                "CURRENT_SNAPSHOT requires available_at (observation "
                "time); an undated snapshot cannot be governed")
        if effective_from < available_at.date():
            raise ValueError(
                "backfill refused: CURRENT_SNAPSHOT effective_from "
                f"{effective_from} predates observation "
                f"{available_at.date()}; current constituents must "
                "never be backfilled as history")
    if raw_payload_hash is not None and len(raw_payload_hash) != 64:
        raise ValueError("raw_payload_hash must be 64 hex chars")
    existing = (db.query(Quant2IndustryClassification)
                .filter_by(scheme=scheme, version=version).first())
    if existing is not None:
        raise ValueError(f"classification {scheme}/{version} already "
                         "registered (append-only, new version required)")
    row = Quant2IndustryClassification(
        scheme=scheme, version=version, source=source, basis=basis,
        effective_from=effective_from, effective_to=effective_to,
        published_at=_aware(published_at), available_at=available_at,
        evidence_ref=(evidence_ref or None),
        raw_payload_hash=raw_payload_hash)
    db.add(row)
    db.commit()
    return {"status": "OK", "classification_id": row.id,
            "scheme": scheme, "version": version, "basis": basis,
            "available_at": available_at.isoformat()
            if available_at else None}


def register_constituents(db: Session, classification_id: str,
                          constituents: list[dict], *,
                          enabled: bool | None = None) -> dict:
    """Append constituents under a registered classification.
    Each item: industry_code, security_id, effective_from,
    optional effective_to/weight/available_at (defaults to the
    classification available_at). Backfill rules of the parent
    classification apply per row."""
    if not _industry_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_industry_enabled_is_off"]}
    parent = db.get(Quant2IndustryClassification, classification_id)
    if parent is None:
        raise ValueError("classification not found")
    parent_avail = _aware(parent.available_at)
    added = 0
    for item in constituents or []:
        industry = _require_text(item.get("industry_code"),
                                 "industry_code")
        security = _require_text(item.get("security_id"), "security_id")
        eff_from = item["effective_from"]
        eff_to = item.get("effective_to")
        if eff_to is not None and eff_to < eff_from:
            raise ValueError("constituent effective_to before from")
        avail = _aware(item.get("available_at")) or parent_avail
        if parent.basis == "CURRENT_SNAPSHOT":
            if avail is None or eff_from < avail.date():
                raise ValueError(
                    "backfill refused: constituent effective_from "
                    f"{eff_from} predates snapshot observation; "
                    "current constituents must never fill history")
        weight = item.get("weight")
        if weight is not None and not (Decimal(0) <= Decimal(str(weight))
                                       <= Decimal(1)):
            raise ValueError("weight must be within [0, 1]")
        dup = (db.query(Quant2IndustryConstituent)
               .filter_by(classification_id=classification_id,
                          industry_code=industry, security_id=security,
                          effective_from=eff_from).first())
        if dup is not None:
            raise ValueError(
                f"constituent {industry}/{security}/{eff_from} "
                "already registered (append-only)")
        db.add(Quant2IndustryConstituent(
            classification_id=classification_id, industry_code=industry,
            security_id=security,
            weight=Decimal(str(weight)) if weight is not None else None,
            effective_from=eff_from, effective_to=eff_to,
            available_at=avail))
        added += 1
    db.commit()
    return {"status": "OK", "classification_id": classification_id,
            "added": added}


def constituents_pit(db: Session, scheme: str, industry_code: str,
                     query_date: date, cutoff: datetime, *,
                     enabled: bool | None = None) -> dict:
    """PIT constituent selection: classification version covering
    query_date with available_at < cutoff (strict, NULL never
    visible), constituents likewise. No classification evidence at
    all = UNKNOWN; version known but no visible constituents =
    MISSING; never falls back to a future/current snapshot."""
    if not _industry_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_industry_enabled_is_off"]}
    cutoff = _aware(cutoff)
    any_registered = (db.query(Quant2IndustryClassification)
                      .filter_by(scheme=scheme).count())
    if not any_registered:
        return {"status": "UNKNOWN", "scheme": scheme,
                "industry_code": industry_code,
                "query_date": str(query_date), "constituents": [],
                "reasons": ["no_classification_evidence_registered"]}
    versions = (db.query(Quant2IndustryClassification)
                .filter(Quant2IndustryClassification.scheme == scheme,
                        Quant2IndustryClassification.effective_from
                        <= query_date)
                .all())
    visible = [v for v in versions
               if (v.effective_to is None
                   or v.effective_to >= query_date)
               and _aware(v.available_at) is not None
               and _aware(v.available_at) < cutoff]
    if not visible:
        return {"status": "UNKNOWN", "scheme": scheme,
                "industry_code": industry_code,
                "query_date": str(query_date), "constituents": [],
                "reasons": ["no_pit_visible_classification_version"]}
    version = max(visible,
                  key=lambda v: (v.effective_from,
                                 _aware(v.available_at)))
    rows = (db.query(Quant2IndustryConstituent)
            .filter_by(classification_id=version.id,
                       industry_code=industry_code).all())
    members = [r for r in rows
               if r.effective_from <= query_date
               and (r.effective_to is None
                    or r.effective_to >= query_date)
               and _aware(r.available_at) is not None
               and _aware(r.available_at) < cutoff]
    if not members:
        return {"status": "MISSING", "scheme": scheme,
                "industry_code": industry_code,
                "query_date": str(query_date),
                "classification_version": version.version,
                "constituents": [],
                "reasons": ["no_pit_visible_constituents"]}
    return {"status": "OK", "scheme": scheme,
            "industry_code": industry_code,
            "query_date": str(query_date),
            "classification_version": version.version,
            "basis": version.basis, "source": version.source,
            "evidence_ref": version.evidence_ref,
            "constituents": [
                {"security_id": r.security_id,
                 "weight": str(r.weight) if r.weight is not None else None,
                 "effective_from": str(r.effective_from),
                 "available_at": _aware(r.available_at).isoformat()}
                for r in sorted(members, key=lambda r: r.security_id)]}


def industry_status(db: Session, *,
                    enabled: bool | None = None) -> dict:
    if not _industry_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_industry_enabled_is_off"],
                "industry_status": "UNKNOWN"}
    total = db.query(Quant2IndustryClassification).count()
    if not total:
        return {"status": "OK", "industry_status": "UNKNOWN",
                "classifications": 0,
                "reasons": ["no_classification_evidence_registered"]}
    return {"status": "OK", "industry_status": "PARTIAL",
            "classifications": total,
            "constituents": db.query(Quant2IndustryConstituent).count()}


# --- C08 commodity --------------------------------------------------

def register_contract(db: Session, *, exchange: str, product_code: str,
                      contract_code: str, delivery_month: str,
                      source: str, listed_date: date | None = None,
                      last_trade_date: date | None = None,
                      night_session: bool = False,
                      evidence_ref: str | None = None,
                      available_at: datetime | None = None,
                      enabled: bool | None = None) -> dict:
    if not _commodity_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_commodity_enabled_is_off"]}
    exchange = _require_text(exchange, "exchange")
    product_code = _require_text(product_code, "product_code")
    contract_code = _require_text(contract_code, "contract_code")
    source = _require_text(source, "source")
    if not _DELIVERY_RE.match(delivery_month or ""):
        raise ValueError("delivery_month must be YYYY-MM")
    if (listed_date and last_trade_date
            and last_trade_date < listed_date):
        raise ValueError("last_trade_date before listed_date")
    existing = (db.query(Quant2CommodityContract)
                .filter_by(exchange=exchange,
                           contract_code=contract_code).first())
    if existing is not None:
        raise ValueError(f"contract {exchange}/{contract_code} already "
                         "registered (append-only)")
    row = Quant2CommodityContract(
        exchange=exchange, product_code=product_code,
        contract_code=contract_code, delivery_month=delivery_month,
        listed_date=listed_date, last_trade_date=last_trade_date,
        night_session=bool(night_session), source=source,
        evidence_ref=(evidence_ref or None),
        available_at=_aware(available_at))
    db.add(row)
    db.commit()
    return {"status": "OK", "contract_id": row.id,
            "exchange": exchange, "contract_code": contract_code,
            "night_session": bool(night_session)}


def register_rollover(db: Session, *, exchange: str, product_code: str,
                      from_contract: str, to_contract: str,
                      effective_date: date, rule: str,
                      evidence_ref: str | None,
                      available_at: datetime | None = None,
                      enabled: bool | None = None) -> dict:
    """Rollover registration. Evidence is mandatory: without it the
    switch is BLOCKED, never inferred."""
    if not _commodity_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_commodity_enabled_is_off"]}
    if not (evidence_ref or "").strip():
        return {"status": "BLOCKED",
                "reasons": ["rollover_evidence_missing"]}
    rule = _require_text(rule, "rule")
    if from_contract == to_contract:
        raise ValueError("from_contract must differ from to_contract")
    for code in (from_contract, to_contract):
        known = (db.query(Quant2CommodityContract)
                 .filter_by(exchange=exchange, contract_code=code)
                 .first())
        if known is None:
            return {"status": "BLOCKED",
                    "reasons": [f"contract_not_registered:{code}"]}
    existing = (db.query(Quant2CommodityRollover)
                .filter_by(exchange=exchange, product_code=product_code,
                           effective_date=effective_date).first())
    if existing is not None:
        raise ValueError("rollover for product/effective_date already "
                         "registered (append-only)")
    row = Quant2CommodityRollover(
        exchange=exchange, product_code=product_code,
        from_contract=from_contract, to_contract=to_contract,
        effective_date=effective_date, rule=rule,
        evidence_ref=evidence_ref.strip(),
        available_at=_aware(available_at))
    db.add(row)
    db.commit()
    return {"status": "OK", "rollover_id": row.id,
            "to_contract": to_contract,
            "effective_date": str(effective_date)}


def main_contract(db: Session, exchange: str, product_code: str,
                  query_date: date, cutoff: datetime, *,
                  enabled: bool | None = None) -> dict:
    """Main contract by rollover evidence only. No contracts =
    MISSING; contracts but no PIT-visible rollover evidence =
    BLOCKED (never guessed from volume/open interest)."""
    if not _commodity_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_commodity_enabled_is_off"],
                "commodity_status": "MISSING", "main_contract": None}
    cutoff = _aware(cutoff)
    contracts = (db.query(Quant2CommodityContract)
                 .filter_by(exchange=exchange,
                            product_code=product_code).all())
    if not contracts:
        return {"status": "MISSING", "commodity_status": "MISSING",
                "exchange": exchange, "product_code": product_code,
                "query_date": str(query_date), "main_contract": None,
                "reasons": ["no_contract_registered"]}
    rollovers = (db.query(Quant2CommodityRollover)
                 .filter_by(exchange=exchange,
                            product_code=product_code).all())
    visible = [r for r in rollovers
               if r.effective_date <= query_date
               and _aware(r.available_at) is not None
               and _aware(r.available_at) < cutoff]
    if not visible:
        return {"status": "BLOCKED", "commodity_status": "PARTIAL",
                "exchange": exchange, "product_code": product_code,
                "query_date": str(query_date), "main_contract": None,
                "reasons": ["rollover_evidence_missing_or_not_pit_visible"]}
    latest = max(visible, key=lambda r: r.effective_date)
    return {"status": "OK", "commodity_status": "PARTIAL",
            "exchange": exchange, "product_code": product_code,
            "query_date": str(query_date),
            "main_contract": latest.to_contract,
            "rollover_effective_date": str(latest.effective_date),
            "rule": latest.rule, "evidence_ref": latest.evidence_ref}


def night_session_attribution(db: Session, exchange: str,
                              contract_code: str, moment: datetime, *,
                              enabled: bool | None = None) -> dict:
    """Attribute a timestamp to a trading-session date. Night
    session (>=21:00 local wall time as supplied) belongs to the
    next calendar day; whether that day is a trading day needs the
    authoritative calendar, so trading_day_status stays UNKNOWN
    here rather than inferred from weekday."""
    if not _commodity_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_commodity_enabled_is_off"]}
    contract = (db.query(Quant2CommodityContract)
                .filter_by(exchange=exchange,
                           contract_code=contract_code).first())
    if contract is None:
        return {"status": "MISSING", "commodity_status": "MISSING",
                "contract_code": contract_code,
                "reasons": ["contract_not_registered"]}
    local_date = moment.date()
    if contract.night_session and moment.time() >= time(21, 0):
        session_date = local_date + timedelta(days=1)
        session = "NIGHT"
    else:
        session_date = local_date
        session = "DAY"
    return {"status": "OK", "contract_code": contract_code,
            "session": session, "session_date": str(session_date),
            "trading_day_status": "UNKNOWN",
            "reasons": ["trading_day_requires_authoritative_calendar"]}


def commodity_status(db: Session, *,
                     enabled: bool | None = None) -> dict:
    if not _commodity_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_commodity_enabled_is_off"],
                "commodity_status": "MISSING"}
    total = db.query(Quant2CommodityContract).count()
    if not total:
        return {"status": "OK", "commodity_status": "MISSING",
                "contracts": 0,
                "reasons": ["no_contract_registered"]}
    return {"status": "OK", "commodity_status": "PARTIAL",
            "contracts": total,
            "rollovers": db.query(Quant2CommodityRollover).count()}
