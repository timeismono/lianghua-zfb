"""D02-B04 corporate actions + factor verification foundation."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from app.quant2.services import corporate_action_service as ca
from app.quant2.services import stock_adjustment_service as st

UTC = timezone.utc
SID = "CN_SH:600519"
ANN, REG, EX = date(2026, 6, 22), date(2026, 6, 25), date(2026, 6, 26)
FETCH_TIMELY = datetime(2026, 6, 22, 10, tzinfo=UTC)   # ann day 18:00 SH
FETCH_LATE = datetime(2026, 12, 18, 9, tzinfo=UTC)
CUTOFF = datetime(2026, 12, 19, tzinfo=UTC)


def _event(cash="100", **kw):
    return {"announcement_date": ANN, "record_date": REG, "ex_date": EX,
            "implementation_date": EX, "payment_date": EX,
            "cash_amount": Decimal(cash), "bonus_ratio": Decimal(0),
            "capitalization_ratio": Decimal(0),
            "split_ratio": Decimal(0), "rights_ratio": Decimal(0),
            "cash_unit": "CNY_PER_10_SHARES",
            "ratio_unit": "PER_10_SHARES", "event_subtype": "年度分红|2025年报",
            "event_status": "IMPLEMENTED", **kw}


def _seed_factor(db, prev="1", cur="1.1111111111", fetched=FETCH_LATE):
    st.ingest_adjust_factors(
        db, SID,
        [{"effective_date": date(2026, 1, 1), "factor": Decimal(prev)},
         {"effective_date": EX, "factor": Decimal(cur)}],
        source="akshare_sina_factor", fetched_at=fetched,
        factor_convention="CUMULATIVE", verification_status="UNVERIFIED")


def test_b04_identity_normalization(db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(ValueError):
            ca.ingest_corporate_actions(
                db, "600519", [_event()], source="x",
                fetched_at=FETCH_LATE)
        with pytest.raises(ValueError):
            ca.ingest_corporate_actions(
                db, "UNKNOWN:600519", [_event()], source="x",
                fetched_at=FETCH_LATE)
        ca.ingest_corporate_actions(
            db, "CN_SZ:000001", [_event()], source="x",
            fetched_at=FETCH_LATE)
        assert ca.events_pit(db, "CN_SZ:000001", CUTOFF)["items"]
        assert not ca.events_pit(db, SID, CUTOFF)["items"]


def test_b04_announcement_implementation_available_isolated(
        db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID, [_event()], source="akshare_cninfo_dividend",
            fetched_at=FETCH_LATE)
        row = ca.event_versions(db, SID)[0]
        assert row.announcement_date == ANN and row.ex_date == EX
        # backfill availability is first-observed, never ann/ex date
        assert row.available_at.replace(tzinfo=UTC) == FETCH_LATE
        assert row.basis_level == "B"
        # cutoff after ex-date but before observation: not knowable
        pit = ca.events_pit(db, SID, datetime(2026, 7, 1, tzinfo=UTC))
        assert not pit["items"]


def test_b04_available_equal_cutoff_blocked(db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID, [_event()], source="x", fetched_at=FETCH_LATE)
        assert not ca.events_pit(db, SID, FETCH_LATE)["items"]
        assert ca.events_pit(
            db, SID, FETCH_LATE + timedelta(seconds=1))["items"]


def test_b04_unknown_available_blocked(db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID, [_event()], source="x", fetched_at=None)
        row = ca.event_versions(db, SID)[0]
        assert row.available_at is None and row.basis_level == "D"
        assert not ca.events_pit(db, SID, CUTOFF)["items"]


def test_b04_historical_revision_own_available(db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID, [_event("100")], source="x",
            fetched_at=FETCH_TIMELY)
        later = datetime(2026, 7, 1, tzinfo=UTC)
        ca.ingest_corporate_actions(
            db, SID, [_event("110")], source="x", fetched_at=later)
        rows = ca.event_versions(db, SID)
        assert len(rows) == 2 and rows[1].is_revision
        assert rows[1].available_at.replace(tzinfo=UTC) == later
        pit_old = ca.events_pit(db, SID, datetime(2026, 6, 24,
                                                  tzinfo=UTC))
        assert pit_old["items"][0]["row"].cash_amount == Decimal("100")


def test_b04_aba_revision_reproduced(db_session_factory):
    with db_session_factory() as db:
        for i, cash in enumerate(("100", "110", "100")):
            ca.ingest_corporate_actions(
                db, SID, [_event(cash)], source="x",
                fetched_at=FETCH_TIMELY + timedelta(days=i))
        assert len(ca.event_versions(db, SID)) == 3
        for days, expect in ((0, "100"), (1, "110"), (2, "100")):
            pit = ca.events_pit(
                db, SID, FETCH_TIMELY + timedelta(days=days, hours=1))
            assert pit["items"][0]["row"].cash_amount == Decimal(expect)


def test_b04_cash_numeric_verification(db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID, [_event("100")], source="akshare_cninfo_dividend",
            fetched_at=FETCH_LATE)
        _seed_factor(db)  # 100 -> 90 ex-div: ratio 10/9
        out = ca.verify_factor_step(db, SID, EX, CUTOFF,
                                    prev_close=Decimal("100"),
                                    prev_close_date=REG)
        assert out["dimensions"]["numeric"] == "PASS"
        assert out["theoretical_ref_price"] == Decimal("90")
        assert out["scope_current_semantics"] == "PASS"


def test_b04_bonus_capitalization_numeric(db_session_factory):
    with db_session_factory() as db:
        ev = _event("0", bonus_ratio=Decimal("2"),
                    capitalization_ratio=Decimal("3"),
                    event_type="COMBINED")
        ca.ingest_corporate_actions(db, SID, [ev], source="x",
                                    fetched_at=FETCH_LATE)
        _seed_factor(db, cur="1.5")  # 10送2转3: ratio 1.5
        out = ca.verify_factor_step(db, SID, EX, CUTOFF,
                                    prev_close=Decimal("15"))
        assert out["dimensions"]["numeric"] == "PASS"
        assert out["theoretical_ref_price"] == Decimal("10")


def test_b04_rights_issue_conditional_numeric(db_session_factory):
    # P_ref=(100-0+5*0.2)/(1+0+0.2)=84.166..; ratio=100/84.166..
    theo = ca.theoretical_ref_price(
        Decimal("100"), cash_per_share=Decimal(0),
        share_ratio=Decimal(0), rights_ratio=Decimal("0.2"),
        rights_price=Decimal("5"))
    assert theo["status"] == "OK"
    assert theo["ref_price"] == Decimal("101") / Decimal("1.2")
    # missing rights price: blocked, never assumed
    blocked = ca.theoretical_ref_price(
        Decimal("100"), cash_per_share=Decimal(0),
        share_ratio=Decimal(0), rights_ratio=Decimal("0.2"))
    assert blocked["status"] == "BLOCKED" and blocked["ref_price"] is None


def test_b04_combined_event_numeric(db_session_factory):
    with db_session_factory() as db:
        ev = _event("50", bonus_ratio=Decimal("5"),
                    event_type="COMBINED")  # 10派50送5
        ca.ingest_corporate_actions(db, SID, [ev], source="x",
                                    fetched_at=FETCH_LATE)
        # P_ref=(100-5)/1.5=63.333, ratio=1.578947..
        _seed_factor(db, cur="1.5789473684")
        out = ca.verify_factor_step(db, SID, EX, CUTOFF,
                                    prev_close=Decimal("100"))
        assert out["dimensions"]["numeric"] == "PASS"


def test_b04_future_event_cannot_change_old_cutoff(db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID, [_event("100")], source="x",
            fetched_at=FETCH_TIMELY)
        old = datetime(2026, 6, 24, tzinfo=UTC)
        before = ca.events_pit(db, SID, old)["items"][0]["row"] \
            .cash_amount
        ca.ingest_corporate_actions(
            db, SID, [_event("999")], source="x",
            fetched_at=datetime(2026, 8, 1, tzinfo=UTC))
        after = ca.events_pit(db, SID, old)["items"][0]["row"] \
            .cash_amount
        assert before == after == Decimal("100")


def test_b04_future_evidence_cannot_change_old_verification(
        db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID, [_event("100")], source="akshare_cninfo_dividend",
            fetched_at=FETCH_LATE)
        _seed_factor(db)
        out1 = ca.verify_factor_step(db, SID, EX, CUTOFF,
                                     prev_close=Decimal("100"))
        # future revision arrives after the verification cutoff
        ca.ingest_corporate_actions(
            db, SID, [_event("200")], source="akshare_cninfo_dividend",
            fetched_at=datetime(2027, 1, 5, tzinfo=UTC))
        out2 = ca.verify_factor_step(db, SID, EX, CUTOFF,
                                     prev_close=Decimal("100"))
        assert out1["dimensions"] == out2["dimensions"]
        assert out1["event_version_ids"] == out2["event_version_ids"]
        assert len(ca.verification_evidence(db, SID)) == 2


def test_b04_date_misalignment_fails_mapping(db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID, [_event("100")], source="x",
            fetched_at=FETCH_LATE)
        _seed_factor(db)
        out = ca.verify_factor_step(
            db, SID, EX + timedelta(days=3), CUTOFF,
            prev_close=Decimal("100"))
        assert out["dimensions"]["effective_date"] == "UNKNOWN"
        assert out["dimensions"]["event_mapping"] == "UNKNOWN"
        assert out["formal_research_eligible"] is False


def test_b04_direction_error_fails_numeric(db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID, [_event("100")], source="x",
            fetched_at=FETCH_LATE)
        _seed_factor(db, cur="0.9")  # cash div must raise factor
        out = ca.verify_factor_step(db, SID, EX, CUTOFF,
                                    prev_close=Decimal("100"))
        assert out["dimensions"]["numeric"] == "FAIL"
        assert out["scope_current_semantics"] == "FAIL"


def test_b04_unit_error_fails_numeric(db_session_factory):
    with db_session_factory() as db:
        # cash labelled per-share but value is per-10: 10x error
        ev = _event("100", cash_unit="CNY_PER_SHARE")
        ca.ingest_corporate_actions(db, SID, [ev], source="x",
                                    fetched_at=FETCH_LATE)
        _seed_factor(db)
        out = ca.verify_factor_step(db, SID, EX, CUTOFF,
                                    prev_close=Decimal("200"))
        assert out["dimensions"]["numeric"] == "FAIL"


def test_b04_missing_component_not_zero_filled(db_session_factory):
    with db_session_factory() as db:
        ev = _event("100", bonus_ratio=None, capitalization_ratio=None)
        ca.ingest_corporate_actions(db, SID, [ev], source="x",
                                    fetched_at=FETCH_LATE)
        row = ca.event_versions(db, SID)[0]
        assert row.bonus_ratio is None  # unknown stays NULL
        _seed_factor(db)
        out = ca.verify_factor_step(db, SID, EX, CUTOFF,
                                    prev_close=Decimal("100"))
        assert out["dimensions"]["numeric"] == "UNKNOWN"
        assert out["formal_research_eligible"] is False


def test_b04_cross_source_conflict_isolated(db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID, [_event("100")], source="akshare_cninfo_dividend",
            fetched_at=FETCH_LATE)
        ca.ingest_corporate_actions(
            db, SID, [_event("101")], source="akshare_sina_dividend",
            fetched_at=FETCH_LATE)
        pit = ca.events_pit(db, SID, CUTOFF)
        assert not pit["items"] and pit["conflicts"]
        assert pit["conflicts"][0]["reason"] == "DATA_SOURCE_CONFLICT"


def test_b04_unverified_never_formal(db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID, [_event("100")], source="akshare_cninfo_dividend",
            fetched_at=FETCH_LATE)
        _seed_factor(db)
        out = ca.verify_factor_step(db, SID, EX, CUTOFF,
                                    prev_close=Decimal("100"))
        assert out["formal_research_eligible"] is False
        assert out["formal_blocker"] == "FACTOR_VERIFICATION_INCOMPLETE"
        cov = ca.coverage_report(db, cutoff=CUTOFF)
        assert cov["formal_research_gate"] == "BLOCKED"
        assert cov["formal_eligible_evidence"] == 0


def test_b04_current_semantics_vs_historical_pit_isolated(
        db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID, [_event("100")], source="akshare_cninfo_dividend",
            fetched_at=FETCH_LATE)
        _seed_factor(db)
        out = ca.verify_factor_step(db, SID, EX, CUTOFF,
                                    prev_close=Decimal("100"))
        assert out["scope_current_semantics"] == "PASS"
        assert out["scope_current_visible"] == "BLOCKED"
        assert out["scope_historical_pit"] == "BLOCKED"
        assert out["dimensions"]["historical_availability"] == "UNKNOWN"
        assert out["dimensions"]["revision_completeness"] == "UNKNOWN"
        assert out["dimensions"]["source_authenticity"] == "UNKNOWN"


def test_b04_eight_event_types_classified(db_session_factory):
    cases = [
        ({"cash_amount": Decimal(1)}, "CASH_DIVIDEND"),
        ({"bonus_ratio": Decimal(1)}, "STOCK_DIVIDEND"),
        ({"capitalization_ratio": Decimal(1)}, "CAPITALIZATION"),
        ({"split_ratio": Decimal(1)}, "STOCK_SPLIT"),
        ({"split_ratio": Decimal("-0.5")}, "REVERSE_SPLIT"),
        ({"rights_ratio": Decimal(1)}, "RIGHTS_ISSUE"),
        ({"cash_amount": Decimal(1), "bonus_ratio": Decimal(1)},
         "COMBINED"),
        ({}, "UNKNOWN"),
    ]
    for row, expect in cases:
        assert ca.classify_event(row) == expect


def test_b04_same_ex_date_distinct_subtypes(db_session_factory):
    with db_session_factory() as db:
        ca.ingest_corporate_actions(
            db, SID,
            [_event("217.8", event_subtype="年度分红|2025年报"),
             _event("477.9", event_subtype="特别分红|2025年报")],
            source="akshare_cninfo_dividend", fetched_at=FETCH_LATE)
        pit = ca.events_pit(db, SID, CUTOFF)
        assert len(pit["items"]) == 2 and not pit["conflicts"]


def test_b04_collect_allowlist_and_failure_recorded(db_session_factory):
    class FakeProvider:
        def get_stock_dividend_cninfo(self, code):
            raise RuntimeError("upstream down")
    with db_session_factory() as db:
        with pytest.raises(ValueError):
            ca.collect_corporate_actions(
                db, FakeProvider(), "CN_SH:601318")
        out = ca.collect_corporate_actions(db, FakeProvider(), SID)
        assert out["status"] == "FETCH_FAILED"
        assert "upstream down" in out["error"]


def test_b04_api_default_off_login_csrf(client):
    r = client.get(f"/api/v1/quant2/corporate-action/{SID}/pit",
                   params={"cutoff": "2026-12-19T00:00:00Z"})
    assert r.status_code == 404  # QUANT2_ENABLED default off
    r = client.post("/api/v1/quant2/corporate-action/collect",
                    json={"security_id": SID})
    assert r.status_code in (401, 403, 404)


def test_b04_switches_default_off():
    from app.config import settings
    assert settings.quant2_enabled is False
    assert settings.akshare_enabled is False


def test_b04_migration_head_roundtrip_nonempty_blocked():
    backend = Path(__file__).resolve().parent.parent
    db_path = Path("/tmp/b04_mig_test.db")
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
    assert run("downgrade", "0022_quant2_d02b03_stock").returncode == 0
    assert run("upgrade", "head").returncode == 0
    from sqlalchemy import create_engine, text
    eng = create_engine(f"sqlite:///{db_path}")
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO quant2_corporate_action_versions (id,"
            "security_id,market,code,event_type,event_status,cash_unit,"
            "cash_currency,ratio_unit,source,source_record_id,"
            "evidence_grade,available_at_basis,basis_level,"
            "time_precision,evidence_class,is_revision,"
            "verification_status,quality_status,version,"
            "raw_payload_hash,detail,created_at) VALUES ('x1',"
            "'CN_SH:600519','CN_SH','600519','CASH_DIVIDEND',"
            "'IMPLEMENTED','CNY_PER_10_SHARES','CNY','PER_10_SHARES',"
            "'s','r','UNKNOWN','UNKNOWN','D','DATE','D_UNKNOWN',0,"
            "'UNVERIFIED','QUARANTINED','v1','h','{}',"
            "'2026-06-26 00:00:00')"))
    down = run("downgrade", "0022_quant2_d02b03_stock")
    assert down.returncode != 0
    with eng.connect() as conn:
        n = conn.execute(text(
            "SELECT count(*) FROM quant2_corporate_action_versions")
        ).scalar()
    assert n == 1
    db_path.unlink(missing_ok=True)


def test_b04_pg_constraints_real():
    """Real PostgreSQL (embedded pgserver locally, NOT Docker; isolated
    Docker PG in owner acceptance via D02B04_PG_TEST_URL)."""
    url = os.environ.get("D02B04_PG_TEST_URL")
    server = None
    if url:
        from sqlalchemy import create_engine
        eng = create_engine(url)
    else:
        if os.environ.get("D02B04_DOCKER_ACCEPTANCE") == "1":
            raise RuntimeError(
                "D02B04_PG_TEST_URL required in Docker acceptance")
        pgserver = pytest.importorskip(
            "pgserver", reason="BLOCKED: embedded PostgreSQL unavailable")
        import tempfile
        server = pgserver.get_server(tempfile.mkdtemp(prefix="b04-pg-"))
        from sqlalchemy import create_engine
        eng = create_engine(server.get_uri().replace(
            "postgresql://", "postgresql+psycopg://", 1))
    try:
        from app.database import Base
        from app.models import (Quant2CorporateActionVersion,
                                Quant2FactorVerificationEvidence)
        from sqlalchemy.exc import IntegrityError
        from sqlalchemy.orm import sessionmaker
        Base.metadata.create_all(eng)
        Session = sessionmaker(bind=eng, expire_on_commit=False)
        with Session() as db:
            base = dict(security_id=SID, market="CN_SH", code="600519",
                        event_type="CASH_DIVIDEND",
                        event_status="IMPLEMENTED", ex_date=EX,
                        cash_amount=Decimal("100"),
                        cash_unit="CNY_PER_10_SHARES",
                        cash_currency="CNY", ratio_unit="PER_10_SHARES",
                        source="t", source_record_id="y",
                        evidence_grade="SECONDARY_AGGREGATOR",
                        observed_at=FETCH_LATE, available_at=FETCH_LATE,
                        available_at_basis="BACKFILL_FIRST_OBSERVED",
                        basis_level="B", time_precision="DATE",
                        evidence_class="BACKFILL_UNVERIFIED",
                        verification_status="UNVERIFIED",
                        quality_status="WARNING", version="v1",
                        raw_payload_hash="h")
            db.add(Quant2CorporateActionVersion(
                **{**base, "event_type": "BOGUS"}))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            db.add(Quant2CorporateActionVersion(
                **{**base, "basis_level": "D"}))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            db.add(Quant2CorporateActionVersion(
                **{**base, "code": "000001"}))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            # formal-eligible without all-PASS dims: DB gate blocks
            db.add(Quant2FactorVerificationEvidence(
                security_id=SID, market="CN_SH", code="600519",
                factor_effective_date=EX,
                verification_cutoff=CUTOFF, verified_at=CUTOFF,
                formal_research_eligible=True,
                tolerance=Decimal("0.000001"), evidence_hash="h"))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
    finally:
        if server is not None:
            server.cleanup()


def test_b04_frozen_spec_unchanged():
    import hashlib
    env_dir = os.environ.get("D02B04_FROZEN_DIR")
    root = Path(env_dir) if env_dir else \
        Path(__file__).resolve().parents[2] / "docs" / "quant" / "s02-4"
    expected = {
        "A02-PIT-DATA-SPEC.md":
        "79a76a1cda571c252e7f7e4772f7d214c7b3469b150c88f0cf473a732f97a671",
        "A02-DATA-DICTIONARY.md":
        "a8de94a41814b451e92a7cfa32cf5f5bdd3975b3879a95c68b54aae88f4268b9",
        "A02-DATA-FOUNDATION-DESIGN.md":
        "8e6ffd7434692b734c594ff2d5ea5e46f05e7756f3c9e1dd7baa23c74f3e4edd",
        "A02-ACCEPTANCE-CRITERIA.md":
        "39004e4f3361cfcd5fdae789d129968451cf4652b3196e2247cca9d0377ae80c",
        "A02-DATA-SOURCE-MATRIX.md":
        "f02f5213d801e6cbfa36e9634679e3273d1a12ae0fc31bd0064153a2b5be3627",
        "A02-FINAL-REVIEW-R1.2.md":
        "18fc1ee81c89cb24c123977aa9ed4ce29d2616042c54ed72474364d1b43cd6a3",
    }
    for name, sha in expected.items():
        got = hashlib.sha256((root / name).read_bytes()).hexdigest()
        assert got == sha, name


def test_b04_script_nodes_and_head():
    script = Path(__file__).resolve().parents[2] / "docs" / "quant" / \
        "d02" / "D02-B04-Docker-PG-Acceptance.ps1"
    env_path = os.environ.get("D02B04_ACCEPTANCE_SCRIPT")
    if env_path:
        script = Path(env_path)
    s = script.read_text(encoding="ascii")
    assert '[string]$ExpectedHead = "0023_quant2_d02b04_corp_action"' in s
    assert "D02B04_DOCKER_POSTGRESQL_ACCEPTANCE_PASS" in s
    assert "D02B04_PG_TEST_URL" in s
    assert "docker compose up" not in s
    assert s.count("tests/test_quant2_d02b04_corp_action.py::") == 28
