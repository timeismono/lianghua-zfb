"""C05 ETF tracking mapping census / premium scan / IOPV status.

Engineering layer over B02 evidence: explicit denominator, UNKNOWN
never guessed from names, conflicts isolated, premium only from
evidenced identity + A/B PIT price/NAV, IOPV BLOCKED, switch off.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from app.config import settings
from app.models import Quant2Fund
from app.quant2.services import etf_foundation_service as svc
from app.quant2.services import fund_foundation_service as fund_svc
from app.quant2.services import index_foundation_service as idx_svc
from tests.conftest import login

UTC = timezone.utc
T0 = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)
ETF = "CN_SH:510300"
CUTOFF = T0 + timedelta(days=1)


def _bar(d, close="4.040"):
    c = Decimal(close)
    return {"trade_date": d, "open": c, "high": c, "low": c, "close": c,
            "volume": Decimal("1000000"), "amount": Decimal("4000000"),
            "change_pct": Decimal("0.5")}


def test_c05_switch_default_off_blocks(db_session_factory):
    assert settings.quant2_etf_tracking_enabled is False
    with db_session_factory() as db:
        out = svc.mapping_census(db, [ETF], date(2026, 12, 18), CUTOFF)
        assert out["status"] == "BLOCKED"
        assert out["iopv_status"] == "BLOCKED"
        out = svc.premium_scan(db, [ETF], date(2026, 12, 17), CUTOFF)
        assert out["status"] == "BLOCKED"


def test_c05_iopv_status_explicit_blocked():
    out = svc.iopv_status()
    assert out["iopv_status"] == "BLOCKED"
    assert out["governed_source"] is None
    assert "IOPV_NOT_GOVERNED" in out["blockers"]


def test_c05_census_denominator_unknown_missing_invalid(
        db_session_factory):
    with db_session_factory() as db:
        idx_svc.seed_profiles(db, observed_at=T0)
        svc.register_mapping(
            db, ETF, index_id="CSI:000300",
            relation_type="FULL_REPLICATION",
            evidence_source="fund_prospectus", source="evidence_a",
            observed_at=T0)
        svc.register_mapping(
            db, "CN_SZ:159915", index_id=None, relation_type="UNKNOWN",
            evidence_source="unverified", source="probe", observed_at=T0)
        out = svc.mapping_census(
            db, [ETF, ETF, "CN_SZ:159915", "CN_SH:510500", "510300"],
            date(2026, 12, 18), CUTOFF, enabled=True)
        assert out["status"] == "OK"
        assert out["denominator"] == 3  # deduped, invalid excluded
        assert out["invalid"] == ["510300"]
        assert out["counts"] == {"KNOWN": 1, "UNKNOWN": 1,
                                 "MISSING": 1,
                                 "DATA_SOURCE_CONFLICT": 0}
        known = [i for i in out["items"] if i["status"] == "KNOWN"][0]
        assert known["index_id"] == "CSI:000300"
        assert known["basis_level"] in ("A", "B")
        assert known["available_at"] is not None
        # no-evidence ETF is MISSING, never name-guessed to an index
        missing = [i for i in out["items"]
                   if i["etf_security_id"] == "CN_SH:510500"][0]
        assert missing["index_id"] is None


def test_c05_census_conflict_isolated(db_session_factory):
    with db_session_factory() as db:
        idx_svc.seed_profiles(db, observed_at=T0)
        for source, index_id in (("evidence_a", "CSI:000300"),
                                 ("evidence_b", "CSI:000905")):
            svc.register_mapping(
                db, ETF, index_id=index_id,
                relation_type="FULL_REPLICATION",
                evidence_source="fund_prospectus", source=source,
                observed_at=T0)
        out = svc.mapping_census(db, [ETF], date(2026, 12, 18),
                                 CUTOFF, enabled=True)
        assert out["counts"]["DATA_SOURCE_CONFLICT"] == 1
        assert out["items"][0]["index_id"] is None


def test_c05_premium_scan_ok_and_blocked(db_session_factory):
    with db_session_factory() as db:
        d = date(2026, 12, 17)
        svc.ingest_etf_daily(db, ETF, [_bar(d)], source="akshare_em",
                             fetched_at=T0, adjustment="NONE")
        db.add(Quant2Fund(code="510300", name="沪深300ETF华泰柏瑞",
                          fund_type="指数型-股票", source="test"))
        db.commit()
        svc.register_nav_identity_link(
            db, ETF, fund_code="510300", nav_currency="CNY",
            nav_currency_source="fund_prospectus_currency",
            evidence_source="fund_prospectus", source="evidence_a",
            observed_at=datetime(2026, 12, 17, 0, tzinfo=UTC),
            valid_from=d, evidence_on=d)
        fund_svc.ingest_nav_versions(
            db, "510300",
            [{"nav_date": d, "unit_nav": Decimal("4.000"),
              "accumulated_nav": Decimal("5.500"),
              "daily_growth_pct": Decimal("0.5")}],
            source="akshare",
            observed_at=datetime(2026, 12, 17, 12, tzinfo=UTC))
        out = svc.premium_scan(db, [ETF, "CN_SH:510500"], d, T0,
                               enabled=True)
        assert out["denominator"] == 2
        assert out["premium_ok"] == 1 and out["premium_blocked"] == 1
        ok = out["items"][0]
        assert Decimal(ok["premium"]) == Decimal("0.01")
        assert ok["price_basis_level"] in ("A", "B")
        assert ok["nav_basis_level"] in ("A", "B")
        blocked = out["items"][1]
        assert blocked["premium"] is None and blocked["blockers"]
        assert out["iopv_status"] == "BLOCKED"
        # IOPV kind via premium_for stays BLOCKED with explicit status
        iopv = svc.premium_for(db, ETF, d, T0, premium_kind="IOPV")
        assert iopv["status"] == "BLOCKED"
        assert iopv["iopv_status"] == "BLOCKED"
        assert iopv["premium"] is None


def test_c05_api_switch_gate(client, monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_etf_tracking_enabled", False)
    login(client)
    r = client.get("/api/v1/quant2/etf-foundation/c05/status")
    assert r.status_code == 200, r.text
    assert r.json()["iopv_status"] == "BLOCKED"
    assert r.json()["c05_enabled"] is False
    body = {"etf_security_ids": [ETF], "query_date": "2026-12-18",
            "cutoff": "2026-12-19T03:00:00+00:00"}
    csrf = {"X-CSRF-Token": client.cookies.get("pfm_csrf")}
    r = client.post("/api/v1/quant2/etf-foundation/c05/mapping-census",
                    json=body, headers=csrf)
    assert r.status_code == 403  # unified DISABLED contract
    assert r.json()["detail"]["status"] == "DISABLED"
    monkeypatch.setattr(settings, "quant2_etf_tracking_enabled", True)
    r = client.post("/api/v1/quant2/etf-foundation/c05/mapping-census",
                    json=body, headers=csrf)
    assert r.status_code == 200, r.text
    assert r.json()["counts"]["MISSING"] == 1
