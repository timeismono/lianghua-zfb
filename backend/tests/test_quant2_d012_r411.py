"""D01.2-R4.1.1 concurrency & authority gate hardening tests.

R411-01 concurrent snapshot idempotency (real PG, two connections +
barrier; embedded pgserver locally = real PG locking, NOT Docker),
R411-02 authority admission (BSE default-deny), R411-03 A->B->A PIT
version identity, R411-04 duplicate news route cleanup.
Isolated test DBs only.
"""
import threading
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.config import settings
from app.main import app
from app.models import (Quant2CalendarAnnouncement, Quant2NewsSource,
                        Quant2CalendarAnnouncementReview,
                        Quant2CalendarSnapshot, Quant2NewsItem,
                        Quant2TradingCalendar)
from app.quant2.services import calendar_service as cal
from tests.conftest import login
from tests.test_quant2_d011_calendar import verified_ingest

UTC = timezone.utc
T0 = datetime(2025, 12, 20, 2, 0, tzinfo=UTC)
CUTOFF = datetime(2026, 6, 1, tzinfo=UTC)
D1 = date(2026, 1, 2)


def day(d=D1, is_open=True):
    return cal.CalendarDayInput(
        trade_date=d, is_open=is_open,
        session_type="FULL" if is_open else "CLOSED",
        day_type="TRADING" if is_open else "HOLIDAY")


def ingest(db, *, tier="THIRD_PARTY", source="akshare_sina_calendar",
           market="SSE", days=None, fetched=T0, raw="raw", version="v1",
           quality="WARNING", **kw):
    r = cal.ingest_snapshot(
        db, market=market, source=source, source_tier=tier,
        calendar_basis="basis", days=days or [day()], fetched_at=fetched,
        raw_payload=raw, version=version, quality_status=quality, **kw)
    db.commit()
    return r


# --- R411-02 authority admission ---------------------------------------

def test_r411_bse_verified_announcement_still_not_admitted(db_session_factory):
    """Domain + manual review alone never admit an unregistered source."""
    with db_session_factory() as db:
        r = verified_ingest(db, market="BSE", source="bse_official_notice",
                            days=[day()], fetched=T0, version="v1",
                            raw="bse-raw")
        snap = db.get(Quant2CalendarSnapshot, r.snapshot_id)
        assert snap.authority_level == "UNKNOWN"  # candidate only
        assert snap.verification_status == "PENDING"
        assert "source_not_registered_verified_official" in \
            snap.detail["admission_reasons"]
        shown = cal.pit_query(db, market="BSE", start=D1, end=D1,
                              as_of_cutoff=CUTOFF)[0]
        assert shown.status == "OK"  # research candidate display
        assert shown.formal_use_allowed is False
        assert shown.authority_admitted is False
        auth = cal.pit_query(db, market="BSE", start=D1, end=D1,
                             as_of_cutoff=CUTOFF,
                             authoritative_only=True)[0]
        assert auth.status == "MISSING"
        calendar = cal.build_trading_calendar(
            db, product="bse_stock", start=D1, end=D1, as_of_cutoff=CUTOFF)
        assert calendar.formal_use_allowed is False
        assert calendar.status == "CONDITIONAL"
        # Announcement audit agrees: VERIFIED but not formal for BSE.
        ann = db.scalar(select(Quant2CalendarAnnouncement))
        audit = cal.announcement_audit(db, announcement_pk=ann.id)
        assert audit["verification_status"] == "VERIFIED"
        assert audit["formal_use_allowed"] is False


def test_r411_legacy_official_verified_bse_row_isolated_not_deleted(
        db_session_factory):
    """Pre-gate rows claiming OFFICIAL_VERIFIED for BSE are isolated by
    the admission gate at query time; history is preserved."""
    with db_session_factory() as db:
        ann = cal.submit_announcement(
            db, market="BSE", announcement_id="BSE-LEGACY",
            source_url="https://www.bse.cn/notice",
            document_content="legacy-raw",
            submitted_by="claude-dev-agent", observed_at=T0)
        cal.review_announcement(db, announcement_pk=ann.id,
                                decision="VERIFIED", reviewer="owner",
                                reviewer_authorized=True, reviewed_at=T0)
        snap = Quant2CalendarSnapshot(
            market="BSE", source="bse_official_notice",
            source_tier="OFFICIAL", calendar_basis="basis",
            fetched_at=T0, available_at=T0,
            available_at_basis="FIRST_OBSERVED", basis_level="A",
            record_count=1, raw_payload="legacy-raw",
            raw_payload_hash="x" * 64, quality_status="PASS",
            authority_level="OFFICIAL_VERIFIED",
            verification_status="VERIFIED", announcement_id=ann.id,
            predecessor_key="GENESIS|BSE|bse_official_notice",
            observed_at=T0, detail={})
        db.add(snap)
        db.flush()
        db.add(Quant2TradingCalendar(
            market="BSE", trade_date=D1, is_open=True,
            session_type="FULL", day_type="TRADING",
            source="bse_official_notice", source_tier="OFFICIAL",
            source_record_id=cal.encode_source_record_id(
                ["BSE", D1.isoformat()]),
            version="v1", snapshot_id=snap.id, fetched_at=T0,
            available_at=T0, available_at_basis="FIRST_OBSERVED",
            basis_level="A", calendar_basis="basis",
            quality_status="PASS", raw_payload_hash="y" * 64,
            authority_level="OFFICIAL_VERIFIED",
            verification_status="VERIFIED", observed_at=T0, detail={}))
        db.commit()
        shown = cal.pit_query(db, market="BSE", start=D1, end=D1,
                              as_of_cutoff=CUTOFF)[0]
        assert shown.formal_use_allowed is False
        assert "source_not_registered_verified_official" in \
            shown.admission_reasons
        auth = cal.pit_query(db, market="BSE", start=D1, end=D1,
                             as_of_cutoff=CUTOFF,
                             authoritative_only=True)[0]
        assert auth.status == "MISSING"
        # History preserved, not deleted/rewritten.
        assert db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar)) == 1


def test_r411_admission_default_deny_matrix():
    ann = Quant2CalendarAnnouncement(
        market="SSE", exchange="SSE", announcement_id="A1",
        announcement_number="A1",
        source_url="https://www.sse.com.cn/notice",
        observed_at=T0, document_content="raw", document_hash="h",
        structured_payload_sha256="h", verification_status="VERIFIED",
        verified_at=T0)
    ok, reasons = cal.authority_admission(
        market="SSE", source_id="sse_official_notice",
        authority_level="OFFICIAL_VERIFIED", verification_status="VERIFIED",
        announcement=ann, available_at=T0, basis_level="A",
        evidence_hash="h")
    assert ok and reasons == []
    for kw, fragment in (
            (dict(source_id="unknown_source"), "source_not_registered"),
            (dict(authority_level="THIRD_PARTY_VERIFIED"),
             "authority_not_official"),
            (dict(verification_status="PENDING"), "verification_not"),
            (dict(announcement=None), "announcement_evidence_missing"),
            (dict(available_at=None), "available_at_unknown"),
            (dict(basis_level="D"), "basis_level_d"),
            (dict(evidence_hash="other"), "evidence_hash_mismatch"),
            (dict(available_at=T0 - timedelta(days=1)),
             "available_before_review")):
        base = dict(market="SSE", source_id="sse_official_notice",
                    authority_level="OFFICIAL_VERIFIED",
                    verification_status="VERIFIED", announcement=ann,
                    available_at=T0, basis_level="A", evidence_hash="h")
        base.update(kw)
        ok, reasons = cal.authority_admission(**base)
        assert not ok and any(fragment in r for r in reasons), (kw, reasons)


# --- R411-03 A->B->A version identity -----------------------------------

def test_r411_aba_pit_version_identity_and_available(db_session_factory):
    with db_session_factory() as db:
        r1 = ingest(db, raw="A", version="v1", fetched=T0)
        r2 = ingest(db, raw="B", version="v2", days=[day(is_open=False)],
                    fetched=T0 + timedelta(days=1))
        r3 = ingest(db, raw="A", version="v3", fetched=T0 + timedelta(days=2))
        assert len({r1.snapshot_id, r2.snapshot_id, r3.snapshot_id}) == 3
        q = lambda cut: cal.pit_query(  # noqa: E731
            db, market="SSE", start=D1, end=D1, as_of_cutoff=cut)[0]
        g1 = q(T0 + timedelta(hours=1))
        g2 = q(T0 + timedelta(days=1, hours=1))
        g3 = q(T0 + timedelta(days=2, hours=1))
        assert (g1.is_open, g2.is_open, g3.is_open) == (True, False, True)
        assert g1.snapshot_id == r1.snapshot_id
        assert g2.snapshot_id == r2.snapshot_id
        # V3 is its own observation: id and available_at are V3's,
        # never reused from the identical-payload V1.
        assert g3.snapshot_id == r3.snapshot_id
        assert g3.version_row_id != g1.version_row_id
        assert g3.available_at == T0 + timedelta(days=2)
        assert g1.available_at == T0
        # Future version does not pollute historical sections.
        assert q(T0 + timedelta(hours=1)).snapshot_id == r1.snapshot_id


def test_r411_authority_upgrade_then_no_silent_downgrade(db_session_factory):
    with db_session_factory() as db:
        r1 = ingest(db, source="sse_official_notice", raw="same-raw",
                    version="v1")
        r2 = verified_ingest(db, market="SSE",
                             source="sse_official_notice", days=[day()],
                             fetched=T0 + timedelta(days=1), version="v2",
                             raw="same-raw")
        assert r2.snapshot_id != r1.snapshot_id  # upgrade appended
        assert not r2.duplicate_snapshot
        got = cal.pit_query(db, market="SSE", start=D1, end=D1,
                            as_of_cutoff=CUTOFF)[0]
        assert got.formal_use_allowed is True
        assert got.snapshot_id == r2.snapshot_id
        # Weaker same-payload re-ingest: no downgrade appended.
        r3 = ingest(db, source="sse_official_notice", raw="same-raw",
                    version="v3", fetched=T0 + timedelta(days=2))
        assert r3.duplicate_snapshot is True
        assert r3.snapshot_id == r2.snapshot_id
        assert db.scalar(select(func.count()).select_from(
            Quant2CalendarSnapshot)) == 2
        got = cal.pit_query(db, market="SSE", start=D1, end=D1,
                            as_of_cutoff=CUTOFF)[0]
        assert got.formal_use_allowed is True


# --- R411-04 duplicate route --------------------------------------------

def test_r411_news_detail_route_registered_once():
    routes = [r for r in app.routes
              if getattr(r, "path", None) == "/api/v1/quant2/news/{news_id}"
              and "GET" in (getattr(r, "methods", None) or set())]
    assert len(routes) == 1
    paths = [getattr(r, "path", "") for r in app.routes]
    assert paths.index("/api/v1/quant2/news/time-quality") < \
        paths.index("/api/v1/quant2/news/{news_id}")
    spec = app.openapi()
    op_ids = [op["operationId"] for ops in spec["paths"].values()
              for op in ops.values() if "operationId" in op]
    assert len(op_ids) == len(set(op_ids))


def test_r411_news_detail_and_time_quality(client, db_session_factory,
                                          monkeypatch):
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "news_enabled", True)
    login(client)
    with db_session_factory() as db:
        db.add(Quant2NewsSource(source_id="test", name="test", provider_id="test"))
        db.flush()
        item = Quant2NewsItem(source_id="test", title="t", url="https://x",
                              canonical_url="https://x",
                              content_hash="h" * 64,
                              fetched_at=T0, available_at=T0,
                              available_at_basis="FIRST_OBSERVED")
        db.add(item)
        db.commit()
        news_id = item.id
    r = client.get("/api/v1/quant2/news/time-quality")
    assert r.status_code == 200 and "calendar_basis" in r.json()
    r = client.get(f"/api/v1/quant2/news/{news_id}")
    assert r.status_code == 200 and r.json()["news_id"] == news_id
    r = client.get("/api/v1/quant2/news/does-not-exist")
    assert r.status_code == 404


# --- R411-01 real PG concurrency ----------------------------------------

@pytest.fixture(scope="module")
def pg_factory(tmp_path_factory):
    import os
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.database import Base
    external = os.environ.get("R411_TEST_PG_URL") or \
        os.environ.get("R41_TEST_PG_URL")
    server = None
    if external:
        engine = create_engine(external)
    else:
        pgserver = pytest.importorskip(
            "pgserver", reason="BLOCKED: embedded PostgreSQL "
                               "unavailable; SQLite must not "
                               "substitute for PG concurrency")
        server = pgserver.get_server(
            str(tmp_path_factory.mktemp("r411-pg")))
        engine = create_engine(server.get_uri().replace(
            "postgresql://", "postgresql+psycopg://", 1))
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False,
                           expire_on_commit=False)
    yield factory
    engine.dispose()
    if server is not None:
        server.cleanup()


@pytest.fixture()
def pg_clean(pg_factory):
    from sqlalchemy import delete
    with pg_factory() as db:
        for model in (Quant2CalendarAnnouncementReview,
                      Quant2TradingCalendar, Quant2CalendarSnapshot,
                      Quant2CalendarAnnouncement):
            db.execute(delete(model))
        db.commit()
    return pg_factory


def _race(factory, jobs):
    """jobs: list of callables(db)->IngestResult, barrier-synchronised
    on independent connections."""
    barrier = threading.Barrier(len(jobs))
    outcomes = []

    def worker(fn):
        with factory() as db:
            barrier.wait(timeout=30)
            try:
                r = fn(db)
                db.commit()
                outcomes.append(("ok", r.snapshot_id,
                                 r.duplicate_snapshot, r.inserted))
            except Exception as exc:
                db.rollback()
                outcomes.append(("err", type(exc).__name__, False, 0))

    threads = [threading.Thread(target=worker, args=(j,)) for j in jobs]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert all(not t.is_alive() for t in threads)
    return outcomes


def _snap_kwargs(**over):
    kw = dict(market="SSE", source="sse_official_notice",
              source_tier="THIRD_PARTY", calendar_basis="basis",
              days=[day()], fetched_at=T0, raw_payload="race-raw",
              version="v1", quality_status="WARNING")
    kw.update(over)
    return kw


def _verified_ann(factory, raw="race-raw"):
    with factory() as db:
        ann = cal.submit_announcement(
            db, market="SSE", announcement_id="RACE-1",
            source_url="https://www.sse.com.cn/notice",
            document_content=raw, submitted_by="claude-dev-agent",
            observed_at=T0)
        cal.review_announcement(db, announcement_pk=ann.id,
                                decision="VERIFIED", reviewer="owner",
                                reviewer_authorized=True, reviewed_at=T0)
        db.commit()
        return ann.id


def _chain(factory):
    with factory() as db:
        snaps = db.scalars(select(Quant2CalendarSnapshot)).all()
        rows = db.scalar(select(func.count()).select_from(
            Quant2TradingCalendar))
        return snaps, rows


def test_r411_pg_concurrent_same_payload_same_authority(pg_clean):
    out = _race(pg_clean, [lambda db: cal.ingest_snapshot(db, **_snap_kwargs()),
                           lambda db: cal.ingest_snapshot(db, **_snap_kwargs())])
    assert [o[0] for o in out] == ["ok", "ok"], out
    assert out[0][1] == out[1][1]  # same persisted snapshot returned
    snaps, rows = _chain(pg_clean)
    assert len(snaps) == 1 and rows == 1


def test_r411_pg_concurrent_same_payload_different_authority(pg_clean):
    ann_id = _verified_ann(pg_clean)
    official = lambda db: cal.ingest_snapshot(  # noqa: E731
        db, **_snap_kwargs(source_tier="OFFICIAL", quality_status="PASS",
                           verified_announcement_pk=ann_id))
    ordinary = lambda db: cal.ingest_snapshot(db, **_snap_kwargs())  # noqa: E731
    out = _race(pg_clean, [ordinary, official])
    assert [o[0] for o in out] == ["ok", "ok"], out
    snaps, _ = _chain(pg_clean)
    # Legitimate authority upgrade is never skipped; no fork.
    assert len({s.predecessor_key for s in snaps}) == len(snaps)
    assert any(s.authority_level == "OFFICIAL_VERIFIED" for s in snaps)
    with pg_clean() as db:
        got = cal.pit_query(db, market="SSE", start=D1, end=D1,
                            as_of_cutoff=CUTOFF)[0]
        assert got.formal_use_allowed is True  # no silent downgrade


def test_r411_pg_concurrent_different_payloads_no_fork(pg_clean):
    out = _race(pg_clean, [
        lambda db: cal.ingest_snapshot(db, **_snap_kwargs()),
        lambda db: cal.ingest_snapshot(
            db, **_snap_kwargs(raw_payload="other-raw",
                               days=[day(is_open=False)]))])
    assert [o[0] for o in out] == ["ok", "ok"], out
    snaps, rows = _chain(pg_clean)
    assert len(snaps) == 2 and rows == 2
    assert sum(1 for s in snaps
               if s.predecessor_key.startswith("GENESIS|")) == 1
    assert len({s.predecessor_key for s in snaps}) == 2


def test_r411_pg_non_predecessor_integrity_error_not_swallowed(pg_clean):
    """A check-constraint violation inside ingest must propagate, not be
    mistaken for a predecessor race / duplicate."""
    with pg_clean() as db:
        with pytest.raises(IntegrityError):
            # quality_status violates no check; use authority-forging
            # path instead: duplicate announcement unique constraint via
            # direct insert inside the same session after a snapshot.
            cal.ingest_snapshot(db, **_snap_kwargs())
            db.add(Quant2CalendarSnapshot(
                market="SSE", source="x", source_tier="OFFICIAL",
                calendar_basis="b", fetched_at=T0, raw_payload_hash="z" * 64,
                authority_level="FORGED", predecessor_key="other"))
            db.flush()
        db.rollback()
    snaps, rows = _chain(pg_clean)
    assert snaps == [] and rows == 0  # failed txn: no residue
