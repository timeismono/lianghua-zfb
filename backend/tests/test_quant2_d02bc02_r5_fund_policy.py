"""R5 per-fund calendar policy persistence counterexamples."""
import hashlib
from datetime import date, datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Quant2CalendarAnnouncement, Quant2FundCalendarPolicy
from app.quant2.services import calendar_governance_service as gov

UTC = timezone.utc
CUT = datetime(2026, 6, 1, tzinfo=UTC)
DAY = date(2026, 1, 5)
HASH = hashlib.sha256(b"policy").hexdigest()


def policy(**kw):
    base = dict(fund_code="110011", version=1, category="OTC",
                exchanges_required=("SSE", "SZSE"),
                effective_from=date(2026, 1, 1), effective_to=None,
                published_at=datetime(2025, 12, 20, tzinfo=UTC),
                available_at=datetime(2025, 12, 21, tzinfo=UTC),
                contract_clause_ref="contract ch.5",
                disclosure_cycle="T+1", source="fund_contract")
    base.update(kw)
    return gov.FundCalendarPolicy(**base)


def test_r5_append_and_pit_select(db_session_factory):
    with db_session_factory() as db:
        gov.append_fund_policy(db, policy(), raw_payload_hash=HASH)
        gov.append_fund_policy(
            db, policy(version=2,
                       available_at=datetime(2026, 2, 1, tzinfo=UTC)),
            raw_payload_hash=HASH)
        db.commit()
        sel = gov.select_fund_policy_from_db(
            db, fund_code="110011", on=DAY, as_of_cutoff=CUT)
        assert sel is not None and sel.version == 2
        # Before v2 was knowable, v1 is selected.
        sel = gov.select_fund_policy_from_db(
            db, fund_code="110011", on=DAY,
            as_of_cutoff=datetime(2026, 1, 15, tzinfo=UTC))
        assert sel is not None and sel.version == 1


def test_r5_future_and_null_available_never_visible(db_session_factory):
    with db_session_factory() as db:
        gov.append_fund_policy(
            db, policy(available_at=datetime(2026, 6, 1, tzinfo=UTC)),
            raw_payload_hash=HASH)
        gov.append_fund_policy(
            db, policy(version=2, available_at=None),
            raw_payload_hash=HASH)
        db.commit()
        # available_at == cutoff is not < cutoff; NULL is D-level.
        assert gov.select_fund_policy_from_db(
            db, fund_code="110011", on=DAY, as_of_cutoff=CUT) is None


def test_r5_expired_and_not_yet_effective(db_session_factory):
    with db_session_factory() as db:
        gov.append_fund_policy(
            db, policy(effective_to=date(2026, 1, 4)),
            raw_payload_hash=HASH)
        gov.append_fund_policy(
            db, policy(version=2, effective_from=date(2026, 2, 1)),
            raw_payload_hash=HASH)
        db.commit()
        assert gov.select_fund_policy_from_db(
            db, fund_code="110011", on=DAY, as_of_cutoff=CUT) is None


def test_r5_append_structural_rejections(db_session_factory):
    with db_session_factory() as db:
        for bad in (policy(exchanges_required=()),
                    policy(exchanges_required=("MOON",)),
                    policy(contract_clause_ref=""),
                    policy(contract_clause_ref="   "),
                    policy(source="blog"),
                    policy(category="CRYPTO"),
                    policy(fund_code="11001"),
                    policy(version=0)):
            with pytest.raises(ValueError):
                gov.append_fund_policy(db, bad, raw_payload_hash=HASH)
            db.rollback()
        with pytest.raises(ValueError):
            gov.append_fund_policy(db, policy(), raw_payload_hash="x")
        db.rollback()


def test_r5_duplicate_version_conflict_and_append_only(db_session_factory):
    with db_session_factory() as db:
        gov.append_fund_policy(db, policy(), raw_payload_hash=HASH)
        db.commit()
        with pytest.raises(ValueError, match="append_only"):
            gov.append_fund_policy(db, policy(), raw_payload_hash=HASH)
        db.rollback()
        with pytest.raises(RuntimeError, match="append-only"):
            gov.update_fund_policy(db, policy())
        with pytest.raises(RuntimeError, match="append-only"):
            gov.delete_fund_policy(db, "110011", 1)
        # DB UNIQUE also refuses a direct duplicate insert.
        db.add(Quant2FundCalendarPolicy(
            fund_code="110011", version=1, category="OTC",
            exchanges_required=["SSE"], effective_from=date(2026, 1, 1),
            contract_clause_ref="c", source="fund_contract",
            pause_events=[], raw_payload_hash=HASH))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()


def test_r5_evidence_announcement_must_be_verified(db_session_factory):
    with db_session_factory() as db:
        ann = Quant2CalendarAnnouncement(
            market="SSE", exchange="SSE", announcement_id="a1",
            source_url="https://www.sse.com.cn/x",
            observed_at=datetime(2025, 12, 20, tzinfo=UTC),
            document_content="x", document_hash=HASH,
            verification_status="PENDING")
        db.add(ann)
        db.flush()
        gov.append_fund_policy(db, policy(),
                               evidence_announcement_id=ann.id,
                               raw_payload_hash=HASH)
        db.commit()
        assert gov.select_fund_policy_from_db(
            db, fund_code="110011", on=DAY, as_of_cutoff=CUT) is None
        ann.verification_status = "VERIFIED"
        db.commit()
        sel = gov.select_fund_policy_from_db(
            db, fund_code="110011", on=DAY, as_of_cutoff=CUT)
        assert sel is not None and sel.version == 1


def test_r5_migration_head_and_nonempty_downgrade_blocked():
    import os
    import sqlite3
    import subprocess
    import sys
    from pathlib import Path
    backend = Path(__file__).resolve().parent.parent
    db_path = Path("/tmp/r5_mig.db")
    db_path.unlink(missing_ok=True)
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{db_path}")

    def run(*args):
        return subprocess.run([sys.executable, "-m", "alembic", *args],
                              cwd=backend, env=env, capture_output=True,
                              text=True)
    assert run("upgrade", "head").returncode == 0
    assert "0030_quant2_c07_c08_industry_commodity" in run("current").stdout
    assert run("heads").stdout.count("0030") == 1
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO quant2_fund_calendar_policies (id, fund_code,"
        " version, category, exchanges_required, effective_from,"
        " contract_clause_ref, source, pause_events, raw_payload_hash,"
        " created_at) VALUES ('x','110011',1,'OTC','[\"SSE\"]',"
        " '2026-01-01','c','fund_contract','[]',?,"
        " '2026-01-01 00:00:00')", (HASH,))
    conn.commit()
    conn.close()
    out = run("downgrade", "0025_quant2_d02b06_quality")
    assert out.returncode != 0
    assert "0026 downgrade blocked" in (out.stdout + out.stderr)
