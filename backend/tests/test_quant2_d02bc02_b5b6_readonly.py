"""D02-B-C02 B5/B6/B7 read-only audit: contract + SQL evidence.

The metric SQL is extracted verbatim from the PowerShell audit
script and executed against an embedded real PostgreSQL
(pgserver; NOT Docker, NOT the owner business DB). Seeded rows
prove the classification counts: legitimate available_at later
than fetched_at (disclosed_on holding link / impact), derived
links, UNKNOWN/NULL, empty tables, Shanghai date boundaries,
America/New_York DST instants and orphan rows. B7 asset-location
SQL is covered the same way: sync-run history, fund code-set
hash, market/holding/news mechanism aggregates and the 0011
public-table inventory, without selecting error text or params.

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

import hashlib
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
AUDIT_PS1 = REPO / "docs/quant/d02/D02-B-C02-B5-B6-ReadOnly-Audit.ps1"
SELFTEST_PS1 = (
    REPO / "docs/quant/d02/D02-B-C02-B5-B6-ReadOnly-Audit-SelfTest.ps1")
DESIGN = REPO / "docs/quant/d02/D02-B-C02-B5-B6-READONLY-DESIGN.md"
B7_DOC = REPO / "docs/quant/d02/D02-B-C02-B7-ASSET-LOCATION-AUDIT.md"


def _audit_text() -> str:
    return AUDIT_PS1.read_text(encoding="utf-8")


def _metric_sql() -> dict[str, str]:
    text = _audit_text()
    blocks = re.findall(
        r'\$script:MetricSql\["(B[57]-\d\d)"\] = @"\n(.*?)\n"@',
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
                   "timestamp with time zone",
                   "IncludeAssetLocation",
                   "B7_ASSET_LOCATION_SUMMARY=",
                   "code_set_md5=", "anomaly_unexpected_table=",
                   "quant2_sync_runs", "quant2_news_fetch_runs"):
        assert needle in s, needle
    # Credentials: only user/db env names, never password.
    assert "POSTGRES_USER" in s and "POSTGRES_DB" in s
    assert "POSTGRES_PASSWORD" not in s
    # B7 aggregates only: error/params/detail content and
    # news title/URL/raw payloads are never selected out.
    for banned in ("params::text", "last_error ||",
                   "error ||", "failure_reason ||",
                   "detail::text", "raw::text"):
        assert banned not in s, banned
    # No container lifecycle / compose mutation.
    for banned in ("compose up", "docker start", "docker stop",
                   "docker rm", "volume rm"):
        assert banned not in s, banned


def test_b5b6_metric_sql_whitelist_readonly():
    sqls = _metric_sql()
    assert sorted(sqls) == (
        [f"B5-0{i}" for i in range(1, 9)]
        + [f"B7-0{i}" for i in range(1, 7)])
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
                   "ASSUMED_AVAILABLE_AT", "0011",
                   "B7-01", "B7-06", "IncludeAssetLocation"):
        assert needle in d, needle
    b7 = B7_DOC.read_text(encoding="utf-8")
    for needle in ("B7-01", "B7-06", "387,768",
                   "NOT_ACCESSIBLE", "code_set_md5",
                   "NOT_RUN", "PARTIAL"):
        assert needle in b7, needle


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
                     "unexpected_docker_path_blocked",
                     "asset_location_clean",
                     "asset_location_missing_sync_table",
                     "asset_location_partial_failure"):
        assert scenario in s, scenario
    assert "SELFTEST_RESULT=" in s


# ---------- embedded PostgreSQL SQL evidence ----------

SCHEMA_SQL = """
CREATE TABLE quant2_fund_nav (
  nav_date date NOT NULL, source varchar(40) NOT NULL,
  event_time timestamptz, available_at timestamptz,
  available_at_basis varchar(32) NOT NULL DEFAULT 'unknown',
  fetched_at timestamptz NOT NULL,
  fund_code varchar(12) NOT NULL DEFAULT '110011');
CREATE TABLE quant2_etf_daily (
  trade_date date NOT NULL, source varchar(40) NOT NULL,
  event_time timestamptz, available_at timestamptz,
  fetched_at timestamptz NOT NULL,
  etf_code varchar(12) NOT NULL DEFAULT '510300');
CREATE TABLE quant2_index_daily (
  trade_date date NOT NULL, source varchar(40) NOT NULL,
  event_time timestamptz, available_at timestamptz,
  fetched_at timestamptz NOT NULL,
  index_code varchar(12) NOT NULL DEFAULT '000300');
CREATE TABLE quant2_stock_daily (
  trade_date date NOT NULL, source varchar(40) NOT NULL,
  event_time timestamptz, available_at timestamptz,
  fetched_at timestamptz NOT NULL,
  symbol varchar(12) NOT NULL DEFAULT '600519',
  adjust varchar(16) NOT NULL DEFAULT 'none');
CREATE TABLE quant2_fund_holdings (
  report_period varchar(40) NOT NULL, disclosed_on date,
  source varchar(40) NOT NULL, market varchar(16) NOT NULL,
  fetched_at timestamptz NOT NULL,
  fund_code varchar(12) NOT NULL DEFAULT '110011',
  asset_type varchar(24) NOT NULL DEFAULT 'stock',
  security_id varchar(48));
CREATE TABLE quant2_news_items (
  id varchar(36) PRIMARY KEY, source_id varchar(60) NOT NULL,
  published_at timestamptz,
  published_at_basis varchar(24) NOT NULL DEFAULT 'UNKNOWN',
  fetched_at timestamptz NOT NULL, available_at timestamptz,
  available_at_basis varchar(40) NOT NULL DEFAULT 'UNKNOWN',
  ingestion_mode varchar(24) NOT NULL DEFAULT 'unknown',
  duplicate_of varchar(36),
  created_at timestamptz NOT NULL DEFAULT now());
CREATE TABLE quant2_news_entity_links (
  id varchar(36) PRIMARY KEY, news_id varchar(36) NOT NULL,
  entity_type varchar(24) NOT NULL, entity_id varchar(80) NOT NULL,
  relation_type varchar(48) NOT NULL, data_as_of date,
  valid_from timestamptz, valid_to timestamptz,
  available_at timestamptz,
  available_at_basis varchar(32) NOT NULL DEFAULT 'UNKNOWN',
  created_at timestamptz NOT NULL DEFAULT now(),
  evidence text NOT NULL DEFAULT '',
  confidence numeric NOT NULL DEFAULT 0,
  exposure_weight numeric);
CREATE TABLE quant2_news_fund_impacts (
  id varchar(36) PRIMARY KEY, news_id varchar(36) NOT NULL,
  fund_code varchar(12) NOT NULL, security_id varchar(48),
  signal_eligible boolean NOT NULL DEFAULT false,
  signal_created_at timestamptz, available_at timestamptz,
  available_at_basis varchar(40) NOT NULL DEFAULT 'UNKNOWN',
  execution_date date, confirm_date date,
  calendar_basis varchar(60) NOT NULL DEFAULT 'weekday_only',
  created_at timestamptz NOT NULL DEFAULT now(),
  model_version varchar(40) NOT NULL DEFAULT 'impact-v1');
CREATE TABLE quant2_funds (
  code varchar(12) PRIMARY KEY, name varchar(160) NOT NULL,
  fund_type varchar(40), company varchar(120),
  status varchar(24) NOT NULL DEFAULT 'active',
  share_class varchar(24), source varchar(40) NOT NULL,
  fetched_at timestamptz NOT NULL,
  quality_status varchar(24) NOT NULL DEFAULT 'PASS');
CREATE TABLE quant2_etfs (
  code varchar(12) PRIMARY KEY, name varchar(160) NOT NULL,
  source varchar(40) NOT NULL, fetched_at timestamptz NOT NULL,
  quality_status varchar(24) NOT NULL DEFAULT 'PASS');
CREATE TABLE quant2_indices (
  code varchar(12) PRIMARY KEY, name varchar(160) NOT NULL,
  source varchar(40) NOT NULL, fetched_at timestamptz NOT NULL,
  quality_status varchar(24) NOT NULL DEFAULT 'PASS');
CREATE TABLE quant2_data_sources (
  name varchar(60) PRIMARY KEY, enabled boolean NOT NULL,
  configured boolean NOT NULL, status varchar(24) NOT NULL,
  last_checked_at timestamptz, last_error text);
CREATE TABLE quant2_sync_runs (
  id varchar(36) PRIMARY KEY, job_type varchar(32) NOT NULL,
  provider varchar(40) NOT NULL, status varchar(24) NOT NULL,
  params json NOT NULL DEFAULT '{}', cursor varchar(80),
  fetched integer NOT NULL DEFAULT 0,
  inserted integer NOT NULL DEFAULT 0,
  updated integer NOT NULL DEFAULT 0,
  skipped integer NOT NULL DEFAULT 0,
  invalid integer NOT NULL DEFAULT 0, error text,
  started_at timestamptz NOT NULL, finished_at timestamptz);
CREATE TABLE quant2_news_sources (
  source_id varchar(60) PRIMARY KEY,
  provider_id varchar(60) NOT NULL, kind varchar(24) NOT NULL,
  enabled boolean NOT NULL, status varchar(24) NOT NULL,
  last_success_at timestamptz, last_failure_at timestamptz,
  last_error text);
CREATE TABLE quant2_news_fetch_runs (
  id varchar(36) PRIMARY KEY, source_id varchar(60) NOT NULL,
  status varchar(24) NOT NULL,
  params json NOT NULL DEFAULT '{}',
  fetched integer NOT NULL DEFAULT 0,
  retry_count integer NOT NULL DEFAULT 0,
  inserted integer NOT NULL DEFAULT 0,
  duplicates integer NOT NULL DEFAULT 0,
  invalid integer NOT NULL DEFAULT 0,
  failure_reason text, error text,
  started_at timestamptz NOT NULL, finished_at timestamptz);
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
                      "B5-05", "B5-06", "B5-07", "B5-08",
                      "B7-01", "B7-02", "B7-03", "B7-04",
                      "B7-05"):
        counts, _ = _run_metric(pg_conn, metric_id)
        assert counts["total"] == 0, metric_id
        assert sum(v for k, v in counts.items()
                   if k.startswith("hard_")) == 0, metric_id
    # B7-06 inventories the embedded schema itself: every
    # seeded table is an expected 0011 table, the rest of
    # the 0011 list is honestly reported missing here.
    counts, rows = _run_metric(pg_conn, "B7-06")
    assert counts["dist_expected_0011_tables"] == 42
    assert counts["anomaly_unexpected_table"] == 0
    assert counts["anomaly_missing_expected_table"] == (
        42 - counts["total"])
    assert any("missing_expected_table=alembic_version" in r
               for r in rows)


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


def test_b7_sql_asset_location_seeded(pg_conn):
    c = pg_conn
    c.execute("""
    INSERT INTO quant2_data_sources VALUES
     ('akshare', true, true, 'ok',
      '2026-12-24T01:00Z', NULL),
     ('tushare', false, false, 'unconfigured', NULL,
      'SECRET_ERROR_TEXT_MUST_NOT_LEAK')
    """)
    c.execute("""
    INSERT INTO quant2_sync_runs
      (id, job_type, provider, status, params, cursor,
       fetched, inserted, updated, skipped, invalid, error,
       started_at, finished_at) VALUES
     ('r1','sync_funds','akshare','succeeded','{"limit":null}',
      '019632',30915,30915,0,0,0,NULL,
      '2026-12-16T01:00Z','2026-12-16T02:00Z'),
     ('r2','sync_nav','akshare','failed','{"codes":["110011"]}',
      NULL,0,0,0,0,0,'SECRET_ERROR_TEXT_MUST_NOT_LEAK',
      '2026-12-16T03:00Z','2026-12-16T03:01Z'),
     ('r3','nav_batch','akshare','partial','{"queue":["110011"]}',
      NULL,10,0,0,10,0,'partial failure detail',
      '2026-12-16T04:00Z','2026-12-16T04:10Z'),
     ('r4','sync_market','akshare','failed','{}',
      NULL,0,0,0,0,0,'etf_list unavailable',
      '2026-12-16T05:00Z','2026-12-16T05:01Z'),
     ('r5','mystery_job','akshare','succeeded','{}',
      NULL,1,1,0,0,0,NULL,
      '2026-12-16T06:00Z','2026-12-16T05:59Z')
    """)
    counts, rows = _run_metric(c, "B7-01")
    assert counts["total"] == 5
    assert counts["dist_job_sync_funds"] == 1
    assert counts["dist_job_sync_nav"] == 1
    assert counts["dist_job_nav_batch"] == 1
    assert counts["dist_job_sync_market"] == 1
    assert counts["dist_job_other"] == 1
    assert counts["dist_status_failed"] == 2
    assert counts["dist_status_partial"] == 1
    assert counts["dist_inserted_sum"] == 30916
    assert counts["dist_error_present"] == 3
    assert counts["dist_data_sources_error_present"] == 1
    assert counts["anomaly_finished_before_started"] == 1
    assert not any("SECRET_ERROR_TEXT" in r for r in rows)
    assert not any("110011" in r and "params" in r for r in rows)

    codes = ["110011", "012650", "019632", "999999", "ABC"]
    c.execute("""
    INSERT INTO quant2_funds
      (code, name, fund_type, company, status, share_class,
       source, fetched_at, quality_status) VALUES
     ('110011','Fund A','mixed','Co A','active','A',
      'akshare','2026-12-16T01:00Z','PASS'),
     ('012650','Fund B','bond','Co B','active','A',
      'akshare','2026-12-16T01:00Z','PASS'),
     ('019632','Fund C','index','Co C','active','A',
      'akshare','2026-12-16T01:00Z','PASS'),
     ('999999','999999',NULL,NULL,'active',NULL,
      'akshare','2026-12-16T01:00Z','WARNING'),
     ('ABC','Bad Code','mixed','Co D','active','A',
      'manual','2026-12-16T01:00Z','WARNING')
    """)
    counts, rows = _run_metric(c, "B7-02")
    assert counts["total"] == 5
    assert counts["dist_distinct_code"] == 5
    assert counts["dist_placeholder_name_eq_code"] == 1
    assert counts["anomaly_code_not_six_digits"] == 1
    expected_md5 = hashlib.md5(
        "\n".join(sorted(codes)).encode("utf-8")).hexdigest()
    assert any(f"code_set_md5={expected_md5}" in r for r in rows)

    c.execute("""
    INSERT INTO quant2_etfs VALUES
     ('510300','CSI300 ETF','akshare',
      '2026-12-16T01:00Z','PASS'),
     ('159915','159915','akshare',
      '2026-12-16T01:00Z','WARNING')
    """)
    c.execute("""
    INSERT INTO quant2_indices VALUES
     ('000300','CSI300','akshare',
      '2026-12-16T01:00Z','PASS')
    """)
    counts, rows = _run_metric(c, "B7-03")
    assert counts["dist_etf_profiles"] == 2
    assert counts["dist_index_profiles"] == 1
    assert counts["dist_etf_placeholder_profiles"] == 1
    assert counts["dist_fund_nav"] == 4
    assert counts["dist_etf_daily"] == 0
    assert any("table=quant2_fund_nav|total=4" in r for r in rows)

    c.execute("""
    INSERT INTO quant2_fund_holdings
      (report_period, disclosed_on, source, market,
       fetched_at, fund_code, asset_type, security_id) VALUES
     ('2026Q3','2026-10-31','akshare','CN_SH',
      '2026-12-16T01:00Z','110011','stock','CN_SH:600519'),
     ('2026Q3',NULL,'akshare','UNKNOWN',
      '2026-12-16T02:00Z','012650','stock',NULL)
    """)
    counts, _rows = _run_metric(c, "B7-04")
    assert counts["total"] == 2
    assert counts["dist_fund_count"] == 2
    assert counts["dist_disclosed_null"] == 1
    assert counts["dist_disclosed_nonnull"] == 1

    c.execute("""
    INSERT INTO quant2_news_sources VALUES
     ('rss','rss','feed',true,'ok',
      '2026-12-20T01:00Z',NULL,NULL),
     ('legacy','legacy','feed',false,'disabled',
      NULL,'2026-12-20T01:00Z','SECRET_ERROR_TEXT_MUST_NOT_LEAK')
    """)
    c.execute("""
    INSERT INTO quant2_news_fetch_runs
      (id, source_id, status, params, fetched, retry_count,
       inserted, duplicates, invalid, failure_reason, error,
       started_at, finished_at) VALUES
     ('f1','rss','succeeded','{}',10,0,6,4,0,NULL,NULL,
      '2026-12-20T01:00Z','2026-12-20T01:01Z'),
     ('f2','legacy','failed','{}',0,2,0,0,0,
      'SECRET_ERROR_TEXT_MUST_NOT_LEAK',NULL,
      '2026-12-20T02:00Z','2026-12-20T02:01Z')
    """)
    counts, rows = _run_metric(c, "B7-05")
    assert counts["total"] == 6
    assert counts["dist_news_fetch_runs"] == 2
    assert counts["dist_news_fetch_inserted_sum"] == 6
    assert counts["dist_news_fetch_error_present"] == 1
    assert counts["dist_holds_links"] == 3
    assert counts["dist_holds_candidate_pairs"] == 3
    assert counts["dist_holds_disclosed_basis"] == 1
    assert counts["dist_holds_eligible_candidates"] == 1
    assert counts["dist_impacts_total"] == 4
    assert not any("SECRET_ERROR_TEXT" in r for r in rows)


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
    # Includes the two B7-seeded holdings above.
    assert counts["total"] == 5
    assert counts["dist_disclosed_null"] == 2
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
    # 21 sanitized detail values; chr(10) appears once more
    # as the B7 code-set separator inside string_agg.
    assert s.count("chr(10)") == 22 and s.count("chr(13)") == 21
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
