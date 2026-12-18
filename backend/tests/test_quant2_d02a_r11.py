"""D02-A-R1.1 final integrity closure regression tests.

Dividend completeness external evidence, coverage vs actual PIT,
field-level cross-source conflict, 0017 non-empty downgrade boundary.
SQLite service tests; migration boundary exercised through real Alembic
on a non-empty database (not empty up/down/up)."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.models import (Quant2Fund, Quant2FundDividend, Quant2FundFeeTier,
                        Quant2FundNavVersion)
from app.quant2.providers.base import NavRecord
from app.quant2.services import fund_foundation_service as svc

UTC = timezone.utc
T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
W_FROM, W_TO = date(2021, 1, 1), date(2021, 12, 31)
NAVS = [(date(2021, 2, 24), Decimal("2.0")), (date(2021, 2, 25), Decimal("1.1"))]


def _fund(db, code="110011", name="测试基金A", ftype="混合型-偏股"):
    db.add(Quant2Fund(code=code, name=name, fund_type=ftype, company="测试公司",
                      source="test", fetched_at=T0, quality_status="PASS"))
    db.commit()


def _div_row(**kw):
    base = {"record_date": date(2021, 2, 25), "ex_date": date(2021, 2, 25),
            "pay_date": date(2021, 2, 26), "raw_amount": Decimal("9.0"),
            "raw_unit": "PER_10_SHARES", "raw_text": "每10份派9元"}
    base.update(kw)
    return base


def _evidence(db, code="110011", source="akshare", cutoff=None,
              cf=W_FROM, ct=W_TO):
    return svc.dividend_completeness_evidence(
        db, code, coverage_from=cf, coverage_to=ct,
        cutoff=cutoff or T0 + timedelta(days=1), source=source)


# --- task 1: dividend completeness external evidence -------------------------
def test_r11_empty_db_unknown_never_total_return(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        ev = _evidence(db)
        assert ev["status"] == "UNKNOWN" and ev["collection_run_id"] is None
        assert svc.total_return_series(
            NAVS, [], completeness_evidence=ev)["return_basis"] == "UNIT_NAV"


def test_r11_verified_empty_real_no_dividend(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        out = svc.ingest_dividends(db, "110011", [], source="akshare",
                                   observed_at=T0, coverage_from=W_FROM,
                                   coverage_to=W_TO)
        assert out["collection_status"] == "SUCCESS"
        ev = _evidence(db)
        assert ev["status"] == "VERIFIED_EMPTY" and ev["event_count"] == 0
        tr = svc.total_return_series(NAVS, [], completeness_evidence=ev)
        assert tr["return_basis"] == "TOTAL_RETURN_REINVESTED"


def test_r11_partial_failed_unverified_window_not_total(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        # partial collection (quarantined row) over the window
        svc.ingest_dividends(db, "110011", [_div_row(), {"ex_date": None}],
                             source="akshare", observed_at=T0,
                             coverage_from=W_FROM, coverage_to=W_TO)
        ev = _evidence(db)
        assert ev["status"] == "PARTIAL"
        events = svc.dividends_pit(db, "110011", T0 + timedelta(days=1))["items"]
        assert svc.total_return_series(
            NAVS, events, completeness_evidence=ev)["return_basis"] == "UNIT_NAV"
        # sub-window run cannot verify a wider window
        _fund(db, code="110012")
        svc.ingest_dividends(db, "110012", [_div_row()], source="akshare",
                             observed_at=T0, coverage_from=date(2021, 2, 1),
                             coverage_to=date(2021, 2, 28))
        assert _evidence(db, code="110012")["status"] == "PARTIAL"
        # no coverage window declared -> UNKNOWN/PARTIAL, never verified
        _fund(db, code="110013")
        svc.ingest_dividends(db, "110013", [_div_row()], source="akshare",
                             observed_at=T0)
        assert _evidence(db, code="110013")["status"] in ("PARTIAL", "UNKNOWN")
        # failed fetch recorded explicitly
        _fund(db, code="110014")
        svc.record_dividend_fetch_failure(
            db, "110014", source="akshare", observed_at=T0, error="timeout",
            coverage_from=W_FROM, coverage_to=W_TO)
        ev4 = _evidence(db, code="110014")
        assert ev4["status"] == "FETCH_FAILED"
        assert svc.total_return_series(
            NAVS, [], completeness_evidence=ev4)["return_basis"] == "UNIT_NAV"


def test_r11_evidence_fund_cutoff_expiry_and_tamper(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        _fund(db, code="110012")
        svc.ingest_dividends(db, "110011", [_div_row()], source="akshare",
                             observed_at=T0, coverage_from=W_FROM,
                             coverage_to=W_TO)
        ev = _evidence(db)
        assert ev["status"] == "VERIFIED_COMPLETE"
        events = svc.dividends_pit(db, "110011", T0 + timedelta(days=1))["items"]
        # evidence for another fund never applies
        assert svc.total_return_series(
            NAVS, events, completeness_evidence=ev,
            fund_code="110012")["return_basis"] == "UNIT_NAV"
        assert _evidence(db, code="110012")["status"] == "UNKNOWN"
        # run not yet known at an earlier cutoff (strict PIT)
        assert _evidence(db, cutoff=T0)["status"] == "UNKNOWN"
        # expired coverage: NAV window beyond verified coverage
        late = [(date(2022, 1, 3), Decimal("1.1")),
                (date(2022, 1, 4), Decimal("1.2"))]
        assert svc.total_return_series(
            late, events, completeness_evidence=ev)["return_basis"] == "UNIT_NAV"
        # tampered evidence (status/count/hash) rejected by seal
        for bad in (dict(ev, event_count=0), dict(ev, status="VERIFIED_EMPTY"),
                    dict(ev, events_hash="0" * 64),
                    dict(ev, collection_run_id="forged")):
            assert svc.total_return_series(
                NAVS, events, completeness_evidence=bad)["return_basis"] == "UNIT_NAV"
        # later revision breaks match with the original run's raw result
        svc.ingest_dividends(db, "110011", [_div_row(raw_amount=Decimal("8.0"))],
                             source="akshare", observed_at=T0 + timedelta(days=2),
                             coverage_from=W_FROM, coverage_to=W_TO)
        ev2 = _evidence(db, cutoff=T0 + timedelta(days=3))
        assert ev2["status"] == "VERIFIED_COMPLETE"  # new run, new raw result
        assert ev2["collection_run_id"] != ev["collection_run_id"]


# --- task 2: coverage consistent with actual PIT ------------------------------
def _nav_rows(code, start, n, unit="1.0", accum=None, growth=None):
    return [NavRecord(fund_code=code, nav_date=start + timedelta(days=i),
                      unit_nav=Decimal(unit),
                      accumulated_nav=Decimal(accum or unit),
                      daily_growth_pct=Decimal(growth) if growth else None)
            for i in range(n)]


def test_r11_coverage_conflict_dates_not_qualified(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        svc.observe_profile(db, "110011",
                            {"name": "测试基金A", "fund_type_raw": "混合型-偏股",
                             "subject_id": "subj-1",
                             "subject_id_source": "test-evidence"},
                            source="akshare", observed_at=T0)
        start = date(2026, 3, 1)
        svc.ingest_nav_versions(db, "110011", _nav_rows("110011", start, 300),
                                source="akshare", observed_at=T0)
        # second source disagrees on every date: PIT isolates all of them
        svc.ingest_nav_versions(db, "110011",
                                _nav_rows("110011", start, 300, unit="2.0"),
                                source="other", observed_at=T0)
        rep = svc.coverage_report(db, as_of=date(2026, 12, 26))
        mixed = rep["categories"]["MIXED"]
        assert mixed["collected_subjects"] == 1       # collected evidence
        assert mixed["conflict_dates"] == 300
        assert mixed["qualified_subjects"] == 0       # conflict != coverage
        assert mixed["candidate_qualified_subjects"] == 0
        assert rep["DATA_COVERAGE_GATE"] == "BLOCKED"


def test_r11_coverage_subject_counts_and_complete_history(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        _fund(db, code="110012", name="测试基金C")
        start = date(2026, 3, 1)
        for code in ("110011", "110012"):
            svc.ingest_nav_versions(db, code, _nav_rows(code, start, 300),
                                    source="akshare", observed_at=T0)
        rep = svc.coverage_report(db, as_of=date(2026, 12, 26))
        mixed = rep["categories"]["MIXED"]
        assert mixed["code_count"] == 2
        assert mixed["candidate_subjects"] == 2
        assert mixed["verified_independent_subjects"] == 0
        assert mixed["qualified_subjects"] == 0
        assert mixed["complete_history_subjects"] == 0
        assert rep["targets"]["MIXED"] == 50 and rep["targets"]["ETF"] == 20
        assert rep["DATA_COVERAGE_GATE"] == "PARTIAL"


# --- task 3: field-level cross-source conflict --------------------------------
def test_r11_same_unit_different_accumulated_conflicts(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        d = date(2026, 12, 1)
        svc.ingest_nav_versions(db, "110011", _nav_rows("110011", d, 1, "1.0", "2.0"),
                                source="akshare", observed_at=T0)
        svc.ingest_nav_versions(db, "110011", _nav_rows("110011", d, 1, "1.0", "2.5"),
                                source="other", observed_at=T0 + timedelta(days=30))
        out = svc.nav_pit_detailed(db, "110011", T0 + timedelta(days=60))
        assert out["items"] == [] and len(out["conflicts"]) == 1
        # growth disagreement also conflicts; full agreement dedupes
        d2 = date(2026, 12, 2)
        svc.ingest_nav_versions(db, "110011",
                                _nav_rows("110011", d2, 1, "1.0", "2.0", "0.10"),
                                source="akshare", observed_at=T0)
        svc.ingest_nav_versions(db, "110011",
                                _nav_rows("110011", d2, 1, "1.0", "2.0", "0.50"),
                                source="other", observed_at=T0)
        out2 = svc.nav_pit_detailed(db, "110011", T0 + timedelta(days=60))
        assert out2["items"] == [] and len(out2["conflicts"]) == 2


def test_r11_profile_cross_source_no_overwrite(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        rec = {"name": "测试基金A", "fund_type_raw": "混合型-偏股",
               "manager": "甲", "status": "ACTIVE"}
        assert svc.observe_profile(db, "110011", rec, source="akshare",
                                   observed_at=T0)["outcome"] == "NEW_VERSION"
        out = svc.observe_profile(db, "110011", dict(rec, manager="乙"),
                                  source="other",
                                  observed_at=T0 + timedelta(days=90))
        assert out["outcome"] == "CROSS_SOURCE_CONFLICT"
        cur = svc.current_profile(db, "110011")
        assert cur.source == "akshare" and cur.manager_names == ["甲"]
        # registered strictly-higher priority may supersede
        out2 = svc.observe_profile(
            db, "110011", dict(rec, manager="乙"), source="other",
            observed_at=T0 + timedelta(days=91),
            source_priorities={"akshare": 1, "other": 2})
        assert out2["outcome"] == "NEW_VERSION"


def test_r11_fee_cross_source_conflict_quarantined(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        tier = svc.parse_fee_tier_text("SUBSCRIPTION", "小于100万元", "1.50%")
        svc.ingest_fee_tiers(db, "110011", [tier], source="akshare",
                             observed_at=T0)
        tier2 = svc.parse_fee_tier_text("SUBSCRIPTION", "小于100万元", "0.50%")
        out = svc.ingest_fee_tiers(db, "110011", [tier2], source="other",
                                   observed_at=T0 + timedelta(days=30))
        assert out["quarantined"] == 1 and out["inserted"] == 0
        pit = svc.fee_tiers_pit(db, "110011", T0 + timedelta(days=31))
        assert pit["cost_status"] == "COST_DATA_INCOMPLETE"
        assert [str(r.rate_pct) for r in pit["items"]] == ["1.5000"]


# --- task 4: 0017 non-empty downgrade boundary ---------------------------------
def _alembic(env, *args):
    return subprocess.run([sys.executable, "-m", "alembic", *args],
                          capture_output=True, text=True, env=env,
                          cwd=os.path.join(os.path.dirname(__file__), ".."))


def test_r11_0017_downgrade_blocked_nonempty_history(tmp_path):
    db_file = tmp_path / "r11.db"
    url = f"sqlite:///{db_file}"
    env = dict(os.environ, DATABASE_URL=url)
    r = _alembic(env, "upgrade", "0017_quant2_d02a_r1")
    assert r.returncode == 0, r.stderr[-2000:]
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO quant2_funds (code,name,source,fetched_at,status,"
            "quality_status) VALUES ('110011','x','t','2026-12-01',"
            "'unknown','PASS')"))
        # A->B->A dividend revisions: duplicate payload hash group
        for i, h in enumerate(("a" * 64, "b" * 64, "a" * 64)):
            conn.execute(text(
                "INSERT INTO quant2_fund_dividends (id,fund_code,ex_date,"
                "cash_per_share,raw_unit,source,source_record_id,version,"
                "raw_payload_hash,fetched_at,available_at_basis,basis_level,"
                "quality_status,created_at) VALUES (:id,'110011','2021-02-25',0.9,"
                "'PER_10_SHARES','akshare','rid',:v,:h,'2026-12-01',"
                "'FIRST_OBSERVED','A','PASS','2026-12-01')"),
                {"id": f"div-{i}", "v": f"v{i+1}", "h": h})
        # UNKNOWN quarantined fee row
        conn.execute(text(
            "INSERT INTO quant2_fund_fee_tiers (id,fund_code,fee_type,"
            "valid_from,valid_from_basis,source,source_record_id,version,"
            "raw_payload_hash,fetched_at,available_at_basis,basis_level,"
            "quality_status,detail,created_at) VALUES ('fee-1','110011','UNKNOWN',"
            "'2026-12-01','OBSERVED','akshare','rid','quarantine',:h,"
            "'2026-12-01','UNKNOWN','D','QUARANTINED','{}','2026-12-01')"),
            {"h": "c" * 64})
    r = _alembic(env, "downgrade", "0016_quant2_d02a_foundation")
    assert r.returncode != 0
    assert "downgrade blocked" in (r.stderr + r.stdout)
    assert "pre-migration backup" in (r.stderr + r.stdout)
    # transaction rolled back: history intact, still at 0017
    with engine.connect() as conn:
        assert conn.execute(text(
            "SELECT count(*) FROM quant2_fund_dividends")).scalar() == 3
        assert conn.execute(text(
            "SELECT count(*) FROM quant2_fund_fee_tiers")).scalar() == 1
        assert conn.execute(text(
            "SELECT version_num FROM alembic_version")).scalar() == \
            "0017_quant2_d02a_r1"
    engine.dispose()
