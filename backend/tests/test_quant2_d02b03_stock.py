"""D02-B03 stock unadjusted daily + adjustment-factor PIT foundation."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from app.quant2.services import stock_adjustment_service as svc

UTC = timezone.utc
SID = "CN_SH:600519"
D1, D2, D3 = date(2026, 6, 25), date(2026, 6, 26), date(2026, 6, 29)
# timely mainland fetch: after 16:00 Shanghai (08:00 UTC) same day
FETCH1 = datetime(2026, 6, 25, 9, tzinfo=UTC)
FETCH2 = datetime(2026, 6, 26, 9, tzinfo=UTC)
CUTOFF = datetime(2026, 7, 1, tzinfo=UTC)


def _bar(td, close, **kw):
    c = Decimal(str(close))
    return {"trade_date": td, "open": c, "high": c, "low": c,
            "close": c, "volume": Decimal("1000"),
            "amount": Decimal("100000"), "change_pct": None, **kw}


def _seed(db):
    svc.ingest_stock_daily(db, SID, [_bar(D1, "100")], source="akshare_sina",
                           fetched_at=FETCH1, adjustment="NONE")
    svc.ingest_stock_daily(db, SID, [_bar(D2, "90")], source="akshare_sina",
                           fetched_at=FETCH2, adjustment="NONE")
    # baseline factor 1.0 then dividend ex-date factor step to 10/9 so
    # the 100 -> 90 ex-dividend drop is not a false -10% return.
    svc.ingest_adjust_factors(
        db, SID,
        [{"effective_date": date(2026, 1, 1), "factor": Decimal("1"),
          "event_type": "BASELINE"},
         {"effective_date": D2, "factor": Decimal("1.1111111111"),
          "event_type": "DIVIDEND"}],
        source="verified_fixture", fetched_at=FETCH2,
        factor_convention="CUMULATIVE", verification_status="VERIFIED")


def test_b03_identity_bare_and_unknown_rejected(db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(ValueError):
            svc.ingest_stock_daily(db, "600519", [_bar(D1, 1)],
                                   source="x", fetched_at=FETCH1)
        with pytest.raises(ValueError):
            svc.parse_stock_identity("UNKNOWN:600519")


def test_b03_cross_market_same_code_distinct(db_session_factory):
    with db_session_factory() as db:
        svc.ingest_stock_daily(db, "CN_SZ:000001", [_bar(D1, "10")],
                               source="akshare_sina", fetched_at=FETCH1,
                               adjustment="NONE")
        svc.ingest_stock_daily(db, "HK:00001", [_bar(D1, "99")],
                               source="manual", fetched_at=FETCH1,
                               adjustment="NONE", currency="HKD")
        out = svc.stock_pit(db, "CN_SZ:000001", CUTOFF)
        assert [i["row"].close for i in out["items"]] == [Decimal("10")]
        out_hk = svc.stock_pit(db, "HK:00001", CUTOFF)
        assert [i["row"].close for i in out_hk["items"]] == [Decimal("99")]


def test_b03_dividend_return_not_false_loss(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        out = svc.pit_return(db, SID, D1, D2, CUTOFF)
        assert out["status"] == "OK"
        assert abs(out["return"]) < Decimal("0.000001")


def test_b03_split_factor_return(db_session_factory):
    with db_session_factory() as db:
        svc.ingest_stock_daily(db, SID, [_bar(D1, "100")],
                               source="akshare_sina", fetched_at=FETCH1,
                               adjustment="NONE")
        svc.ingest_stock_daily(db, SID, [_bar(D2, "55")],
                               source="akshare_sina", fetched_at=FETCH2,
                               adjustment="NONE")
        svc.ingest_adjust_factors(
            db, SID,
            [{"effective_date": date(2026, 1, 1), "factor": Decimal("1"),
              "event_type": "BASELINE"},
             {"effective_date": D2, "factor": Decimal("2"),
              "event_type": "SPLIT"}],
            source="verified_fixture", fetched_at=FETCH2,
            factor_convention="CUMULATIVE",
            verification_status="VERIFIED")
        out = svc.pit_return(db, SID, D1, D2, CUTOFF)
        assert out["status"] == "OK"
        assert out["return"] == Decimal("0.1")  # 55*2/100-1


def test_b03_future_factor_cannot_change_old_cutoff(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        before = svc.pit_return(db, SID, D1, D2, CUTOFF)
        # future corporate action + factor revision observed later
        svc.ingest_adjust_factors(
            db, SID,
            [{"effective_date": D2, "factor": Decimal("2"),
              "event_type": "DIVIDEND"}],
            source="verified_fixture",
            fetched_at=datetime(2026, 8, 1, tzinfo=UTC),
            factor_convention="CUMULATIVE",
            verification_status="VERIFIED")
        after_old = svc.pit_return(db, SID, D1, D2, CUTOFF)
        assert after_old["return"] == before["return"]
        later = svc.pit_return(db, SID, D1, D2,
                               datetime(2026, 9, 1, tzinfo=UTC))
        assert later["status"] == "OK"
        assert later["return"] != before["return"]


def test_b03_available_equal_cutoff_blocked(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        # factor fetched FETCH2; cutoff exactly FETCH2 -> not visible
        f = svc.factor_pit(db, SID, D2, FETCH2)
        assert f["status"] in ("MISSING", "BLOCKED")
        assert f["factor"] is None
        out = svc.pit_return(db, SID, D1, D2, FETCH2)
        assert out["status"] == "BLOCKED" and out["return"] is None


def test_b03_factor_aba_revision_reproduced(db_session_factory):
    with db_session_factory() as db:
        rows = lambda v: [{"effective_date": D2, "factor": Decimal(v),
                           "event_type": "DIVIDEND"}]
        svc.ingest_adjust_factors(
            db, SID, rows("1.1"), source="verified_fixture",
            fetched_at=FETCH2, factor_convention="CUMULATIVE",
            verification_status="VERIFIED")
        svc.ingest_adjust_factors(
            db, SID, rows("1.2"), source="verified_fixture",
            fetched_at=datetime(2026, 7, 2, tzinfo=UTC),
            factor_convention="CUMULATIVE",
            verification_status="VERIFIED")
        svc.ingest_adjust_factors(
            db, SID, rows("1.1"), source="verified_fixture",
            fetched_at=datetime(2026, 7, 3, tzinfo=UTC),
            factor_convention="CUMULATIVE",
            verification_status="VERIFIED")
        assert svc.factor_pit(db, SID, D2, CUTOFF)["factor"] == \
            Decimal("1.1")
        assert svc.factor_pit(
            db, SID, D2, datetime(2026, 7, 2, 12, tzinfo=UTC))["factor"] \
            == Decimal("1.2")
        assert svc.factor_pit(
            db, SID, D2, datetime(2026, 7, 4, tzinfo=UTC))["factor"] \
            == Decimal("1.1")


def test_b03_adjustment_bases_isolated(db_session_factory):
    with db_session_factory() as db:
        svc.ingest_stock_daily(db, SID, [_bar(D1, "80")],
                               source="manual_qfq", fetched_at=FETCH1,
                               adjustment="FORWARD")
        out = svc.stock_pit(db, SID, CUTOFF, adjustment="NONE",
                            start=D1, end=D1)
        assert out["items"] == []
        assert out["missing"][0]["reason"] == "ADJUSTMENT_ONLY"
        fwd = svc.stock_pit(db, SID, CUTOFF, adjustment="FORWARD")
        assert fwd["research_eligible"] is False
        assert fwd["research_blocker"] == \
            "ADJUSTED_SERIES_NOT_PIT_RESEARCH_INPUT"


def test_b03_unverified_factor_no_formal_series(db_session_factory):
    with db_session_factory() as db:
        svc.ingest_stock_daily(db, SID, [_bar(D1, "100"), _bar(D2, "90")],
                               source="akshare_sina",
                               fetched_at=FETCH2, adjustment="NONE")
        svc.ingest_adjust_factors(
            db, SID,
            [{"effective_date": date(2026, 1, 1), "factor": Decimal("1")}],
            source="akshare_sina_factor", fetched_at=FETCH2,
            factor_convention="CUMULATIVE",
            verification_status="UNVERIFIED")
        f = svc.factor_pit(db, SID, D1, CUTOFF)
        assert f["status"] == "BLOCKED" and f["factor"] is None
        out = svc.pit_return(db, SID, D1, D2, CUTOFF)
        assert out["status"] == "BLOCKED" and out["return"] is None


def test_b03_missing_factor_never_defaults_one(db_session_factory):
    with db_session_factory() as db:
        svc.ingest_stock_daily(db, SID, [_bar(D1, "100"), _bar(D2, "90")],
                               source="akshare_sina",
                               fetched_at=FETCH2, adjustment="NONE")
        f = svc.factor_pit(db, SID, D1, CUTOFF)
        assert f["status"] == "MISSING" and f["factor"] is None
        assert f["blocker"] == "FACTOR_MISSING_NO_DEFAULT"


def test_b03_invalid_factor_quarantined(db_session_factory):
    with db_session_factory() as db:
        for bad in ("0", "-1", "NaN", "Infinity", None):
            stats = svc.ingest_adjust_factors(
                db, SID,
                [{"effective_date": D2, "factor": bad,
                  "raw_factor_text": str(bad)}],
                source=f"src_{bad}", fetched_at=FETCH2,
                factor_convention="CUMULATIVE",
                verification_status="VERIFIED")
            assert stats["invalid"] == 1
        f = svc.factor_pit(db, SID, D2, CUTOFF)
        assert f["factor"] is None and f["status"] != "OK"


def test_b03_cross_source_factor_conflict_isolated(db_session_factory):
    with db_session_factory() as db:
        for src, val in (("src_a", "1.1"), ("src_b", "1.3")):
            svc.ingest_adjust_factors(
                db, SID,
                [{"effective_date": D2, "factor": Decimal(val)}],
                source=src, fetched_at=FETCH2,
                factor_convention="CUMULATIVE",
                verification_status="VERIFIED")
        f = svc.factor_pit(db, SID, D2, CUTOFF)
        assert f["status"] == "DATA_SOURCE_CONFLICT"
        assert f["factor"] is None


def test_b03_cross_source_bar_conflict_isolated(db_session_factory):
    with db_session_factory() as db:
        svc.ingest_stock_daily(db, SID, [_bar(D1, "100")], source="src_a",
                               fetched_at=FETCH1, adjustment="NONE")
        svc.ingest_stock_daily(db, SID, [_bar(D1, "101")], source="src_b",
                               fetched_at=FETCH1, adjustment="NONE")
        out = svc.stock_pit(db, SID, CUTOFF)
        assert out["items"] == [] and out["conflicts"]


def test_b03_time_leakage_batch_rejected(db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(ValueError, match="time leakage"):
            svc.ingest_stock_daily(
                db, SID, [_bar(D2, "90")], source="akshare_sina",
                fetched_at=datetime(2026, 6, 26, 2, tzinfo=UTC),
                adjustment="NONE")
        assert svc.stock_pit(db, SID, CUTOFF)["items"] == []


def test_b03_idempotent_and_revision_aba(db_session_factory):
    with db_session_factory() as db:
        for fetched, close in ((FETCH1, "100"), (FETCH1, "100"),
                               (FETCH2, "101"),
                               (datetime(2026, 6, 29, 9, tzinfo=UTC),
                                "100")):
            stats = svc.ingest_stock_daily(
                db, SID, [_bar(D1, close)], source="akshare_sina",
                fetched_at=fetched, adjustment="NONE")
        assert stats["inserted"] == 1  # A->B->A retained
        out = svc.stock_pit(db, SID, CUTOFF)
        assert out["items"][0]["row"].close == Decimal("100")
        early = svc.stock_pit(db, SID, datetime(2026, 6, 26, tzinfo=UTC))
        assert early["items"][0]["row"].close == Decimal("100")


def test_b03_forward_backward_price_bases(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        back = svc.adjusted_price(db, SID, D2, CUTOFF, basis="BACKWARD")
        assert back["status"] == "OK"
        assert abs(back["adjusted_close"] - Decimal("100")) < \
            Decimal("0.001")
        fwd = svc.adjusted_price(db, SID, D1, CUTOFF, basis="FORWARD",
                                 reference_date=D2)
        assert fwd["status"] == "OK"
        assert abs(fwd["adjusted_close"] - Decimal("90")) < \
            Decimal("0.001")
        # future reference factor not knowable at old cutoff
        blocked = svc.adjusted_price(
            db, SID, D1, datetime(2026, 6, 25, 12, tzinfo=UTC),
            basis="FORWARD", reference_date=D2)
        assert blocked["status"] == "BLOCKED"
        assert blocked["adjusted_close"] is None


def test_b03_provider_market_and_basis_isolation(db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(ValueError, match="verified markets"):
            svc.ingest_stock_daily(db, "HK:00700", [_bar(D1, "10")],
                                   source="akshare_sina",
                                   fetched_at=FETCH1, adjustment="NONE",
                                   currency="HKD")
        with pytest.raises(ValueError, match="verified adjustment"):
            svc.ingest_stock_daily(db, SID, [_bar(D1, "10")],
                                   source="akshare_sina",
                                   fetched_at=FETCH1, adjustment="FORWARD")


def test_b03_d_level_never_selected(db_session_factory):
    with db_session_factory() as db:
        svc.ingest_stock_daily(db, SID, [_bar(D1, "100")], source="unknown",
                               fetched_at=None, adjustment="NONE")
        out = svc.stock_pit(db, SID, CUTOFF)
        assert out["items"] == []
        cov = svc.coverage_report(db, cutoff=CUTOFF)
        assert cov["current_visible_none_bars"] == 0
        assert cov["data_coverage_gate"] == "PARTIAL"
        assert cov["cross_source_verified_coverage"] == "BLOCKED"
        assert cov["authoritative_calendar_coverage"] == "UNKNOWN"


def test_b03_compute_gate_clears_invisible():
    out = svc.compute_adjusted_return(
        raw_close_start=Decimal("100"), raw_close_end=Decimal("90"),
        factor_start=Decimal("1"), factor_end=Decimal("2"),
        factor_end_visible=False)
    assert out["status"] == "BLOCKED" and out["return"] is None
    assert out["factor_end"] is None


def test_b03_api_default_off_and_login(client):
    r = client.get(f"/api/v1/quant2/stock-adjustment/{SID}/pit",
                   params={"cutoff": "2026-07-01T00:00:00Z"})
    assert r.status_code == 404  # QUANT2_ENABLED default off


def test_b03_migration_head_and_downgrade_blocked():
    backend = Path(__file__).resolve().parent.parent
    db_path = Path("/tmp/b03_mig.db")
    db_path.unlink(missing_ok=True)
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{db_path}")
    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "alembic", *args], cwd=backend,
            env=env, capture_output=True, text=True)
    assert run("upgrade", "head").returncode == 0
    out = run("current")
    assert "0030_quant2_c07_c08_industry_commodity" in out.stdout
    assert run("check").returncode == 0
    # empty downgrade/upgrade roundtrip
    assert run("downgrade", "0021_quant2_d02b02_r1").returncode == 0
    assert run("upgrade", "head").returncode == 0
    # non-empty downgrade blocked, history preserved
    from sqlalchemy import create_engine, text
    eng = create_engine(f"sqlite:///{db_path}")
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO quant2_stock_adjust_factors (id,security_id,"
            "market,code,effective_date,factor,factor_convention,"
            "event_type,verification_status,source,source_record_id,"
            "version,raw_payload_hash,available_at_basis,basis_level,"
            "evidence_class,is_revision,quality_status,detail,created_at)"
            " VALUES ('x1','CN_SH:600519','CN_SH','600519',"
            "'2026-06-26',1.1,'CUMULATIVE','DIVIDEND','VERIFIED','s',"
            "'r','v1','h','UNKNOWN','D','D_UNKNOWN',0,'QUARANTINED',"
            "'{}','2026-06-26 00:00:00')"))
    down = run("downgrade", "0021_quant2_d02b02_r1")
    assert down.returncode != 0
    with eng.connect() as conn:
        n = conn.execute(text(
            "SELECT count(*) FROM quant2_stock_adjust_factors")).scalar()
    assert n == 1
    db_path.unlink(missing_ok=True)


def test_b03_pg_constraints_real():
    """Real PostgreSQL (embedded pgserver locally, NOT Docker; isolated
    Docker PG in owner acceptance via D02B03_PG_TEST_URL)."""
    url = os.environ.get("D02B03_PG_TEST_URL")
    server = None
    if url:
        from sqlalchemy import create_engine
        eng = create_engine(url)
    else:
        if os.environ.get("D02B03_DOCKER_ACCEPTANCE") == "1":
            raise RuntimeError(
                "D02B03_PG_TEST_URL required in Docker acceptance")
        pgserver = pytest.importorskip(
            "pgserver", reason="BLOCKED: embedded PostgreSQL unavailable")
        import tempfile
        server = pgserver.get_server(tempfile.mkdtemp(prefix="b03-pg-"))
        from sqlalchemy import create_engine
        eng = create_engine(server.get_uri().replace(
            "postgresql://", "postgresql+psycopg://", 1))
    try:
        from app.database import Base
        from app.models import Quant2StockAdjustFactor
        from sqlalchemy.exc import IntegrityError
        from sqlalchemy.orm import sessionmaker
        Base.metadata.create_all(eng)
        Session = sessionmaker(bind=eng, expire_on_commit=False)
        with Session() as db:
            base = dict(security_id=SID, market="CN_SH", code="600519",
                        effective_date=D2, factor=Decimal("1.1"),
                        factor_convention="CUMULATIVE",
                        event_type="DIVIDEND",
                        verification_status="VERIFIED", source="t",
                        source_record_id="y", version="v1",
                        raw_payload_hash="h", fetched_at=FETCH2,
                        available_at=FETCH2,
                        available_at_basis="FIRST_OBSERVED",
                        basis_level="A", evidence_class="ORIGINAL_RULE",
                        quality_status="PASS")
            db.add(Quant2StockAdjustFactor(
                **{**base, "factor": Decimal("-1")}))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            db.add(Quant2StockAdjustFactor(
                **{**base, "code": "000001"}))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            db.add(Quant2StockAdjustFactor(
                **{**base, "basis_level": "D"}))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
    finally:
        if server is not None:
            server.cleanup()


def test_b03_script_nodes_and_head():
    script = Path(__file__).resolve().parents[2] / "docs" / "quant" / \
        "d02" / "D02-B03-Docker-PG-Acceptance.ps1"
    env_path = os.environ.get("D02B03_ACCEPTANCE_SCRIPT")
    if env_path:
        script = Path(env_path)
    s = script.read_text(encoding="ascii")
    assert '[string]$ExpectedHead = "0022_quant2_d02b03_stock"' in s
    assert "D02B03_DOCKER_POSTGRESQL_ACCEPTANCE_PASS" in s
    assert "D02B03_PG_TEST_URL" in s
    assert "docker compose up" not in s
    assert s.count("tests/test_quant2_d02b03_stock.py::") == 23
