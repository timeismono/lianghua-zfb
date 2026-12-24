"""C04 first-observation registry counterexamples."""
import hashlib
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.quant2.services import observation_service as obs

UTC = timezone.utc
T0 = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
H1 = hashlib.sha256(b"nav-v1").hexdigest()
H2 = hashlib.sha256(b"nav-v2").hexdigest()


def reg(db, clock=T0, **kw):
    base = dict(domain="fund_nav", entity_key="110011:2026-12-23",
                content_hash=H1, source="akshare")
    base.update(kw)
    return obs.register_observation(db, _clock=lambda: clock, **base)


def test_c04_register_new_and_pit_read(db_session_factory):
    with db_session_factory() as db:
        row = reg(db)
        db.commit()
        assert row.change_kind == "NEW"
        assert row.first_observed_at.replace(tzinfo=UTC) == T0
        assert obs.latest_known_as_of(
            db, domain="fund_nav", entity_key="110011:2026-12-23",
            cutoff=T0 + timedelta(seconds=1)) is not None
        # strict <: at cutoff == first_observed_at not yet knowable
        assert obs.latest_known_as_of(
            db, domain="fund_nav", entity_key="110011:2026-12-23",
            cutoff=T0) is None


def test_c04_no_backfill_parameter_and_claimed_never_earlier(
        db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(TypeError):
            obs.register_observation(
                db, domain="fund_nav", entity_key="x",
                content_hash=H1, source="s", first_observed_at=T0)
        row = reg(db, claimed_available_at=T0 - timedelta(days=30),
                  claimed_published_at=T0 - timedelta(days=31))
        db.commit()
        # claimed history stored for audit, availability not moved
        assert obs.effective_available_at(row).replace(
            tzinfo=UTC) == T0
        assert obs.latest_known_as_of(
            db, domain="fund_nav", entity_key="110011:2026-12-23",
            cutoff=T0 - timedelta(days=1)) is None


def test_c04_future_claimed_rejected(db_session_factory):
    with db_session_factory() as db:
        with pytest.raises(obs.ObservationError):
            reg(db, claimed_available_at=T0 + timedelta(hours=1))
        with pytest.raises(obs.ObservationError):
            reg(db, claimed_published_at=T0 + timedelta(hours=1))


def test_c04_idempotent_reobservation(db_session_factory):
    with db_session_factory() as db:
        first = reg(db)
        db.commit()
        again = reg(db, clock=T0 + timedelta(days=2))
        db.commit()
        assert again.id == first.id
        assert again.first_observed_at.replace(tzinfo=UTC) == T0


def test_c04_changed_content_version_chain(db_session_factory):
    with db_session_factory() as db:
        v1 = reg(db)
        db.commit()
        v2 = reg(db, clock=T0 + timedelta(days=1), content_hash=H2,
                 diff_summary={"nav": ["1.0000", "1.0001"]})
        db.commit()
        assert v2.change_kind == "CHANGED"
        assert v2.prev_observation_id == v1.id
        known = obs.observations_as_of(
            db, domain="fund_nav", entity_key="110011:2026-12-23",
            cutoff=T0 + timedelta(days=2))
        assert [r.content_hash for r in known] == [H1, H2]


def test_c04_structural_rejections_and_append_only(db_session_factory):
    with db_session_factory() as db:
        for kw in (dict(domain="bogus"), dict(entity_key=" "),
                   dict(source=""), dict(content_hash="xyz")):
            with pytest.raises(obs.ObservationError):
                reg(db, **kw)
        with pytest.raises(obs.ObservationError):
            obs.update_observation()
        with pytest.raises(obs.ObservationError):
            obs.delete_observation()


def test_c04_migration_head_and_nonempty_downgrade_blocked(tmp_path):
    backend = Path(__file__).resolve().parents[1]
    env_url = f"sqlite:///{tmp_path}/c04.db"
    import os
    env = dict(os.environ, DATABASE_URL=env_url)

    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=backend, env=env, capture_output=True, text=True)

    assert run("upgrade", "head").returncode == 0
    out = run("current")
    assert "0030_quant2_c07_c08_industry_commodity" in out.stdout
    import sqlite3
    con = sqlite3.connect(tmp_path / "c04.db")
    con.execute(
        "INSERT INTO quant2_observation_log (id,domain,entity_key,"
        "content_hash,source,first_observed_at,change_kind,"
        "diff_summary,created_at) VALUES ('x','fund_nav','e',?,"
        "'s','2026-12-24 12:00:00','NEW','{}',"
        "'2026-12-24 12:00:00')", (H1,))
    con.commit(); con.close()
    assert run("downgrade", "0026_quant2_c02_r5_fund_policy"
               ).returncode != 0
