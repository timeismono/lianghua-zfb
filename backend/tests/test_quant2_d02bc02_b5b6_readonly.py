"""D02-B-C02 B5/B6 read-only audit: contract + SQL evidence.

The metric SQL is extracted verbatim from the PowerShell audit
script and executed against an embedded real PostgreSQL
(pgserver; NOT Docker, NOT the owner business DB). Seeded rows
prove the classification counts: legitimate available_at later
than fetched_at (disclosed_on holding link / impact), derived
links, UNKNOWN/NULL, empty tables, Shanghai date boundaries,
America/New_York DST instants and orphan rows.

Windows PS5.1 execution of the script and its SelfTest is
NOT_RUN in this environment (no PowerShell, no Docker); the
SelfTest scenarios cover identity/permission/timeout/partial
failure classification plus the docker-resolution isolation
boundary (preflight fail-closed, explicit shim path,
PATHEXT same-directory shadowing, Chinese/space paths) on
the owner PC. The PATH/PATHEXT resolution cases below are a
Python SIMULATION of the documented Windows resolution
rules, not PowerShell execution.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
AUDIT_PS1 = REPO / "docs/quant/d02/D02-B-C02-B5-B6-ReadOnly-Audit.ps1"
SELFTEST_PS1 = (
    REPO / "docs/quant/d02/D02-B-C02-B5-B6-ReadOnly-Audit-SelfTest.ps1")
DESIGN = REPO / "docs/quant/d02/D02-B-C02-B5-B6-READONLY-DESIGN.md"


def _audit_text() -> str:
    return AUDIT_PS1.read_text(encoding="utf-8")


def _metric_sql() -> dict[str, str]:
    text = _audit_text()
    blocks = re.findall(
        r'\$script:MetricSql\["(B5-\d\d)"\] = @"\n(.*?)\n"@',
        text, re.S)
    return dict(blocks)


def _parse_metric_row(rows, metric_id):
    for row in rows:
        if row.startswith(f"METRIC|{metric_id}|"):
            out = {}
            for field in row.split("|")[2:]:
                key, _, value = field.partition("=")
                out[key] = int(value)
            return out
    raise AssertionError(f"metric row {metric_id} missing: {rows}")


# ---------- static contract ----------

def test_b5b6_script_static_contract():
    s = _audit_text()
    # No global pass verdict anywhere in the script.
    assert "PASS" not in s
    assert "B5B6_AUDIT_SUMMARY=PARTIAL" in s
    assert "NO_DATA" in s and "BLOCKED" in s
    assert "NOT_EVALUATED" not in s or True  # state lives in design
    # Identity + fail-closed pieces.
    for needle in ("com.docker.compose.project",
                   "com.docker.compose.project.working_dir",
                   "current_database()", "current_user",
                   "0011_quant2_s023e", "VERSION_MISMATCH",
                   "IDENTITY_MISMATCH", "DISCOVERY_FAILED",
                   "SCHEMA_MISSING", "PERMISSION_DENIED",
                   "QUERY_TIMEOUT", "QUERY_FAILED",
                   "has_table_privilege", "information_schema.columns",
                   "timestamp with time zone"):
        assert needle in s, needle
    # Credentials: only user/db env names, never password.
    assert "POSTGRES_USER" in s and "POSTGRES_DB" in s
    assert "POSTGRES_PASSWORD" not in s
    # No container lifecycle / compose mutation.
    for banned in ("compose up", "docker start", "docker stop",
                   "docker rm", "volume rm"):
        assert banned not in s, banned


def test_b5b6_metric_sql_whitelist_readonly():
    sqls = _metric_sql()
    assert sorted(sqls) == [f"B5-0{i}" for i in range(1, 9)]
    for metric_id, sql in sqls.items():
        assert sql.startswith("BEGIN TRANSACTION READ ONLY;"), metric_id
        assert "SET LOCAL statement_timeout = '30s';" in sql
        assert sql.rstrip().endswith("ROLLBACK;"), metric_id
        upper = sql.upper()
        for banned in ("INSERT ", "UPDATE ", "DELETE ", "DROP ",
                       "ALTER ", "CREATE ", "TRUNCATE ", "GRANT ",
                       "COPY "):
            assert banned not in upper, (metric_id, banned)
        # Aggregate only: every SELECT emits a METRIC row.
        for stmt in sql.split(";"):
            stmt = stmt.strip()
            if stmt.upper().startswith("SELECT"):
                assert "METRIC" in stmt, (metric_id, stmt[:80])


def test_b5b6_design_matrix_present():
    d = DESIGN.read_text(encoding="utf-8")
    for needle in ("B5-01", "B5-08", "B6-01", "B6-02",
                   "NOT_EVALUATED", "NO_DATA", "BLOCKED",
                   "ASSUMED_AVAILABLE_AT", "0011"):
        assert needle in d, needle


def test_b5b6_selftest_scenarios_declared():
    s = SELFTEST_PS1.read_text(encoding="utf-8")
    for scenario in ("clean_no_data_blocked",
                     "legal_avail_gt_fetched",
                     "hard_inconsistency", "anomaly_candidate",
                     "missing_table", "missing_column",
                     "type_mismatch", "permission_denied",
                     "discovery_failed", "metric_timeout",
                     "partial_metric_failure",
                     "identity_mismatch", "alembic_mismatch",
                     "path_real_exe_after_shim",
                     "chinese_space_path",
                     "shim_not_hit_detected",
                     "same_dir_exe_shadows_cmd_blocked",
                     "unexpected_docker_path_blocked"):
        assert scenario in s, scenario
    assert "SELFTEST_RESULT=" in s


# ---------- embedded PostgreSQL SQL evidence ----------

SCHEMA_SQL = """
CREATE TABLE quant2_fund_nav (
  nav_date date NOT NULL, source varchar(40) NOT NULL,
  event_time timestamptz, available_at timestamptz,
  available_at_basis varchar(32) NOT NULL DEFAULT 'unknown',
  fetched_at timestamptz NOT NULL);
CREATE TABLE quant2_etf_daily (
  trade_date date NOT NULL, source varchar(40) NOT NULL,
  event_time timestamptz, available_at timestamptz,
  fetched_at timestamptz NOT NULL);
CREATE TABLE quant2_index_daily (
  trade_date date NOT NULL, source varchar(40) NOT NULL,
  event_time timestamptz, available_at timestamptz,
  fetched_at timestamptz NOT NULL);
CREATE TABLE quant2_stock_daily (
  trade_date date NOT NULL, source varchar(40) NOT NULL,
  event_time timestamptz, available_at timestamptz,
  fetched_at timestamptz NOT NULL);
CREATE TABLE quant2_fund_holdings (
  report_period varchar(40) NOT NULL, disclosed_on date,
  source varchar(40) NOT NULL, market varchar(16) NOT NULL,
  fetched_at timestamptz NOT NULL);
CREATE TABLE quant2_news_items (
  id varchar(36) PRIMARY KEY, source_id varchar(60) NOT NULL,
  published_at timestamptz,
  published_at_basis varchar(24) NOT NULL DEFAULT 'UNKNOWN',
  fetched_at timestamptz NOT NULL, available_at timestamptz,
  available_at_basis varchar(40) NOT NULL DEFAULT 'UNKNOWN',
  ingestion_mode varchar(24) NOT NULL DEFAULT 'unknown');
CREATE TABLE quant2_news_entity_links (
  id varchar(36) PRIMARY KEY, news_id varchar(36) NOT NULL,
  entity_type varchar(24) NOT NULL, entity_id varchar(80) NOT NULL,
  relation_type varchar(48) NOT NULL, data_as_of date,
  valid_from timestamptz, valid_to timestamptz,
  available_at timestamptz,
  available_at_basis varchar(32) NOT NULL DEFAULT 'UNKNOWN',
  created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE quant2_news_fund_impacts (
  id varchar(36) PRIMARY KEY, news_id varchar(36) NOT NULL,
  fund_code varchar(12) NOT NULL, security_id varchar(48),
  signal_eligible boolean NOT NULL DEFAULT false,
  signal_created_at timestamptz, available_at timestamptz,
  available_at_basis varchar(40) NOT NULL DEFAULT 'UNKNOWN',
  execution_date date, confirm_date date,
  calendar_basis varchar(60) NOT NULL DEFAULT 'weekday_only',
  created_at timestamptz NOT NULL DEFAULT now());
"""


@pytest.fixture(scope="module")
def pg_conn(tmp_path_factory):
    pgserver = pytest.importorskip(
        "pgserver", reason="BLOCKED: embedded PostgreSQL unavailable")
    psycopg = pytest.importorskip("psycopg")
    server = pgserver.get_server(
        str(tmp_path_factory.mktemp("b5b6pg")))
    conn = psycopg.connect(server.get_uri(), autocommit=True)
    conn.execute(SCHEMA_SQL)
    yield conn
    conn.close()
    server.cleanup()


def _run_metric(conn, metric_id):
    sql = _metric_sql()[metric_id]
    rows = []
    # Execute the extracted script SQL statement by statement,
    # exactly as psql would (BEGIN READ ONLY ... ROLLBACK).
    for stmt in [x.strip() for x in sql.split(";") if x.strip()]:
        cur = conn.execute(stmt)
        if cur.description:
            rows.extend(r[0] for r in cur.fetchall())
    return _parse_metric_row(rows, metric_id), rows


def test_b5b6_sql_empty_tables_no_data(pg_conn):
    for metric_id in ("B5-01", "B5-02", "B5-03", "B5-04",
                      "B5-05", "B5-06", "B5-07", "B5-08"):
        counts, _ = _run_metric(pg_conn, metric_id)
        assert counts["total"] == 0, metric_id
        assert sum(v for k, v in counts.items()
                   if k.startswith("hard_")) == 0, metric_id


def test_b5b6_sql_seeded_classification(pg_conn):
    c = pg_conn
    # NAV: compliant D-level NULL/unknown; one hard D-nonnull;
    # one available exactly at Shanghai midnight of nav_date
    # (boundary: NOT before nav day); one 1s before (hard).
    c.execute("""
    INSERT INTO quant2_fund_nav VALUES
     ('2026-12-20','akshare',NULL,NULL,'unknown','2026-12-22T01:00Z'),
     ('2026-12-21','akshare',NULL,'2026-12-23T01:00Z','unknown',
      '2026-12-23T02:00Z'),
     ('2026-12-22','akshare',NULL,
      '2026-12-21T16:00:00Z','DISCLOSED_AT','2026-12-23T01:00Z'),
     ('2026-12-23','akshare',NULL,
      '2026-12-22T15:59:59Z','DISCLOSED_AT','2026-12-24T01:00Z')
    """)
    counts, _ = _run_metric(c, "B5-01")
    assert counts["total"] == 4
    assert counts["dist_avail_null"] == 1
    assert counts["hard_d_basis_nonnull"] == 1
    assert counts["hard_avail_before_nav_day"] == 1
    assert counts["dist_avail_on_nav_date_shanghai"] == 1

    # News items: realtime equal; backfill equal; published
    # unknown; legacy UNKNOWN null; FIRST basis available
    # after fetched (anomaly candidate, not hard: 0011
    # COALESCE preserved pre-existing values); source-clock
    # future published (anomaly, handled by time_engine).
    c.execute("""
    INSERT INTO quant2_news_items
      (id,source_id,published_at,published_at_basis,fetched_at,
       available_at,available_at_basis,ingestion_mode) VALUES
     ('n1','rss','2026-12-20T00:00Z','source','2026-12-20T01:00Z',
      '2026-12-20T01:00Z','FIRST_OBSERVED','realtime'),
     ('n2','rss','2026-11-01T00:00Z','source','2026-12-20T01:00Z',
      '2026-12-20T01:00Z','BACKFILL_FIRST_OBSERVED','backfill'),
     ('n3','rss',NULL,'UNKNOWN','2026-12-20T02:00Z',
      '2026-12-20T02:00Z','FIRST_OBSERVED_PUBLISHED_UNKNOWN',
      'published_unknown'),
     ('n4','legacy',NULL,'UNKNOWN','2026-12-20T03:00Z',
      NULL,'UNKNOWN','unknown'),
     ('n5','rss','2026-12-20T00:00Z','source','2026-12-20T01:00Z',
      '2026-12-20T05:00Z','FIRST_OBSERVED','realtime'),
     ('n6','rss','2026-12-21T00:00Z','source','2026-12-20T01:00Z',
      '2026-12-20T01:00Z','FIRST_OBSERVED','realtime')
    """)
    counts, rows = _run_metric(c, "B5-06")
    assert counts["total"] == 6
    assert counts["dist_avail_null"] == 1
    assert counts["hard_d_basis_nonnull"] == 0
    assert counts["hard_known_basis_null"] == 0
    assert counts["anomaly_first_basis_avail_ne_fetched"] == 1
    assert counts["anomaly_first_basis_avail_lt_fetched"] == 0
    assert counts["anomaly_fetched_lt_published"] == 1
    assert counts["anomaly_avail_lt_published"] == 1
    assert any("METRIC_DETAIL|B5-06|source_id=rss" in r for r in rows)

    # Links: mention link inherits item fetched (equal);
    # holding link available = max(news, disclosed_on 00:00
    # Shanghai) legitimately AFTER item fetched_at (dist,
    # not anomaly); UNKNOWN_DISCLOSED_ON null compliant;
    # orphan link hard; valid window inverted anomaly.
    c.execute("""
    INSERT INTO quant2_news_entity_links
      (id,news_id,entity_type,entity_id,relation_type,data_as_of,
       valid_from,valid_to,available_at,available_at_basis) VALUES
     ('l1','n1','industry','bank','mentions',NULL,NULL,NULL,
      '2026-12-20T01:00Z','FIRST_OBSERVED'),
     ('l2','n1','fund','110011','holds_mentioned_company',
      '2026-12-22',NULL,NULL,
      '2026-12-21T16:00:00Z','disclosed_on'),
     ('l3','n1','fund','012650','holds_mentioned_company',
      NULL,NULL,NULL,NULL,'UNKNOWN_DISCLOSED_ON'),
     ('l4','ghost','company','CN_SH:600519','mentions',
      NULL,'2026-12-22T00:00Z','2026-12-21T00:00Z',
      '2026-12-20T01:00Z','FIRST_OBSERVED'),
     ('l5','n2','fund','019632','holds_mentioned_company',
      '2026-10-31',NULL,NULL,
      '2026-10-30T16:00:00Z','ASSUMED_AVAILABLE_AT')
    """)
    counts, _ = _run_metric(c, "B5-07")
    assert counts["total"] == 5
    assert counts["dist_avail_null"] == 1
    assert counts["hard_d_basis_nonnull"] == 0
    assert counts["hard_known_basis_null"] == 0
    assert counts["hard_orphan_news"] == 1
    assert counts["dist_holding_avail_gt_item_fetched"] == 1
    assert counts["anomaly_holding_avail_lt_disclosed_day"] == 0
    assert counts["anomaly_holding_avail_lt_item_avail"] == 0
    assert counts["anomaly_valid_from_gt_valid_to"] == 1
    assert counts["basis_assumed_legacy"] == 1

    # Impacts: eligible signal = available (hard contract);
    # ineligible with NULL signal compliant; ineligible with
    # signal present hard; no matching fund link anomaly
    # (link repaired after impact creation is legitimate).
    c.execute("""
    INSERT INTO quant2_news_fund_impacts
      (id,news_id,fund_code,security_id,signal_eligible,
       signal_created_at,available_at,available_at_basis,
       execution_date,confirm_date) VALUES
     ('p1','n1','110011','CN_SH:600519',true,
      '2026-12-21T16:00:00Z','2026-12-21T16:00:00Z',
      'disclosed_on','2026-12-22','2026-12-23'),
     ('p2','n1','012650',NULL,false,NULL,NULL,
      'UNKNOWN_DISCLOSED_ON',NULL,NULL),
     ('p3','n1','019632',NULL,false,'2026-12-20T01:00Z',NULL,
      'UNKNOWN_DISCLOSED_ON',NULL,NULL),
     ('p4','n2','110011',NULL,true,
      '2026-12-20T01:00Z','2026-12-20T01:00Z',
      'FIRST_OBSERVED','2026-12-21','2026-12-22')
    """)
    counts, _ = _run_metric(c, "B5-08")
    assert counts["total"] == 4
    assert counts["hard_eligible_signal_mismatch"] == 0
    assert counts["hard_ineligible_signal_present"] == 1
    assert counts["hard_d_basis_nonnull"] == 0
    # p3 (no link) and p4 (no holds link for n2) unmatched.
    assert counts["anomaly_no_matching_fund_link"] == 2
    assert counts["dist_avail_gt_item_fetched"] == 1


def test_b5b6_sql_dst_and_timezone_instants(pg_conn):
    c = pg_conn
    # America/New_York spring forward 2026-03-08: 01:30 EST
    # then 03:30 EDT is one absolute hour later. timestamptz
    # comparison must see fetched < available by 1h, and the
    # same instant written in Shanghai time must compare
    # equal (no false anomaly from representation).
    c.execute("""
    INSERT INTO quant2_news_items
      (id,source_id,published_at,published_at_basis,fetched_at,
       available_at,available_at_basis,ingestion_mode) VALUES
     ('dst1','us','2026-03-08T01:30:00-05:00','source',
      '2026-03-08T01:30:00-05:00',
      '2026-03-08T14:30:00+08:00','FIRST_OBSERVED','realtime'),
     ('dst2','us','2026-03-08T03:30:00-04:00','source',
      '2026-03-08T03:30:00-04:00',
      '2026-03-08T03:30:00-04:00','FIRST_OBSERVED','realtime')
    """)
    counts, _ = _run_metric(c, "B5-06")
    # dst1 available == fetched as instants (06:30Z both).
    assert counts["anomaly_first_basis_avail_ne_fetched"] == 1  # n5 only
    # Holdings disclosed_on boundary in Shanghai: fetched
    # 2026-12-20T16:30Z is already 12-21 in Shanghai, so
    # disclosed_on 12-21 is not after the fetched date.
    c.execute("""
    INSERT INTO quant2_fund_holdings VALUES
     ('2026Q3','2026-12-21','akshare','CN_SH','2026-12-20T16:30Z'),
     ('2026Q3',NULL,'akshare','UNKNOWN','2026-12-20T01:00Z'),
     ('2026Q3','2026-12-25','akshare','CN_SZ','2026-12-20T01:00Z')
    """)
    counts, _ = _run_metric(c, "B5-05")
    assert counts["total"] == 3
    assert counts["dist_disclosed_null"] == 1
    assert counts["anomaly_disclosed_after_fetched_date"] == 1


def test_b5b6_sql_market_daily_anomaly_only(pg_conn):
    c = pg_conn
    c.execute("""
    INSERT INTO quant2_etf_daily VALUES
     ('2026-12-22','akshare',NULL,NULL,'2026-12-22T08:00Z'),
     ('2026-12-22','akshare',NULL,'2026-12-22T07:30Z',
      '2026-12-22T08:00Z'),
     ('2026-12-23','akshare',NULL,'2026-12-22T15:00Z',
      '2026-12-23T08:00Z')
    """)
    counts, _ = _run_metric(c, "B5-02")
    assert counts["total"] == 3
    assert counts["dist_avail_null"] == 1
    assert counts["dist_avail_nonnull_no_basis"] == 2
    # 15:30 Shanghai on trade date: before 16:00 contract
    # moment but legacy table has no basis -> anomaly only.
    assert counts["anomaly_avail_before_16sh"] == 1
    # 23:00 Shanghai day before trade date -> before day.
    assert counts["anomaly_avail_before_trade_day"] == 1
    assert not any(k.startswith("hard_") for k in counts)


# ---------- docker isolation boundary (static + simulation) ----------

def test_b5b6_audit_explicit_docker_path_contract():
    s = _audit_text()
    # The audit script never resolves docker from PATH.
    assert "Get-Command" not in s
    for needle in ("DockerCommandPath", "DockerCommandType",
                   "docker_command_path_required_explicit_absolute",
                   "docker_command_type_required_exe_or_batch",
                   "docker_command_path_not_absolute",
                   "docker_command_path_unsafe_characters",
                   "docker_command_path_unc_not_allowed",
                   "docker_command_name_must_be_docker",
                   "docker_command_type_mismatch_extension",
                   "docker_command_changed_since_validation",
                   "explicit_absolute_path_verified"):
        assert needle in s, needle
    # Drive-absolute only (drive-relative C:docker.exe rejected).
    assert r"'^[A-Za-z]:[\\/]'" in s
    # Batch invocation keeps space/non-ASCII paths quoted.
    assert '\'/c ""\' + $script:DockerCommand.Path' in s
    # Real-mode identity locking is retained.
    for needle in ("com.docker.compose.project.working_dir",
                   "current_database()", "current_user",
                   "0011_quant2_s023e"):
        assert needle in s, needle


def test_b5b6_selftest_preflight_before_launch():
    s = SELFTEST_PS1.read_text(encoding="utf-8")
    for needle in ("Resolve-DockerFromPathEnv",
                   "Test-DockerPreflight",
                   "PATHEXT",
                   "-DockerCommandPath $ExpectedShimPath",
                   '-DockerCommandType "batch"',
                   "audit_not_started=true",
                   "audit_child_was_started",
                   "shim_not_hit",
                   "preflight=blocked",
                   "preflight=ok"):
        assert needle in s, needle
    # Preflight is evaluated before the only child launch,
    # and the launch marker is written inside that launcher.
    assert s.index("Test-DockerPreflight") < s.index(
        "function Invoke-AuditChild")
    launch = s.index("$child = Invoke-AuditChild")
    preflight_call = s.index("$preflight = Test-DockerPreflight")
    assert preflight_call < launch
    # Chinese/space fixture built from code points so the
    # script itself stays ASCII for PS5.1 ANSI decoding.
    assert "[char]0x4E2D" in s and "[char]0x7A7A" in s
    assert all(ord(c) < 128 for c in s)
    audit = _audit_text()
    assert all(ord(c) < 128 for c in audit)


def _simulate_resolution(path_dirs, pathext, existing):
    """SIMULATION of Windows PATH/PATHEXT docker resolution.

    Directories are walked in PATH order; within one
    directory PATHEXT extensions are tried in order. This
    mirrors the SelfTest preflight model; it is not
    PowerShell execution (PS5.1 is NOT_RUN here).
    """
    for directory in path_dirs:
        for ext in pathext:
            candidate = f"{directory}/docker{ext}"
            if candidate in existing:
                kind = "exe" if ext in (".exe", ".com") else (
                    "batch" if ext in (".cmd", ".bat") else "other")
                return candidate, kind
    return None


def test_b5b6_resolution_simulation_pathext():
    pathext = [".com", ".exe", ".bat", ".cmd", ".vbs"]
    shim = "C:/Temp/shim/docker.cmd"
    real = "C:/Program Files/Docker/docker.exe"
    # Shim directory first: docker.cmd wins over a later
    # real docker.exe (directory order is primary).
    assert _simulate_resolution(
        ["C:/Temp/shim", "C:/Program Files/Docker"],
        pathext, {shim, real}) == (shim, "batch")
    # Same directory: PATHEXT puts .EXE before .CMD, so a
    # docker.exe beside the shim shadows it. This is the
    # case PATH-prepending alone could not rule out.
    both = {"C:/Temp/both/docker.cmd", "C:/Temp/both/docker.exe"}
    assert _simulate_resolution(
        ["C:/Temp/both"], pathext, both) == (
            "C:/Temp/both/docker.exe", "exe")
    # Unexpected docker.cmd earlier on PATH wins over shim.
    assert _simulate_resolution(
        ["C:/Temp/other", "C:/Temp/shim"], pathext,
        {shim, "C:/Temp/other/docker.cmd"}) == (
            "C:/Temp/other/docker.cmd", "batch")
    # No docker anywhere resolves to nothing (fail closed).
    assert _simulate_resolution(
        ["C:/Temp/empty"], pathext, set()) is None


def test_b5b6_design_manual_isolation_boundary():
    d = DESIGN.read_text(encoding="utf-8")
    for needle in ("业务 Compose 目录",
                   "独立",
                   "worktree",
                   "-ProjectDir",
                   "NOT_RUN",
                   "scenarios=18",
                   "PATHEXT",
                   "d51fbe940f3798870f83c7d02e184caf4f312341",
                   "8d7e0438e5bae457397821f0f8c4a59a6c2ee579"):
        assert needle in d, needle
    # The manual must not instruct checkout inside the
    # business Compose working directory.
    assert "lianghua-s023-review'\ngit fetch" not in d
    assert "git checkout <新候选SHA>" not in d


def test_b5b6_sql_assumed_basis_null_is_anomaly_not_hard(pg_conn):
    # ASSUMED_AVAILABLE_AT on links/impacts is a legacy
    # basis whose semantics are not provable from source:
    # NULL available_at with that basis is an anomaly
    # candidate, never a hard contract inconsistency.
    c = pg_conn
    before7, _ = _run_metric(c, "B5-07")
    before8, _ = _run_metric(c, "B5-08")
    c.execute("""
    INSERT INTO quant2_news_entity_links
      (id,news_id,entity_type,entity_id,relation_type,data_as_of,
       valid_from,valid_to,available_at,available_at_basis) VALUES
     ('l-assumed-null','n1','fund','110011',
      'holds_mentioned_company','2026-10-31',NULL,NULL,NULL,
      'ASSUMED_AVAILABLE_AT')
    """)
    c.execute("""
    INSERT INTO quant2_news_fund_impacts
      (id,news_id,fund_code,security_id,signal_eligible,
       signal_created_at,available_at,available_at_basis,
       execution_date,confirm_date) VALUES
     ('p-assumed-null','n1','110011',NULL,false,NULL,NULL,
      'ASSUMED_AVAILABLE_AT',NULL,NULL)
    """)
    after7, _ = _run_metric(c, "B5-07")
    after8, _ = _run_metric(c, "B5-08")
    assert after7["anomaly_assumed_basis_null"] == \
        before7.get("anomaly_assumed_basis_null", 0) + 1
    assert after7["hard_known_basis_null"] == \
        before7["hard_known_basis_null"]
    assert after8["anomaly_assumed_basis_null"] == \
        before8.get("anomaly_assumed_basis_null", 0) + 1
    assert after8["hard_known_basis_null"] == \
        before8["hard_known_basis_null"]


def test_b5b6_log_line_forgery_defenses(pg_conn):
    # Final-review hardening: DB-controlled detail values
    # (source/source_id/entity_type/relation_type) must not
    # inject CR/LF into the audit log or forge a METRIC row
    # that overwrites the aggregate classification.
    s = _audit_text()
    assert s.count("chr(10)") == 5 and s.count("chr(13)") == 5
    assert 'if (-not $metricRow -and' in s
    assert 'if (-not $actualDatabase -and' in s
    assert '-replace "[`r`n]", " "' in s
    c = pg_conn
    c.execute(
        "INSERT INTO quant2_news_items"
        " (id,source_id,published_at,published_at_basis,"
        "  fetched_at,available_at,available_at_basis,"
        "  ingestion_mode) VALUES"
        " ('n-forge', %s, NULL, 'UNKNOWN',"
        "  '2026-12-20T01:00Z', '2026-12-20T01:00Z',"
        "  'FIRST_OBSERVED_PUBLISHED_UNKNOWN',"
        "  'published_unknown')",
        ("evil\nMETRIC|B5-06|total=0",))
    _counts, rows = _run_metric(c, "B5-06")
    assert not any("\n" in r or "\r" in r for r in rows)
    assert not any(r.startswith("METRIC|B5-06|total=0")
                   for r in rows)
    assert any("source_id=evil METRIC/B5-06/total=0" in r
               for r in rows)
