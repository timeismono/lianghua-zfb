"""C07 industry + C08 commodity governance engineering layer.

Trusted-clock discipline (same as C04 observation log / B02 ETF
routes): first_observed_at comes only from the server clock at
registration; caller-supplied available_at is a *claim*, stored as
claimed_available_at for audit, and effective availability is
max(claimed, first_observed_at) -- a claim can delay visibility,
never backfill it. PIT reads additionally require
first_observed_at < cutoff, so even a direct-SQL row with a forged
past available_at is not visible before it was first observed.
evidence_ref is an unverified pointer: HISTORICAL_EVIDENCE rows are
PENDING_VERIFICATION, the string never upgrades authority and no
VERIFIED state is manufactured here.

C07: versioned industry classification + historical-constituent PIT.
No evidence = UNKNOWN; a CURRENT_SNAPSHOT effective_from must not
predate the Asia/Shanghai date of first observation. Constituent
intervals must lie inside the parent version interval, one security
holds one industry at a time per version, known weights per industry
must not sum above 1. Overlapping visible versions that disagree on
constituents isolate as DATA_SOURCE_CONFLICT (no silent winner).

C08: commodity contract registration, rollover evidence (both ends
must belong to the product, effective date inside contract life,
chain continuous), night-session attribution in Asia/Shanghai.
No contract = MISSING; no rollover evidence = BLOCKED, never guessed.

Caller datetimes must be timezone-aware (naive rejected); stored
naive values (SQLite) are read as UTC. Both switches default off;
off = BLOCKED with nothing fabricated.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models import (Quant2CommodityContract, Quant2CommodityRollover,
                        Quant2IndustryClassification,
                        Quant2IndustryConstituent, utc_now)

UTC = timezone.utc
SHANGHAI = ZoneInfo("Asia/Shanghai")
BASES = ("HISTORICAL_EVIDENCE", "CURRENT_SNAPSHOT")
_DELIVERY_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_HASH_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_FAR = date(9999, 12, 31)


def _aware_input(value: datetime | None, field: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError(f"{field} must be a timezone-aware datetime; "
                         "naive wall-clock times are rejected")
    return value.astimezone(UTC)


def _aware_stored(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:  # SQLite drops tzinfo; stored as UTC
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _server_now(_clock) -> datetime:
    """_clock is a test seam for the server clock only (C04 pattern);
    production callers must not pass it."""
    now = _clock() if _clock else utc_now()
    return _aware_input(now, "server clock")


def _effective_available(claimed: datetime | None,
                         first_observed: datetime) -> datetime:
    return max(claimed, first_observed) if claimed else first_observed


def _pit_visible(row, cutoff: datetime) -> bool:
    avail = _aware_stored(row.available_at)
    first = _aware_stored(getattr(row, "first_observed_at", None))
    return (avail is not None and first is not None
            and avail < cutoff and first < cutoff)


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
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be non-empty")
    return value.strip()


def _commit(db: Session) -> None:
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


# --- C07 industry ---------------------------------------------------

def register_classification(db: Session, *, scheme: str, version: str,
                            source: str, basis: str,
                            effective_from: date,
                            effective_to: date | None = None,
                            published_at: datetime | None = None,
                            available_at: datetime | None = None,
                            evidence_ref: str | None = None,
                            raw_payload_hash: str | None = None,
                            enabled: bool | None = None,
                            _clock=None) -> dict:
    """Register one classification version. available_at is the
    caller's claim only; effective availability never predates the
    server first observation."""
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
    now = _server_now(_clock)
    claimed = _aware_input(available_at, "available_at")
    published = _aware_input(published_at, "published_at")
    if published is not None and published > now:
        raise ValueError("published_at in the future rejected")
    if basis == "HISTORICAL_EVIDENCE":
        _require_text(evidence_ref, "evidence_ref")
    if basis == "CURRENT_SNAPSHOT":
        observed_date = now.astimezone(SHANGHAI).date()
        if effective_from < observed_date:
            raise ValueError(
                "backfill refused: CURRENT_SNAPSHOT effective_from "
                f"{effective_from} predates first observation "
                f"{observed_date} (Asia/Shanghai); current constituents "
                "must never be backfilled as history")
    if raw_payload_hash is not None and not _HASH_RE.match(raw_payload_hash):
        raise ValueError("raw_payload_hash must be 64 hex chars")
    existing = (db.query(Quant2IndustryClassification)
                .filter_by(scheme=scheme, version=version).first())
    if existing is not None:
        raise ValueError(f"classification {scheme}/{version} already "
                         "registered (append-only, new version required)")
    avail = _effective_available(claimed, now)
    row = Quant2IndustryClassification(
        scheme=scheme, version=version, source=source, basis=basis,
        effective_from=effective_from, effective_to=effective_to,
        published_at=published, available_at=avail,
        claimed_available_at=claimed, first_observed_at=now,
        evidence_ref=(evidence_ref.strip() if evidence_ref else None),
        raw_payload_hash=raw_payload_hash)
    db.add(row)
    _commit(db)
    return {"status": "OK", "classification_id": row.id,
            "scheme": scheme, "version": version, "basis": basis,
            "available_at": avail.isoformat(),
            "claimed_available_at": claimed.isoformat() if claimed else None,
            "first_observed_at": now.isoformat(),
            "evidence_status": ("PENDING_VERIFICATION"
                                if basis == "HISTORICAL_EVIDENCE"
                                else "CURRENT_SNAPSHOT")}


def _overlap(a_from, a_to, b_from, b_to) -> bool:
    return a_from <= (b_to or _FAR) and b_from <= (a_to or _FAR)


def register_constituents(db: Session, classification_id: str,
                          constituents: list[dict], *,
                          enabled: bool | None = None,
                          _clock=None) -> dict:
    """Append constituents under a registered classification.
    Atomic: the whole batch is validated before any row is added,
    and a failed commit rolls back. Intervals must lie inside the
    parent version; one security, one industry at a time; known
    weights per industry sum to at most 1 over overlapping rows."""
    if not _industry_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_industry_enabled_is_off"]}
    parent = db.get(Quant2IndustryClassification, classification_id)
    if parent is None:
        raise ValueError("classification not found")
    now = _server_now(_clock)
    parent_avail = _aware_stored(parent.available_at)
    parent_first = _aware_stored(parent.first_observed_at)
    existing = (db.query(Quant2IndustryConstituent)
                .filter_by(classification_id=classification_id).all())
    prepared: list[Quant2IndustryConstituent] = []
    for item in constituents or []:
        if not isinstance(item, dict):
            raise ValueError("constituent item must be a dict")
        industry = _require_text(item.get("industry_code"), "industry_code")
        security = _require_text(item.get("security_id"), "security_id")
        eff_from = item.get("effective_from")
        if not isinstance(eff_from, date) or isinstance(eff_from, datetime):
            raise ValueError("constituent effective_from must be a date")
        eff_to = item.get("effective_to")
        if eff_to is not None and eff_to < eff_from:
            raise ValueError("constituent effective_to before from")
        claimed = _aware_input(item.get("available_at"), "available_at")
        avail = _effective_available(claimed, now)
        if parent_avail is not None:
            avail = max(avail, parent_avail)
        if parent.basis == "CURRENT_SNAPSHOT":
            observed_date = (parent_first or now).astimezone(SHANGHAI).date()
            if eff_from < observed_date:
                raise ValueError(
                    "backfill refused: constituent effective_from "
                    f"{eff_from} predates snapshot first observation "
                    f"{observed_date} (Asia/Shanghai)")
        if eff_from < parent.effective_from or (
                parent.effective_to is not None
                and (eff_to is None or eff_to > parent.effective_to
                     or eff_from > parent.effective_to)):
            raise ValueError(
                "constituent interval outside classification version "
                f"interval {parent.effective_from}..{parent.effective_to}")
        weight = item.get("weight")
        weight_dec = None
        if weight is not None:
            try:
                weight_dec = Decimal(str(weight))
            except InvalidOperation:
                raise ValueError("weight must be a decimal number") from None
            if not weight_dec.is_finite() or not (
                    Decimal(0) <= weight_dec <= Decimal(1)):
                raise ValueError("weight must be within [0, 1]")
        for other in existing + prepared:
            if other.security_id == security and _overlap(
                    eff_from, eff_to, other.effective_from,
                    other.effective_to):
                raise ValueError(
                    f"constituent {security} already registered with an "
                    "overlapping interval in this version (one security, "
                    "one industry at a time; append-only)")
        if weight_dec is not None:
            total = weight_dec + sum(
                (o.weight for o in existing + prepared
                 if o.industry_code == industry and o.weight is not None
                 and _overlap(eff_from, eff_to, o.effective_from,
                              o.effective_to)), Decimal(0))
            if total > Decimal(1):
                raise ValueError(
                    f"constituent weights for industry {industry} sum "
                    f"to {total} > 1 over overlapping intervals")
        prepared.append(Quant2IndustryConstituent(
            classification_id=classification_id, industry_code=industry,
            security_id=security, weight=weight_dec,
            effective_from=eff_from, effective_to=eff_to,
            available_at=avail, claimed_available_at=claimed,
            first_observed_at=now))
    for row in prepared:
        db.add(row)
    _commit(db)
    return {"status": "OK", "classification_id": classification_id,
            "added": len(prepared),
            "first_observed_at": now.isoformat()}


def _visible_members(db, version, industry_code, query_date, cutoff):
    rows = (db.query(Quant2IndustryConstituent)
            .filter_by(classification_id=version.id,
                       industry_code=industry_code).all())
    return [r for r in rows
            if r.effective_from <= query_date
            and (r.effective_to is None or r.effective_to >= query_date)
            and _pit_visible(r, cutoff)]


def constituents_pit(db: Session, scheme: str, industry_code: str,
                     query_date: date, cutoff: datetime, *,
                     enabled: bool | None = None) -> dict:
    """PIT constituent selection: version covering query_date, both
    available_at and first_observed_at strictly before cutoff.
    Same-effective_from visible versions disagreeing on constituents
    isolate as DATA_SOURCE_CONFLICT; a later snapshot superseding a
    historical version is flagged, never silent."""
    if not _industry_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_industry_enabled_is_off"]}
    cutoff = _aware_input(cutoff, "cutoff")
    base = {"scheme": scheme, "industry_code": industry_code,
            "query_date": str(query_date), "constituents": []}
    any_registered = (db.query(Quant2IndustryClassification)
                      .filter_by(scheme=scheme).count())
    if not any_registered:
        return {**base, "status": "UNKNOWN",
                "reasons": ["no_classification_evidence_registered"]}
    versions = (db.query(Quant2IndustryClassification)
                .filter(Quant2IndustryClassification.scheme == scheme,
                        Quant2IndustryClassification.effective_from
                        <= query_date).all())
    visible = [v for v in versions
               if (v.effective_to is None or v.effective_to >= query_date)
               and _pit_visible(v, cutoff)]
    if not visible:
        return {**base, "status": "UNKNOWN",
                "reasons": ["no_pit_visible_classification_version"]}
    latest_from = max(v.effective_from for v in visible)
    tier = sorted((v for v in visible if v.effective_from == latest_from),
                  key=lambda v: (v.version, v.source))
    member_sets = {}
    for v in tier:
        members = _visible_members(db, v, industry_code, query_date, cutoff)
        member_sets[v.id] = (v, members,
                             frozenset((m.security_id, str(m.weight))
                                       for m in members))
    distinct = {s for _, _, s in member_sets.values()}
    if len(tier) > 1 and len(distinct) > 1:
        return {**base, "status": "DATA_SOURCE_CONFLICT",
                "reasons": ["overlapping_versions_disagree_no_winner"],
                "claims": [{"classification_version": v.version,
                            "source": v.source, "basis": v.basis,
                            "constituent_count": len(m)}
                           for v, m, _ in member_sets.values()]}
    version, members, _ = member_sets[tier[0].id]
    reasons = []
    if len(tier) > 1:
        reasons.append("duplicate_versions_agree")
    if version.basis == "CURRENT_SNAPSHOT" and any(
            v.basis == "HISTORICAL_EVIDENCE" and v.id != version.id
            for v in visible):
        reasons.append("snapshot_supersedes_historical_version")
    if not members:
        return {**base, "status": "MISSING",
                "classification_version": version.version,
                "reasons": reasons + ["no_pit_visible_constituents"]}
    securities = [m.security_id for m in members]
    if len(set(securities)) != len(securities):
        return {**base, "status": "DATA_SOURCE_CONFLICT",
                "classification_version": version.version,
                "reasons": reasons + ["duplicate_security_rows"]}
    known_weights = [m.weight for m in members if m.weight is not None]
    weight_sum = sum(known_weights, Decimal(0))
    if weight_sum > Decimal(1):
        reasons.append("weight_sum_exceeds_1")
    return {**base, "status": "OK",
            "classification_version": version.version,
            "basis": version.basis, "source": version.source,
            "evidence_ref": version.evidence_ref,
            "evidence_status": ("PENDING_VERIFICATION"
                                if version.basis == "HISTORICAL_EVIDENCE"
                                else "CURRENT_SNAPSHOT"),
            "first_observed_at": _aware_stored(
                version.first_observed_at).isoformat()
            if version.first_observed_at else None,
            "weight_sum": str(weight_sum),
            "weight_complete": len(known_weights) == len(members),
            "reasons": reasons,
            "constituents": [
                {"security_id": r.security_id,
                 "weight": str(r.weight) if r.weight is not None else None,
                 "effective_from": str(r.effective_from),
                 "available_at": _aware_stored(r.available_at).isoformat(),
                 "first_observed_at": _aware_stored(
                     r.first_observed_at).isoformat()
                 if r.first_observed_at else None}
                for r in sorted(members, key=lambda r: r.security_id)]}


def industry_status(db: Session, *, enabled: bool | None = None) -> dict:
    if not _industry_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_industry_enabled_is_off"],
                "industry_status": "UNKNOWN"}
    total = db.query(Quant2IndustryClassification).count()
    constituents = db.query(Quant2IndustryConstituent).count()
    if not total or not constituents:
        return {"status": "OK", "industry_status": "UNKNOWN",
                "classifications": total, "constituents": constituents,
                "reasons": ["no_classification_evidence_registered"
                            if not total else
                            "classifications_without_constituents"]}
    return {"status": "OK", "industry_status": "PARTIAL",
            "classifications": total, "constituents": constituents}


# --- C08 commodity --------------------------------------------------

def register_contract(db: Session, *, exchange: str, product_code: str,
                      contract_code: str, delivery_month: str,
                      source: str, listed_date: date | None = None,
                      last_trade_date: date | None = None,
                      night_session: bool = False,
                      evidence_ref: str | None = None,
                      available_at: datetime | None = None,
                      enabled: bool | None = None,
                      _clock=None) -> dict:
    if not _commodity_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_commodity_enabled_is_off"]}
    exchange = _require_text(exchange, "exchange").upper()
    product_code = _require_text(product_code, "product_code").upper()
    contract_code = _require_text(contract_code, "contract_code").upper()
    source = _require_text(source, "source")
    if not _DELIVERY_RE.match(delivery_month or ""):
        raise ValueError("delivery_month must be YYYY-MM")
    if not contract_code.startswith(product_code):
        raise ValueError("contract_code must start with product_code")
    suffix = contract_code[len(product_code):]
    if re.fullmatch(r"\d{4}", suffix):
        implied = f"20{suffix[:2]}-{suffix[2:]}"
        if implied != delivery_month:
            raise ValueError(
                f"contract_code {contract_code} implies delivery_month "
                f"{implied}, not {delivery_month}")
    if (listed_date and last_trade_date
            and last_trade_date < listed_date):
        raise ValueError("last_trade_date before listed_date")
    now = _server_now(_clock)
    claimed = _aware_input(available_at, "available_at")
    existing = (db.query(Quant2CommodityContract)
                .filter_by(exchange=exchange,
                           contract_code=contract_code).first())
    if existing is not None:
        raise ValueError(f"contract {exchange}/{contract_code} already "
                         "registered (append-only)")
    avail = _effective_available(claimed, now)
    row = Quant2CommodityContract(
        exchange=exchange, product_code=product_code,
        contract_code=contract_code, delivery_month=delivery_month,
        listed_date=listed_date, last_trade_date=last_trade_date,
        night_session=bool(night_session), source=source,
        evidence_ref=(evidence_ref.strip() if evidence_ref else None),
        available_at=avail, claimed_available_at=claimed,
        first_observed_at=now)
    db.add(row)
    _commit(db)
    return {"status": "OK", "contract_id": row.id,
            "exchange": exchange, "contract_code": contract_code,
            "night_session": bool(night_session),
            "available_at": avail.isoformat(),
            "first_observed_at": now.isoformat()}


def register_rollover(db: Session, *, exchange: str, product_code: str,
                      from_contract: str, to_contract: str,
                      effective_date: date, rule: str,
                      evidence_ref: str | None,
                      available_at: datetime | None = None,
                      enabled: bool | None = None,
                      _clock=None) -> dict:
    """Rollover registration. Evidence is mandatory; both contracts
    must belong to the product, the effective date must fall inside
    both contracts' known life, and the chain must be continuous."""
    if not _commodity_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_commodity_enabled_is_off"]}
    if not (evidence_ref or "").strip():
        return {"status": "BLOCKED",
                "reasons": ["rollover_evidence_missing"]}
    rule = _require_text(rule, "rule")
    exchange = _require_text(exchange, "exchange").upper()
    product_code = _require_text(product_code, "product_code").upper()
    from_contract = _require_text(from_contract, "from_contract").upper()
    to_contract = _require_text(to_contract, "to_contract").upper()
    if from_contract == to_contract:
        raise ValueError("from_contract must differ from to_contract")
    rows = {}
    for code in (from_contract, to_contract):
        known = (db.query(Quant2CommodityContract)
                 .filter_by(exchange=exchange, contract_code=code).first())
        if known is None:
            return {"status": "BLOCKED",
                    "reasons": [f"contract_not_registered:{code}"]}
        if known.product_code != product_code:
            return {"status": "BLOCKED",
                    "reasons": [f"contract_product_mismatch:{code}"]}
        rows[code] = known
    to_row, from_row = rows[to_contract], rows[from_contract]
    if ((to_row.listed_date and effective_date < to_row.listed_date)
            or (to_row.last_trade_date
                and effective_date > to_row.last_trade_date)
            or (from_row.last_trade_date
                and effective_date > from_row.last_trade_date)):
        return {"status": "BLOCKED",
                "reasons": ["rollover_effective_outside_contract_life"]}
    chain = (db.query(Quant2CommodityRollover)
             .filter_by(exchange=exchange, product_code=product_code)
             .order_by(Quant2CommodityRollover.effective_date).all())
    for other in chain:
        if other.effective_date == effective_date:
            raise ValueError("rollover for product/effective_date already "
                             "registered (append-only)")
    predecessor = [r for r in chain if r.effective_date < effective_date]
    successor = [r for r in chain if r.effective_date > effective_date]
    if predecessor and predecessor[-1].to_contract != from_contract:
        return {"status": "BLOCKED",
                "reasons": ["rollover_chain_discontinuity"]}
    if successor and successor[0].from_contract != to_contract:
        return {"status": "BLOCKED",
                "reasons": ["rollover_chain_discontinuity"]}
    now = _server_now(_clock)
    claimed = _aware_input(available_at, "available_at")
    avail = _effective_available(claimed, now)
    row = Quant2CommodityRollover(
        exchange=exchange, product_code=product_code,
        from_contract=from_contract, to_contract=to_contract,
        effective_date=effective_date, rule=rule,
        evidence_ref=evidence_ref.strip(),
        available_at=avail, claimed_available_at=claimed,
        first_observed_at=now)
    db.add(row)
    _commit(db)
    return {"status": "OK", "rollover_id": row.id,
            "to_contract": to_contract,
            "effective_date": str(effective_date),
            "available_at": avail.isoformat(),
            "claimed_available_at": claimed.isoformat() if claimed else None,
            "first_observed_at": now.isoformat(),
            "evidence_status": "PENDING_VERIFICATION"}


def main_contract(db: Session, exchange: str, product_code: str,
                  query_date: date, cutoff: datetime, *,
                  enabled: bool | None = None) -> dict:
    """Main contract by rollover evidence only, PIT-visible by both
    available_at and first_observed_at. An expired / not-yet-listed
    / not-PIT-visible to-contract is BLOCKED, never returned as OK."""
    if not _commodity_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_commodity_enabled_is_off"],
                "commodity_status": "MISSING", "main_contract": None}
    cutoff = _aware_input(cutoff, "cutoff")
    exchange = (exchange or "").strip().upper()
    product_code = (product_code or "").strip().upper()
    base = {"exchange": exchange, "product_code": product_code,
            "query_date": str(query_date), "main_contract": None}
    contracts = (db.query(Quant2CommodityContract)
                 .filter_by(exchange=exchange,
                            product_code=product_code).all())
    if not contracts:
        return {**base, "status": "MISSING",
                "commodity_status": "MISSING",
                "reasons": ["no_contract_registered"]}
    rollovers = (db.query(Quant2CommodityRollover)
                 .filter_by(exchange=exchange,
                            product_code=product_code).all())
    visible = [r for r in rollovers
               if r.effective_date <= query_date
               and _pit_visible(r, cutoff)]
    if not visible:
        return {**base, "status": "BLOCKED",
                "commodity_status": "PARTIAL",
                "reasons": ["rollover_evidence_missing_or_not_pit_visible"]}
    latest = max(visible, key=lambda r: r.effective_date)
    to_row = next((c for c in contracts
                   if c.contract_code == latest.to_contract), None)
    if to_row is None:
        return {**base, "status": "BLOCKED",
                "commodity_status": "PARTIAL",
                "reasons": ["main_contract_not_registered_for_product"]}
    if not _pit_visible(to_row, cutoff):
        return {**base, "status": "BLOCKED",
                "commodity_status": "PARTIAL",
                "reasons": ["main_contract_not_pit_visible"]}
    if to_row.last_trade_date and query_date > to_row.last_trade_date:
        return {**base, "status": "BLOCKED",
                "commodity_status": "PARTIAL",
                "expired_contract": latest.to_contract,
                "reasons": ["main_contract_expired_no_successor_evidence"]}
    if to_row.listed_date and query_date < to_row.listed_date:
        return {**base, "status": "BLOCKED",
                "commodity_status": "PARTIAL",
                "reasons": ["main_contract_not_yet_listed"]}
    return {**base, "status": "OK", "commodity_status": "PARTIAL",
            "main_contract": latest.to_contract,
            "rollover_effective_date": str(latest.effective_date),
            "rule": latest.rule, "evidence_ref": latest.evidence_ref,
            "evidence_status": "PENDING_VERIFICATION",
            "first_observed_at": _aware_stored(
                latest.first_observed_at).isoformat()
            if latest.first_observed_at else None}


def night_session_attribution(db: Session, exchange: str,
                              contract_code: str, moment: datetime, *,
                              enabled: bool | None = None) -> dict:
    """Attribute a timestamp to a session date in Asia/Shanghai.
    Night session 21:00-02:30: the evening part belongs to the next
    calendar day, the post-midnight part to that same (local) date;
    whether either is a trading day needs the authoritative
    calendar, so trading_day_status stays UNKNOWN."""
    if not _commodity_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_commodity_enabled_is_off"]}
    moment = _aware_input(moment, "moment")
    contract = (db.query(Quant2CommodityContract)
                .filter_by(exchange=(exchange or "").strip().upper(),
                           contract_code=(contract_code or "").strip().upper())
                .first())
    if contract is None:
        return {"status": "MISSING", "commodity_status": "MISSING",
                "contract_code": contract_code,
                "reasons": ["contract_not_registered"]}
    local = moment.astimezone(SHANGHAI)
    session, session_date = "DAY", local.date()
    if contract.night_session:
        if local.time() >= time(21, 0):
            session, session_date = "NIGHT", local.date() + timedelta(days=1)
        elif local.time() < time(2, 30):
            session, session_date = "NIGHT", local.date()
    return {"status": "OK", "contract_code": contract.contract_code,
            "session": session, "session_date": str(session_date),
            "session_timezone": "Asia/Shanghai",
            "session_date_basis":
                "calendar_day_pending_authoritative_calendar",
            "trading_day_status": "UNKNOWN",
            "reasons": ["trading_day_requires_authoritative_calendar"]}


def commodity_status(db: Session, *, enabled: bool | None = None) -> dict:
    if not _commodity_enabled(enabled):
        return {"status": "BLOCKED",
                "reasons": ["quant2_commodity_enabled_is_off"],
                "commodity_status": "MISSING"}
    total = db.query(Quant2CommodityContract).count()
    rollovers = db.query(Quant2CommodityRollover).count()
    if not total or not rollovers:
        return {"status": "OK", "commodity_status": "MISSING",
                "contracts": total, "rollovers": rollovers,
                "reasons": ["no_contract_registered" if not total
                            else "rollover_evidence_missing"]}
    return {"status": "OK", "commodity_status": "PARTIAL",
            "contracts": total, "rollovers": rollovers}
