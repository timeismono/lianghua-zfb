"""2026-12-25 audit regression: P0x2 + P1x9 counterexamples.

Core: caller-claimed available_at can never backfill past the
server first observation; evidence_ref never upgrades authority.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.models import (Quant2CommodityContract, Quant2CommodityRollover,
                        Quant2IndustryClassification)
from app.quant2.services import etf_foundation_service as etf
from app.quant2.services import industry_commodity_service as svc
from app.quant2.services import index_foundation_service as idx_svc
from tests.conftest import login

UTC = timezone.utc
NOW = datetime(2026, 12, 25, 1, 0, tzinfo=UTC)  # 09:00 Shanghai
ON = {"enabled": True, "_clock": lambda: NOW}
PAST = datetime(2020, 1, 1, tzinfo=UTC)


def _hist(db, version="2021", source="sw_official", **kw):
    args = dict(scheme="SW2021", version=version, source=source,
                basis="HISTORICAL_EVIDENCE",
                effective_from=date(2021, 7, 30),
                effective_to=date(2022, 12, 31),
                available_at=PAST, evidence_ref="x")
    args.update(kw)
    return svc.register_classification(db, **args, **ON)


def test_p0_forged_past_claim_never_backfills(db_session_factory):
    with db_session_factory() as db:
        reg = _hist(db)
        # claim stored for audit; effective availability = first obs
        assert reg["claimed_available_at"].startswith("2020-01-01")
        assert reg["available_at"] == NOW.isoformat()
        assert reg["evidence_status"] == "PENDING_VERIFICATION"
        svc.register_constituents(db, reg["classification_id"], [{
            "industry_code": "801010", "security_id": "CN_SH:600000",
            "effective_from": date(2021, 7, 30),
            "effective_to": date(2022, 12, 31),
            "available_at": PAST}], **ON)
        # PIT in 2021: not visible, forged claim does not help
        out = svc.constituents_pit(db, "SW2021", "801010",
                                   date(2021, 8, 15),
                                   datetime(2021, 8, 16, tzinfo=UTC),
                                   enabled=True)
        assert out["status"] == "UNKNOWN"
        # after first observation it is visible, still unverified
        out = svc.constituents_pit(db, "SW2021", "801010",
                                   date(2021, 8, 15),
                                   NOW + timedelta(days=1), enabled=True)
        assert out["status"] == "OK"
        assert out["evidence_status"] == "PENDING_VERIFICATION"
        # snapshot with forged past claim + old effective: refused
        with pytest.raises(ValueError, match="backfill refused"):
            svc.register_classification(
                db, scheme="SW2021", version="snap", source="x",
                basis="CURRENT_SNAPSHOT", effective_from=date(2020, 1, 1),
                available_at=PAST, **ON)


def test_p0_direct_row_forged_available_not_pit_visible(
        db_session_factory):
    with db_session_factory() as db:
        db.add(Quant2IndustryClassification(
            scheme="SW2021", version="direct", source="sql",
            basis="HISTORICAL_EVIDENCE", effective_from=date(2020, 1, 1),
            available_at=NOW, claimed_available_at=PAST,
            first_observed_at=NOW, evidence_ref="x"))
        db.commit()
        out = svc.constituents_pit(db, "SW2021", "801010",
                                   date(2020, 6, 1),
                                   datetime(2020, 6, 2, tzinfo=UTC),
                                   enabled=True)
        assert out["status"] == "UNKNOWN"
        # DB CHECK: available_at before first_observed_at refused
        db.add(Quant2IndustryClassification(
            scheme="SW2021", version="bad", source="sql",
            basis="HISTORICAL_EVIDENCE", effective_from=date(2020, 1, 1),
            available_at=PAST, first_observed_at=NOW, evidence_ref="x"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_p1_1_census_canonical_dedup(db_session_factory):
    with db_session_factory() as db:
        idx_svc.seed_profiles(db, observed_at=NOW)
        etf.register_mapping(
            db, "CN_SH:510300", index_id="CSI:000300",
            relation_type="FULL_REPLICATION",
            evidence_source="fund_prospectus", source="evidence_a",
            observed_at=NOW)
        out = etf.mapping_census(
            db, ["510300", "510300", "cn_sh:510300", " CN_SH:510300 ",
                 None, None, ["x"]],
            date(2026, 12, 25), NOW + timedelta(days=1), enabled=True)
        assert out["denominator"] == 1
        assert out["counts"]["KNOWN"] == 1
        assert out["counts"]["MISSING"] == 0
        assert out["invalid"] == ["510300", None, ["x"]]
        assert out["items"][0]["etf_security_id"] == "CN_SH:510300"


def test_p1_2_constituent_interval_overlap_weight(db_session_factory):
    with db_session_factory() as db:
        reg = _hist(db)
        cid = reg["classification_id"]
        base = {"industry_code": "801010", "security_id": "CN_SH:600000",
                "effective_from": date(2021, 7, 30),
                "effective_to": date(2022, 12, 31), "weight": "0.8"}
        with pytest.raises(ValueError, match="outside classification"):
            svc.register_constituents(db, cid, [
                {**base, "effective_from": date(2019, 1, 1)}], **ON)
        svc.register_constituents(db, cid, [base], **ON)
        # same security, other industry, overlapping: refused
        with pytest.raises(ValueError, match="overlapping"):
            svc.register_constituents(db, cid, [
                {**base, "industry_code": "801020",
                 "effective_from": date(2021, 8, 1)}], **ON)
        # weight sum > 1 in one industry: refused
        with pytest.raises(ValueError, match="sum"):
            svc.register_constituents(db, cid, [{
                "industry_code": "801010", "security_id": "CN_SZ:000001",
                "effective_from": date(2021, 7, 30),
                "effective_to": date(2022, 12, 31), "weight": "0.8"}], **ON)
        with pytest.raises(ValueError, match="weight"):
            svc.register_constituents(db, cid, [{
                "industry_code": "801010", "security_id": "CN_SZ:000002",
                "effective_from": date(2021, 7, 30),
                "effective_to": date(2022, 12, 31), "weight": "nan"}], **ON)


def test_p1_3_overlapping_versions_conflict_isolated(db_session_factory):
    with db_session_factory() as db:
        for version, source, sec in (("v1", "src_a", "CN_SH:600000"),
                                     ("v2", "src_b", "CN_SZ:000001")):
            reg = _hist(db, version=version, source=source)
            svc.register_constituents(db, reg["classification_id"], [{
                "industry_code": "801010", "security_id": sec,
                "effective_from": date(2021, 7, 30),
                "effective_to": date(2022, 12, 31)}], **ON)
        out = svc.constituents_pit(db, "SW2021", "801010",
                                   date(2021, 8, 15),
                                   NOW + timedelta(days=1), enabled=True)
        assert out["status"] == "DATA_SOURCE_CONFLICT"
        assert out["constituents"] == []
        assert {c["source"] for c in out["claims"]} == {"src_a", "src_b"}


def test_p1_4_constituent_batch_atomic(db_session_factory):
    with db_session_factory() as db:
        reg = _hist(db)
        with pytest.raises(ValueError):
            svc.register_constituents(db, reg["classification_id"], [
                {"industry_code": "801010", "security_id": "CN_SH:111111",
                 "effective_from": date(2021, 7, 30),
                 "effective_to": date(2022, 12, 31)},
                {"industry_code": "801010", "security_id": "CN_SH:222222",
                 "effective_from": date(2021, 7, 30),
                 "effective_to": date(2022, 12, 31), "weight": 2}], **ON)
        assert not db.new
        # a later successful commit must not flush the failed batch
        svc.register_constituents(db, reg["classification_id"], [{
            "industry_code": "801010", "security_id": "CN_SH:333333",
            "effective_from": date(2021, 7, 30),
            "effective_to": date(2022, 12, 31)}], **ON)
        out = svc.constituents_pit(db, "SW2021", "801010",
                                   date(2021, 8, 15),
                                   NOW + timedelta(days=1), enabled=True)
        assert [c["security_id"] for c in out["constituents"]] == [
            "CN_SH:333333"]


def _contract(db, code, product="CU", month="2026-02", **kw):
    args = dict(exchange="SHFE", product_code=product,
                contract_code=code, delivery_month=month,
                source="shfe_official", night_session=True,
                available_at=PAST)
    args.update(kw)
    return svc.register_contract(db, **args, **ON)


def test_p1_5_night_session_shanghai_and_post_midnight(
        db_session_factory):
    with db_session_factory() as db:
        _contract(db, "CU2602")
        # 21:30 UTC = 05:30 Shanghai next day: DAY, not NIGHT
        out = svc.night_session_attribution(
            db, "SHFE", "CU2602",
            datetime(2026, 12, 24, 21, 30, tzinfo=UTC), enabled=True)
        assert out["session"] == "DAY"
        assert out["session_date"] == "2026-12-25"
        # 01:30 Shanghai: post-midnight night continuation
        out = svc.night_session_attribution(
            db, "SHFE", "CU2602",
            datetime(2026, 12, 24, 17, 30, tzinfo=UTC), enabled=True)
        assert out["session"] == "NIGHT"
        assert out["session_date"] == "2026-12-25"
        assert out["trading_day_status"] == "UNKNOWN"
        with pytest.raises(ValueError, match="timezone-aware"):
            svc.night_session_attribution(
                db, "SHFE", "CU2602", datetime(2026, 12, 24, 21, 30),
                enabled=True)


def test_p1_6_rollover_product_chain_and_expiry(db_session_factory):
    with db_session_factory() as db:
        _contract(db, "CU2602", last_trade_date=date(2026, 2, 13))
        _contract(db, "CU2603", month="2026-03",
                  listed_date=date(2025, 3, 17),
                  last_trade_date=date(2026, 3, 16))
        _contract(db, "AL2603", product="AL", month="2026-03")
        _contract(db, "CU2605", month="2026-05")
        _contract(db, "CU2606", month="2026-06")
        # cross-product rollover blocked
        out = svc.register_rollover(
            db, exchange="SHFE", product_code="CU",
            from_contract="CU2602", to_contract="AL2603",
            effective_date=date(2026, 1, 15), rule="oi",
            evidence_ref="x", available_at=PAST, **ON)
        assert out["status"] == "BLOCKED"
        assert "contract_product_mismatch:AL2603" in out["reasons"]
        out = svc.register_rollover(
            db, exchange="SHFE", product_code="CU",
            from_contract="CU2602", to_contract="CU2603",
            effective_date=date(2026, 1, 15), rule="oi",
            evidence_ref="x", available_at=PAST, **ON)
        assert out["status"] == "OK"
        assert out["available_at"] == NOW.isoformat()  # no backfill
        # chain break CU2605->CU2606 after CU2602->CU2603 blocked
        out = svc.register_rollover(
            db, exchange="SHFE", product_code="CU",
            from_contract="CU2605", to_contract="CU2606",
            effective_date=date(2026, 4, 15), rule="oi",
            evidence_ref="x", available_at=PAST, **ON)
        assert out["status"] == "BLOCKED"
        assert "rollover_chain_discontinuity" in out["reasons"]
        # forged past claim: not PIT-visible in 2026-02
        out = svc.main_contract(db, "SHFE", "CU", date(2026, 2, 1),
                                datetime(2026, 2, 2, tzinfo=UTC),
                                enabled=True)
        assert out["status"] == "BLOCKED"
        # expired main contract: BLOCKED, never OK in 2030
        out = svc.main_contract(db, "SHFE", "CU", date(2030, 1, 1),
                                NOW + timedelta(days=1), enabled=True)
        assert out["status"] == "BLOCKED"
        assert out["main_contract"] is None
        assert "main_contract_expired_no_successor_evidence" in \
            out["reasons"]


def test_p1_7_c05_api_csrf_limit_disabled(client, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_etf_tracking_enabled", True)
    login(client)
    body = {"etf_security_ids": ["CN_SH:510300"],
            "query_date": "2026-12-25",
            "cutoff": "2026-12-26T00:00:00+00:00"}
    url = "/api/v1/quant2/etf-foundation/c05/mapping-census"
    assert client.post(url, json=body).status_code == 403  # no CSRF
    csrf = {"X-CSRF-Token": client.cookies.get("pfm_csrf")}
    big = {**body, "etf_security_ids": ["CN_SH:510300"] * 501}
    assert client.post(url, json=big, headers=csrf).status_code == 422
    monkeypatch.setattr(settings, "quant2_etf_tracking_enabled", False)
    r = client.post(url, json=body, headers=csrf)
    assert r.status_code == 403
    assert r.json()["detail"]["status"] == "DISABLED"
    scan = "/api/v1/quant2/etf-foundation/c05/premium-scan"
    assert client.post(scan, json={
        "etf_security_ids": ["CN_SH:510300"],
        "trade_date": "2026-12-24",
        "cutoff": "2026-12-26T00:00:00+00:00"}).status_code == 403


def test_p1_8_shanghai_observation_date_and_naive(db_session_factory):
    # 2026-12-24 01:00 Shanghai = 2026-12-23 17:00 UTC
    early = datetime(2026, 12, 23, 17, 0, tzinfo=UTC)
    with db_session_factory() as db:
        with pytest.raises(ValueError, match="backfill refused"):
            svc.register_classification(
                db, scheme="SW2021", version="snap", source="x",
                basis="CURRENT_SNAPSHOT",
                effective_from=date(2026, 12, 23), available_at=early,
                enabled=True, _clock=lambda: early)
        with pytest.raises(ValueError, match="timezone-aware"):
            svc.register_classification(
                db, scheme="SW2021", version="naive", source="x",
                basis="HISTORICAL_EVIDENCE",
                effective_from=date(2020, 1, 1),
                available_at=datetime(2020, 1, 1), evidence_ref="x", **ON)
        with pytest.raises(ValueError, match="64 hex"):
            _hist(db, version="hash", raw_payload_hash="z" * 64)


def test_p1_9_db_constraints_delivery_and_rollover_fk(db_session_factory):
    with db_session_factory() as db:
        db.add(Quant2CommodityContract(
            exchange="SHFE", product_code="CU", contract_code="CU2613",
            delivery_month="2026-13", source="sql",
            available_at=NOW, first_observed_at=NOW))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
        _contract(db, "CU2602")
        _contract(db, "AL2603", product="AL", month="2026-03")
        # composite FK binds rollover product: CU rollover to AL
        # contract violates fk_q2_cmdty_rollover_to where FKs enforced
        fk_names = {fk.name for fk in
                    Quant2CommodityRollover.__table__.foreign_key_constraints}
        assert fk_names == {"fk_q2_cmdty_rollover_from",
                            "fk_q2_cmdty_rollover_to"}


def test_p2_empty_universe_and_status_not_optimistic(db_session_factory):
    with db_session_factory() as db:
        out = etf.mapping_census(db, [], date(2026, 12, 25),
                                 NOW + timedelta(days=1), enabled=True)
        assert out["status"] == "UNKNOWN"
        assert out["denominator_unknown"] is True
        out = etf.premium_scan(db, ["bad"], date(2026, 12, 24),
                               NOW + timedelta(days=1), enabled=True)
        assert out["status"] == "UNKNOWN"
        _hist(db)  # classification, zero constituents
        assert svc.industry_status(db, enabled=True)[
            "industry_status"] == "UNKNOWN"
        _contract(db, "CU2602")  # contract, zero rollovers
        assert svc.commodity_status(db, enabled=True)[
            "commodity_status"] == "MISSING"
        with pytest.raises(ValueError, match="delivery_month|implies"):
            _contract(db, "CU2602", month="2027-12")


def test_p2_census_claims_and_blocked_premium_forced_none(
        db_session_factory, monkeypatch):
    with db_session_factory() as db:
        idx_svc.seed_profiles(db, observed_at=NOW)
        for source, index_id in (("evidence_a", "CSI:000300"),
                                 ("evidence_b", "CSI:000905")):
            etf.register_mapping(
                db, "CN_SH:510300", index_id=index_id,
                relation_type="FULL_REPLICATION",
                evidence_source="fund_prospectus", source=source,
                observed_at=NOW)
        out = etf.mapping_census(db, ["CN_SH:510300"], date(2026, 12, 25),
                                 NOW + timedelta(days=1), enabled=True)
        assert out["items"][0]["status"] == "DATA_SOURCE_CONFLICT"
        assert {c["index_id"] for c in out["items"][0]["claims"]} == {
            "CSI:000300", "CSI:000905"}
        monkeypatch.setattr(etf, "premium_for", lambda *a, **k: {
            "status": "BLOCKED", "premium": Decimal("0.5"),
            "blockers": ["X"], "price_basis_level": None,
            "nav_basis_level": None, "identity_status": None,
            "fund_code": None})
        out = etf.premium_scan(db, ["CN_SH:510300"], date(2026, 12, 24),
                               NOW + timedelta(days=1), enabled=True)
        assert out["items"][0]["premium"] is None
        assert out["premium_blocked"] == 1
