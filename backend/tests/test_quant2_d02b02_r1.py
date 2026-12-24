"""D02-B02-R1 negative tests: future-value leakage, NAV identity,
currency evidence, IOPV isolation, collection-market isolation and
mapping-revision resurrection. Every test is a refusal/blocker case;
none may be weakened into a pass."""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import (Quant2EtfDailyVersion, Quant2EtfNavIdentityLink,
                        Quant2Fund)
from app.quant2.services import etf_foundation_service as svc
from app.quant2.services import fund_foundation_service as fund_svc
from app.quant2.services import index_foundation_service as idx_svc
from tests.conftest import login

UTC = timezone.utc
T0 = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)
ETF = "CN_SH:510300"
D = date(2026, 12, 17)
SECRET_NAV = "9.876543"
SECRET_PRICE = "8.765432"


def _bar(d=D, close="4.040"):
    c = Decimal(close)
    return {"trade_date": d, "open": c, "high": c + Decimal("0.02"),
            "low": c - Decimal("0.02"), "close": c,
            "volume": Decimal("1000"), "amount": Decimal("4000"),
            "change_pct": Decimal("0.5")}


def _fund(db, code="510300", name="沪深300ETF", fund_type="指数型-股票"):
    db.add(Quant2Fund(code=code, name=name, fund_type=fund_type,
                      source="test"))
    db.commit()


def _link(db, etf=ETF, fund_code="510300", currency="CNY", **kw):
    args = dict(fund_code=fund_code, nav_currency=currency,
                nav_currency_source="prospectus_currency" if currency else None,
                evidence_source="fund_prospectus", source="evidence_a",
                observed_at=datetime(2026, 12, 17, 0, tzinfo=UTC),
                valid_from=D, evidence_on=D)
    args.update(kw)
    return svc.register_nav_identity_link(db, etf, **args)


def _seed_price_nav(db, nav=SECRET_NAV, nav_observed=None):
    svc.ingest_etf_daily(db, ETF, [_bar()], source="akshare_em",
                         fetched_at=T0, adjustment="NONE")
    _fund(db)
    _link(db)
    fund_svc.ingest_nav_versions(
        db, "510300",
        [{"nav_date": D, "unit_nav": Decimal(nav),
          "accumulated_nav": Decimal("11.111111"),
          "daily_growth_pct": Decimal("0.5")}],
        source="akshare",
        observed_at=nav_observed or datetime(2026, 12, 17, 12, tzinfo=UTC))


def _premium_args(**kw):
    args = dict(premium_kind="HISTORICAL_NAV",
                cutoff=datetime(2026, 12, 18, tzinfo=UTC),
                price=Decimal("4.04"), price_currency="CNY", price_date=D,
                price_available_at=datetime(2026, 12, 17, 8, tzinfo=UTC),
                price_adjustment="NONE", nav=Decimal("4.00"),
                nav_kind="UNIT_NAV", nav_currency="CNY", nav_date=D,
                nav_available_at=datetime(2026, 12, 17, 12, tzinfo=UTC))
    args.update(kw)
    return args


# 1-3. future values never exposed -------------------------------------------
def test_r1_future_nav_not_in_api_json(client, db_session_factory,
                                       monkeypatch):
    with db_session_factory() as db:
        _seed_price_nav(db)
    from app.config import settings
    monkeypatch.setattr(settings, "quant2_enabled", True)
    login(client)
    # cutoff before NAV disclosure (12:00Z): value must not appear anywhere
    r = client.get(f"/api/v1/quant2/etf-foundation/{ETF}/premium",
                   params={"trade_date": str(D),
                           "cutoff": "2026-12-17T10:00:00+00:00"})
    assert r.status_code == 200
    body = r.json()
    assert body["premium"] is None and body["comparable_nav"] is None
    assert "FUTURE_NAV_LEAKAGE" in body["blockers"]
    assert SECRET_NAV not in json.dumps(body)
    assert "11.111111" not in json.dumps(body)


def test_r1_future_price_not_in_api_json(client, db_session_factory,
                                         monkeypatch):
    with db_session_factory() as db:
        # backfill bar first observed T0: available only from T0
        svc.ingest_etf_daily(db, ETF, [_bar(close=SECRET_PRICE)],
                             source="akshare_em",
                             fetched_at=T0 + timedelta(days=30),
                             adjustment="NONE")
        _fund(db)
        _link(db)
        fund_svc.ingest_nav_versions(
            db, "510300",
            [{"nav_date": D, "unit_nav": Decimal("4.000"),
              "accumulated_nav": None, "daily_growth_pct": None}],
            source="akshare",
            observed_at=datetime(2026, 12, 17, 12, tzinfo=UTC))
    from app.config import settings
    monkeypatch.setattr(settings, "quant2_enabled", True)
    login(client)
    r = client.get(f"/api/v1/quant2/etf-foundation/{ETF}/premium",
                   params={"trade_date": str(D),
                           "cutoff": "2026-12-18T00:00:00+00:00"})
    assert r.status_code == 200
    body = r.json()
    assert body["premium"] is None and body["price"] is None
    assert "FUTURE_PRICE_LEAKAGE" in body["blockers"]
    assert SECRET_PRICE not in json.dumps(body)


def test_r1_available_equal_cutoff_blocked_and_cleared():
    out = svc.compute_premium(**_premium_args(
        cutoff=datetime(2026, 12, 17, 12, tzinfo=UTC)))
    assert "FUTURE_NAV_LEAKAGE" in out["blockers"]
    assert out["comparable_nav"] is None and out["premium"] is None
    out = svc.compute_premium(**_premium_args(
        cutoff=datetime(2026, 12, 17, 8, tzinfo=UTC),
        nav_available_at=datetime(2026, 12, 17, 7, tzinfo=UTC)))
    assert "FUTURE_PRICE_LEAKAGE" in out["blockers"]
    assert out["price"] is None
    # availability unknown also clears the value
    out = svc.compute_premium(**_premium_args(nav_available_at=None))
    assert out["comparable_nav"] is None
    out = svc.compute_premium(**_premium_args(price_available_at=None))
    assert out["price"] is None


# 4. currency evidence ---------------------------------------------------------
def test_r1_currency_missing_and_mismatch_blocked(db_session_factory):
    for kw in ({"nav_currency": None}, {"price_currency": None},
               {"nav_currency": "UNKNOWN"}, {"nav_currency": "CN"},
               {"price_currency": ""}):
        out = svc.compute_premium(**_premium_args(**kw))
        assert out["premium"] is None
        assert "CURRENCY_UNKNOWN" in out["blockers"], kw
    out = svc.compute_premium(**_premium_args(nav_currency="HKD"))
    assert "CURRENCY_MISMATCH" in out["blockers"]
    # service path: link without evidenced currency -> blocked, no
    # manufactured nav_currency=price_currency
    with db_session_factory() as db:
        svc.ingest_etf_daily(db, ETF, [_bar()], source="akshare_em",
                             fetched_at=T0, adjustment="NONE")
        _fund(db)
        _link(db, currency=None)
        fund_svc.ingest_nav_versions(
            db, "510300",
            [{"nav_date": D, "unit_nav": Decimal("4.000"),
              "accumulated_nav": None, "daily_growth_pct": None}],
            source="akshare",
            observed_at=datetime(2026, 12, 17, 12, tzinfo=UTC))
        out = svc.premium_for(db, ETF, D, T0 + timedelta(days=1))
        assert out["premium"] is None
        assert "CURRENCY_UNKNOWN" in out["blockers"]
        assert out["nav_currency"] is None


def test_r1_premium_basis_and_numeric_guards():
    for kw, blocker in (
            ({"nav_date": None}, "NAV_DATE_MISSING"),
            ({"price_date": None}, "PRICE_DATE_MISSING"),
            ({"nav_kind": "SOMETHING"}, "NAV_KIND_UNKNOWN"),
            ({"nav": Decimal("NaN")}, "NAV_INVALID"),
            ({"nav": Decimal("Infinity")}, "NAV_INVALID"),
            ({"price": Decimal("Infinity")}, "PRICE_INVALID"),
            ({"price_adjustment": "FORWARD"},
             "ADJUSTED_PRICE_NOT_COMPARABLE")):
        out = svc.compute_premium(**_premium_args(**kw))
        assert out["premium"] is None and blocker in out["blockers"], kw


# 5-7. identity ------------------------------------------------------------------
def test_r1_cross_market_same_code_not_linked(db_session_factory):
    with db_session_factory() as db:
        _seed_price_nav(db, nav="4.000")
        # same digits, different market: no identity evidence there
        out = svc.premium_for(db, "CN_SZ:510300", D,
                              T0 + timedelta(days=1))
        assert out["premium"] is None
        assert "IDENTITY_UNVERIFIED" in out["blockers"]
        assert out["comparable_nav"] is None
        with pytest.raises(ValueError):
            svc.nav_identity_pit(db, "HK:510300", D,
                                 T0 + timedelta(days=1))


def test_r1_unverified_identity_blocked_no_nav_exposed(db_session_factory):
    with db_session_factory() as db:
        svc.ingest_etf_daily(db, ETF, [_bar()], source="akshare_em",
                             fetched_at=T0, adjustment="NONE")
        _fund(db)  # fund + NAV exist, but no identity evidence link
        fund_svc.ingest_nav_versions(
            db, "510300",
            [{"nav_date": D, "unit_nav": Decimal(SECRET_NAV),
              "accumulated_nav": None, "daily_growth_pct": None}],
            source="akshare",
            observed_at=datetime(2026, 12, 17, 12, tzinfo=UTC))
        out = svc.premium_for(db, ETF, D, T0 + timedelta(days=1))
        assert out["premium"] is None
        assert "IDENTITY_UNVERIFIED" in out["blockers"]
        assert out["comparable_nav"] is None
        assert SECRET_NAV not in json.dumps(out, default=str)
        # link evidence available only after the cutoff: still unverified
        _link(db, observed_at=T0 + timedelta(days=10),
              valid_from=date(2026, 12, 28), evidence_on=date(2026, 12, 28))
        out = svc.premium_for(db, ETF, D, T0 + timedelta(days=1))
        assert "IDENTITY_UNVERIFIED" in out["blockers"]


def test_r1_feeder_fund_link_refused(db_session_factory):
    with db_session_factory() as db:
        _fund(db, code="006131", name="沪深300ETF联接A",
              fund_type="指数型-股票")
        with pytest.raises(ValueError, match="feeder"):
            _link(db, fund_code="006131")
        # unregistered fund refused; name resemblance never suffices
        with pytest.raises(ValueError, match="no fund archive"):
            _link(db, fund_code="999999")
        # conflicting evidenced identities isolate, no winner
        _fund(db)
        _fund(db, code="510310", name="沪深300ETF易方达")
        _link(db, source="evidence_a")
        _link(db, fund_code="510310", source="evidence_b")
        ident = svc.nav_identity_pit(db, ETF, D, T0 + timedelta(days=1))
        assert ident["status"] == "DATA_SOURCE_CONFLICT"
        out = svc.premium_for(db, ETF, D, T0 + timedelta(days=1))
        assert "IDENTITY_CONFLICT" in out["blockers"]
        assert out["comparable_nav"] is None


# 8-9. IOPV ----------------------------------------------------------------------
def test_r1_daily_close_not_intraday_iopv(db_session_factory):
    with db_session_factory() as db:
        _seed_price_nav(db, nav="4.000")
        # external dict trying to dress the daily close as intraday
        out = svc.premium_for(
            db, ETF, D, T0 + timedelta(days=1), premium_kind="IOPV",
            iopv={"value": Decimal("4.000"), "currency": "CNY",
                  "date": D, "at": T0, "price_at": T0,
                  "available_at": T0})
        assert out["premium"] is None and out["status"] == "BLOCKED"
        assert "IOPV_NOT_GOVERNED" in out["blockers"]
        assert out["comparable_nav"] is None


def test_r1_iopv_future_timestamp_and_session_blocked():
    at = datetime(2026, 12, 17, 2, 0, tzinfo=UTC)
    base = _premium_args(premium_kind="IOPV", nav_kind="IOPV",
                         price_at=at, nav_at=at + timedelta(minutes=5),
                         price_available_at=at,
                         nav_available_at=at + timedelta(minutes=5),
                         price_session="AM", nav_session="AM",
                         cutoff=datetime(2026, 12, 17, 3, tzinfo=UTC))
    assert svc.compute_premium(**base)["status"] == "OK"
    # observation at/after cutoff: blocked and value cleared
    out = svc.compute_premium(**{**base, "nav_at":
                                 datetime(2026, 12, 17, 3, tzinfo=UTC)})
    assert "IOPV_FUTURE_OBSERVATION" in out["blockers"]
    out = svc.compute_premium(**{**base, "price_at":
                                 datetime(2026, 12, 17, 4, tzinfo=UTC),
                                 "price_available_at":
                                 datetime(2026, 12, 17, 4, tzinfo=UTC)})
    assert "IOPV_FUTURE_OBSERVATION" in out["blockers"]
    assert out["price"] is None
    # available before observed is impossible evidence
    out = svc.compute_premium(**{**base, "nav_available_at": at})
    assert "IOPV_TIME_MISMATCH" in out["blockers"]
    # session evidence required and must match
    out = svc.compute_premium(**{**base, "price_session": None})
    assert "IOPV_SESSION_UNKNOWN" in out["blockers"]
    out = svc.compute_premium(**{**base, "nav_session": "PM"})
    assert "IOPV_SESSION_MISMATCH" in out["blockers"]


# 10-11. collection isolation / adjustment ---------------------------------------
def test_r1_unsupported_market_collection_blocked(db_session_factory):
    class Fake:
        def get_etf_daily_sina(self, code):  # pragma: no cover
            raise AssertionError("must not fetch unsupported market")

        def get_etf_daily(self, code, start, end):  # pragma: no cover
            raise AssertionError("must not fetch unsupported market")

    with db_session_factory() as db:
        for etf_id, kind in (("HK:02800", "akshare_em"),
                             ("HK:02800", "akshare_sina"),
                             ("US:SPY", "akshare_em"),
                             ("CN_BJ:430001", "akshare_sina")):
            with pytest.raises(ValueError, match="verified markets"):
                svc.collect_etf(db, Fake(), etf_id, source_kind=kind)
        # mainland interface data never written under overseas identity
        with pytest.raises(ValueError, match="verified markets"):
            svc.ingest_etf_daily(db, "HK:02800", [_bar()],
                                 source="akshare_em", fetched_at=T0,
                                 adjustment="NONE", currency="HKD")
        with pytest.raises(ValueError, match="verified currency"):
            svc.ingest_etf_daily(db, ETF, [_bar()], source="akshare_em",
                                 fetched_at=T0, adjustment="NONE",
                                 currency="HKD")
        assert db.scalars(select(Quant2EtfDailyVersion)).all() == []


def test_r1_unknown_adjustment_not_research_eligible(db_session_factory):
    with db_session_factory() as db:
        svc.ingest_etf_daily(db, ETF, [_bar()], source="akshare_sina",
                             fetched_at=T0 + timedelta(days=30),
                             adjustment="UNKNOWN")
        pit = svc.etf_pit(db, ETF, T0 + timedelta(days=31),
                          adjustment="UNKNOWN")
        assert len(pit["items"]) == 1  # raw/diagnostic visibility only
        assert pit["research_eligible"] is False
        assert pit["research_blocker"] == "ADJUSTMENT_UNKNOWN"
        out = svc.premium_for(db, ETF, D, T0 + timedelta(days=31))
        assert out["premium"] is None  # UNKNOWN never substitutes NONE


def test_r1_unfinalised_overseas_bar_quarantined(db_session_factory):
    with db_session_factory() as db:
        # fetched on the trade date itself: finality unconfirmed
        svc.ingest_etf_daily(db, "HK:02800", [_bar()],
                             source="hkex_manual_evidence",
                             fetched_at=datetime(2026, 12, 17, 6,
                                                 tzinfo=UTC),
                             adjustment="NONE", currency="HKD")
        row = db.scalar(select(Quant2EtfDailyVersion))
        assert row.quality_status == "QUARANTINED"
        pit = svc.etf_pit(db, "HK:02800", T0 + timedelta(days=30),
                          adjustment="NONE")
        assert pit["items"] == []
        # future trade_date batch rejected whole
        with pytest.raises(ValueError, match="future trade_date"):
            svc.ingest_etf_daily(db, "HK:02800",
                                 [_bar(date(2026, 12, 20))],
                                 source="hkex_manual_evidence",
                                 fetched_at=T0, adjustment="NONE",
                                 currency="HKD")


# 12. mapping revision resurrection -------------------------------------------------
def test_r1_mapping_termination_revision_no_resurrection(db_session_factory):
    with db_session_factory() as db:
        idx_svc.seed_profiles(db, observed_at=T0)
        svc.register_mapping(
            db, ETF, index_id="CSI:000300",
            relation_type="FULL_REPLICATION",
            evidence_source="prospectus", source="evidence_a",
            observed_at=datetime(2020, 1, 2, tzinfo=UTC),
            valid_from=date(2020, 1, 1), evidence_on=date(2020, 1, 1))
        # same-source revision terminates the mapping at 2023-01-01
        svc.register_mapping(
            db, ETF, index_id="CSI:000300",
            relation_type="FULL_REPLICATION",
            evidence_source="prospectus", source="evidence_a",
            observed_at=datetime(2023, 1, 2, tzinfo=UTC),
            valid_from=date(2020, 1, 1), valid_to=date(2023, 1, 1),
            evidence_on=date(2020, 1, 1))
        # after the revision is knowable, 2024 must NOT resurrect v1
        pit = svc.mapping_pit(db, ETF, date(2024, 6, 1),
                              datetime(2024, 6, 2, tzinfo=UTC))
        assert pit["status"] == "MISSING" and pit["index_id"] is None
        # historical belief before the revision remains reproducible
        pit = svc.mapping_pit(db, ETF, date(2024, 6, 1),
                              datetime(2022, 6, 2, tzinfo=UTC))
        assert pit["status"] == "KNOWN"
        # inside the terminated interval still known after revision
        pit = svc.mapping_pit(db, ETF, date(2021, 6, 1),
                              datetime(2024, 6, 2, tzinfo=UTC))
        assert pit["status"] == "KNOWN" and pit["valid_to"] == "2023-01-01"
        # legitimate later-period mapping is not lost
        svc.register_mapping(
            db, ETF, index_id="SSE:000016", relation_type="SAMPLING",
            evidence_source="new_prospectus", source="evidence_a",
            observed_at=datetime(2023, 6, 2, tzinfo=UTC),
            valid_from=date(2023, 6, 1), evidence_on=date(2023, 6, 1))
        pit = svc.mapping_pit(db, ETF, date(2024, 6, 1),
                              datetime(2024, 6, 2, tzinfo=UTC))
        assert pit["status"] == "KNOWN" and pit["index_id"] == "SSE:000016"
        pit = svc.mapping_pit(db, ETF, date(2021, 6, 1),
                              datetime(2024, 6, 2, tzinfo=UTC))
        assert pit["status"] == "KNOWN" and pit["index_id"] == "CSI:000300"


def test_r1_mapping_valid_from_correction_supersedes(db_session_factory):
    with db_session_factory() as db:
        idx_svc.seed_profiles(db, observed_at=T0)
        svc.register_mapping(
            db, ETF, index_id="CSI:000300",
            relation_type="FULL_REPLICATION",
            evidence_source="prospectus", source="evidence_a",
            observed_at=datetime(2020, 1, 2, tzinfo=UTC),
            valid_from=date(2020, 1, 1), evidence_on=date(2020, 1, 1))
        # correction: the same claim actually began 2021-01-01
        svc.register_mapping(
            db, ETF, index_id="CSI:000300",
            relation_type="FULL_REPLICATION",
            evidence_source="prospectus", source="evidence_a",
            observed_at=datetime(2022, 1, 2, tzinfo=UTC),
            valid_from=date(2021, 1, 1), evidence_on=date(2020, 1, 1))
        pit = svc.mapping_pit(db, ETF, date(2020, 6, 1),
                              datetime(2022, 6, 2, tzinfo=UTC))
        assert pit["status"] == "MISSING"  # old slot superseded
        pit = svc.mapping_pit(db, ETF, date(2020, 6, 1),
                              datetime(2021, 6, 2, tzinfo=UTC))
        assert pit["status"] == "KNOWN"  # prior belief reproducible


# migration / PG / script ------------------------------------------------------------
def test_r1_0021_downgrade_blocked_nonempty():
    import subprocess
    import sys
    env = dict(os.environ, DATABASE_URL="sqlite:////tmp/b02r1_down.db")
    subprocess.run(["rm", "-f", "/tmp/b02r1_down.db"], check=True)
    backend = os.path.join(os.path.dirname(__file__), "..")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=backend, env=env, check=True, capture_output=True)
    out = subprocess.run([sys.executable, "-m", "alembic", "current"],
                         cwd=backend, env=env, capture_output=True,
                         text=True)
    assert "0030_quant2_c07_c08_industry_commodity" in out.stdout
    from sqlalchemy import create_engine
    eng = create_engine("sqlite:////tmp/b02r1_down.db")
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO quant2_funds (code,name,source,fetched_at,"
            "status,quality_status) VALUES ('510300','x','t',"
            "'2026-12-18 03:00:00','unknown','UNKNOWN')"))
        conn.execute(text(
            "INSERT INTO quant2_etf_nav_identity_links (id,"
            "etf_security_id,market,etf_code,fund_code,relation_type,"
            "evidence_source,valid_from,source,source_record_id,version,"
            "raw_payload_hash,available_at,available_at_basis,basis_level,"
            "quality_status,detail,created_at) VALUES ('x',"
            "'CN_SH:510300','CN_SH','510300','510300','SAME_LISTED_FUND',"
            "'prospectus','2026-12-17','t','srid','v1','h',"
            "'2026-12-18 03:00:00',"
            "'FIRST_OBSERVED','A','WARNING','{}','2026-12-18 03:00:00')"))
    out = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade",
         "0020_quant2_d02b02_etf"],
        cwd=backend, env=env, capture_output=True, text=True)
    assert out.returncode != 0
    assert "0021 downgrade blocked" in (out.stderr + out.stdout)
    with eng.connect() as conn:
        assert conn.execute(text(
            "SELECT count(*) FROM quant2_etf_nav_identity_links")
        ).scalar() == 1


def test_r1_pg_navlink_constraints_real():
    """Real PostgreSQL (embedded pgserver locally, NOT Docker; isolated
    Docker PG in owner acceptance via D02B02_PG_TEST_URL)."""
    url = os.environ.get("D02B02_PG_TEST_URL")
    server = None
    if url:
        from sqlalchemy import create_engine
        eng = create_engine(url)
    else:
        if os.environ.get("D02B02_DOCKER_ACCEPTANCE") == "1":
            raise RuntimeError(
                "D02B02_PG_TEST_URL required in Docker acceptance")
        pgserver = pytest.importorskip(
            "pgserver", reason="BLOCKED: embedded PostgreSQL unavailable")
        import tempfile
        server = pgserver.get_server(tempfile.mkdtemp(prefix="b02r1-pg-"))
        from sqlalchemy import create_engine
        eng = create_engine(server.get_uri().replace(
            "postgresql://", "postgresql+psycopg://", 1))
    try:
        from app.database import Base
        Base.metadata.create_all(eng)
        from sqlalchemy.orm import sessionmaker
        Session = sessionmaker(bind=eng, expire_on_commit=False)
        with Session() as db:
            _fund(db)
            _link(db)
            base = dict(etf_security_id=ETF, market="CN_SH",
                        etf_code="510300", evidence_source="x",
                        valid_from=D, source="t", source_record_id="y",
                        version="v9", raw_payload_hash="h", fetched_at=T0,
                        available_at=T0,
                        available_at_basis="FIRST_OBSERVED",
                        basis_level="A", quality_status="WARNING")
            # UNKNOWN relation carrying a fund: DB rejects
            db.add(Quant2EtfNavIdentityLink(
                fund_code="510300", relation_type="UNKNOWN", **base))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            # currency without its own source: DB rejects
            db.add(Quant2EtfNavIdentityLink(
                fund_code="510300", relation_type="SAME_LISTED_FUND",
                nav_currency="CNY", nav_currency_source=None, **base))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            # identity mismatch: DB rejects
            db.add(Quant2EtfNavIdentityLink(
                fund_code="510300", relation_type="SAME_LISTED_FUND",
                **{**base, "etf_code": "159919"}))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
    finally:
        if server is not None:
            server.cleanup()


def test_r1_script_nodes_and_head():
    env_path = os.environ.get("D02B02_R1_ACCEPTANCE_SCRIPT")
    if env_path:
        s = Path(env_path).read_text(encoding="ascii")
    else:
        s = (Path(__file__).resolve().parents[2] / "docs" / "quant"
             / "d02" / "D02-B02-R1-Docker-PG-Acceptance.ps1").read_text(
                 encoding="ascii")
    assert s.isascii()
    assert '[string]$ExpectedHead = "0021_quant2_d02b02_r1"' in s
    assert "Business database: never connected" in s
    assert s.count("D02B02_R1_DOCKER_POSTGRESQL_ACCEPTANCE_PASS") == 1
    assert s.count("D02B02_R1_DOCKER_POSTGRESQL_PREFLIGHT_PASS") == 1
    nodes = re.findall(r'"tests/test_quant2_d02b02_(?:etf|r1)\.py::', s)
    assert len(nodes) >= 36
    for token in ("??", "?.", "&&", "||", "-AsHashtable"):
        assert token not in s
    assert not [ln for ln in s.splitlines() if ln.rstrip().endswith("\\")]
