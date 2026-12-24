# D02-B-C02 B5/B6 READ-ONLY audit (available_at / PIT data
# quality + calendar applicability). Owner PC, Windows
# PowerShell 5.1. ASCII only.
#
# Scope and honesty contract:
# - Business DB contract is Alembic 0011_quant2_s023e ONLY
#   (the measured owner business DB). Any other version is
#   VERSION_MISMATCH and stops before metrics. This script
#   never migrates, writes, backfills, starts/stops/rebuilds
#   containers or volumes, and never reads or prints the
#   database password (only POSTGRES_USER / POSTGRES_DB
#   names are read, exactly like the accepted B1-B4 Verify).
# - Identity is locked by exact Compose labels (project +
#   service + working_dir), a unique running container, and
#   current_database()/current_user read-back. No image-name
#   identity, no single-container fallback.
# - The docker executable is NEVER resolved from PATH by
#   this script (no bare-name lookup at all). The caller
#   must pass -DockerCommandPath (absolute, file name
#   docker.exe / docker.cmd / docker.bat) and
#   -DockerCommandType (exe / batch) after verifying that
#   exact path; this script re-validates root, name,
#   extension/type agreement and existence before the
#   first invocation, re-checks length/mtime before every
#   invocation, and only ever executes that one path.
#   Missing or mismatched values fail closed before any
#   docker process starts. This removes PATH/PATHEXT
#   resolution ambiguity (within one directory PATHEXT
#   normally puts .EXE before .CMD, so a same-directory
#   docker.exe would shadow a docker.cmd shim).
# - Discovery first: table presence, column names, column
#   TYPES and SELECT privilege are read from the catalogs
#   before any metric query. A missing table/column or a
#   type that differs from the 0011 migration contract
#   (timestamptz vs timestamp vs date are NOT assumed
#   equal) marks that table SCHEMA_MISSING; missing SELECT
#   privilege marks it PERMISSION_DENIED. Metrics depending
#   on such a table are not executed. Other metrics still
#   run: one failure never erases completed observations.
# - Metric SQL is a fixed whitelist in this file. Every
#   metric is one aggregate SELECT (plus optional grouped
#   detail rows) inside BEGIN TRANSACTION READ ONLY with a
#   30s statement timeout and ROLLBACK, transported as
#   UTF-8 stdin with safe argv (W1 contract: no container
#   shell, no pipes/quotes in argv).
# - Findings are classified per metric, never globally:
#   hard_* counts are contract inconsistencies proven from
#   source (see the design doc matrix); anomaly_* counts
#   are candidates needing human interpretation and are
#   NOT PIT violations by themselves (available_at later
#   than fetched_at is legitimate for disclosed_on holding
#   links, impacts inheriting them, ASSUMED_T_PLUS_N and
#   DISCLOSED_DATE_ONLY). dist_* counts are distributions.
# - Empty table = NO_DATA (never a quality verdict).
#   B6 calendar capability = BLOCKED at 0011 (calendar
#   tables arrive in 0012; absence at 0011 is a discovery
#   fact, not applicability of the whole B6 question).
# - The summary is PARTIAL whenever any metric is not
#   OBSERVED, and this script never prints a global pass
#   verdict. Exit 0 means only: the audit ran to defined
#   terminal states with no inconsistency, anomaly,
#   schema/permission problem or query failure. Exit 2
#   otherwise. Exit 0 is NOT a B5/B6 pass.
param(
  [string]$ProjectDir = "",
  [string]$ComposeProject = "lianghua-s023",
  [string]$ComposeService = "db",
  [string]$ExpectedDatabase = "private_fund_manager",
  [string]$ExpectedUser = "pfm",
  [string]$ExpectedAlembic = "0011_quant2_s023e",
  [int]$DockerTimeoutSec = 90,
  [string]$DockerCommandPath = "",
  [string]$DockerCommandType = ""
)
$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

# 0011 schema contract: table -> column -> catalog data_type.
# Types from migrations 0005/0009/0010/0011 and models.py at
# the 0011 point: every moment column is timestamptz
# ("timestamp with time zone"), every day column is date.
$script:SchemaContract = [ordered]@{
  "alembic_version" = [ordered]@{
    "version_num" = "character varying" }
  "quant2_fund_nav" = [ordered]@{
    "nav_date" = "date"; "source" = "character varying"
    "event_time" = "timestamp with time zone"
    "available_at" = "timestamp with time zone"
    "available_at_basis" = "character varying"
    "fetched_at" = "timestamp with time zone" }
  "quant2_etf_daily" = [ordered]@{
    "trade_date" = "date"; "source" = "character varying"
    "event_time" = "timestamp with time zone"
    "available_at" = "timestamp with time zone"
    "fetched_at" = "timestamp with time zone" }
  "quant2_index_daily" = [ordered]@{
    "trade_date" = "date"; "source" = "character varying"
    "event_time" = "timestamp with time zone"
    "available_at" = "timestamp with time zone"
    "fetched_at" = "timestamp with time zone" }
  "quant2_stock_daily" = [ordered]@{
    "trade_date" = "date"; "source" = "character varying"
    "event_time" = "timestamp with time zone"
    "available_at" = "timestamp with time zone"
    "fetched_at" = "timestamp with time zone" }
  "quant2_fund_holdings" = [ordered]@{
    "report_period" = "character varying"
    "disclosed_on" = "date"; "source" = "character varying"
    "market" = "character varying"
    "fetched_at" = "timestamp with time zone" }
  "quant2_news_items" = [ordered]@{
    "source_id" = "character varying"
    "published_at" = "timestamp with time zone"
    "published_at_basis" = "character varying"
    "fetched_at" = "timestamp with time zone"
    "available_at" = "timestamp with time zone"
    "available_at_basis" = "character varying"
    "ingestion_mode" = "character varying" }
  "quant2_news_entity_links" = [ordered]@{
    "news_id" = "character varying"
    "entity_type" = "character varying"
    "entity_id" = "character varying"
    "relation_type" = "character varying"
    "data_as_of" = "date"
    "valid_from" = "timestamp with time zone"
    "valid_to" = "timestamp with time zone"
    "available_at" = "timestamp with time zone"
    "available_at_basis" = "character varying"
    "created_at" = "timestamp with time zone" }
  "quant2_news_fund_impacts" = [ordered]@{
    "news_id" = "character varying"
    "fund_code" = "character varying"
    "security_id" = "character varying"
    "signal_eligible" = "boolean"
    "signal_created_at" = "timestamp with time zone"
    "available_at" = "timestamp with time zone"
    "available_at_basis" = "character varying"
    "execution_date" = "date"; "confirm_date" = "date"
    "calendar_basis" = "character varying"
    "created_at" = "timestamp with time zone" }
}
# Calendar tables (0012) are discovery-only at 0011: their
# absence is the expected discovery fact; presence would be
# reported, never treated as calendar capability proof.
$script:CalendarTables = @(
  "quant2_calendar_snapshots", "quant2_trading_calendar")

# Metric -> tables it reads. A metric runs only when every
# dependency table passed discovery (present, typed as
# contracted, SELECT privilege held).
$script:MetricDeps = [ordered]@{
  "B5-01" = @("quant2_fund_nav")
  "B5-02" = @("quant2_etf_daily")
  "B5-03" = @("quant2_index_daily")
  "B5-04" = @("quant2_stock_daily")
  "B5-05" = @("quant2_fund_holdings")
  "B5-06" = @("quant2_news_items")
  "B5-07" = @("quant2_news_entity_links", "quant2_news_items")
  "B5-08" = @("quant2_news_fund_impacts",
              "quant2_news_entity_links", "quant2_news_items")
}

# Whitelist metric SQL. Key naming drives classification:
# total / hard_* / anomaly_* / dist_* / basis_*.
# Date-vs-timestamptz comparisons always convert the date
# through Asia/Shanghai explicitly (modern disclosed/nav/
# trade dates; Shanghai has no DST in the data era).
# timestamptz comparisons are absolute-instant comparisons,
# so source-market DST (e.g. America/New_York) cannot shift
# them. NULLs never satisfy a comparison and are counted
# separately as distributions.
$script:MetricSql = [ordered]@{}
$script:MetricSql["B5-01"] = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SET LOCAL timezone = 'UTC';
SELECT 'METRIC|B5-01|total=' || count(*)
 || '|dist_avail_null=' || count(*) FILTER (WHERE available_at IS NULL)
 || '|dist_basis_unknown_lower=' || count(*) FILTER (WHERE available_at_basis = 'unknown')
 || '|hard_d_basis_nonnull=' || count(*) FILTER (WHERE available_at_basis IN ('unknown','UNKNOWN','UNKNOWN_DISCLOSED_ON') AND available_at IS NOT NULL)
 || '|hard_known_basis_null=' || count(*) FILTER (WHERE available_at_basis IN ('DISCLOSED_AT','DISCLOSED_DATE_ONLY','FIRST_OBSERVED','BACKFILL_FIRST_OBSERVED','FIRST_OBSERVED_PUBLISHED_UNKNOWN','MARKET_CLOSE','ASSUMED_T_PLUS_N','DERIVED') AND available_at IS NULL)
 || '|anomaly_unknown_basis_value=' || count(*) FILTER (WHERE available_at_basis NOT IN ('unknown','UNKNOWN','UNKNOWN_DISCLOSED_ON','DISCLOSED_AT','DISCLOSED_DATE_ONLY','FIRST_OBSERVED','BACKFILL_FIRST_OBSERVED','FIRST_OBSERVED_PUBLISHED_UNKNOWN','MARKET_CLOSE','ASSUMED_T_PLUS_N','DERIVED'))
 || '|hard_avail_before_nav_day=' || count(*) FILTER (WHERE available_at IS NOT NULL AND available_at < (nav_date::timestamp AT TIME ZONE 'Asia/Shanghai'))
 || '|dist_avail_on_nav_date_shanghai=' || count(*) FILTER (WHERE available_at IS NOT NULL AND (available_at AT TIME ZONE 'Asia/Shanghai')::date = nav_date)
 || '|dist_avail_gt_fetched=' || count(*) FILTER (WHERE available_at IS NOT NULL AND available_at > fetched_at)
 || '|anomaly_fetched_future=' || count(*) FILTER (WHERE fetched_at > now() + interval '5 minutes')
 FROM quant2_fund_nav;
SELECT 'METRIC_DETAIL|B5-01|source=' || replace(replace(replace(source, '|', '/'), chr(10), ' '), chr(13), ' ')
 || '|total=' || count(*)
 || '|avail_null=' || count(*) FILTER (WHERE available_at IS NULL)
 FROM quant2_fund_nav GROUP BY source ORDER BY source;
ROLLBACK;
"@
$script:MetricSql["B5-02"] = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SET LOCAL timezone = 'UTC';
SELECT 'METRIC|B5-02|total=' || count(*)
 || '|dist_avail_null=' || count(*) FILTER (WHERE available_at IS NULL)
 || '|dist_avail_nonnull_no_basis=' || count(*) FILTER (WHERE available_at IS NOT NULL)
 || '|dist_event_time_nonnull=' || count(*) FILTER (WHERE event_time IS NOT NULL)
 || '|anomaly_avail_before_trade_day=' || count(*) FILTER (WHERE available_at IS NOT NULL AND available_at < (trade_date::timestamp AT TIME ZONE 'Asia/Shanghai'))
 || '|anomaly_avail_before_16sh=' || count(*) FILTER (WHERE available_at IS NOT NULL AND available_at >= (trade_date::timestamp AT TIME ZONE 'Asia/Shanghai') AND available_at < ((trade_date::timestamp + interval '16 hours') AT TIME ZONE 'Asia/Shanghai'))
 || '|dist_avail_gt_fetched=' || count(*) FILTER (WHERE available_at IS NOT NULL AND available_at > fetched_at)
 || '|anomaly_fetched_future=' || count(*) FILTER (WHERE fetched_at > now() + interval '5 minutes')
 FROM quant2_etf_daily;
ROLLBACK;
"@
$script:MetricSql["B5-03"] = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SET LOCAL timezone = 'UTC';
SELECT 'METRIC|B5-03|total=' || count(*)
 || '|dist_avail_null=' || count(*) FILTER (WHERE available_at IS NULL)
 || '|dist_avail_nonnull_no_basis=' || count(*) FILTER (WHERE available_at IS NOT NULL)
 || '|dist_event_time_nonnull=' || count(*) FILTER (WHERE event_time IS NOT NULL)
 || '|anomaly_avail_before_trade_day=' || count(*) FILTER (WHERE available_at IS NOT NULL AND available_at < (trade_date::timestamp AT TIME ZONE 'Asia/Shanghai'))
 || '|anomaly_avail_before_16sh=' || count(*) FILTER (WHERE available_at IS NOT NULL AND available_at >= (trade_date::timestamp AT TIME ZONE 'Asia/Shanghai') AND available_at < ((trade_date::timestamp + interval '16 hours') AT TIME ZONE 'Asia/Shanghai'))
 || '|dist_avail_gt_fetched=' || count(*) FILTER (WHERE available_at IS NOT NULL AND available_at > fetched_at)
 || '|anomaly_fetched_future=' || count(*) FILTER (WHERE fetched_at > now() + interval '5 minutes')
 FROM quant2_index_daily;
ROLLBACK;
"@
$script:MetricSql["B5-04"] = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SET LOCAL timezone = 'UTC';
SELECT 'METRIC|B5-04|total=' || count(*)
 || '|dist_avail_null=' || count(*) FILTER (WHERE available_at IS NULL)
 || '|dist_avail_nonnull_no_basis=' || count(*) FILTER (WHERE available_at IS NOT NULL)
 || '|dist_event_time_nonnull=' || count(*) FILTER (WHERE event_time IS NOT NULL)
 || '|anomaly_avail_before_trade_day=' || count(*) FILTER (WHERE available_at IS NOT NULL AND available_at < (trade_date::timestamp AT TIME ZONE 'Asia/Shanghai'))
 || '|anomaly_avail_before_16sh=' || count(*) FILTER (WHERE available_at IS NOT NULL AND available_at >= (trade_date::timestamp AT TIME ZONE 'Asia/Shanghai') AND available_at < ((trade_date::timestamp + interval '16 hours') AT TIME ZONE 'Asia/Shanghai'))
 || '|dist_avail_gt_fetched=' || count(*) FILTER (WHERE available_at IS NOT NULL AND available_at > fetched_at)
 || '|anomaly_fetched_future=' || count(*) FILTER (WHERE fetched_at > now() + interval '5 minutes')
 FROM quant2_stock_daily;
ROLLBACK;
"@
$script:MetricSql["B5-05"] = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SET LOCAL timezone = 'UTC';
SELECT 'METRIC|B5-05|total=' || count(*)
 || '|dist_disclosed_null=' || count(*) FILTER (WHERE disclosed_on IS NULL)
 || '|dist_disclosed_nonnull=' || count(*) FILTER (WHERE disclosed_on IS NOT NULL)
 || '|dist_source_count=' || count(DISTINCT source)
 || '|anomaly_disclosed_after_fetched_date=' || count(*) FILTER (WHERE disclosed_on IS NOT NULL AND disclosed_on > (fetched_at AT TIME ZONE 'Asia/Shanghai')::date)
 || '|anomaly_fetched_future=' || count(*) FILTER (WHERE fetched_at > now() + interval '5 minutes')
 FROM quant2_fund_holdings;
SELECT 'METRIC_DETAIL|B5-05|source=' || replace(replace(replace(source, '|', '/'), chr(10), ' '), chr(13), ' ')
 || '|total=' || count(*)
 || '|disclosed_null=' || count(*) FILTER (WHERE disclosed_on IS NULL)
 FROM quant2_fund_holdings GROUP BY source ORDER BY source;
ROLLBACK;
"@
$script:MetricSql["B5-06"] = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SET LOCAL timezone = 'UTC';
SELECT 'METRIC|B5-06|total=' || count(*)
 || '|dist_avail_null=' || count(*) FILTER (WHERE available_at IS NULL)
 || '|basis_first_observed=' || count(*) FILTER (WHERE available_at_basis = 'FIRST_OBSERVED')
 || '|basis_backfill=' || count(*) FILTER (WHERE available_at_basis = 'BACKFILL_FIRST_OBSERVED')
 || '|basis_published_unknown=' || count(*) FILTER (WHERE available_at_basis = 'FIRST_OBSERVED_PUBLISHED_UNKNOWN')
 || '|basis_unknown=' || count(*) FILTER (WHERE available_at_basis = 'UNKNOWN')
 || '|hard_d_basis_nonnull=' || count(*) FILTER (WHERE available_at_basis IN ('UNKNOWN','UNKNOWN_DISCLOSED_ON','unknown') AND available_at IS NOT NULL)
 || '|hard_known_basis_null=' || count(*) FILTER (WHERE available_at_basis IN ('FIRST_OBSERVED','BACKFILL_FIRST_OBSERVED','FIRST_OBSERVED_PUBLISHED_UNKNOWN','DISCLOSED_AT','DISCLOSED_DATE_ONLY','MARKET_CLOSE','ASSUMED_T_PLUS_N','DERIVED') AND available_at IS NULL)
 || '|anomaly_unknown_basis_value=' || count(*) FILTER (WHERE available_at_basis NOT IN ('FIRST_OBSERVED','BACKFILL_FIRST_OBSERVED','FIRST_OBSERVED_PUBLISHED_UNKNOWN','UNKNOWN','UNKNOWN_DISCLOSED_ON','unknown','DISCLOSED_AT','DISCLOSED_DATE_ONLY','MARKET_CLOSE','ASSUMED_T_PLUS_N','DERIVED'))
 || '|anomaly_first_basis_avail_ne_fetched=' || count(*) FILTER (WHERE available_at_basis IN ('FIRST_OBSERVED','BACKFILL_FIRST_OBSERVED','FIRST_OBSERVED_PUBLISHED_UNKNOWN') AND available_at IS NOT NULL AND available_at <> fetched_at)
 || '|anomaly_first_basis_avail_lt_fetched=' || count(*) FILTER (WHERE available_at_basis IN ('FIRST_OBSERVED','BACKFILL_FIRST_OBSERVED','FIRST_OBSERVED_PUBLISHED_UNKNOWN') AND available_at IS NOT NULL AND available_at < fetched_at)
 || '|dist_avail_gt_fetched_other_basis=' || count(*) FILTER (WHERE available_at_basis NOT IN ('FIRST_OBSERVED','BACKFILL_FIRST_OBSERVED','FIRST_OBSERVED_PUBLISHED_UNKNOWN') AND available_at IS NOT NULL AND available_at > fetched_at)
 || '|anomaly_avail_lt_published=' || count(*) FILTER (WHERE available_at IS NOT NULL AND published_at IS NOT NULL AND available_at < published_at)
 || '|anomaly_fetched_lt_published=' || count(*) FILTER (WHERE published_at IS NOT NULL AND fetched_at < published_at)
 || '|anomaly_published_label_mismatch=' || count(*) FILTER (WHERE (published_at IS NULL AND published_at_basis <> 'UNKNOWN') OR (published_at IS NOT NULL AND published_at_basis = 'UNKNOWN'))
 || '|anomaly_mode_basis_mismatch=' || count(*) FILTER (WHERE (available_at_basis = 'FIRST_OBSERVED' AND ingestion_mode <> 'realtime') OR (available_at_basis = 'BACKFILL_FIRST_OBSERVED' AND ingestion_mode <> 'backfill') OR (available_at_basis = 'FIRST_OBSERVED_PUBLISHED_UNKNOWN' AND ingestion_mode <> 'published_unknown'))
 || '|dist_avail_future=' || count(*) FILTER (WHERE available_at IS NOT NULL AND available_at > now())
 || '|anomaly_fetched_future=' || count(*) FILTER (WHERE fetched_at > now() + interval '5 minutes')
 FROM quant2_news_items;
SELECT 'METRIC_DETAIL|B5-06|source_id=' || replace(replace(replace(source_id, '|', '/'), chr(10), ' '), chr(13), ' ')
 || '|total=' || count(*)
 || '|avail_null=' || count(*) FILTER (WHERE available_at IS NULL)
 FROM quant2_news_items GROUP BY source_id ORDER BY source_id;
ROLLBACK;
"@
$script:MetricSql["B5-07"] = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SET LOCAL timezone = 'UTC';
SELECT 'METRIC|B5-07|total=' || count(*)
 || '|dist_avail_null=' || count(*) FILTER (WHERE l.available_at IS NULL)
 || '|basis_first_observed=' || count(*) FILTER (WHERE l.available_at_basis = 'FIRST_OBSERVED')
 || '|basis_backfill=' || count(*) FILTER (WHERE l.available_at_basis = 'BACKFILL_FIRST_OBSERVED')
 || '|basis_published_unknown=' || count(*) FILTER (WHERE l.available_at_basis = 'FIRST_OBSERVED_PUBLISHED_UNKNOWN')
 || '|basis_disclosed_on=' || count(*) FILTER (WHERE l.available_at_basis = 'disclosed_on')
 || '|basis_unknown_disclosed_on=' || count(*) FILTER (WHERE l.available_at_basis = 'UNKNOWN_DISCLOSED_ON')
 || '|basis_unknown=' || count(*) FILTER (WHERE l.available_at_basis = 'UNKNOWN')
 || '|basis_assumed_legacy=' || count(*) FILTER (WHERE l.available_at_basis = 'ASSUMED_AVAILABLE_AT')
 || '|hard_d_basis_nonnull=' || count(*) FILTER (WHERE l.available_at_basis IN ('UNKNOWN','UNKNOWN_DISCLOSED_ON') AND l.available_at IS NOT NULL)
 || '|hard_known_basis_null=' || count(*) FILTER (WHERE l.available_at_basis IN ('FIRST_OBSERVED','BACKFILL_FIRST_OBSERVED','FIRST_OBSERVED_PUBLISHED_UNKNOWN','disclosed_on','DISCLOSED_AT','DISCLOSED_DATE_ONLY','MARKET_CLOSE','ASSUMED_T_PLUS_N','DERIVED') AND l.available_at IS NULL)
 || '|anomaly_assumed_basis_null=' || count(*) FILTER (WHERE l.available_at_basis = 'ASSUMED_AVAILABLE_AT' AND l.available_at IS NULL)
 || '|anomaly_unknown_basis_value=' || count(*) FILTER (WHERE l.available_at_basis NOT IN ('FIRST_OBSERVED','BACKFILL_FIRST_OBSERVED','FIRST_OBSERVED_PUBLISHED_UNKNOWN','disclosed_on','UNKNOWN_DISCLOSED_ON','UNKNOWN','ASSUMED_AVAILABLE_AT','DISCLOSED_AT','DISCLOSED_DATE_ONLY','MARKET_CLOSE','ASSUMED_T_PLUS_N','DERIVED'))
 || '|hard_orphan_news=' || count(*) FILTER (WHERE i.id IS NULL)
 || '|anomaly_first_basis_avail_ne_item_fetched=' || count(*) FILTER (WHERE l.available_at_basis IN ('FIRST_OBSERVED','BACKFILL_FIRST_OBSERVED','FIRST_OBSERVED_PUBLISHED_UNKNOWN') AND l.available_at IS NOT NULL AND i.id IS NOT NULL AND l.available_at <> i.fetched_at)
 || '|anomaly_nonholding_avail_ne_item_coalesce=' || count(*) FILTER (WHERE l.relation_type <> 'holds_mentioned_company' AND l.available_at IS NOT NULL AND i.id IS NOT NULL AND l.available_at <> COALESCE(i.available_at, i.fetched_at))
 || '|dist_holding_avail_gt_item_fetched=' || count(*) FILTER (WHERE l.relation_type = 'holds_mentioned_company' AND l.available_at IS NOT NULL AND i.id IS NOT NULL AND l.available_at > i.fetched_at)
 || '|anomaly_holding_avail_lt_disclosed_day=' || count(*) FILTER (WHERE l.available_at_basis = 'disclosed_on' AND l.available_at IS NOT NULL AND l.data_as_of IS NOT NULL AND l.available_at < (l.data_as_of::timestamp AT TIME ZONE 'Asia/Shanghai'))
 || '|anomaly_holding_avail_lt_item_avail=' || count(*) FILTER (WHERE l.available_at_basis = 'disclosed_on' AND l.available_at IS NOT NULL AND i.id IS NOT NULL AND i.available_at IS NOT NULL AND l.available_at < i.available_at)
 || '|dist_valid_window_nonnull=' || count(*) FILTER (WHERE l.valid_from IS NOT NULL OR l.valid_to IS NOT NULL)
 || '|anomaly_valid_from_gt_valid_to=' || count(*) FILTER (WHERE l.valid_from IS NOT NULL AND l.valid_to IS NOT NULL AND l.valid_from > l.valid_to)
 FROM quant2_news_entity_links l
 LEFT JOIN quant2_news_items i ON i.id = l.news_id;
SELECT 'METRIC_DETAIL|B5-07|entity_type=' || replace(replace(replace(entity_type, '|', '/'), chr(10), ' '), chr(13), ' ')
 || '|relation_type=' || replace(replace(replace(relation_type, '|', '/'), chr(10), ' '), chr(13), ' ')
 || '|total=' || count(*)
 || '|avail_null=' || count(*) FILTER (WHERE available_at IS NULL)
 FROM quant2_news_entity_links
 GROUP BY entity_type, relation_type
 ORDER BY entity_type, relation_type;
ROLLBACK;
"@
$script:MetricSql["B5-08"] = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SET LOCAL timezone = 'UTC';
SELECT 'METRIC|B5-08|total=' || count(*)
 || '|dist_avail_null=' || count(*) FILTER (WHERE p.available_at IS NULL)
 || '|dist_signal_eligible=' || count(*) FILTER (WHERE p.signal_eligible)
 || '|basis_disclosed_on=' || count(*) FILTER (WHERE p.available_at_basis = 'disclosed_on')
 || '|basis_unknown_disclosed_on=' || count(*) FILTER (WHERE p.available_at_basis = 'UNKNOWN_DISCLOSED_ON')
 || '|basis_unknown=' || count(*) FILTER (WHERE p.available_at_basis = 'UNKNOWN')
 || '|hard_d_basis_nonnull=' || count(*) FILTER (WHERE p.available_at_basis IN ('UNKNOWN','UNKNOWN_DISCLOSED_ON') AND p.available_at IS NOT NULL)
 || '|hard_known_basis_null=' || count(*) FILTER (WHERE p.available_at_basis IN ('FIRST_OBSERVED','BACKFILL_FIRST_OBSERVED','FIRST_OBSERVED_PUBLISHED_UNKNOWN','disclosed_on','DISCLOSED_AT','DISCLOSED_DATE_ONLY','MARKET_CLOSE','ASSUMED_T_PLUS_N','DERIVED') AND p.available_at IS NULL)
 || '|anomaly_assumed_basis_null=' || count(*) FILTER (WHERE p.available_at_basis = 'ASSUMED_AVAILABLE_AT' AND p.available_at IS NULL)
 || '|anomaly_unknown_basis_value=' || count(*) FILTER (WHERE p.available_at_basis NOT IN ('FIRST_OBSERVED','BACKFILL_FIRST_OBSERVED','FIRST_OBSERVED_PUBLISHED_UNKNOWN','disclosed_on','UNKNOWN_DISCLOSED_ON','UNKNOWN','ASSUMED_AVAILABLE_AT','DISCLOSED_AT','DISCLOSED_DATE_ONLY','MARKET_CLOSE','ASSUMED_T_PLUS_N','DERIVED'))
 || '|hard_orphan_news=' || count(*) FILTER (WHERE i.id IS NULL)
 || '|hard_eligible_signal_mismatch=' || count(*) FILTER (WHERE p.signal_eligible AND (p.available_at IS NULL OR p.signal_created_at IS NULL OR p.signal_created_at <> p.available_at OR p.execution_date IS NULL OR p.confirm_date IS NULL))
 || '|hard_ineligible_signal_present=' || count(*) FILTER (WHERE NOT p.signal_eligible AND (p.signal_created_at IS NOT NULL OR p.execution_date IS NOT NULL OR p.confirm_date IS NOT NULL))
 || '|anomaly_no_matching_fund_link=' || count(*) FILTER (WHERE NOT EXISTS (SELECT 1 FROM quant2_news_entity_links l WHERE l.news_id = p.news_id AND l.entity_type = 'fund' AND l.entity_id = p.fund_code AND l.relation_type = 'holds_mentioned_company' AND l.available_at IS NOT DISTINCT FROM p.available_at AND l.available_at_basis = p.available_at_basis))
 || '|dist_avail_gt_item_fetched=' || count(*) FILTER (WHERE p.available_at IS NOT NULL AND i.id IS NOT NULL AND p.available_at > i.fetched_at)
 || '|anomaly_execution_before_avail_date=' || count(*) FILTER (WHERE p.execution_date IS NOT NULL AND p.available_at IS NOT NULL AND p.execution_date < (p.available_at AT TIME ZONE 'Asia/Shanghai')::date)
 || '|anomaly_confirm_before_execution=' || count(*) FILTER (WHERE p.execution_date IS NOT NULL AND p.confirm_date IS NOT NULL AND p.confirm_date < p.execution_date)
 FROM quant2_news_fund_impacts p
 LEFT JOIN quant2_news_items i ON i.id = p.news_id;
ROLLBACK;
"@

if (-not $ProjectDir) {
  $ProjectDir = Join-Path $env:USERPROFILE "lianghua-s023-review"
}
$Stamp = Get-Date -Format "yyyyMMddHHmmss"
$LogBase = $env:LOCALAPPDATA
if (-not $LogBase) { $LogBase = $env:TEMP }
$LogDir = Join-Path $LogBase "lianghua-asset-verify"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogGuid = [System.Guid]::NewGuid().ToString("N")
$Log = Join-Path $LogDir ("b5b6-readonly-audit-" + $Stamp +
  "-" + $LogGuid + ".log")
$script:MetricStatus = [ordered]@{}
$script:ExitProblem = $false
function Log-Line($Text) {
  # One physical log line per call: embedded CR/LF from DB
  # values or stderr must not forge status lines in the log.
  $safeText = ([string]$Text) -replace "[`r`n]", " "
  $line = "[" + (Get-Date -Format "HH:mm:ss") + "] " + $safeText
  Write-Host $line
  [System.IO.File]::AppendAllText($Log, $line + "`r`n",
    (New-Object System.Text.UTF8Encoding($false)))
}
function Finish-Early($Status, $Reason) {
  # Identity / version / discovery failure: no metric ran.
  Log-Line ("B5B6_AUDIT_STATUS=" + $Status)
  if ($Reason) { Log-Line ("reason=" + $Reason) }
  Log-Line "metrics=NOT_RUN b6_capability=BLOCKED"
  Log-Line "B5B6_AUDIT_SUMMARY=PARTIAL"
  Log-Line ("log=" + $Log)
  exit 2
}
trap {
  try {
    Log-Line ("unexpected_error=" +
      $_.Exception.GetType().Name + ": " +
      [string]$_.Exception.Message)
  } catch { }
  Finish-Early "QUERY_FAILED" "unexpected_exception"
  exit 2
}
function Normalize-DirPath($PathText) {
  if (-not $PathText) { return "" }
  $full = $PathText
  try { $full = [System.IO.Path]::GetFullPath($PathText) } catch { }
  return $full.TrimEnd("\", "/")
}
function Test-SafeDockerArg($Arg) {
  if ($null -eq $Arg) { return $false }
  $text = [string]$Arg
  if ($text -match '^-[A-Za-z]+$') { return $true }
  return ($text -match '^[A-Za-z0-9_][A-Za-z0-9_.\-:/=+@]*$')
}
function Resolve-ExplicitDockerCommand {
  # Validate the caller-supplied docker path. No PATH or
  # PATHEXT lookup happens here or anywhere in this
  # script: the returned absolute path is the only docker
  # executable that will ever be started.
  param(
    [string]$PathText,
    [string]$TypeText
  )
  if (-not $PathText) {
    return [pscustomobject]@{
      Error = "docker_command_path_required_explicit_absolute" }
  }
  $typeLower = ([string]$TypeText).ToLowerInvariant()
  if ($typeLower -ne "exe" -and $typeLower -ne "batch") {
    return [pscustomobject]@{
      Error = "docker_command_type_required_exe_or_batch" }
  }
  # Percent would be expanded by cmd.exe even inside
  # quotes; a quote would break the batch quoting below.
  if ($PathText.Contains("%") -or $PathText.Contains('"') -or
      $PathText.Contains("`r") -or $PathText.Contains("`n")) {
    return [pscustomobject]@{
      Error = "docker_command_path_unsafe_characters" }
  }
  if ($PathText.StartsWith("\\")) {
    return [pscustomobject]@{
      Error = "docker_command_path_unc_not_allowed" }
  }
  # Drive-absolute only: IsPathRooted alone also accepts
  # drive-relative forms such as C:docker.exe, which
  # would silently resolve against the current directory.
  if ($PathText -notmatch '^[A-Za-z]:[\\/]') {
    return [pscustomobject]@{
      Error = "docker_command_path_not_absolute" }
  }
  $full = [System.IO.Path]::GetFullPath($PathText)
  if (-not (Test-Path -LiteralPath $full -PathType Leaf)) {
    return [pscustomobject]@{ Error = "docker_command_not_found" }
  }
  $fileName = [System.IO.Path]::GetFileName($full)
  if ($fileName -ine "docker.exe" -and
      $fileName -ine "docker.cmd" -and
      $fileName -ine "docker.bat") {
    return [pscustomobject]@{
      Error = "docker_command_name_must_be_docker" }
  }
  $ext = [System.IO.Path]::GetExtension($full).ToLowerInvariant()
  $derived = ""
  if ($ext -eq ".exe") { $derived = "exe" }
  if ($ext -eq ".cmd" -or $ext -eq ".bat") { $derived = "batch" }
  if (-not $derived) {
    return [pscustomobject]@{
      Error = "docker_command_unsupported_extension" }
  }
  if ($derived -ne $typeLower) {
    return [pscustomobject]@{
      Error = "docker_command_type_mismatch_extension" }
  }
  $item = Get-Item -LiteralPath $full
  return [pscustomobject]@{
    Error = ""; Path = $full; Type = $derived
    Length = $item.Length
    LastWriteUtc = $item.LastWriteTimeUtc }
}
$script:DockerCommand = $null
function Invoke-DockerProcess {
  param(
    [string[]]$Arguments,
    [string]$StdinText = "",
    [int]$TimeoutSec = 90
  )
  foreach ($arg in $Arguments) {
    if (-not (Test-SafeDockerArg $arg)) {
      return [pscustomobject]@{
        ExitCode = -2; StdOut = ""; TimedOut = $false
        StdErr = "unsafe_docker_argument_rejected" }
    }
  }
  # Re-verify the validated file before every invocation:
  # a swapped or edited executable at the same path fails
  # closed instead of running unverified code.
  $dockerItem = Get-Item -LiteralPath $script:DockerCommand.Path `
    -ErrorAction SilentlyContinue
  if (-not $dockerItem -or
      $dockerItem.Length -ne $script:DockerCommand.Length -or
      $dockerItem.LastWriteTimeUtc -ne
        $script:DockerCommand.LastWriteUtc) {
    return [pscustomobject]@{
      ExitCode = -4; StdOut = ""; TimedOut = $false
      StdErr = "docker_command_changed_since_validation" }
  }
  $psi = New-Object System.Diagnostics.ProcessStartInfo
  $joinedArgs = ($Arguments -join " ")
  if ($script:DockerCommand.Type -eq "exe") {
    $psi.FileName = $script:DockerCommand.Path
    $psi.Arguments = $joinedArgs
  } else {
    $cmdExe = $env:ComSpec
    if (-not $cmdExe -or -not (Test-Path -LiteralPath $cmdExe)) {
      $cmdExe = Join-Path $env:SystemRoot "System32\cmd.exe"
    }
    $psi.FileName = $cmdExe
    # cmd /c ""<path>" <args>" is the quoting form that
    # keeps a batch path containing spaces or non-ASCII
    # (e.g. Chinese) characters intact. Percent and quote
    # characters in the path were rejected during
    # validation, so no expansion or quote breakout is
    # possible; arguments are whitelist-safe tokens only.
    $psi.Arguments = '/c ""' + $script:DockerCommand.Path +
      '" ' + $joinedArgs + '"'
  }
  $psi.UseShellExecute = $false
  $psi.RedirectStandardInput = $true
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.CreateNoWindow = $true
  $proc = New-Object System.Diagnostics.Process
  $proc.StartInfo = $psi
  try {
    [void]$proc.Start()
  } catch {
    return [pscustomobject]@{
      ExitCode = -3; StdOut = ""; TimedOut = $false
      StdErr = ("docker_start_failed: " + $_.Exception.Message) }
  }
  $outStream = New-Object System.IO.MemoryStream
  $errStream = New-Object System.IO.MemoryStream
  $outTask = $proc.StandardOutput.BaseStream.CopyToAsync($outStream)
  $errTask = $proc.StandardError.BaseStream.CopyToAsync($errStream)
  try {
    if ($StdinText) {
      $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
      $stdinBytes = $utf8NoBom.GetBytes($StdinText)
      $proc.StandardInput.BaseStream.Write(
        $stdinBytes, 0, $stdinBytes.Length)
      $proc.StandardInput.BaseStream.Flush()
    }
  } catch {
  } finally {
    try { $proc.StandardInput.Close() } catch { }
  }
  $timedOut = $false
  if (-not $proc.WaitForExit($TimeoutSec * 1000)) {
    $timedOut = $true
    try { $proc.Kill() } catch { }
    try { [void]$proc.WaitForExit(5000) } catch { }
  }
  try {
    [void][System.Threading.Tasks.Task]::WaitAll(
      @($outTask, $errTask), 5000)
  } catch { }
  $exitCode = -1
  try { $exitCode = $proc.ExitCode } catch { $exitCode = -1 }
  if ($timedOut) { $exitCode = -1 }
  $utf8 = [System.Text.Encoding]::UTF8
  $stdout = $utf8.GetString($outStream.ToArray())
  $stderr = $utf8.GetString($errStream.ToArray())
  $outStream.Dispose(); $errStream.Dispose(); $proc.Dispose()
  return [pscustomobject]@{
    ExitCode = $exitCode; StdOut = $stdout
    StdErr = $stderr; TimedOut = $timedOut }
}
function Invoke-DockerLogged {
  param(
    [string]$Name,
    [string[]]$Arguments,
    [string]$StdinText = ""
  )
  $result = Invoke-DockerProcess -Arguments $Arguments `
    -StdinText $StdinText -TimeoutSec $DockerTimeoutSec
  $errLines = @($result.StdErr -split "`r?`n")
  foreach ($errLine in $errLines) {
    if ($errLine.Trim() -ne "") {
      Log-Line ("docker_stderr[" + $Name + "]: " + $errLine)
    }
  }
  if ($result.TimedOut) {
    Log-Line ("docker_timeout step=" + $Name +
      " timeout_sec=" + $DockerTimeoutSec)
  } elseif ($result.ExitCode -ne 0) {
    Log-Line ("docker_exit step=" + $Name +
      " exit_code=" + $result.ExitCode)
  }
  return $result
}
function Split-OutputLines($Text) {
  $lines = @()
  $rawLines = @([string]$Text -split "`r?`n")
  foreach ($line in $rawLines) {
    if ($line -ne "") { $lines += $line }
  }
  return ,$lines
}

Log-Line "D02-B-C02 B5/B6 read-only audit (0011 contract)"
Log-Line ("powershell_version=" +
  $PSVersionTable.PSVersion.ToString())
Log-Line ("expected_project=" + $ComposeProject +
          " expected_service=" + $ComposeService)
Log-Line ("expected_database=" + $ExpectedDatabase +
          " expected_user=" + $ExpectedUser)
Log-Line ("expected_alembic=" + $ExpectedAlembic)
if ($ExpectedAlembic -ne "0011_quant2_s023e") {
  Finish-Early "VERSION_MISMATCH" `
    "b5b6_contract_is_0011_only_do_not_migrate_from_this_script"
}
if ($DockerTimeoutSec -lt 2 -or $DockerTimeoutSec -gt 600) {
  Finish-Early "NOT_ACCESSIBLE" "invalid_docker_timeout"
}
$ProjectDir = Normalize-DirPath $ProjectDir
Log-Line ("project_dir=" + $ProjectDir)
if (-not (Test-Path -LiteralPath $ProjectDir)) {
  Finish-Early "NOT_ACCESSIBLE" "project_dir_not_found"
}
$script:DockerCommand = Resolve-ExplicitDockerCommand `
  -PathText $DockerCommandPath -TypeText $DockerCommandType
if ($script:DockerCommand.Error) {
  Finish-Early "NOT_ACCESSIBLE" $script:DockerCommand.Error
}
Log-Line ("docker_command_type=" + $script:DockerCommand.Type +
  " docker_command_name=" +
  [System.IO.Path]::GetFileName($script:DockerCommand.Path) +
  " docker_command_source=explicit_absolute_path_verified" +
  " path_resolution=none")
Log-Line "sql_transport=utf8_stdin_safe_argv_no_shell"

# ---- 1. Container identity (exact labels + working_dir) ----
$psResult = Invoke-DockerLogged "ps" @("ps", "-aq")
if ($psResult.ExitCode -ne 0) {
  Finish-Early "NOT_ACCESSIBLE" `
    "docker_unavailable_or_daemon_stopped"
}
$containerIds = Split-OutputLines $psResult.StdOut
$labelCandidates = @()
foreach ($cidRaw in $containerIds) {
  $cid = $cidRaw.Trim()
  if (-not $cid) { continue }
  $inspectResult = Invoke-DockerLogged "inspect" @("inspect", $cid)
  if ($inspectResult.ExitCode -ne 0) { continue }
  try {
    $inspectObj = $inspectResult.StdOut | ConvertFrom-Json
  } catch {
    Finish-Early "NOT_ACCESSIBLE" `
      "docker_inspect_json_unparseable"
  }
  if ($inspectObj -is [System.Array]) {
    $inspectObj = $inspectObj[0]
  }
  $cfg = $inspectObj.Config
  $labelsObj = $null
  if ($cfg) { $labelsObj = $cfg.Labels }
  $labelProject = ""; $labelService = ""; $labelWorkDir = ""
  if ($labelsObj) {
    $labelProject = [string]$labelsObj."com.docker.compose.project"
    $labelService = [string]$labelsObj."com.docker.compose.service"
    $labelWorkDir = [string]$labelsObj."com.docker.compose.project.working_dir"
  }
  if ($labelProject -eq $ComposeProject -and
      $labelService -eq $ComposeService) {
    $labelCandidates += [pscustomobject]@{
      Name = ([string]$inspectObj.Name).TrimStart("/")
      Running = [bool]$inspectObj.State.Running
      LabelWorkDir = Normalize-DirPath $labelWorkDir }
  }
}
if ($labelCandidates.Count -eq 0) {
  Finish-Early "IDENTITY_MISMATCH" `
    "no_container_with_exact_compose_project_service_labels"
}
if ($labelCandidates.Count -gt 1) {
  Finish-Early "IDENTITY_MISMATCH" `
    "multiple_containers_with_exact_compose_labels"
}
$DbEntry = $labelCandidates[0]
if (-not $DbEntry.LabelWorkDir) {
  Finish-Early "IDENTITY_MISMATCH" "working_dir_label_missing"
}
if ($DbEntry.LabelWorkDir -ine $ProjectDir) {
  Finish-Early "IDENTITY_MISMATCH" `
    ("working_dir_label_mismatch label=" + $DbEntry.LabelWorkDir)
}
if (-not $DbEntry.Running) {
  Finish-Early "NOT_ACCESSIBLE" `
    "business_db_container_stopped_do_not_start_from_this_script"
}
$DbContainer = $DbEntry.Name
if (-not (Test-SafeDockerArg $DbContainer)) {
  Finish-Early "IDENTITY_MISMATCH" "container_name_unsafe"
}
Log-Line ("db_container=" + $DbContainer +
  " identity=compose_labels+working_dir_verified")

function Get-ContainerEnvValue($EnvName) {
  $envResult = Invoke-DockerLogged ("printenv_" + $EnvName) @(
    "exec", $DbContainer, "printenv", $EnvName)
  if ($envResult.ExitCode -ne 0) { return $null }
  $valueLines = Split-OutputLines $envResult.StdOut
  if ($valueLines.Count -ne 1) { return $null }
  $value = $valueLines[0].Trim()
  if ($value.Length -gt 128) { return $null }
  if ($value -notmatch '^[A-Za-z_][A-Za-z0-9_.\-]*$') {
    return $null
  }
  return $value
}
$ContainerUser = Get-ContainerEnvValue "POSTGRES_USER"
if (-not $ContainerUser) {
  Finish-Early "QUERY_FAILED" "container_env_missing_or_unsafe"
}
$ContainerDb = Get-ContainerEnvValue "POSTGRES_DB"
if (-not $ContainerDb) {
  Finish-Early "QUERY_FAILED" "container_env_missing_or_unsafe"
}
Log-Line "container_env_user_db=present_validated_not_printed"

function Invoke-ReadOnlySqlRaw($StepName, $Sql) {
  $sqlText = [string]$Sql
  if (-not $sqlText.EndsWith("`n")) { $sqlText += "`n" }
  return Invoke-DockerLogged $StepName @(
    "exec", "-i", $DbContainer, "psql", "-v",
    "ON_ERROR_STOP=1", "-At", "-U", $ContainerUser,
    "-d", $ContainerDb) $sqlText
}

# ---- 2. Database identity + server time read-back ----
$identitySql = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT 'IDENTITY|' || current_database() || '|' || current_user
 || '|' || now()::text;
ROLLBACK;
"@
$identityResult = Invoke-ReadOnlySqlRaw "psql_identity" $identitySql
if ($identityResult.ExitCode -ne 0) {
  Finish-Early "QUERY_FAILED" "identity_query_failed"
}
$actualDatabase = ""; $actualUser = ""
$identityRows = Split-OutputLines $identityResult.StdOut
foreach ($rowLine in $identityRows) {
  Log-Line $rowLine
  $fields = @($rowLine -split "\|")
  if (-not $actualDatabase -and $fields.Count -ge 3 -and
      $fields[0] -eq "IDENTITY") {
    $actualDatabase = $fields[1]; $actualUser = $fields[2]
  }
}
if ($actualDatabase -ne $ExpectedDatabase -or
    $actualUser -ne $ExpectedUser) {
  Finish-Early "IDENTITY_MISMATCH" `
    ("database_user_mismatch actual_database=" + $actualDatabase +
     " actual_user=" + $actualUser)
}

# ---- 3. Alembic version (exact 0011 contract) ----
$alembicSql = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT 'ALEMBIC|' || COALESCE(string_agg(version_num, ','), 'EMPTY')
 FROM alembic_version;
ROLLBACK;
"@
$alembicResult = Invoke-ReadOnlySqlRaw "psql_alembic" $alembicSql
if ($alembicResult.ExitCode -ne 0) {
  Finish-Early "QUERY_FAILED" `
    "alembic_query_failed_table_missing_or_no_privilege"
}
$actualAlembic = ""
$alembicRows = Split-OutputLines $alembicResult.StdOut
foreach ($rowLine in $alembicRows) {
  Log-Line $rowLine
  $fields = @($rowLine -split "\|", 2)
  if ($fields.Count -ge 2 -and $fields[0] -eq "ALEMBIC") {
    $actualAlembic = $fields[1]
  }
}
if ($actualAlembic -ne $ExpectedAlembic) {
  Finish-Early "VERSION_MISMATCH" `
    ("actual_alembic=" + $actualAlembic +
     " expected_alembic=" + $ExpectedAlembic +
     " do_not_migrate_from_this_script")
}

# ---- 4. Discovery: tables, column types, SELECT privilege ----
$scopeTables = @()
foreach ($t in $script:SchemaContract.Keys) { $scopeTables += $t }
foreach ($t in $script:CalendarTables) { $scopeTables += $t }
$quotedTables = @()
foreach ($t in $scopeTables) { $quotedTables += ("'" + $t + "'") }
$tableInList = $quotedTables -join ","
$discoverSql = @"
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT 'DISCOVERY_TABLE|' || tablename || '|'
 || has_table_privilege(current_user,
      'public.' || quote_ident(tablename), 'SELECT')::text
 FROM pg_tables
 WHERE schemaname = 'public'
   AND tablename IN ($tableInList)
 ORDER BY tablename;
SELECT 'DISCOVERY_COLUMN|' || table_name || '|' || column_name
 || '|' || data_type
 FROM information_schema.columns
 WHERE table_schema = 'public'
   AND table_name IN ($tableInList)
 ORDER BY table_name, ordinal_position;
ROLLBACK;
"@
$discoverResult = Invoke-ReadOnlySqlRaw "psql_discovery" $discoverSql
if ($discoverResult.ExitCode -ne 0) {
  Finish-Early "DISCOVERY_FAILED" "schema_discovery_query_failed"
}
$tablePriv = @{}; $columnType = @{}
$discoverRows = Split-OutputLines $discoverResult.StdOut
foreach ($rowLine in $discoverRows) {
  Log-Line $rowLine
  $fields = @($rowLine -split "\|")
  if ($fields[0] -eq "DISCOVERY_TABLE" -and $fields.Count -ge 3) {
    $tablePriv[$fields[1]] = ($fields[2] -eq "true" -or
      $fields[2] -eq "t")
  }
  if ($fields[0] -eq "DISCOVERY_COLUMN" -and $fields.Count -ge 4) {
    if (-not $columnType.ContainsKey($fields[1])) {
      $columnType[$fields[1]] = @{}
    }
    $columnType[$fields[1]][$fields[2]] = $fields[3]
  }
}
# Per-table discovery verdict. Permission outranks column
# absence: information_schema hides columns the user cannot
# read, so a no-privilege table must not look schema-missing.
$tableVerdict = @{}
foreach ($t in $script:SchemaContract.Keys) {
  if (-not $tablePriv.ContainsKey($t)) {
    $tableVerdict[$t] = "SCHEMA_MISSING"
    Log-Line ("TABLE_VERDICT|" + $t + "|SCHEMA_MISSING|absent")
    continue
  }
  if (-not $tablePriv[$t]) {
    $tableVerdict[$t] = "PERMISSION_DENIED"
    Log-Line ("TABLE_VERDICT|" + $t + "|PERMISSION_DENIED")
    continue
  }
  $problems = @()
  $cols = $script:SchemaContract[$t]
  foreach ($c in $cols.Keys) {
    if (-not $columnType.ContainsKey($t) -or
        -not $columnType[$t].ContainsKey($c)) {
      $problems += ("missing_column:" + $c)
    } elseif ($columnType[$t][$c] -ne $cols[$c]) {
      $problems += ("type_mismatch:" + $c + "=" +
        $columnType[$t][$c] + "_expected_" + $cols[$c])
    }
  }
  if ($problems.Count -gt 0) {
    $tableVerdict[$t] = "SCHEMA_MISSING"
    Log-Line ("TABLE_VERDICT|" + $t + "|SCHEMA_MISSING|" +
      ($problems -join ","))
  } else {
    $tableVerdict[$t] = "OK"
    Log-Line ("TABLE_VERDICT|" + $t + "|OK")
  }
}
foreach ($t in $script:CalendarTables) {
  if ($tablePriv.ContainsKey($t)) {
    Log-Line ("CALENDAR_TABLE_DISCOVERY|" + $t +
      "|present_at_discovery_time|select_privilege=" +
      $tablePriv[$t])
  } else {
    Log-Line ("CALENDAR_TABLE_DISCOVERY|" + $t +
      "|absent_at_discovery_time|expected_at_0011")
  }
}

# ---- 5. Metrics (whitelist SQL, one aggregate row each) ----
foreach ($metricId in $script:MetricSql.Keys) {
  $deps = @($script:MetricDeps[$metricId])
  $blockedBy = ""
  foreach ($dep in $deps) {
    if ($tableVerdict[$dep] -ne "OK") {
      $blockedBy = $tableVerdict[$dep] + ":" + $dep
      break
    }
  }
  if ($blockedBy) {
    $depStatus = ($blockedBy -split ":")[0]
    $script:MetricStatus[$metricId] = $depStatus
    $script:ExitProblem = $true
    Log-Line ("METRIC_STATUS|" + $metricId + "|" + $depStatus +
      "|blocked_by=" + $blockedBy)
    continue
  }
  $metricResult = Invoke-ReadOnlySqlRaw `
    ("psql_" + $metricId) $script:MetricSql[$metricId]
  if ($metricResult.TimedOut) {
    $script:MetricStatus[$metricId] = "QUERY_TIMEOUT"
    $script:ExitProblem = $true
    Log-Line ("METRIC_STATUS|" + $metricId + "|QUERY_TIMEOUT")
    continue
  }
  if ($metricResult.ExitCode -ne 0) {
    $script:MetricStatus[$metricId] = "QUERY_FAILED"
    $script:ExitProblem = $true
    Log-Line ("METRIC_STATUS|" + $metricId +
      "|QUERY_FAILED|exit_code=" + $metricResult.ExitCode)
    continue
  }
  $metricRow = ""
  $metricRows = Split-OutputLines $metricResult.StdOut
  foreach ($rowLine in $metricRows) {
    Log-Line $rowLine
    if (-not $metricRow -and
        $rowLine.StartsWith("METRIC|" + $metricId + "|")) {
      $metricRow = $rowLine
    }
  }
  if (-not $metricRow) {
    $script:MetricStatus[$metricId] = "QUERY_FAILED"
    $script:ExitProblem = $true
    Log-Line ("METRIC_STATUS|" + $metricId +
      "|QUERY_FAILED|metric_row_missing")
    continue
  }
  $total = -1; $hard = 0; $anomaly = 0
  $kvFields = @($metricRow -split "\|")
  foreach ($kv in $kvFields) {
    $pair = @($kv -split "=", 2)
    if ($pair.Count -ne 2) { continue }
    $num = 0
    if (-not [long]::TryParse($pair[1], [ref]$num)) { continue }
    if ($pair[0] -eq "total") { $total = $num }
    if ($pair[0].StartsWith("hard_")) { $hard += $num }
    if ($pair[0].StartsWith("anomaly_")) { $anomaly += $num }
  }
  if ($total -lt 0) {
    $status = "QUERY_FAILED"
    $script:ExitProblem = $true
  } elseif ($hard -gt 0) {
    $status = "CONTRACT_INCONSISTENCY_FOUND"
    $script:ExitProblem = $true
  } elseif ($total -eq 0) {
    $status = "NO_DATA"
  } elseif ($anomaly -gt 0) {
    $status = "ANOMALY_CANDIDATES"
    $script:ExitProblem = $true
  } else {
    $status = "OBSERVED"
  }
  $script:MetricStatus[$metricId] = $status
  Log-Line ("METRIC_STATUS|" + $metricId + "|" + $status +
    "|total=" + $total + "|hard=" + $hard +
    "|anomaly=" + $anomaly)
}

# ---- 6. B6 verdicts (discovery fact vs capability) ----
$calendarPresent = @()
foreach ($t in $script:CalendarTables) {
  if ($tablePriv.ContainsKey($t)) { $calendarPresent += $t }
}
if ($calendarPresent.Count -eq 0) {
  $script:MetricStatus["B6-01"] = "OBSERVED"
  Log-Line ("METRIC_STATUS|B6-01|OBSERVED|" +
    "calendar_tables_absent_at_discovery_time" +
    "|expected_at_0011|not_a_capability_verdict")
} else {
  $script:MetricStatus["B6-01"] = "OBSERVED"
  Log-Line ("METRIC_STATUS|B6-01|OBSERVED|" +
    "calendar_tables_present=" +
    ($calendarPresent -join ",") +
    "|presence_is_not_coverage_or_authority_proof")
}
$script:MetricStatus["B6-02"] = "BLOCKED"
Log-Line ("METRIC_STATUS|B6-02|BLOCKED|" +
  "calendar_coverage_policy_authority_not_evaluated_at_0011")

# ---- 7. Summary (never a global pass verdict) ----
$allObserved = $true
foreach ($metricId in $script:MetricStatus.Keys) {
  if ($script:MetricStatus[$metricId] -ne "OBSERVED") {
    $allObserved = $false
  }
}
if ($allObserved) {
  Log-Line "B5B6_AUDIT_SUMMARY=OBSERVED_COMPLETE"
} else {
  Log-Line "B5B6_AUDIT_SUMMARY=PARTIAL"
}
Log-Line ("note=exit_0_means_audit_completed_cleanly_" +
  "not_b5b6_pass|no_data_and_blocked_are_defined_states")
Log-Line ("log=" + $Log)
if ($script:ExitProblem) { exit 2 }
exit 0
