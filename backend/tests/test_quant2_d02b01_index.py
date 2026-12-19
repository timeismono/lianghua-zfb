"""D02-B01 index profile + broad-index PIT tests.

Real execution: SQLite service/API tests + embedded PostgreSQL (pgserver,
NOT Docker) constraint tests; Docker acceptance reuses the same nodes via
D02B01_PG_TEST_URL. Covers identity collision/alias, no-profile refusal,
pre-launch backcalc isolation, idempotency, A->B->A revisions,
MARKET_CLOSE A/16:00, strict cutoff, revision PIT slices, backfill not
masquerading, return-basis isolation, OHLC legality, field/unit handling,
cross-source conflict isolation + approved priority, weekend/missing
reconciliation, leakage whole-batch failure, default-off API + auth."""
from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import (Quant2IndexDailyVersion, Quant2IndexProfile,
                        Quant2IndexSourcePriority)
from app.quant2.services import index_foundation_service as svc
from tests.conftest import login

UTC = timezone.utc
T0 = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)  # 11:00 Shanghai
CSI300 = "CSI:000300"


def _seed(db):
    svc.seed_profiles(db, observed_at=T0)


def _bar(d, close="4000", **kw):
    c = Decimal(close)
    base = {"trade_date": d, "open": c - 10, "high": c + 10,
            "low": c - 20, "close": c, "volume": Decimal("1000000"),
            "amount": None, "change_pct": None}
    base.update(kw)
    return base


def test_b01_seed_identity_and_alias_mapping(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        profiles = db.scalars(select(Quant2IndexProfile)).all()
        assert len(profiles) == 8
        assert {p.index_type for p in profiles} == {"BROAD"}
        # bare code never identity: SSE 000001 vs CSI 000300 distinct ids
        assert svc.current_profile(db, "SSE:000001").name == "上证指数"
        assert svc.resolve_alias(db, "sina", "sh000300") == CSI300
        assert svc.resolve_alias(db, "em", "000300") == CSI300
        # idempotent re-seed
        svc.seed_profiles(db, observed_at=T0 + timedelta(days=1))
        assert len(db.scalars(select(Quant2IndexProfile)).all()) == 8


def test_b01_alias_collision_and_bare_code_rejected(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        with pytest.raises(ValueError, match="alias collision"):
            svc.register_alias(db, "SSE:000016", "sina", "sh000300",
                               role="PRIMARY_CANDIDATE", source="test",
                               observed_at=T0)
        with pytest.raises(ValueError, match="publisher namespace"):
            svc.register_profile(db, {"index_id": "000300",
                                      "index_code": "000300",
                                      "name": "x", "publisher": "y"},
                                 source="test", observed_at=T0)
        # STYLE type accepted (B01 P0-6), unknown type rejected
        rec = {"index_id": "CSI:000919", "index_code": "000919",
               "publisher": "中证指数有限公司", "publisher_namespace": "CSI",
               "market": "CN", "name": "300价值", "index_type": "STYLE"}
        assert svc.register_profile(db, rec, source="test",
                                    observed_at=T0)["outcome"] == "NEW_VERSION"
        with pytest.raises(ValueError, match="index_type"):
            svc.register_profile(db, {**rec, "index_id": "CSI:000920",
                                      "index_code": "000920",
                                      "index_type": "SECTOR"},
                                 source="test", observed_at=T0)


def test_b01_no_profile_refuses_market_rows(db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(ValueError, match="no index profile"):
            svc.ingest_index_daily(db, CSI300, [_bar(date(2026, 12, 17))],
                                   source="akshare_sina", fetched_at=T0)
        assert db.scalars(select(Quant2IndexDailyVersion)).all() == []


def test_b01_prelaunch_backcalc_quarantined_d(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        # CSI300 launched 2005-04-08; 2002 rows are back-calculated
        stats = svc.ingest_index_daily(
            db, CSI300, [_bar(date(2002, 1, 4)), _bar(date(2026, 12, 17))],
            source="akshare_sina", fetched_at=T0)
        assert stats["quarantined"] == 1
        rows = {r.trade_date: r for r in db.scalars(
            select(Quant2IndexDailyVersion)).all()}
        old = rows[date(2002, 1, 4)]
        assert old.evidence_class == "BACKCALC_PRE_LAUNCH"
        assert old.basis_level == "D" and old.available_at is None
        pit = svc.index_pit(db, CSI300, T0 + timedelta(days=1))
        assert [i["row"].trade_date for i in pit["items"]] == [date(2026, 12, 17)]


def test_b01_backfill_b_level_not_backfilled_to_1600(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        svc.ingest_index_daily(db, CSI300, [_bar(date(2020, 6, 1))],
                               source="akshare_sina", fetched_at=T0)
        row = db.scalar(select(Quant2IndexDailyVersion))
        assert row.evidence_class == "BACKFILL_UNVERIFIED"
        assert row.basis_level == "B"
        assert row.available_at.replace(tzinfo=UTC) == T0
        # historical slice before observation: MISSING, no fallback
        pit = svc.index_pit(db, CSI300, datetime(2020, 6, 2, tzinfo=UTC))
        assert pit["items"] == []


def test_b01_market_close_a_level_timely_and_cross_verified(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        # timely: fetched next morning Shanghai for 2026-12-17 bar
        svc.ingest_index_daily(db, CSI300, [_bar(date(2026, 12, 17))],
                               source="akshare_sina", fetched_at=T0)
        row = db.scalar(select(Quant2IndexDailyVersion))
        assert row.evidence_class == "ORIGINAL_RULE"
        assert row.available_at_basis == "MARKET_CLOSE"
        assert row.basis_level == "A"
        # 16:00 Asia/Shanghai == 08:00 UTC
        assert row.available_at.replace(tzinfo=UTC) == datetime(
            2026, 12, 17, 8, 0, tzinfo=UTC)
        # strict cutoff: equal excluded, one second later included
        assert svc.index_pit(db, CSI300, datetime(
            2026, 12, 17, 8, 0, tzinfo=UTC))["items"] == []
        assert len(svc.index_pit(db, CSI300, datetime(
            2026, 12, 17, 8, 0, 1, tzinfo=UTC))["items"]) == 1
        # R1.2: current dual-source agreement never upgrades historical
        # backfill to A/MARKET_CLOSE (not historical-version evidence)
        svc.ingest_index_daily(
            db, CSI300, [_bar(date(2019, 6, 3))], source="akshare_sina",
            fetched_at=T0, cross_verified_dates={date(2019, 6, 3)})
        old = db.scalar(select(Quant2IndexDailyVersion).where(
            Quant2IndexDailyVersion.trade_date == date(2019, 6, 3)))
        assert old.basis_level == "B"
        assert old.evidence_class == "BACKFILL_UNVERIFIED"
        assert old.available_at.replace(tzinfo=UTC) == T0


def test_b01_idempotent_and_aba_revisions(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        d = date(2026, 12, 17)
        svc.ingest_index_daily(db, CSI300, [_bar(d, "4000")],
                               source="akshare_sina", fetched_at=T0)
        again = svc.ingest_index_daily(db, CSI300, [_bar(d, "4000")],
                                       source="akshare_sina",
                                       fetched_at=T0 + timedelta(hours=1))
        assert again["duplicates"] == 1 and again["inserted"] == 0
        svc.ingest_index_daily(db, CSI300, [_bar(d, "4010")],
                               source="akshare_sina",
                               fetched_at=T0 + timedelta(days=1))
        svc.ingest_index_daily(db, CSI300, [_bar(d, "4000")],
                               source="akshare_sina",
                               fetched_at=T0 + timedelta(days=2))
        rows = db.scalars(select(Quant2IndexDailyVersion)
                          .order_by(Quant2IndexDailyVersion.version)).all()
        assert [r.version for r in rows] == ["v1", "v2", "v3"]
        assert rows[1].is_revision and rows[2].is_revision
        # revision available_at is its own observation, never 16:00 reuse
        assert rows[1].available_at.replace(tzinfo=UTC) == T0 + timedelta(days=1)
        # PIT slices reproduce each historical state
        def close_at(cutoff):
            pit = svc.index_pit(db, CSI300, cutoff)
            return pit["items"][0]["row"].close if pit["items"] else None
        assert close_at(T0 + timedelta(hours=12)) == Decimal("4000")
        assert close_at(T0 + timedelta(days=1, hours=12)) == Decimal("4010")
        assert close_at(T0 + timedelta(days=3)) == Decimal("4000")


def test_b01_return_basis_isolation(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        with pytest.raises(ValueError, match="return basis"):
            svc.ingest_index_daily(db, CSI300, [_bar(date(2026, 12, 17))],
                                   source="akshare_sina", fetched_at=T0,
                                   return_basis="TOTAL_RETURN")


def test_b01_ohlc_legality_and_missing_amount_null(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        bad = _bar(date(2026, 12, 16), "4000", high=Decimal("3990"))
        stats = svc.ingest_index_daily(
            db, CSI300, [bad, _bar(date(2026, 12, 17))],
            source="akshare_sina", fetched_at=T0)
        assert stats["invalid"] == 1
        rows = {r.trade_date: r for r in db.scalars(
            select(Quant2IndexDailyVersion)).all()}
        assert rows[date(2026, 12, 16)].quality_status == "INVALID"
        assert rows[date(2026, 12, 17)].amount is None  # never zero-filled
        pit = svc.index_pit(db, CSI300, T0 + timedelta(days=1))
        assert [i["row"].trade_date for i in pit["items"]] == [date(2026, 12, 17)]


def test_b01_cross_source_conflict_isolated_and_priority(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        d = date(2026, 12, 17)
        svc.ingest_index_daily(db, CSI300, [_bar(d, "4000")],
                               source="akshare_sina", fetched_at=T0)
        # same close, different high: whole-bar disagreement, not agreement
        svc.ingest_index_daily(
            db, CSI300, [_bar(d, "4000", high=Decimal("4050"),
                              amount=Decimal("123456"), change_pct=Decimal("0.5"))],
            source="akshare_em", fetched_at=T0, amount_unit="CNY")
        pit = svc.index_pit(db, CSI300, T0 + timedelta(days=1))
        assert pit["items"] == [] and len(pit["conflicts"]) == 1
        assert pit["conflicts"][0]["reason"] == "DATA_SOURCE_CONFLICT"
        # approved effective priority resolves deterministically
        for src, prio in (("akshare_sina", 1), ("akshare_em", 2)):
            db.add(Quant2IndexSourcePriority(
                source=src, priority=prio, effective_from=date(2026, 1, 1),
                approved_by="owner-test"))
        db.commit()
        pit2 = svc.index_pit(db, CSI300, T0 + timedelta(days=1))
        assert len(pit2["items"]) == 1
        assert pit2["items"][0]["row"].source == "akshare_sina"
        assert pit2["items"][0]["conflict_resolved_by_priority"] is True


def test_b01_unit_mismatch_never_compared(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        d = date(2026, 12, 17)
        svc.ingest_index_daily(db, CSI300, [_bar(d)], source="akshare_sina",
                               fetched_at=T0, volume_unit="SHARES")
        svc.ingest_index_daily(db, CSI300, [_bar(d)], source="akshare_em",
                               fetched_at=T0, volume_unit="LOTS")
        pit = svc.index_pit(db, CSI300, T0 + timedelta(days=1))
        assert pit["items"] == [] and len(pit["conflicts"]) == 1


def test_b01_leakage_whole_batch_failure(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        # fetched 2026-12-17 07:00 UTC = 15:00 Shanghai, before 16:00 rule
        early = datetime(2026, 12, 17, 7, 0, tzinfo=UTC)
        with pytest.raises(ValueError, match="time leakage"):
            svc.ingest_index_daily(
                db, CSI300, [_bar(date(2026, 12, 16)), _bar(date(2026, 12, 17))],
                source="akshare_sina", fetched_at=early)
        assert db.scalars(select(Quant2IndexDailyVersion)).all() == []
        with pytest.raises(ValueError, match="time leakage"):
            svc.assert_no_leakage(
                [type("R", (), {"index_id": CSI300,
                                "trade_date": date(2026, 12, 17),
                                "available_at": T0})()], T0)


def test_b01_coverage_missing_days_and_single_source(db_session_factory):
    with db_session_factory() as db:
        _seed(db)
        # Mon 2026-12-14, Tue 15, Thu 17 present; Wed 16 missing (weekday)
        rows = [_bar(date(2026, 12, 14)), _bar(date(2026, 12, 15)),
                _bar(date(2026, 12, 17))]
        svc.ingest_index_daily(db, CSI300, rows, source="akshare_sina",
                               fetched_at=T0)
        rep = svc.coverage_report(db, cutoff=T0 + timedelta(days=1))
        item = next(i for i in rep["indices"] if i["index_id"] == CSI300)
        assert item["collected_rows"] == 3
        assert item["qualified_pit_dates"] == 3
        assert item["weekday_missing_estimate"] == 1
        assert item["cross_validation"] == "INSUFFICIENT_SINGLE_SOURCE"
        assert item["field_complete"]["amount"] == 0
        assert rep["gate"] == "PARTIAL"


def test_b01_collect_records_run_and_failure(db_session_factory):
    class FakeProvider:
        def get_index_daily_sina(self, code):
            assert code == "sh000300"
            return [_bar(date(2026, 12, 17))]

    class FailingProvider:
        def get_index_daily_sina(self, code):
            raise RuntimeError("rate limited")

    with db_session_factory() as db:
        _seed(db)
        out = svc.collect_index(db, FakeProvider(), CSI300)
        assert out["status"] == "SUCCESS" and out["rows"] == 1
        out2 = svc.collect_index(db, FailingProvider(), CSI300)
        assert out2["status"] == "FETCH_FAILED"
        audit = svc.quality_audit(db, CSI300)
        assert audit["total_versions"] == 1


def test_b01_api_default_off_and_auth(client, monkeypatch):
    login(client)
    r = client.get("/api/v1/quant2/index-foundation/profiles")
    assert r.status_code == 404  # QUANT2_ENABLED default false
    from app.config import settings
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quality_operator_usernames", "owner")  # C01
    r = client.get("/api/v1/quant2/index-foundation/profiles")
    assert r.status_code == 200 and r.json()["items"] == []
    # seed requires CSRF: no token header -> rejected
    r = client.post("/api/v1/quant2/index-foundation/seed")
    assert r.status_code in (401, 403)
    csrf = client.cookies.get("pfm_csrf") or ""
    r = client.post("/api/v1/quant2/index-foundation/seed",
                    headers={"x-csrf-token": csrf})
    assert r.status_code == 200
    r = client.get("/api/v1/quant2/index-foundation/profiles")
    assert len(r.json()["items"]) == 8
    r = client.get("/api/v1/quant2/index-foundation/coverage")
    assert r.status_code == 200 and r.json()["gate"] == "PARTIAL"


def test_b01_0019_downgrade_blocked_nonempty():
    """Non-empty rollback boundary: downgrade guard raises before DDL when
    B01 evidence rows exist (checked against the migration source logic on
    a real SQLite database upgraded to 0019)."""
    import subprocess
    import sys
    env = dict(os.environ, DATABASE_URL="sqlite:////tmp/b01_down.db")
    subprocess.run(["rm", "-f", "/tmp/b01_down.db"], check=True)
    backend = os.path.join(os.path.dirname(__file__), "..")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=backend, env=env, check=True,
                   capture_output=True)
    from sqlalchemy import create_engine
    eng = create_engine("sqlite:////tmp/b01_down.db")
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO quant2_index_profiles (id,index_id,index_code,"
            "publisher,publisher_namespace,market,name,index_type,currency,"
            "return_basis,status,valid_from,source,source_record_id,version,"
            "raw_payload_hash,fetched_at,available_at,available_at_basis,"
            "basis_level,quality_status,detail,created_at) VALUES "
            "('x','CSI:000300','000300','p','CSI','CN','n','BROAD','CNY',"
            "'PRICE','ACTIVE','2026-12-18','seed','srid','v1','h',"
            "'2026-12-18 03:00:00','2026-12-18 03:00:00','FIRST_OBSERVED',"
            "'A','WARNING','{}','2026-12-18 03:00:00')"))
    out = subprocess.run([sys.executable, "-m", "alembic", "downgrade",
                          "0018_quant2_d02a_r11"],
                         cwd=backend, env=env, capture_output=True, text=True)
    assert out.returncode != 0
    assert "0019 downgrade blocked" in (out.stderr + out.stdout)
    with eng.connect() as conn:
        assert conn.execute(text(
            "SELECT count(*) FROM quant2_index_profiles")).scalar() == 1


def _pg_engine():
    url = os.environ.get("D02B01_PG_TEST_URL")
    if url:
        from sqlalchemy import create_engine
        return create_engine(url), None
    if os.environ.get("D02B01_DOCKER_ACCEPTANCE") == "1":
        raise RuntimeError("D02B01_PG_TEST_URL required in Docker acceptance")
    pgserver = pytest.importorskip(
        "pgserver", reason="BLOCKED: embedded PostgreSQL unavailable")
    import tempfile
    server = pgserver.get_server(tempfile.mkdtemp(prefix="b01-pg-"))
    from sqlalchemy import create_engine
    return create_engine(server.get_uri().replace(
        "postgresql://", "postgresql+psycopg://", 1)), server


def test_b01_pg_constraints_real():
    """Real PostgreSQL: partial-unique current profile/alias, D-level
    check, evidence-class check enforced by the database itself."""
    from app.database import Base
    eng, server = _pg_engine()
    try:
        Base.metadata.create_all(eng)
        from sqlalchemy.orm import sessionmaker
        Session = sessionmaker(bind=eng, expire_on_commit=False)
        with Session() as db:
            svc.seed_profiles(db, observed_at=T0)
            # second current profile for same index_id -> DB rejects
            cur = svc.current_profile(db, CSI300)
            dupe = Quant2IndexProfile(
                index_id=CSI300, index_code="000300", publisher="x",
                publisher_namespace="CSI", market="CN", name="dupe",
                valid_from=date(2026, 12, 18), source="test",
                source_record_id="x", version="v9", raw_payload_hash="h",
                fetched_at=T0, available_at=T0,
                available_at_basis="FIRST_OBSERVED", basis_level="A")
            db.add(dupe)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            # D level with available_at -> check constraint rejects
            bad = Quant2IndexDailyVersion(
                index_id=CSI300, trade_date=date(2026, 12, 17),
                close=Decimal("1"), source="test", source_record_id="y",
                version="v1", raw_payload_hash="h", fetched_at=T0,
                available_at=T0, available_at_basis="UNKNOWN",
                basis_level="D", evidence_class="D_UNKNOWN",
                quality_status="QUARANTINED")
            db.add(bad)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            assert cur is not None
    finally:
        if server is not None:
            server.cleanup()
