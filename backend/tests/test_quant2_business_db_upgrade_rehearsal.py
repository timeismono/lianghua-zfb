"""Business-DB upgrade rehearsal: Alembic 0011 -> head (0032).

Purpose: evidence for the owner-pending business-DB upgrade decision.
This NEVER touches the real business DB: every run builds an isolated
database (SQLite file, or an isolated schema on the Docker PG test
server), upgrades to 0011, seeds representative stock rows shaped like
the measured business DB (funds with share classes, holdings, news,
links, impacts=0, nav=0, users/accounts/holding_entries), records
per-table row counts + content hashes, then upgrades to head and
asserts stock preservation item by item.

Failure modes covered:
- 0029 sim owner: rows present in sim_accounts (only possible if the
  app wrote between a staged 0028 and 0029; a single 0011->head run
  creates sim_accounts empty) refuse the upgrade, version stays 0028,
  no owner column, rows intact -- no half-migration illusion.
- Non-empty downgrade is blocked (0032 first blocker); empty
  downgrade back to 0011 preserves stock rows.

SQLite vs PG: SQLite is the local fast path; the Docker PG node is
authoritative for PG-only behaviour (transactional DDL, triggers in
0016/0030, timestamptz). Both run the same assertions.
"""
import hashlib
import os
import re
import subprocess
import sys
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import (Boolean, Date, DateTime, Float, Integer, JSON,
                        MetaData, Numeric, String, Text,
                        create_engine, inspect, text)

BACKEND = Path(__file__).resolve().parents[1]
VERSIONS = BACKEND / "alembic" / "versions"
BASE_REV = "0011_quant2_s023e"
HEAD_REV = "0032_quant2_c09_cov"
EXPECTED_NODES = 348  # 347 prior + 1 C14 announcement_audit formal node


def _alembic(url, *args):
    env = dict(os.environ, DATABASE_URL=url)
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args], cwd=BACKEND,
        env=env, capture_output=True, text=True, timeout=600)


def _fill(table, overrides):
    row = {}
    for col in table.columns:
        if col.name in overrides:
            row[col.name] = overrides[col.name]
        elif col.nullable and col.default is None \
                and col.server_default is None:
            continue
        else:
            ty = col.type
            if isinstance(ty, (String, Text)):
                v = f"syn-{col.name}"
                row[col.name] = v[:col.type.length] \
                    if getattr(col.type, "length", None) else v
            elif isinstance(ty, DateTime):
                row[col.name] = datetime(2026, 1, 5, 9, 30,
                                         tzinfo=timezone.utc)
            elif isinstance(ty, Date):
                row[col.name] = date(2026, 1, 5)
            elif isinstance(ty, Numeric):
                row[col.name] = Decimal("1.2345")
            elif isinstance(ty, Integer):
                row[col.name] = 1
            elif isinstance(ty, Boolean):
                row[col.name] = False
            elif isinstance(ty, JSON):
                row[col.name] = {}
            elif isinstance(ty, Float):
                row[col.name] = 1.5
            else:
                row[col.name] = "syn"
    return row


def _seed_stock(engine):
    """Representative stock rows shaped like the measured business DB."""
    md = MetaData()
    md.reflect(bind=engine)
    t = md.tables
    rows = {
        "users": [{"id": "u-owner", "username": "owner",
                   "password_hash": "synthetic-hash", "is_active": True}],
        "accounts": [{"id": "acc-1", "user_id": "u-owner",
                      "platform": "alipay", "account_label": "main",
                      "currency": "CNY", "status": "active"}],
        "funds": [
            {"id": "f-1", "market": "CN", "code": "110011",
             "share_class": "A", "name": "synthetic fund A",
             "fund_type": "mixed", "currency": "CNY"},
            {"id": "f-2", "market": "CN", "code": "110012",
             "share_class": "C", "name": "synthetic fund C",
             "fund_type": "mixed", "currency": "CNY"}],
        "holding_entries": [
            {"id": "h-1", "account_id": "acc-1", "fund_id": "f-1",
             "kind": "nav", "day": date(2025, 12, 1),
             "shares": Decimal("100.5"), "cost": Decimal("200.25"),
             "recurring": False}],
        "quant2_funds": [
            {"code": c, "name": f"synthetic {c}", "status": "active",
             "share_class": sc, "source": "akshare",
             "fund_type": ft, "company": "synthetic co",
             "scale_cny": Decimal("123456789.12")}
            for c, sc, ft in [
                ("110011", "A", "mixed"), ("110012", "C", "mixed"),
                ("012650", "A", "equity"), ("000001", "A", "bond"),
                ("513100", "A", "QDII"), ("159915", "A", "index")]],
        "quant2_fund_holdings": [
            {"id": f"fh-{i}", "fund_code": "012650",
             "report_period": "2025Q3", "asset_type": "stock",
             "security_code": f"60000{i}",
             "security_name": f"synthetic stock {i}",
             "weight_pct": Decimal("3.25"), "source": "akshare"}
            for i in range(5)],
        "quant2_news_sources": [
            {"source_id": "syn-src", "name": "synthetic source",
             "provider_id": "syn", "kind": "rss", "priority": 1,
             "enabled": False, "status": "disabled"}],
        "quant2_news_items": [
            {"id": f"n-{i}", "source_id": "syn-src",
             "title": f"synthetic news {i}",
             "url": f"https://example.invalid/{i}",
             "canonical_url": f"https://example.invalid/{i}",
             "content_hash": f"{i:064d}"} for i in range(4)],
        "quant2_news_events": [
            {"id": f"ev-{i}", "news_id": f"n-{i}",
             "event_type": "synthetic"} for i in range(2)],
        "quant2_news_entity_links": [
            {"id": f"lk-{i}", "news_id": f"n-{i % 4}",
             "entity_type": "stock", "entity_id": f"60000{i}",
             "relation_type": "mentions",
             "confidence": Decimal("0.5"),
             "evidence_source": "synthetic"} for i in range(6)],
        "quant2_etfs": [
            {"code": "510300", "name": "synthetic etf placeholder",
             "trading_status": "unknown", "source": "akshare"}],
        "quant2_sync_runs": [
            {"id": "sr-1", "job_type": "sync_market",
             "provider": "akshare", "status": "failed",
             "error": "synthetic failure"},
            {"id": "sr-2", "job_type": "sync_funds",
             "provider": "akshare", "status": "success"}],
        # business-DB shape: nav and impacts stay empty
        "quant2_fund_nav": [],
        "quant2_news_fund_impacts": [],
    }
    with engine.begin() as conn:
        for name, items in rows.items():
            for item in items:
                conn.execute(t[name].insert().values(
                    **_fill(t[name], item)))


def _snapshot(engine):
    """{table: (columns, count, sha256 of ordered row reprs)}."""
    insp = inspect(engine)
    snap = {}
    with engine.connect() as conn:
        for name in sorted(insp.get_table_names()):
            if name == "alembic_version":
                continue
            cols = [c["name"] for c in insp.get_columns(name)]
            rows = conn.execute(text(
                f'SELECT * FROM "{name}"')).fetchall()
            norm = sorted(repr(tuple(
                None if v is None else str(v) for v in r))
                for r in rows)
            snap[name] = (cols, len(rows), hashlib.sha256(
                "\n".join(norm).encode()).hexdigest())
    return snap


def _version(engine):
    with engine.connect() as conn:
        return conn.execute(text(
            "SELECT version_num FROM alembic_version")).scalar()


def _assert_preserved(before, after):
    for name, (cols, count, digest) in before.items():
        assert name in after, f"stock table {name} vanished"
        a_cols, a_count, a_digest = after[name]
        assert a_cols == cols, f"{name} columns changed"
        assert a_count == count, f"{name} count {count}->{a_count}"
        assert a_digest == digest, f"{name} content hash changed"


def _sqlite_url(tmp_path, name="rehearsal.db"):
    return f"sqlite:///{tmp_path / name}"


def _build_0011(url):
    r = _alembic(url, "upgrade", BASE_REV)
    assert r.returncode == 0, r.stderr[-2000:]
    engine = create_engine(url)
    _seed_stock(engine)
    return engine


# ---------------------------------------------------------------- static

def test_rehearsal_chain_static_no_pre0012_table_mutation():
    """0012..0032 never add/alter/drop columns on pre-0012 tables and
    never UPDATE/DELETE stock tables; only new tables are created and
    later steps only touch tables created after 0011."""
    pre, created_after = set(), set()
    updates = []
    for path in sorted(VERSIONS.glob("00*.py")):
        rev = int(path.name[:4])
        src = path.read_text(encoding="utf-8")
        consts = dict(re.findall(
            r"^([A-Z_]+)\s*=\s*['\"]([\w]+)['\"]", src, re.M))
        creates = re.findall(r"create_table\(\s*['\"]([\w]+)['\"]", src)
        creates += [consts[m] for m in re.findall(
            r"create_table\(\s*([A-Z_]+)\s*[,)]", src) if m in consts]
        if rev <= 11:
            pre.update(creates)
            continue
        created_after.update(creates)
        for fn in ("add_column", "alter_column", "drop_column",
                   "batch_alter_table"):
            for target in re.findall(
                    fn + r"\(\s*['\"]([\w]+)['\"]", src):
                assert target not in pre, \
                    f"{path.name}: {fn} on stock table {target}"
        for target in re.findall(
                r"(?:UPDATE|DELETE FROM|INSERT INTO)\s+([a-z][\w]+)", src):
            updates.append((path.name, target))
            assert target not in pre, \
                f"{path.name}: DML on stock table {target}"
    assert len(pre) >= 37  # literal creates; rest via loops
    assert len(created_after) >= 40
    # the only DML in the whole chain is calendar backfill (0013/0014)
    assert {t for _, t in updates} <= {
        "quant2_calendar_snapshots", "quant2_trading_calendar",
        "quant2_calendar_announcements"}


def test_rehearsal_switches_default_off():
    from app.config import Settings
    s = Settings()
    flags = [k for k in vars(s) if k.endswith("_enabled")]
    assert len(flags) >= 15
    assert all(getattr(s, k) is False for k in flags), flags


def test_rehearsal_script_nodes_and_head():
    env_path = os.environ.get("D02BC02_ACCEPTANCE_SCRIPT")
    if env_path:
        path = Path(env_path)
        assert path.is_file(), f"acceptance script unreadable: {env_path}"
        script = path.read_text(encoding="utf-8", errors="ignore")
    elif os.environ.get("D02BC02_DOCKER_ACCEPTANCE") == "1":
        raise AssertionError("D02BC02_ACCEPTANCE_SCRIPT required in "
                             "Docker acceptance; fallback forbidden")
    else:
        script = (BACKEND.parent / "docs" / "quant" / "d02" /
                  "D02-B-C02-Docker-PG-Acceptance.ps1").read_text(
                      encoding="utf-8", errors="ignore")
    assert f"exactly {EXPECTED_NODES} required" in script
    assert HEAD_REV in script
    for node in (
            "test_rehearsal_chain_static_no_pre0012_table_mutation",
            "test_rehearsal_upgrade_0011_to_head_preserves_stock",
            "test_rehearsal_new_tables_empty_and_single_head",
            "test_rehearsal_sim_owner_refusal_no_half_migration",
            "test_rehearsal_nonempty_downgrade_blocked",
            "test_rehearsal_empty_downgrade_back_to_0011",
            "test_rehearsal_switches_default_off",
            "test_rehearsal_pg_upgrade_0011_to_head_preserves_stock",
            "test_rehearsal_script_nodes_and_head"):
        assert f"test_quant2_business_db_upgrade_rehearsal.py::{node}" \
            in script


# ---------------------------------------------------------------- sqlite

def test_rehearsal_upgrade_0011_to_head_preserves_stock(tmp_path):
    url = _sqlite_url(tmp_path)
    engine = _build_0011(url)
    before = _snapshot(engine)
    engine.dispose()
    assert _version(create_engine(url)) == BASE_REV
    assert before["quant2_funds"][1] == 6
    assert before["quant2_fund_nav"][1] == 0
    assert before["quant2_news_fund_impacts"][1] == 0
    r = _alembic(url, "upgrade", "head")
    assert r.returncode == 0, r.stderr[-2000:]
    engine = create_engine(url)
    assert _version(engine) == HEAD_REV
    _assert_preserved(before, _snapshot(engine))
    engine.dispose()


def test_rehearsal_new_tables_empty_and_single_head(tmp_path):
    url = _sqlite_url(tmp_path)
    engine = _build_0011(url)
    before = _snapshot(engine)
    engine.dispose()
    assert _alembic(url, "upgrade", "head").returncode == 0
    heads = _alembic(url, "heads")
    head_lines = [ln for ln in heads.stdout.splitlines()
                  if HEAD_REV in ln]
    assert len(head_lines) == 1, heads.stdout
    engine = create_engine(url)
    after = _snapshot(engine)
    new_tables = set(after) - set(before)
    assert len(new_tables) >= 40, sorted(new_tables)
    for name in new_tables:
        assert after[name][1] == 0, f"new table {name} not empty"
    assert "sim_accounts" in new_tables
    assert "quant2_coverage_expansion_plans" in new_tables
    engine.dispose()


def test_rehearsal_sim_owner_refusal_no_half_migration(tmp_path):
    """Staged upgrade: rows written into sim_accounts between 0028 and
    0029 (app running mid-upgrade) refuse 0029 fail-closed. Version
    stays 0028, owner column absent, row intact; after explicit
    cleanup the upgrade completes. A single 0011->head run cannot hit
    this: sim_accounts is created empty inside the same run."""
    url = _sqlite_url(tmp_path)
    engine = _build_0011(url)
    engine.dispose()
    assert _alembic(url, "upgrade",
                    "0028_quant2_s09_sim_ledger").returncode == 0
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO sim_accounts (id, name, initial_cash_cny, "
            "created_at) VALUES ('sim-1', 'synthetic', 100000, "
            "'2026-12-25 00:00:00')"))
    engine.dispose()
    r = _alembic(url, "upgrade", "head")
    assert r.returncode != 0
    assert "refusing upgrade" in (r.stderr + r.stdout)
    engine = create_engine(url)
    assert _version(engine) == "0028_quant2_s09_sim_ledger"
    cols = [c["name"] for c in inspect(engine).get_columns(
        "sim_accounts")]
    assert "owner_user_id" not in cols
    with engine.connect() as conn:
        assert conn.execute(text(
            "SELECT COUNT(*) FROM sim_accounts")).scalar() == 1
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM sim_accounts"))
    engine.dispose()
    assert _alembic(url, "upgrade", "head").returncode == 0
    engine = create_engine(url)
    assert _version(engine) == HEAD_REV
    cols = {c["name"]: c for c in inspect(engine).get_columns(
        "sim_accounts")}
    assert cols["owner_user_id"]["nullable"] is False
    engine.dispose()


def test_rehearsal_nonempty_downgrade_blocked(tmp_path):
    url = _sqlite_url(tmp_path)
    engine = _build_0011(url)
    engine.dispose()
    assert _alembic(url, "upgrade", "head").returncode == 0
    engine = create_engine(url)
    md = MetaData()
    md.reflect(bind=engine, only=["quant2_observation_log"])
    tbl = md.tables["quant2_observation_log"]
    with engine.begin() as conn:
        conn.execute(tbl.insert().values(**_fill(tbl, {
            "id": "obs-1", "domain": "fund_nav",
            "content_hash": "a" * 64, "change_kind": "NEW"})))
    engine.dispose()
    r = _alembic(url, "downgrade", BASE_REV)
    assert r.returncode != 0, "non-empty downgrade must be blocked"
    engine = create_engine(url)
    assert _version(engine) != BASE_REV
    engine.dispose()


def test_rehearsal_empty_downgrade_back_to_0011(tmp_path):
    """Rollback rehearsal: with no rows in post-0011 tables, downgrade
    head->0011 succeeds and stock rows survive both directions."""
    url = _sqlite_url(tmp_path)
    engine = _build_0011(url)
    before = _snapshot(engine)
    engine.dispose()
    assert _alembic(url, "upgrade", "head").returncode == 0
    r = _alembic(url, "downgrade", BASE_REV)
    assert r.returncode == 0, r.stderr[-2000:]
    engine = create_engine(url)
    assert _version(engine) == BASE_REV
    after = _snapshot(engine)
    assert set(after) == set(before)
    _assert_preserved(before, after)
    engine.dispose()


# ---------------------------------------------------------------- pg

def test_rehearsal_pg_upgrade_0011_to_head_preserves_stock():
    """Authoritative PG rehearsal in an isolated schema on the Docker
    PG test server. Locally skipped without D02B06_PG_TEST_URL; in
    Docker acceptance the URL is mandatory (no silent fallback)."""
    env_url = os.environ.get("D02B06_PG_TEST_URL")
    if os.environ.get("D02BC02_DOCKER_ACCEPTANCE") == "1" and not env_url:
        raise AssertionError(
            "D02B06_PG_TEST_URL required in Docker acceptance")
    if not env_url:
        pytest.skip("BLOCKED locally: D02B06_PG_TEST_URL not set; "
                    "Docker PG node is authoritative")
    schema = f"rehearsal_{uuid.uuid4().hex[:12]}"
    admin = create_engine(env_url)
    with admin.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    sep = "&" if "?" in env_url else "?"
    url = (f"{env_url}{sep}options="
           f"-csearch_path%3D{schema}")
    try:
        engine = _build_0011(url)
        before = _snapshot(engine)
        engine.dispose()
        r = _alembic(url, "upgrade", "head")
        assert r.returncode == 0, r.stderr[-2000:]
        engine = create_engine(url)
        assert _version(engine) == HEAD_REV
        after = _snapshot(engine)
        _assert_preserved(before, after)
        for name in set(after) - set(before):
            assert after[name][1] == 0, f"new table {name} not empty"
        engine.dispose()
    finally:
        with admin.begin() as conn:
            conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        admin.dispose()
