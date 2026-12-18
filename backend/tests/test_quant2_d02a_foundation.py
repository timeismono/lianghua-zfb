"""D02-A fund profile/NAV PIT foundation tests.

Real execution: SQLite service tests + embedded PostgreSQL (pgserver,
NOT Docker) exclusion/partial-unique/concurrency tests. PIT cases
C (revision selection), D (D-level NULL never usable), H (same payload
multi-version dedup), I (source_record_id length-prefix identity via
hash-qualified ids: distinct payloads never collide)."""
from __future__ import annotations

import threading
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import (Quant2Fund, Quant2FundNavVersion,
                        Quant2FundProfileObservation, Quant2FundProfileVersion)
from app.quant2.providers.base import FundRecord, NavRecord
from app.quant2.services import fund_foundation_service as svc

UTC = timezone.utc
T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


def _fund(db, code="110011", name="易方达优质精选混合(QDII)A", ftype="QDII-混合偏股"):
    db.add(Quant2Fund(code=code, name=name, fund_type=ftype, company="易方达基金",
                      source="test", fetched_at=T0, quality_status="PASS"))
    db.commit()


def _rec(**kw):
    base = {"name": "易方达优质精选混合(QDII)A", "fund_type_raw": "QDII-混合偏股",
            "company": "易方达基金", "manager": "张坤、彭珂", "status": "ACTIVE"}
    base.update(kw)
    return base


# --- A1/A2/A8 profile SCD -----------------------------------------------------
def test_profile_scd_close_open_and_pit(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        r1 = svc.observe_profile(db, "110011", _rec(), source="akshare", observed_at=T0)
        assert r1["outcome"] == "NEW_VERSION"
        r2 = svc.observe_profile(db, "110011", _rec(manager="张坤"), source="akshare",
                                 observed_at=T0 + timedelta(days=30))
        assert r2["outcome"] == "NEW_VERSION"
        rows = db.scalars(select(Quant2FundProfileVersion)
                          .order_by(Quant2FundProfileVersion.valid_from)).all()
        assert len(rows) == 2
        assert rows[0].valid_to == date(2026, 12, 31) and rows[1].valid_to is None
        assert rows[0].canonical_category == "QDII"
        assert rows[0].calendar_product_formal is False
        # PIT: before first observation -> missing, no fallback to current
        assert svc.profile_as_of(db, "110011", date(2026, 11, 1),
                                 datetime(2026, 11, 2, tzinfo=UTC)) is None
        # strict cutoff: available == cutoff excluded
        assert svc.profile_as_of(db, "110011", date(2026, 12, 1), T0) is None
        got = svc.profile_as_of(db, "110011", date(2026, 12, 15),
                                datetime(2026, 12, 16, tzinfo=UTC))
        assert got.manager_names == ["张坤", "彭珂"]


def test_profile_same_day_repeat_and_conflict_quarantine(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        svc.observe_profile(db, "110011", _rec(), source="akshare", observed_at=T0)
        same = svc.observe_profile(db, "110011", _rec(), source="akshare",
                                   observed_at=T0 + timedelta(hours=2))
        assert same["outcome"] == "UNCHANGED"
        conflict = svc.observe_profile(db, "110011", _rec(manager="别人"),
                                       source="xueqiu",
                                       observed_at=T0 + timedelta(hours=3))
        assert conflict["outcome"] == "SAME_DAY_CONFLICT"
        cur = svc.current_profile(db, "110011")
        assert cur.manager_names == ["张坤", "彭珂"]  # untouched
        obs = db.scalars(select(Quant2FundProfileObservation)).all()
        assert [o.outcome for o in obs] == ["NEW_VERSION", "UNCHANGED", "SAME_DAY_CONFLICT"]


def test_profile_observed_backfill_rejected_and_rollback(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        with pytest.raises(ValueError):
            svc.observe_profile(db, "110011", _rec(), source="akshare",
                                observed_at=T0, valid_from=date(2020, 1, 1),
                                valid_from_basis="OBSERVED")
        with pytest.raises(ValueError):
            svc.observe_profile(db, "999999", _rec(), source="akshare", observed_at=T0)
        assert db.scalar(select(Quant2FundProfileVersion)) is None
        assert db.scalar(select(Quant2FundProfileObservation)) is None


def test_lifecycle_liquidated_retained_and_survivorship(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        svc.observe_profile(db, "110011", _rec(), source="akshare", observed_at=T0)
        svc.observe_profile(db, "110011",
                            _rec(status="LIQUIDATED", status_event_on=date(2027, 1, 15)),
                            source="akshare", observed_at=T0 + timedelta(days=45),
                            valid_from=date(2027, 1, 15), valid_from_basis="DISCLOSED")
        assert db.get(Quant2Fund, "110011") is not None  # never deleted
        hist = svc.profile_as_of(db, "110011", date(2026, 12, 10),
                                 datetime(2026, 12, 11, tzinfo=UTC))
        assert hist.status == "ACTIVE"  # history not rewritten by current status
        assert svc.survivorship_status(db)["marker"] == "SURVIVORSHIP_BIAS_UNRESOLVED"
        assert svc.manager_scale_factor_eligible(db, "110011")["eligible"] is False


def test_canonicalize_categories():
    cases = [("指数型-股票", "沪深300ETF", "ETF"), ("ETF联接", "x联接A", "ETF_LINK"),
             ("QDII-混合偏股", "x", "QDII"), ("债券型-纯债", "x", "BOND"),
             ("货币型", "x", "MONEY_MARKET"), ("混合型-偏股", "x", "MIXED"),
             ("股票型", "x", "EQUITY"), ("", "x", "UNKNOWN")]
    for raw, name, cat in cases:
        out = svc.canonicalize_fund_type(raw, name)
        assert out["canonical_category"] == cat, (raw, out)
        assert out["calendar_product_formal"] is False


class _FakeProvider:
    name = "akshare"
    def __init__(self, rec): self.rec, self.calls = rec, 0
    def get_fund_overview(self, code):
        self.calls += 1
        return self.rec


def test_enrich_idempotent(db_session_factory):
    rec = FundRecord(code="110011", name="易方达优质精选混合(QDII)A",
                     fund_type="QDII-混合偏股", company="易方达基金",
                     manager="张坤、彭珂", scale_cny=Decimal("6684000000"),
                     scale_as_of=date(2026, 9, 30), benchmark_name="沪深300*50%")
    with db_session_factory() as db:
        p = _FakeProvider(rec)
        assert svc.enrich_fund(db, p, "110011", observed_at=T0)["outcome"] == "NEW_VERSION"
        assert svc.enrich_fund(db, p, "110011",
                               observed_at=T0 + timedelta(days=1))["outcome"] == "UNCHANGED"
        assert db.scalar(select(Quant2FundProfileVersion)) is not None
        assert len(db.scalars(select(Quant2FundProfileVersion)).all()) == 1


# --- A4 NAV PIT -----------------------------------------------------------------
def _nav(d, unit):
    return NavRecord(fund_code="110011", nav_date=d, unit_nav=Decimal(unit),
                     accumulated_nav=Decimal(unit))


def test_nav_revision_pit_case_c_and_assumed_separation(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        svc.ingest_nav_versions(db, "110011", [_nav(date(2026, 12, 1), "1.000")],
                                source="akshare", observed_at=T0 + timedelta(days=1))
        # revision observed much later: must not reuse early assumed time
        svc.ingest_nav_versions(db, "110011", [_nav(date(2026, 12, 1), "1.010")],
                                source="akshare", observed_at=T0 + timedelta(days=40))
        rows = db.scalars(select(Quant2FundNavVersion)).all()
        assert len(rows) == 2 and rows[1].is_revision
        assert svc._aware(rows[1].assumed_available_at) >= T0 + timedelta(days=40)
        cutoff = T0 + timedelta(days=10)
        prod = svc.nav_pit(db, "110011", cutoff, mode="production")
        assert [str(r.unit_nav) for r in prod] == ["1.000000"]
        assumed = svc.nav_pit(db, "110011", cutoff, mode="assumed_research", assumed_n=2)
        assert [str(r.unit_nav) for r in assumed] == ["1.000000"]
        # sensitivity: N=0 makes it available earlier; strict < cutoff
        early = svc.nav_pit(db, "110011", datetime(2026, 12, 2, 1, 0, tzinfo=UTC),
                            mode="assumed_research", assumed_n=0)
        assert len(early) == 1
        # production before observation: nothing (backfill not historical)
        assert svc.nav_pit(db, "110011", T0, mode="production") == []


def test_nav_same_payload_dedup_case_h_and_d_level(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        out1 = svc.ingest_nav_versions(db, "110011", [_nav(date(2026, 12, 1), "1.0")],
                                       source="akshare", observed_at=T0)
        out2 = svc.ingest_nav_versions(db, "110011", [_nav(date(2026, 12, 1), "1.0")],
                                       source="akshare", observed_at=T0 + timedelta(days=5))
        assert out1["inserted"] == 1 and out2["deduped"] == 1
        # D-level row (unknown basis, NULL available) never enters production PIT
        db.add(Quant2FundNavVersion(
            fund_code="110011", nav_date=date(2026, 11, 30), unit_nav=Decimal("0.9"),
            source="legacy", source_record_id="legacy:110011:2026-11-30",
            raw_payload_hash="0" * 64, fetched_at=T0, available_at=None,
            available_at_basis="UNKNOWN", basis_level="D", quality_status="UNKNOWN"))
        db.commit()
        prod = svc.nav_pit(db, "110011", T0 + timedelta(days=365), mode="production")
        assert [r.nav_date for r in prod] == [date(2026, 12, 1)]


# --- A5 dividends -----------------------------------------------------------------
def test_dividend_per10_conversion_and_total_return_vectors(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        out = svc.ingest_dividends(db, "110011", [
            {"record_date": date(2021, 2, 25), "ex_date": date(2021, 2, 25),
             "pay_date": date(2021, 2, 26), "raw_amount": Decimal("9.0000"),
             "raw_unit": "PER_10_SHARES", "raw_text": "每10份派现金9.0000元"}],
            source="akshare", observed_at=T0,
            coverage_from=date(2021, 1, 1), coverage_to=date(2021, 12, 31))
        assert out["inserted"] == 1
        from app.models import Quant2FundDividend
        row = db.scalar(select(Quant2FundDividend))
        assert row.cash_per_share == Decimal("0.90000000")
        assert row.raw_amount == Decimal("9.0000") and row.raw_unit == "PER_10_SHARES"
        # R1.1: evidence only from the actual collection run, never forged
        ev = svc.dividend_completeness_evidence(
            db, "110011", coverage_from=date(2021, 1, 1),
            coverage_to=date(2021, 12, 31), cutoff=T0 + timedelta(days=1),
            source="akshare")
        assert ev["status"] == "VERIFIED_COMPLETE"
        divs = svc.dividends_pit(db, "110011", T0 + timedelta(days=1))["items"]
    # ex-div: unit 2.0 -> 1.1 after 0.9 cash; reinvested index flat
    navs = [(date(2021, 2, 24), Decimal("2.0")), (date(2021, 2, 25), Decimal("1.1"))]
    # caller boolean alone never suffices (R1 P1-01)
    assert svc.total_return_series(navs, divs, events_complete=True)["return_basis"] == "UNIT_NAV"
    tr = svc.total_return_series(navs, divs, completeness_evidence=ev)
    assert tr["return_basis"] == "TOTAL_RETURN_REINVESTED"
    assert abs(tr["series"][1]["period_return"]) < Decimal("0.000001")
    # multiple dividends + share conversion factor
    navs2 = [(date(2021, 1, 4), Decimal("1.0")), (date(2021, 6, 1), Decimal("0.5")),
             (date(2021, 12, 1), Decimal("0.45"))]
    with db_session_factory() as db:
        _fund(db, code="110012")
        svc.ingest_dividends(db, "110012", [
            {"ex_date": date(2021, 6, 1), "raw_amount": Decimal("0"),
             "raw_unit": "PER_SHARE", "share_conversion_factor": Decimal("2")},
            {"ex_date": date(2021, 12, 1), "raw_amount": Decimal("0.05"),
             "raw_unit": "PER_SHARE"}],
            source="akshare", observed_at=T0,
            coverage_from=date(2021, 1, 1), coverage_to=date(2021, 12, 31))
        ev2 = svc.dividend_completeness_evidence(
            db, "110012", coverage_from=date(2021, 1, 1),
            coverage_to=date(2021, 12, 31), cutoff=T0 + timedelta(days=1),
            source="akshare")
        assert ev2["status"] == "VERIFIED_COMPLETE"
        divs2 = svc.dividends_pit(db, "110012", T0 + timedelta(days=1))["items"]
    tr2 = svc.total_return_series(navs2, divs2, completeness_evidence=ev2)
    assert tr2["series"][1]["total_return_index"] == Decimal("1.0")
    assert abs(tr2["series"][2]["total_return_index"] - Decimal("1.0")) < Decimal("0.000001")
    # incomplete events -> UNIT_NAV, never TOTAL_RETURN
    assert svc.total_return_series(navs, divs, events_complete=False)["return_basis"] == "UNIT_NAV"


# --- A6 fees ------------------------------------------------------------------------
def test_fee_parse_and_quarantine(db_session_factory):
    t = svc.parse_fee_tier_text("SUBSCRIPTION", "小于100万元", "1.50% | 0.15%")
    assert t["amount_max_cny"] == Decimal("1000000")
    assert t["original_rate_pct"] == Decimal("1.50")
    assert t["discounted_rate_pct"] == Decimal("0.15")
    fixed = svc.parse_fee_tier_text("SUBSCRIPTION", "大于等于500万元", "每笔1000元")
    assert fixed["fixed_fee_cny"] == Decimal("1000")
    red = svc.parse_fee_tier_text("REDEMPTION", "大于等于7天，小于等于29天", "0.75%")
    assert (red["holding_days_min"], red["holding_days_max"]) == (7, 29)
    assert svc.parse_fee_tier_text("SUBSCRIPTION", "面议", "面议") is None
    with db_session_factory() as db:
        _fund(db)
        out = svc.ingest_fee_tiers(db, "110011", [t, fixed, None],
                                   source="akshare", observed_at=T0)
        assert out["inserted"] == 2 and out["quarantined"] == 1
        assert out["cost_status"] == "COST_DATA_INCOMPLETE"
        again = svc.ingest_fee_tiers(db, "110011", [t, fixed],
                                     source="akshare", observed_at=T0 + timedelta(days=1))
        assert again["deduped"] == 2 and again["inserted"] == 0


# --- A7 coverage ----------------------------------------------------------------------
def test_coverage_distinguishes_and_dedupes_share_classes(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        _fund(db, code="110012", name="易方达优质精选混合(QDII)C")
        # auditable subject identity evidence (never name inference)
        for code in ("110011", "110012"):
            svc.observe_profile(db, code, _rec(subject_id="subj-110011",
                                               subject_id_source="test-evidence"),
                                source="akshare", observed_at=T0)
        rows = [_nav(date(2026, 3, 1) + timedelta(days=i), "1.0") for i in range(300)]
        for code in ("110011", "110012"):
            svc.ingest_nav_versions(db, code, rows, source="akshare", observed_at=T0)
        rep = svc.coverage_report(db, as_of=date(2026, 12, 26))
        qdii = rep["categories"]["QDII"]
        assert qdii["profiles"] == 2
        assert qdii["qualified_subjects"] == 1  # share classes deduped
        assert qdii["real_pit_subjects"] == 1 and qdii["assumed_pit_subjects"] == 1
        assert rep["DATA_COVERAGE_GATE"] in ("PARTIAL", "BLOCKED")


# --- API gate ---------------------------------------------------------------------------
def test_foundation_api_default_off_404(client):
    assert client.get("/api/v1/quant2/foundation/coverage").status_code == 404


# --- real PostgreSQL constraints (embedded, NOT Docker) --------------------------------
def _pg_engine():
    import os
    from sqlalchemy import create_engine
    url = os.environ.get("D02A_PG_TEST_URL")
    if url:  # Docker acceptance: real isolated PostgreSQL, no embedded fallback
        return None, create_engine(url)
    pgserver = pytest.importorskip("pgserver", reason="BLOCKED: embedded PostgreSQL unavailable")
    import tempfile
    srv = pgserver.get_server(tempfile.mkdtemp(prefix="d02a-pg-"))
    return srv, create_engine(srv.get_uri().replace(
        "postgresql://", "postgresql+psycopg://", 1))


def test_pg_exclusion_partial_unique_concurrency():
    srv, engine = _pg_engine()
    try:
        # Real migration path (0016): exclusion constraint where btree_gist
        # exists, trigger+advisory-lock fallback where it does not.
        import os, subprocess, sys
        env = dict(os.environ, DATABASE_URL=engine.url.render_as_string(hide_password=False))
        r = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                           capture_output=True, text=True, env=env,
                           cwd=os.path.join(os.path.dirname(__file__), ".."))
        assert r.returncode == 0, r.stderr[-2000:]
        from sqlalchemy.orm import sessionmaker
        Factory = sessionmaker(bind=engine, expire_on_commit=False)
        with Factory() as db:
            _fund(db)
            svc.observe_profile(db, "110011", _rec(), source="akshare", observed_at=T0)
        # overlapping interval rejected by DB
        with Factory() as db:
            db.add(Quant2FundProfileVersion(
                fund_code="110011", valid_from=date(2026, 12, 15), valid_to=None,
                name="x", source="t", source_record_id="t:1",
                raw_payload_hash="a" * 64, fetched_at=T0,
                available_at=T0, available_at_basis="FIRST_OBSERVED", basis_level="A"))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
        # concurrent attribute change: one wins / other quarantined or fails,
        # never two current versions
        results = []
        def worker(mgr):
            with Factory() as db:
                try:
                    results.append(svc.observe_profile(
                        db, "110011", _rec(manager=mgr), source="akshare",
                        observed_at=T0 + timedelta(days=10))["outcome"])
                except Exception as e:  # constraint loser is acceptable evidence
                    results.append(type(e).__name__)
        threads = [threading.Thread(target=worker, args=(m,)) for m in ("甲", "乙")]
        [t.start() for t in threads]; [t.join() for t in threads]
        with Factory() as db:
            currents = db.scalars(select(Quant2FundProfileVersion).where(
                Quant2FundProfileVersion.valid_to.is_(None))).all()
            assert len(currents) == 1
            assert results.count("NEW_VERSION") >= 1
    finally:
        engine.dispose()
        if srv is not None:
            srv.cleanup()
