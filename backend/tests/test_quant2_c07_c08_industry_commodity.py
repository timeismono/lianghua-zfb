"""C07 industry constituents + C08 commodity governance.

Negative core: current-snapshot backfill refused, future/NULL
constituents invisible, no evidence = UNKNOWN, commodity MISSING
explicit, rollover without evidence BLOCKED, switches default off.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.config import settings
from app.quant2.services import industry_commodity_service as svc

UTC = timezone.utc
T0 = datetime(2026, 12, 24, 3, 0, tzinfo=UTC)
CUTOFF = T0 + timedelta(days=1)
# Server clock pinned at T0 via the _clock test seam (C04 pattern):
# registration first_observed_at is server-injected, never caller
# supplied, so deterministic PIT assertions pin the server clock.
ON = {"enabled": True, "_clock": lambda: T0}


def _hist_classification(db, **kw):
    args = dict(scheme="SW2021", version="2021", source="sw_official",
                basis="HISTORICAL_EVIDENCE",
                effective_from=date(2021, 7, 30),
                available_at=T0, evidence_ref="sw_notice_2021")
    args.update(kw)
    return svc.register_classification(db, **args, **ON)


def test_c07_c08_switches_default_off_block(db_session_factory):
    assert settings.quant2_industry_enabled is False
    assert settings.quant2_commodity_enabled is False
    with db_session_factory() as db:
        assert svc.industry_status(db)["status"] == "BLOCKED"
        assert svc.commodity_status(db)["commodity_status"] == "MISSING"
        out = svc.constituents_pit(db, "SW2021", "801010",
                                   date(2026, 12, 24), CUTOFF)
        assert out["status"] == "BLOCKED"
        out = svc.main_contract(db, "SHFE", "CU", date(2026, 12, 24),
                                CUTOFF)
        assert out["status"] == "BLOCKED"
        assert out["main_contract"] is None


def test_c07_no_evidence_unknown_and_missing(db_session_factory):
    with db_session_factory() as db:
        out = svc.constituents_pit(db, "SW2021", "801010",
                                   date(2026, 12, 24), CUTOFF, enabled=True)
        assert out["status"] == "UNKNOWN"
        assert out["constituents"] == []
        assert svc.industry_status(db, enabled=True)["industry_status"] == "UNKNOWN"
        _hist_classification(db)
        out = svc.constituents_pit(db, "SW2021", "801010",
                                   date(2026, 12, 24), CUTOFF, enabled=True)
        assert out["status"] == "MISSING"
        assert out["classification_version"] == "2021"


def test_c07_current_snapshot_backfill_refused(db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(ValueError, match="backfill refused"):
            svc.register_classification(
                db, scheme="SW2021", version="snap", source="probe",
                basis="CURRENT_SNAPSHOT",
                effective_from=date(2020, 1, 1), available_at=T0, **ON)
        with pytest.raises(ValueError, match="evidence_ref"):
            svc.register_classification(
                db, scheme="SW2021", version="hist", source="probe",
                basis="HISTORICAL_EVIDENCE",
                effective_from=date(2020, 1, 1), available_at=T0, **ON)
        ok = svc.register_classification(
            db, scheme="SW2021", version="snap", source="probe",
            basis="CURRENT_SNAPSHOT", effective_from=date(2026, 12, 24),
            available_at=T0, **ON)
        with pytest.raises(ValueError, match="backfill refused"):
            svc.register_constituents(db, ok["classification_id"], [{
                "industry_code": "801010", "security_id": "CN_SH:600000",
                "effective_from": date(2020, 1, 1)}], **ON)


def test_c07_pit_selection_future_and_null_invisible(db_session_factory):
    with db_session_factory() as db:
        reg = _hist_classification(db)
        svc.register_constituents(db, reg["classification_id"], [
            {"industry_code": "801010", "security_id": "CN_SH:600000",
             "effective_from": date(2021, 7, 30),
             "weight": Decimal("0.05")},
            {"industry_code": "801010", "security_id": "CN_SZ:000001",
             "effective_from": date(2021, 7, 30),
             "available_at": CUTOFF + timedelta(days=30)},
        ], **ON)
        out = svc.constituents_pit(db, "SW2021", "801010",
                                   date(2026, 12, 24), CUTOFF, enabled=True)
        assert out["status"] == "OK"
        assert [c["security_id"] for c in out["constituents"]] == [
            "CN_SH:600000"]
        # cutoff == available_at: strict <, nothing visible
        out = svc.constituents_pit(db, "SW2021", "801010",
                                   date(2026, 12, 24), T0, enabled=True)
        assert out["status"] == "UNKNOWN"
        # historical query before effective_from: no version covers it
        out = svc.constituents_pit(db, "SW2021", "801010",
                                   date(2020, 1, 1), CUTOFF, enabled=True)
        assert out["status"] == "UNKNOWN"


def test_c07_duplicate_version_and_constituent_refused(
        db_session_factory):
    with db_session_factory() as db:
        reg = _hist_classification(db)
        with pytest.raises(ValueError, match="already registered"):
            _hist_classification(db)
        item = {"industry_code": "801010",
                "security_id": "CN_SH:600000",
                "effective_from": date(2021, 7, 30)}
        svc.register_constituents(db, reg["classification_id"], [item],
                                  **ON)
        with pytest.raises(ValueError, match="already registered"):
            svc.register_constituents(db, reg["classification_id"],
                                      [item], **ON)


def _contract(db, code="CU2602", **kw):
    args = dict(exchange="SHFE", product_code="CU", contract_code=code,
                delivery_month="2026-02", source="shfe_official",
                night_session=True, available_at=T0)
    args.update(kw)
    return svc.register_contract(db, **args, enabled=True)


def test_c08_missing_explicit_and_rollover_blocked(db_session_factory):
    with db_session_factory() as db:
        out = svc.main_contract(db, "SHFE", "CU", date(2026, 12, 24),
                                CUTOFF, enabled=True)
        assert out["status"] == "MISSING"
        assert out["commodity_status"] == "MISSING"
        assert svc.commodity_status(db, enabled=True)["commodity_status"] == \
            "MISSING"
        _contract(db)
        _contract(db, "CU2603", delivery_month="2026-03")
        # contracts exist, no rollover evidence: BLOCKED, not guessed
        out = svc.main_contract(db, "SHFE", "CU", date(2026, 12, 24),
                                CUTOFF, enabled=True)
        assert out["status"] == "BLOCKED"
        assert out["main_contract"] is None
        out = svc.register_rollover(
            db, exchange="SHFE", product_code="CU",
            from_contract="CU2602", to_contract="CU2603",
            effective_date=date(2026, 1, 15), rule="oi_crossover",
            evidence_ref=None, available_at=T0, **ON)
        assert out["status"] == "BLOCKED"
        assert "rollover_evidence_missing" in out["reasons"]


def test_c08_rollover_pit_and_night_session(db_session_factory):
    with db_session_factory() as db:
        _contract(db)
        _contract(db, "CU2603", delivery_month="2026-03")
        out = svc.register_rollover(
            db, exchange="SHFE", product_code="CU",
            from_contract="CU2602", to_contract="CU2603",
            effective_date=date(2026, 1, 15), rule="oi_crossover",
            evidence_ref="shfe_rollover_notice", available_at=T0, **ON)
        assert out["status"] == "OK"
        out = svc.main_contract(db, "SHFE", "CU", date(2026, 12, 24),
                                CUTOFF, enabled=True)
        assert out["status"] == "OK"
        assert out["main_contract"] == "CU2603"
        # before rollover effective / cutoff == available_at: BLOCKED
        out = svc.main_contract(db, "SHFE", "CU", date(2026, 1, 1),
                                CUTOFF, enabled=True)
        assert out["status"] == "BLOCKED"
        out = svc.main_contract(db, "SHFE", "CU", date(2026, 12, 24),
                                T0, enabled=True)
        assert out["status"] == "BLOCKED"
        # 13:30 UTC = 21:30 Asia/Shanghai: night session belongs to
        # the next calendar day (trading-day status stays UNKNOWN)
        night = svc.night_session_attribution(
            db, "SHFE", "CU2603",
            datetime(2026, 12, 24, 13, 30, tzinfo=UTC), enabled=True)
        assert night["session"] == "NIGHT"
        assert night["session_date"] == "2026-12-25"
        assert night["trading_day_status"] == "UNKNOWN"
        day = svc.night_session_attribution(
            db, "SHFE", "CU2603",
            datetime(2026, 12, 24, 10, 0, tzinfo=UTC), enabled=True)
        assert day["session"] == "DAY"
        missing = svc.night_session_attribution(
            db, "SHFE", "CU9999",
            datetime(2026, 12, 24, 21, 30, tzinfo=UTC), enabled=True)
        assert missing["status"] == "MISSING"


def test_c08_invalid_contract_and_unknown_rollover_contract(
        db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(ValueError, match="delivery_month"):
            _contract(db, delivery_month="2026-13")
        _contract(db)
        with pytest.raises(ValueError, match="already registered"):
            _contract(db)
        out = svc.register_rollover(
            db, exchange="SHFE", product_code="CU",
            from_contract="CU2602", to_contract="CU9999",
            effective_date=date(2026, 1, 15), rule="oi_crossover",
            evidence_ref="notice", available_at=T0, **ON)
        assert out["status"] == "BLOCKED"


def test_all_alembic_revision_ids_fit_varchar32():
    """alembic_version.version_num is varchar(32); a longer revision
    id fails upgrade head on PostgreSQL (0030 was 38 chars)."""
    import ast
    from pathlib import Path
    versions = (Path(__file__).resolve().parents[1]
                / "alembic" / "versions")
    ids = []
    for path in sorted(versions.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if (isinstance(node, ast.Assign)
                    and getattr(node.targets[0], "id", "") == "revision"
                    and isinstance(node.value, ast.Constant)):
                ids.append((path.name, node.value.value))
    assert ids
    too_long = [(n, r) for n, r in ids if len(r) > 32]
    assert too_long == []
    assert ("0030_quant2_c07_c08_industry_commodity.py",
            "0030_quant2_c07_c08") in ids
