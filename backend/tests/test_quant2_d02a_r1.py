"""D02-A-R1 targeted regression tests (P0-01..P0-06, P1-01).

SQLite service tests + real PostgreSQL constraint tests. PG tests use
D02A_PG_TEST_URL when set (Docker acceptance isolated instance; failure
there is FAIL, never skip) and embedded pgserver otherwise (labelled
NOT Docker; trigger fallback there does not equal exclusion PASS).
"""
from __future__ import annotations

import os
import threading
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import (Quant2Fund, Quant2FundDividend, Quant2FundFeeTier,
                        Quant2FundNavVersion, Quant2FundProfileVersion)
from app.quant2.providers.base import NavRecord
from app.quant2.services import fund_foundation_service as svc

UTC = timezone.utc
T0 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


def _fund(db, code="110011", name="测试基金A", ftype="混合型-偏股"):
    db.add(Quant2Fund(code=code, name=name, fund_type=ftype, company="测试基金公司",
                      source="test", fetched_at=T0, quality_status="PASS"))
    db.commit()


def _rec(**kw):
    base = {"name": "测试基金A", "fund_type_raw": "混合型-偏股",
            "company": "测试基金公司", "manager": "甲", "status": "ACTIVE"}
    base.update(kw)
    return base


def _nav(code, d, unit):
    return NavRecord(fund_code=code, nav_date=d, unit_nav=Decimal(unit),
                     accumulated_nav=Decimal(unit))


# --- P0-01 identity ------------------------------------------------------------
def test_r1_identity_length_prefix_roundtrip_and_collision_pairs():
    enc = svc.encode_source_record_id
    dec = svc.decode_source_record_id
    # collision pairs that colon-joining would merge
    assert enc(["a:b", "c"]) != enc(["a", "b:c"])
    assert enc(["ab", "c"]) != enc(["a", "bc"])
    assert dec(enc(["fund_nav", "110011", "2026-12-01"])) == [
        "fund_nav", "110011", "2026-12-01"]
    assert dec(svc.nav_record_id("110011", date(2026, 12, 1))) == [
        "fund_nav", "110011", "2026-12-01"]
    # identity contains no payload hash material
    assert ":" in svc.profile_record_id("110011")
    assert dec(svc.dividend_record_id("110011", date(2021, 2, 25)))[0] == "fund_dividend"
    assert dec(svc.fee_tier_record_id("110011", "SUBSCRIPTION"))[2] == "SUBSCRIPTION"


def test_r1_same_logical_record_multi_version_all_domains(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        svc.observe_profile(db, "110011", _rec(), source="akshare", observed_at=T0)
        svc.observe_profile(db, "110011", _rec(manager="乙"), source="akshare",
                            observed_at=T0 + timedelta(days=10))
        profs = db.scalars(select(Quant2FundProfileVersion)).all()
        assert len({p.source_record_id for p in profs}) == 1
        assert [p.version for p in profs] == ["v1", "v2"]
        assert all(len(p.raw_payload_hash) == 64 for p in profs)
        # nav / dividend / fee identities stable across revisions
        svc.ingest_nav_versions(db, "110011", [_nav("110011", date(2026, 12, 1), "1.0")],
                                source="akshare", observed_at=T0)
        svc.ingest_nav_versions(db, "110011", [_nav("110011", date(2026, 12, 1), "1.1")],
                                source="akshare", observed_at=T0 + timedelta(days=3))
        navs = db.scalars(select(Quant2FundNavVersion)).all()
        assert len({n.source_record_id for n in navs}) == 1
        assert [n.version for n in navs] == ["v1", "v2"]
        tier = svc.parse_fee_tier_text("SUBSCRIPTION", "小于100万元", "1.50%")
        svc.ingest_fee_tiers(db, "110011", [tier], source="akshare", observed_at=T0)
        fees = db.scalars(select(Quant2FundFeeTier)).all()
        assert fees[0].source_record_id == svc.fee_tier_record_id("110011", "SUBSCRIPTION")
        assert fees[0].version == "v1"


# --- P0-02 A->B->A ---------------------------------------------------------------
def test_r1_nav_a_b_a_revision_chain_and_pit_selection(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        d = date(2026, 12, 1)
        svc.ingest_nav_versions(db, "110011", [_nav("110011", d, "1.000")],
                                source="akshare", observed_at=T0 + timedelta(days=1))
        svc.ingest_nav_versions(db, "110011", [_nav("110011", d, "1.010")],
                                source="akshare", observed_at=T0 + timedelta(days=5))
        out = svc.ingest_nav_versions(db, "110011", [_nav("110011", d, "1.000")],
                                      source="akshare", observed_at=T0 + timedelta(days=9))
        assert out["inserted"] == 1 and out["revisions"] == 1  # third A retained
        rows = db.scalars(select(Quant2FundNavVersion)
                          .order_by(Quant2FundNavVersion.version)).all()
        assert [r.version for r in rows] == ["v1", "v2", "v3"]
        assert rows[0].raw_payload_hash == rows[2].raw_payload_hash
        assert svc._aware(rows[2].available_at) == T0 + timedelta(days=9)
        # same-payload re-collection after v3 dedupes (not a 4th version)
        out2 = svc.ingest_nav_versions(db, "110011", [_nav("110011", d, "1.000")],
                                       source="akshare", observed_at=T0 + timedelta(days=10))
        assert out2["deduped"] == 1
        # historical cutoffs select the version known then; no double count
        for days, expect in ((3, "1.000000"), (7, "1.010000"), (11, "1.000000")):
            pit = svc.nav_pit(db, "110011", T0 + timedelta(days=days))
            assert len(pit) == 1 and str(pit[0].unit_nav) == expect


def test_r1_dividend_a_b_a_and_full_field_hash(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        base = {"record_date": date(2021, 2, 25), "ex_date": date(2021, 2, 25),
                "pay_date": date(2021, 2, 26), "raw_amount": Decimal("9.0"),
                "raw_unit": "PER_10_SHARES", "raw_text": "每10份派9元"}
        svc.ingest_dividends(db, "110011", [base], source="akshare", observed_at=T0)
        svc.ingest_dividends(db, "110011", [dict(base, pay_date=date(2021, 3, 1))],
                             source="akshare", observed_at=T0 + timedelta(days=2))
        out = svc.ingest_dividends(db, "110011", [base], source="akshare",
                                   observed_at=T0 + timedelta(days=4))
        assert out["inserted"] == 1  # pay_date-only revision + A->B->A retained
        rows = db.scalars(select(Quant2FundDividend)
                          .order_by(Quant2FundDividend.version)).all()
        assert [r.version for r in rows] == ["v1", "v2", "v3"]
        assert len({r.source_record_id for r in rows}) == 1


def test_r1_profile_later_disclosed_valid_from_does_not_rewrite_knowledge(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        svc.observe_profile(db, "110011", _rec(), source="akshare", observed_at=T0)
        # later observation discloses change effective 2026-12-05
        svc.observe_profile(db, "110011", _rec(manager="乙"), source="akshare",
                            observed_at=T0 + timedelta(days=20),
                            valid_from=date(2026, 12, 5), valid_from_basis="DISCLOSED")
        # cutoff before disclosure: knowledge state still shows 甲 for 12-10
        known = svc.profile_as_of(db, "110011", date(2026, 12, 10),
                                  T0 + timedelta(days=10))
        assert known is not None and known.manager_names == ["甲"]
        # cutoff after disclosure: 乙 effective 12-05
        later = svc.profile_as_of(db, "110011", date(2026, 12, 10),
                                  T0 + timedelta(days=21))
        assert later.manager_names == ["乙"]


# --- P0-03 PIT / conflict ---------------------------------------------------------
def test_r1_pit_excludes_invalid_quarantined_d_and_strict_cutoff(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        svc.ingest_nav_versions(db, "110011", [_nav("110011", date(2026, 12, 1), "1.0")],
                                source="akshare", observed_at=T0)
        for i, (quality, basis, avail) in enumerate([
                ("INVALID", "A", T0), ("QUARANTINED", "A", T0),
                ("PASS", "D", None), ("PASS", "C", T0)]):
            db.add(Quant2FundNavVersion(
                fund_code="110011", nav_date=date(2026, 11, 20 + i),
                unit_nav=Decimal("9.9"), source="bad",
                source_record_id=svc.nav_record_id("110011", date(2026, 11, 20 + i)),
                version="v1", raw_payload_hash=str(i) * 64, fetched_at=T0,
                available_at=avail, available_at_basis="UNKNOWN",
                basis_level=basis, assumed_available_at=T0, assumed_n=2,
                assumed_calendar_basis="weekday_only", quality_status=quality))
        db.commit()
        prod = svc.nav_pit(db, "110011", T0 + timedelta(days=365))
        assert [r.nav_date for r in prod] == [date(2026, 12, 1)]
        assumed = svc.nav_pit_detailed(db, "110011", T0 + timedelta(days=365),
                                       mode="assumed_research", assumed_n=2)
        # C-basis row is a legitimate assumed candidate; INVALID/QUARANTINED/D out
        assert [i["row"].nav_date for i in assumed["items"]] == [
            date(2026, 11, 23), date(2026, 12, 1)]
        item = assumed["items"][1]
        assert item["effective_basis_level"] == "C"  # never mislabelled A/B
        assert item["effective_basis"] == "ASSUMED_T_PLUS_N"
        assert item["assumed_n"] == 2 and item["assumed_calendar_basis"]
        # strict cutoff: available == cutoff excluded in both modes
        assert svc.nav_pit(db, "110011", T0) == []


def test_r1_cross_source_conflict_isolates_no_fetched_winner(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        d = date(2026, 12, 1)
        svc.ingest_nav_versions(db, "110011", [_nav("110011", d, "1.000")],
                                source="akshare", observed_at=T0)
        svc.ingest_nav_versions(db, "110011", [_nav("110011", d, "1.500")],
                                source="other", observed_at=T0 + timedelta(days=30))
        out = svc.nav_pit_detailed(db, "110011", T0 + timedelta(days=60))
        assert out["items"] == [] and len(out["conflicts"]) == 1
        # agreeing cross-source dedupes deterministically, counted once
        svc.ingest_nav_versions(db, "110011", [_nav("110011", date(2026, 12, 2), "2.0")],
                                source="akshare", observed_at=T0)
        svc.ingest_nav_versions(db, "110011", [_nav("110011", date(2026, 12, 2), "2.0")],
                                source="other", observed_at=T0 + timedelta(days=1))
        out2 = svc.nav_pit_detailed(db, "110011", T0 + timedelta(days=60))
        assert [i["row"].nav_date for i in out2["items"]] == [date(2026, 12, 2)]


def test_r1_legacy_nav_formal_guard():
    with pytest.raises(ValueError):
        svc.assert_not_legacy_nav_for_formal("quant2_fund_nav")
    svc.assert_not_legacy_nav_for_formal("quant2_fund_nav_versions")


# --- P0-04 coverage -----------------------------------------------------------------
def test_r1_coverage_empty_unknown_stale_never_pass(db_session_factory):
    with db_session_factory() as db:
        rep = svc.coverage_report(db, as_of=date(2026, 12, 18))
        assert rep["DATA_COVERAGE_GATE"] == "BLOCKED"
        assert rep["targets"]["ETF"] == 20 and rep["targets"]["EQUITY"] == 50
        assert rep["categories"]["EQUITY"]["qualified_subjects"] == 0
        _fund(db, code="999999", name="未知基金", ftype="")
        rep2 = svc.coverage_report(db, as_of=date(2026, 12, 18))
        assert rep2["DATA_COVERAGE_GATE"] == "BLOCKED"  # UNKNOWN-only
        # stale-only qualified-length series: as_of far after latest NAV
        _fund(db)
        rows = [_nav("110011", date(2020, 1, 1) + timedelta(days=i), "1.0")
                for i in range(300)]
        svc.ingest_nav_versions(db, "110011", rows, source="akshare",
                                observed_at=datetime(2020, 11, 1, tzinfo=UTC))
        rep3 = svc.coverage_report(db, as_of=date(2026, 12, 18))
        assert rep3["categories"]["MIXED"]["qualified_subjects"] == 0
        assert rep3["DATA_COVERAGE_GATE"] == "BLOCKED"
        # one A/B row is collected evidence, not a real-PIT subject
        svc.ingest_nav_versions(db, "110011", [_nav("110011", date(2026, 12, 17), "1.0")],
                                source="akshare", observed_at=T0)
        rep4 = svc.coverage_report(db, as_of=date(2026, 12, 18))
        assert rep4["categories"]["MIXED"]["collected_subjects"] == 1
        assert rep4["categories"]["MIXED"]["real_pit_subjects"] == 0


def test_r1_coverage_no_name_inference_dedup(db_session_factory):
    with db_session_factory() as db:
        _fund(db, name="同名基金A")
        _fund(db, code="110012", name="同名基金C")
        rows = [_nav("110011", date(2026, 3, 1) + timedelta(days=i), "1.0")
                for i in range(300)]
        for code in ("110011", "110012"):
            svc.ingest_nav_versions(db, code, rows, source="akshare", observed_at=T0)
        rep = svc.coverage_report(db, as_of=date(2026, 12, 26))
        # R1.1: no share-class evidence -> two CANDIDATE subjects, never
        # name-merged and never counted as verified independent subjects
        assert rep["categories"]["MIXED"]["candidate_subjects"] == 2
        assert rep["categories"]["MIXED"]["candidate_qualified_subjects"] == 2
        assert rep["categories"]["MIXED"]["verified_independent_subjects"] == 0
        assert rep["categories"]["MIXED"]["qualified_subjects"] == 0
        assert rep["DATA_COVERAGE_GATE"] == "PARTIAL"


# --- P1-01 fee evidence ---------------------------------------------------------------
def test_r1_fee_partial_failure_quarantine_retained_and_requery_incomplete(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        tier = svc.parse_fee_tier_text("SUBSCRIPTION", "小于100万元", "1.50%")
        out = svc.ingest_fee_tiers(
            db, "110011", [tier, None], source="akshare", observed_at=T0,
            raw_rows=[("SUBSCRIPTION", "小于100万元", "1.50%"),
                      ("REDEMPTION", "面议", "面议")])
        assert out["inserted"] == 1 and out["quarantined"] == 1
        assert out["cost_status"] == "COST_DATA_INCOMPLETE"
        quar = db.scalars(select(Quant2FundFeeTier).where(
            Quant2FundFeeTier.quality_status == "QUARANTINED")).all()
        assert len(quar) == 1 and "面议" in quar[0].raw_text
        assert quar[0].detail["parse_failure_reason"]
        # re-query still incomplete despite one parsed tier
        pit = svc.fee_tiers_pit(db, "110011", T0 + timedelta(days=1))
        assert pit["cost_status"] == "COST_DATA_INCOMPLETE"
        assert pit["quarantined_count"] == 1 and len(pit["items"]) == 1


def test_r1_total_return_evidence_from_stored_events(db_session_factory):
    with db_session_factory() as db:
        _fund(db)
        svc.ingest_dividends(db, "110011", [
            {"record_date": date(2021, 2, 25), "ex_date": date(2021, 2, 25),
             "pay_date": date(2021, 2, 26), "raw_amount": Decimal("9.0"),
             "raw_unit": "PER_10_SHARES", "raw_text": "每10份派9元"}],
            source="akshare", observed_at=T0,
            coverage_from=date(2021, 2, 24), coverage_to=date(2021, 2, 25))
        ev = svc.dividend_completeness_evidence(
            db, "110011", coverage_from=date(2021, 2, 24),
            coverage_to=date(2021, 2, 25), cutoff=T0 + timedelta(days=1),
            source="akshare")
        events = svc.dividends_pit(db, "110011", T0 + timedelta(days=1))["items"]
        navs = [(date(2021, 2, 24), Decimal("2.0")), (date(2021, 2, 25), Decimal("1.1"))]
        tr = svc.total_return_series(navs, events, completeness_evidence=ev)
        assert tr["return_basis"] == "TOTAL_RETURN_REINVESTED"
        # tampered count/hash evidence rejected
        bad = dict(ev, event_count=99)
        assert svc.total_return_series(
            navs, events, completeness_evidence=bad)["return_basis"] == "UNIT_NAV"


# --- P0-05 real PostgreSQL SCD constraints -------------------------------------------
@pytest.fixture(scope="module")
def pg_factory():
    import subprocess
    import sys
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    url = os.environ.get("D02A_PG_TEST_URL")
    srv = None
    if url:  # Docker isolated PG: failure is FAIL, never skip/fallback
        engine = create_engine(url)
    else:
        pgserver = pytest.importorskip(
            "pgserver", reason="BLOCKED: embedded PostgreSQL unavailable")
        import tempfile
        srv = pgserver.get_server(tempfile.mkdtemp(prefix="d02a-r1-pg-"))
        engine = create_engine(srv.get_uri().replace(
            "postgresql://", "postgresql+psycopg://", 1))
    env = dict(os.environ,
               DATABASE_URL=engine.url.render_as_string(hide_password=False))
    r = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                       capture_output=True, text=True, env=env,
                       cwd=os.path.join(os.path.dirname(__file__), ".."))
    assert r.returncode == 0, r.stderr[-2000:]
    yield sessionmaker(bind=engine, expire_on_commit=False), engine
    engine.dispose()
    if srv is not None:
        srv.cleanup()


def _profile_row(code, vf, vt, name="x"):
    return Quant2FundProfileVersion(
        fund_code=code, valid_from=vf, valid_to=vt, name=name, source="t",
        source_record_id=svc.profile_record_id(code), version="v1",
        raw_payload_hash="b" * 64, fetched_at=T0, available_at=T0,
        available_at_basis="FIRST_OBSERVED", basis_level="A",
        quality_status="PASS")


def test_pg_r1_exclusion_constraint_real_type(pg_factory):
    _, engine = pg_factory
    with engine.connect() as conn:
        row = conn.execute(text(
            "SELECT contype::text, pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname='ex_q2_profile_no_overlap'")).first()
        trigger = conn.execute(text(
            "SELECT count(*) FROM pg_trigger WHERE tgname='trg_q2_profile_no_overlap'"
        )).scalar()
    if os.environ.get("D02A_DOCKER_ACCEPTANCE") == "1":
        # Formal Docker path: real btree_gist exclusion, trigger not accepted.
        assert row is not None and row[0] == "x", row
        assert "EXCLUDE USING gist" in row[1]
        assert trigger == 0
    else:
        # Embedded PG may lack btree_gist: trigger fallback is recorded as
        # NOT the formal exclusion path (does not cancel Docker requirement).
        assert (row is not None and row[0] == "x") or trigger == 1


def test_pg_r1_profile_overlap_rejected_by_database(pg_factory):
    Factory, _ = pg_factory
    with Factory() as db:
        _fund(db, code="220001")
        # two CLOSED overlapping intervals: partial-unique cannot interfere
        db.add(_profile_row("220001", date(2026, 1, 1), date(2026, 6, 1)))
        db.commit()
        db.add(_profile_row("220001", date(2026, 3, 1), date(2026, 9, 1)))
        with pytest.raises(IntegrityError) as exc:
            db.commit()
        assert "ex_q2_profile_no_overlap" in str(exc.value)
        db.rollback()
        # adjacent legal interval accepted; failed txn left no residue
        db.add(_profile_row("220001", date(2026, 6, 1), date(2026, 12, 1)))
        db.commit()
        rows = db.scalars(select(Quant2FundProfileVersion).where(
            Quant2FundProfileVersion.fund_code == "220001")).all()
        assert len(rows) == 2


def test_pg_r1_partial_unique_current_enforced(pg_factory):
    Factory, _ = pg_factory
    with Factory() as db:
        _fund(db, code="220002")
        db.add(_profile_row("220002", date(2026, 1, 1), None))
        db.commit()
        db.add(_profile_row("220002", date(2027, 1, 1), None))
        with pytest.raises(IntegrityError) as exc:
            db.commit()
        assert "uq_q2_profile_current" in str(exc.value) or \
            "ex_q2_profile_no_overlap" in str(exc.value)
        db.rollback()


def test_pg_r1_concurrent_change_single_current(pg_factory):
    Factory, _ = pg_factory
    with Factory() as db:
        _fund(db, code="220003")
        svc.observe_profile(db, "220003", _rec(), source="akshare", observed_at=T0)
    results = []

    def worker(mgr):
        with Factory() as db:
            try:
                results.append(svc.observe_profile(
                    db, "220003", _rec(manager=mgr), source="akshare",
                    observed_at=T0 + timedelta(days=10))["outcome"])
            except Exception as e:
                results.append(type(e).__name__)

    threads = [threading.Thread(target=worker, args=(m,)) for m in ("甲", "乙")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    with Factory() as db:
        currents = db.scalars(select(Quant2FundProfileVersion).where(
            Quant2FundProfileVersion.fund_code == "220003",
            Quant2FundProfileVersion.valid_to.is_(None))).all()
        assert len(currents) == 1
        assert results.count("NEW_VERSION") >= 1
