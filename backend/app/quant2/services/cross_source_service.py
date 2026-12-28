"""D02-B05 multi-source cross-validation & conflict governance.

Governance layer over the B01-B04 append-only versioned tables. It
answers: do two sources describe the same security / instant / basis /
event, are they actually independent, is a difference unit / precision /
rounding / timing / basis or a real conflict, what is blocked, and what
was knowable at a historical decision cutoff.

Hard rules (owner boundaries + frozen A02):
- Source count != independent-source count. The same upstream reached
  via different libraries / APIs / aggregators / interfaces is
  SAME_UPSTREAM, never independent. Unprovable independence is UNKNOWN.
  No majority vote, no latest-wins, no max-wins, no default primary
  source, no absolute credibility ranking.
- Numeric comparison only after comparability pre-checks pass:
  identity (MARKET:CODE), market, date/event date, currency, units,
  adjustment basis, event granularity (or a verified aggregation
  rule), and one shared PIT cutoff. Unknown/inconsistent key condition
  => no numeric verdict. Unadjusted/forward/backward never mix;
  cumulative factors on different bases are never compared absolutely
  (only a verified step ratio may be compared).
- Difference classes are multi-cause. Unresolved conflicts stay
  isolated and traceable to the original record versions; originals
  are never overwritten and conflict records are never deleted.
- PIT: source records AND the verification evidence itself must be
  available strictly before the query cutoff. Future sources,
  revisions or handling never change an old cutoff's judgement.
  Current agreement never upgrades historical-PIT trust.
- Cross-source agreement is a necessary condition for formal research,
  never sufficient: formal_research_eligible is always False here and
  no path bypasses the B04 seven-dimension factor gate. The 300750
  factor anomaly stays FAIL without new evidence; tolerances are
  versioned profiles with stated sources, never widened ad hoc.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (Quant2ConflictGovernanceVersion,
                        Quant2CorporateActionVersion,
                        Quant2CrossSourceEvidence,
                        Quant2FactorVerificationEvidence,
                        Quant2SourceLineageVersion,
                        Quant2StockAdjustFactor, Quant2StockDailyVersion)
from app.quant2.services.calendar_service import (
    decode_source_record_id, encode_source_record_id)
from app.quant2.services.corporate_action_service import (
    SAMPLE_ALLOWLIST, SOURCE_INTERFACES, _aggregate_events,
    collect_corporate_actions)
from app.quant2.services.fund_foundation_service import _hash
from app.quant2.services.stock_adjustment_service import (
    VALID_QUALITY, _aware, _finite, _next_version, collect_adjust_factors,
    collect_stock, parse_stock_identity)

RULE_VERSION = "cross-source-v4"
LEGACY_RULE_VERSIONS = ("cross-source-v3", "cross-source-v2")
BOUND_MANIFEST_VERSION = 1
EVIDENCE_DOMAINS = ("STOCK_DAILY", "ADJUST_FACTOR", "CORPORATE_ACTION")
DATA_DOMAINS = ("STOCK_DAILY", "ADJUST_FACTOR", "CORPORATE_ACTION",
                "FUND_NAV", "FUND_PROFILE", "ETF_DAILY", "INDEX_DAILY",
                "COMMODITY", "UNKNOWN")
DIFFERENCE_CLASSES = (
    "EXACT_MATCH", "ROUNDING_DIFFERENCE",
    "WITHIN_TOLERANCE_DIFFERENCE", "UNIT_MISMATCH",
    "SEMANTIC_MISMATCH", "TEMPORAL_MISMATCH", "SOURCE_LAG",
    "MISSING_DATA", "EVENT_GRANULARITY_MISMATCH", "VERSION_CONFLICT",
    "NUMERIC_CONFLICT", "SOURCE_INDEPENDENCE_UNKNOWN", "UNRESOLVED")
RESULT_STATUSES = ("PENDING_VERIFICATION", "VERIFIED_CURRENT",
                   "VERIFIED_HISTORICAL_PIT", "CONFLICTED", "UNRESOLVED",
                   "SUPERSEDED")
GOVERNANCE_ACTIONS = ("OPEN", "ACKNOWLEDGED", "SELECTED_CANDIDATE",
                      "RESOLVED_WITH_BASIS", "UNRESOLVED_CONFIRMED",
                      "SUPERSEDED", "REOPENED")

# Versioned, explainable tolerance profiles. Each states its source and
# applicability; changing one requires a new profile version + audit.
# R1: profiles are versioned v2. A rounding explanation additionally
# requires per-record reported-precision evidence (see
# _precision_evidence) and its bound may never exceed the profile's
# max_rounding_bound: precision claims cannot be used to widen
# tolerance beyond the profile, however coarse they claim to be.
TOLERANCE_PROFILES = {
    "stock-daily-cny-v2": {
        "domain": "STOCK_DAILY", "version": "v2",
        "price_abs": "0.01", "volume_abs_shares": "1",
        "amount_abs_cny": "1", "amount_rel": "0.000001",
        "price_max_rounding_bound": "0.01",
        "volume_max_rounding_bound_shares": "1",
        "amount_max_rounding_bound_cny": "1",
        "source": "A-share minimum price tick 0.01 CNY; volume/amount "
                  "reported as integers (shares / CNY)",
        "conditions": "CNY unadjusted (NONE) bars, known units only; "
                      "rounding requires precision evidence"},
    "dividend-cash-per-share-v2": {
        "domain": "CORPORATE_ACTION", "version": "v2",
        "cash_abs_per_share": "0.00005",
        "cash_max_rounding_bound_per_share": "0.0001",
        "share_ratio_abs": "0.00000001",
        "share_ratio_max_rounding_bound": "0.0001",
        "source": "evidenced reported precisions 2026-12-18 (sina "
                  "3dp per-10-shares vs cninfo 4dp): rounding bound "
                  "is the sum of both half-units converted from each "
                  "side's original unit, capped at 0.001 per 10 "
                  "shares = 0.0001 per share",
        "conditions": "cash normalized to CNY/share; rounding class "
                      "requires precision evidence on both sides"},
    "factor-ratio-v2": {
        "domain": "ADJUST_FACTOR", "version": "v2",
        "ratio_rel": "0.000001",
        "source": "B04 DEFAULT_TOLERANCE retained unchanged; 300750 "
                  "rel diff 2.34e-5 stays FAIL (no widening)",
        "conditions": "same CUMULATIVE convention; step ratio only "
                      "when bases differ; four-record binding"},
}

# Registered source lineage catalog (code-defined claims; seeded into
# append-only DB versions with first-observed availability before use
# as PIT evidence). authorization UNVERIFIED = upstream licence not
# evidenced; AKShare use stays inside the owner's personal-research
# scope. independence_status here is per-source claim state; pairwise
# independence is derived, and stays UNKNOWN without evidence refs.
SOURCE_LINEAGE = [
    dict(provider_id="akshare_sina", upstream_source_id="sina",
         source_family="sina", data_domain="STOCK_DAILY",
         interface="stock_zh_a_hist_sina", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> sina finance",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["open", "high", "low", "close", "volume",
                           "amount"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN", semantic_basis="UNADJUSTED",
         units={"price": "CNY", "volume": "SHARES", "amount": "CNY"},
         independence_status="UNKNOWN",
         detail={"probe": "2026-12-18 OK 600519/000001/300750"}),
    dict(provider_id="akshare_tx", upstream_source_id="tencent",
         source_family="tencent", data_domain="STOCK_DAILY",
         interface="stock_zh_a_hist_tx", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> proxy.finance.qq.com; "
                    "C22 probe 2026-12-26 PC egress sh600519 "
                    "2026-12-14..25 OK 10 rows, OHLC exact vs "
                    "sina 40/40, evidence/c22",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["open", "high", "low", "close", "volume",
                           "amount"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN", semantic_basis="UNADJUSTED",
         units={"price": "CNY", "volume": "UNKNOWN",
                "amount": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"probe": "2026-12-18 read timeout x3 BLOCKED; "
                          "C22 2026-12-26 PC egress OK 10 rows "
                          "sh600519, OHLC exact vs sina 40/40, "
                          "volume rounded to nearest 100 and "
                          "amount to nearest 100 (diff vs sina "
                          "<=45/<=46, observation only, units "
                          "still UNKNOWN); catalog only, not "
                          "seeded into business DB (C22)"}),
    dict(provider_id="akshare_em", upstream_source_id="eastmoney",
         source_family="eastmoney", data_domain="STOCK_DAILY",
         interface="stock_zh_a_hist_em", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> eastmoney push2",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["open", "high", "low", "close", "volume",
                           "amount", "change_pct"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN", semantic_basis="UNADJUSTED",
         units={"price": "CNY", "volume": "UNKNOWN",
                "amount": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"probe": "2026-12-18 push2 rate-limited (explicit "
                          "upstream notice); not retried"}),
    dict(provider_id="baostock", upstream_source_id="baostock",
         source_family="baostock", data_domain="STOCK_DAILY",
         interface="query_history_k_data_plus",
         source_role="AGGREGATOR",
         source_ref="baostock 0.9.40 anonymous login protocol; "
                    "C22 probe 2026-12-26 PC egress sh.600519 "
                    "2026-12-14..25 OK 10 rows adjustflag=3 "
                    "(unadjusted), OHLC exact vs sina 40/40, "
                    "evidence/c22",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK", "INDEX"],
         supported_fields=["open", "high", "low", "close", "volume",
                           "amount"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN", semantic_basis="UNADJUSTED",
         units={"price": "CNY", "volume": "UNKNOWN",
                "amount": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"probe": "2026-12-18 login error 10002007 "
                          "connection reset BLOCKED; C22 "
                          "2026-12-26 PC egress login/query OK "
                          "10 rows sh.600519, OHLC exact vs sina "
                          "40/40, volume exact 10/10, amount "
                          "sub-CNY diff vs sina integer amount "
                          "(max 0.50, observation only, units "
                          "still UNKNOWN); catalog only, not "
                          "seeded into business DB (C22)"}),
    dict(provider_id="akshare_sina_factor", upstream_source_id="sina",
         source_family="sina", data_domain="ADJUST_FACTOR",
         interface="stock_zh_a_hist_sina:adjust=hfq-factor",
         source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> sina hfq.js change points",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["effective_date", "factor"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="CUMULATIVE_BACKWARD",
         units={"factor": "RATIO"},
         independence_status="UNKNOWN",
         detail={"note": "same upstream as akshare_sina: agreement "
                         "between them is never independent"}),
    dict(provider_id="akshare_cninfo_dividend",
         upstream_source_id="cninfo", source_family="cninfo",
         data_domain="CORPORATE_ACTION",
         interface="stock_dividend_cninfo", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> cninfo secondary view "
                    "(not official announcement original)",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["announcement_date", "record_date",
                           "ex_date", "payment_date", "cash_amount",
                           "bonus_ratio", "capitalization_ratio"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="IMPLEMENTATION_ANNOUNCEMENT_DATE",
         units={"cash": "CNY_PER_10_SHARES",
                "ratio": "PER_10_SHARES"},
         independence_status="UNKNOWN",
         detail={"probe": "2026-12-18 lag: 600519 latest ex "
                          "2026-06-26 vs sina 2026-12-18"}),
    dict(provider_id="akshare_sina_dividend",
         upstream_source_id="sina", source_family="sina",
         data_domain="CORPORATE_ACTION",
         interface="stock_history_dividend_detail:indicator=dividend",
         source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> sina finance",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["announcement_date", "record_date",
                           "ex_date", "cash_amount", "bonus_ratio",
                           "capitalization_ratio"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="ANNOUNCEMENT_DATE_UNSPECIFIED_STAGE",
         units={"cash": "CNY_PER_10_SHARES",
                "ratio": "PER_10_SHARES"},
         independence_status="UNKNOWN",
         detail={"probe": "2026-12-18 300750 special dividend not "
                          "separately listed (granularity)"}),
    dict(provider_id="akshare_em_fhps", upstream_source_id="eastmoney",
         source_family="eastmoney", data_domain="CORPORATE_ACTION",
         interface="stock_fhps_detail_em", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> eastmoney",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["report_period", "cash_amount",
                           "record_date", "ex_date"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="PLAN_AND_LATEST_ANNOUNCEMENT_DATES",
         units={"cash": "CNY_PER_10_SHARES",
                "ratio": "PER_10_SHARES"},
         independence_status="UNKNOWN",
         detail={"probe": "B04 probe only; collection not wired; "
                          "eastmoney rate-limit history"}),
    dict(provider_id="tushare", upstream_source_id="tushare",
         source_family="tushare", data_domain="STOCK_DAILY",
         interface="daily", source_role="AGGREGATOR",
         source_ref="candidate only; no token/points purchased",
         authorization_status="BLOCKED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["STOCK"],
         supported_fields=["open", "high", "low", "close", "volume",
                           "amount"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN", semantic_basis="UNADJUSTED",
         units={"price": "CNY", "volume": "UNKNOWN",
                "amount": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"candidate": "not collected; availability and "
                              "independence unverified"}),
    # C03 fund-NAV lineage (2026-12-24 small sample). Manager sites
    # are the NAV producer/discloser, eastmoney republishes; but
    # pairwise independence stays UNKNOWN: eastmoney's production
    # chain (whether it republishes the same manager disclosure)
    # is not evidenced, authorization terms are UNVERIFIED on
    # every side, and revision policies are UNKNOWN. Numeric
    # agreement therefore stays PENDING_VERIFICATION.
    dict(provider_id="eastmoney_fund_nav",
         upstream_source_id="eastmoney", source_family="eastmoney",
         data_domain="FUND_NAV",
         interface="fund.eastmoney.com/pingzhongdata/{code}.js",
         source_role="AGGREGATOR",
         source_ref="direct eastmoney upstream of akshare "
                    "fund_open_fund_info_em; C03 probe 2026-12-24 "
                    "5/5 OK, evidence/c03/nav-summary.md",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_FUND"],
         supported_security_types=["FUND"],
         supported_fields=["nav_date", "unit_nav",
                           "accumulated_nav"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="MANAGER_DISCLOSED_NAV_REPUBLISHED",
         units={"unit_nav": "CNY_PER_SHARE",
                "accumulated_nav": "CNY_PER_SHARE"},
         independence_status="UNKNOWN",
         detail={"gaps": "production chain vs manager disclosure "
                         "not evidenced; authorization UNVERIFIED; "
                         "revision policy UNKNOWN"}),
    dict(provider_id="efunds_official_nav",
         upstream_source_id="efunds", source_family="efunds",
         data_domain="FUND_NAV",
         interface="cdn.efunds.com.cn/market/2.0/{code}_1y.js",
         source_role="OFFICIAL",
         source_ref="E Fund official site CDN NAV series linked "
                    "from fund pages; C03 probe 2026-12-24 "
                    "110011/110020/118001 OK, fund-page table "
                    "cross-checked 110011 10d",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_FUND"],
         supported_security_types=["FUND"],
         supported_fields=["nav_date", "unit_nav",
                           "accumulated_nav"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="MANAGER_DISCLOSED_NAV",
         units={"unit_nav": "CNY_PER_SHARE",
                "accumulated_nav": "CNY_PER_SHARE"},
         independence_status="UNKNOWN",
         detail={"producer": "manager is NAV calculator/discloser "
                             "per prospectus disclosure clauses "
                             "(evidence/r6)",
                 "gaps": "site terms for systematic collection "
                         "not evidenced; revision policy UNKNOWN; "
                         "pairwise independence vs eastmoney "
                         "republication chain not evidenced"}),
    dict(provider_id="foresightfund_official_nav",
         upstream_source_id="foresightfund",
         source_family="foresightfund", data_domain="FUND_NAV",
         interface="foresightfund.com/common-web/chart/"
                   "fundnettable/getFundNetTableJson",
         source_role="OFFICIAL",
         source_ref="Foresight Fund official site NAV table API; "
                    "C03 probe 2026-12-24 008969 OK",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_FUND"],
         supported_security_types=["FUND"],
         supported_fields=["nav_date", "unit_nav",
                           "accumulated_nav"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="MANAGER_DISCLOSED_NAV",
         units={"unit_nav": "CNY_PER_SHARE",
                "accumulated_nav": "CNY_PER_SHARE"},
         independence_status="UNKNOWN",
         detail={"producer": "manager is NAV calculator/discloser "
                             "per fund contract (evidence/r6/008969)",
                 "gaps": "site terms not evidenced; revision "
                         "policy UNKNOWN; pairwise independence "
                         "vs eastmoney not evidenced"}),
    dict(provider_id="nffund_official_nav",
         upstream_source_id="nffund", source_family="nffund",
         data_domain="FUND_NAV",
         interface="nffund.com/nfwebApi/fund/newValueList",
         source_role="OFFICIAL",
         source_ref="China Southern official site NAV API; C03 "
                    "probe 2026-12-24 BLOCKED (POST timeout, XLS "
                    "truncated at 4096 bytes, retry same)",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_FUND"],
         supported_security_types=["FUND"],
         supported_fields=["nav_date", "unit_nav",
                           "accumulated_nav"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="MANAGER_DISCLOSED_NAV",
         units={"unit_nav": "CNY_PER_SHARE",
                "accumulated_nav": "CNY_PER_SHARE"},
         independence_status="UNKNOWN",
         detail={"availability": "BLOCKED 2026-12-24, two "
                                 "low-frequency retries failed",
                 "gaps": "no successful observation; terms and "
                         "revision policy UNKNOWN"}),
    # C17 index-daily lineage (2026-12-26 small sample). csindex/cni
    # are the index publishers' own sites reached via AKShare, sina
    # republishes; distinct upstreams are NOT evidenced independence:
    # sina's production chain (whether it republishes publisher or
    # exchange feeds) is not evidenced, every authorization is
    # UNVERIFIED, revision policies are UNKNOWN, and volume/amount
    # units are undeclared upstream (magnitude observations in
    # evidence/c17 are not unit declarations). Numeric agreement
    # therefore stays PENDING_VERIFICATION, VERIFIED stays 0.
    dict(provider_id="akshare_sina_index",
         upstream_source_id="sina", source_family="sina",
         data_domain="INDEX_DAILY",
         interface="index_zh_daily_sina", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> sina finance index history; "
                    "C17 probe 2026-12-26 sh000300/sz399001/"
                    "sh000905 OK, evidence/c17",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ", "CN"],
         supported_security_types=["INDEX"],
         supported_fields=["open", "high", "low", "close",
                           "volume"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="PRICE_INDEX_REPUBLISHED",
         units={"price": "INDEX_POINTS", "volume": "UNKNOWN",
                "amount": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "authorization UNVERIFIED (no licence "
                         "held by this project; sina's own vendor "
                         "licence does not transfer); revision "
                         "policy UNKNOWN; volume unit undeclared "
                         "(numeric scale equals csindex volume "
                         "60/60d x2 in C17, magnitude only, not a "
                         "unit declaration); no amount field",
                 "terms_check": "C18 2026-12-26: SSE data-service "
                         "vendor list (english.sse.com.cn/markets/"
                         "dataservice/list/, sha256 4db97725...d49) "
                         "names Beijing Sina Finance Information "
                         "Service Co., Ltd. as a Real Time China "
                         "Indices licensee (indices created by "
                         "CSIC/SSE): sina index values are licensed "
                         "redistribution of publisher values, not "
                         "independent production; pairwise "
                         "independence vs csindex/cni therefore "
                         "stays UNKNOWN (negative evidence), "
                         "never INDEPENDENT_EVIDENCED"}),
    dict(provider_id="akshare_csindex",
         upstream_source_id="csindex", source_family="csindex",
         data_domain="INDEX_DAILY",
         interface="index_hist_csindex", source_role="OFFICIAL",
         source_ref="akshare 1.20.81 -> csindex.com.cn "
                    "index-perf (CSI publisher site); C17 probe "
                    "2026-12-26 000300/000905 OK, evidence/c17",
         authorization_status="UNVERIFIED",
         supported_markets=["CN"],
         supported_security_types=["INDEX"],
         supported_fields=["open", "high", "low", "close",
                           "change", "change_pct", "volume",
                           "amount"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="PRICE_INDEX_PUBLISHER",
         units={"price": "INDEX_POINTS", "volume": "UNKNOWN",
                "amount": "UNKNOWN", "change_pct": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "no site terms granting systematic "
                         "collection or personal-research use "
                         "found (C18 check below); index licence "
                         "not held, formal admission needs owner "
                         "approval; revision policy UNKNOWN; "
                         "volume/amount/change_pct units "
                         "undeclared upstream (C17 magnitude: "
                         "amount consistent with CNY 100M scale, "
                         "change_pct consistent with percent; "
                         "observations, not declarations); "
                         "pairwise independence vs sina licensed "
                         "redistribution not evidenced",
                 "terms_check": "C18 2026-12-26 low-frequency "
                         "official-site check: csindex.com.cn "
                         "homepage is a JS shell with no terms "
                         "text (sha256 811bcea9...d8f4); official "
                         "CSIC publication legal statement "
                         "(oss-ch.csindex.com.cn 2025 semi-annual "
                         "report, sha256 46f093fc...9b3) reserves "
                         "copyright and bars copying/republishing/"
                         "citing/public release without prior "
                         "written consent of CSIC, trademarks "
                         "likewise; no personal-research or "
                         "systematic-collection permission found, "
                         "authorization stays UNVERIFIED"}),
    dict(provider_id="akshare_cni",
         upstream_source_id="cni", source_family="cni",
         data_domain="INDEX_DAILY",
         interface="index_hist_cni", source_role="OFFICIAL",
         source_ref="akshare 1.20.81 -> cnindex.com.cn "
                    "getIndexDailyDataWithDataFormat (CNI "
                    "publisher site); C17 probe 2026-12-26 "
                    "399001 OK, evidence/c17",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SZ", "CN"],
         supported_security_types=["INDEX"],
         supported_fields=["open", "high", "low", "close",
                           "change_pct", "volume", "amount"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="PRICE_INDEX_PUBLISHER",
         units={"price": "INDEX_POINTS", "volume": "UNKNOWN",
                "amount": "UNKNOWN", "change_pct": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "no site terms granting systematic "
                         "collection or personal-research use "
                         "found (C18 check below); index licence "
                         "not held, formal admission needs owner "
                         "approval; revision policy UNKNOWN; "
                         "volume/amount units undeclared and C17 "
                         "volume scale is not a constant multiple "
                         "of sina volume (ratio 3.4-3.6M varying), "
                         "so the quantity itself is UNRESOLVED; "
                         "akshare source divides change_pct by "
                         "100 (fraction form, library transform, "
                         "not upstream declaration); pairwise "
                         "independence vs sina licensed "
                         "redistribution not evidenced",
                 "terms_check": "C18 2026-12-26 low-frequency "
                         "official-site check: cnindex.com.cn "
                         "homepage carries no terms text (sha256 "
                         "f6e9b07e...9b4); SZSE Component Index "
                         "methodology (399001, szse.cn official "
                         "PDF 2019-02, sha256 212dc87d...9ee6) "
                         "states the index is SZSE property and "
                         "bars tracking/trading/benchmark use "
                         "without written permission of SZSE or "
                         "Shenzhen Securities Information, whose "
                         "disclaimer likewise bars copying or "
                         "redistributing file data without "
                         "written permission; no personal-"
                         "research permission found, "
                         "authorization stays UNVERIFIED"}),
    # C19 ETF-daily lineage (2026-12-26 small sample). Both sides
    # are aggregators republishing exchange bars; distinct
    # upstreams are NOT evidenced independence: neither production
    # chain is evidenced, every authorization is UNVERIFIED,
    # revision policies are UNKNOWN, volume/amount units are
    # undeclared upstream (AKShare 1.20.81 docstrings/source carry
    # no unit declaration; magnitude observations in evidence/c19
    # are not declarations), and the sina adjustment basis is
    # UNKNOWN while eastmoney adjust="" is NONE -- unlike bases
    # never upgrade. Numeric agreement therefore stays
    # PENDING_VERIFICATION, VERIFIED stays 0.
    dict(provider_id="akshare_em_etf",
         upstream_source_id="eastmoney", source_family="eastmoney",
         data_domain="ETF_DAILY",
         interface="fund_etf_hist_em", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> eastmoney push2his "
                    "stock/kline/get (adjust='' unadjusted); C19 "
                    "probe 2026-12-26 VM egress push2 "
                    "rate-limited, PC egress 510300/159915 OK "
                    "510500 rate-limited, never retried, "
                    "evidence/c19",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["ETF"],
         supported_fields=["open", "high", "low", "close",
                           "volume", "amount", "change_pct"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="UNADJUSTED",
         units={"price": "CNY", "volume": "UNKNOWN",
                "amount": "UNKNOWN", "change_pct": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "authorization UNVERIFIED; revision "
                         "policy UNKNOWN; volume unit undeclared "
                         "(C19 sina/em volume ratio "
                         "99.99999-100.00001 over 60d x2: em "
                         "hands-like, sina shares-like, "
                         "magnitude only, not a declaration); "
                         "amount/change_pct units undeclared; "
                         "pairwise independence vs sina "
                         "republication chain not evidenced",
                 "etf_foundation_source_key": "akshare_em"}),
    dict(provider_id="akshare_sina_etf",
         upstream_source_id="sina", source_family="sina",
         data_domain="ETF_DAILY",
         interface="fund_etf_hist_sina", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> sina finance "
                    "hisdata_klc2/klc_kl.js; C19 probe "
                    "2026-12-26 sh510300/sz159915/sh510500 OK, "
                    "evidence/c19",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SH", "CN_SZ"],
         supported_security_types=["ETF"],
         supported_fields=["open", "high", "low", "close",
                           "volume"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="ADJUSTMENT_UNKNOWN",
         units={"price": "CNY", "volume": "UNKNOWN",
                "amount": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "authorization UNVERIFIED (sina terms "
                         "RESTRICTED per C03 record; no licence "
                         "held by this project); revision policy "
                         "UNKNOWN; adjustment basis UNKNOWN, "
                         "never labelled NONE; volume unit "
                         "undeclared (C19 magnitude 510300 "
                         "2026-12-25 volume 936467332 is "
                         "shares-like, magnitude only, not a "
                         "unit declaration); no amount field; "
                         "pairwise independence vs eastmoney "
                         "republication chain not evidenced",
                 "etf_foundation_source_key": "akshare_sina"}),
    # C20 commodity main-continuous lineage (2026-12-26). Both
    # sides are aggregators republishing exchange futures bars as
    # a spliced main-contract series: the rollover rule and the
    # contract identity behind each date are not disclosed by
    # either interface, so a spliced series is never a single
    # contract's history (C08 rollover evidence stays BLOCKED).
    # Eastmoney is requested with fqt=1 (adjusted continuous) in
    # akshare 1.20.81 source, sina main-continuous carries no
    # adjustment parameter -- unlike bases. Price units are
    # per-product (CNY/g, CNY/t, ...) and undeclared by the
    # interfaces, volume/open-interest/amount units likewise
    # UNKNOWN. Authorization UNVERIFIED, independence UNKNOWN:
    # numeric agreement stays PENDING_VERIFICATION, VERIFIED 0.
    dict(provider_id="akshare_sina_futures_main",
         upstream_source_id="sina", source_family="sina",
         data_domain="COMMODITY",
         interface="futures_main_sina", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> sina finance "
                    "InnerFuturesNewService.getDailyKLine "
                    "main-continuous (AU0/RB0/CU0 form); C20 "
                    "probe 2026-12-26 AU0/RB0/CU0 OK 78 rows "
                    "each 2026-09-01..2026-12-25, OHLC/settle/"
                    "open-interest exact vs SHFE official "
                    "max-OI contract 2d x3 (AU volume off by "
                    "1 on 2026-12-25), evidence/c20",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SHFE", "CN_DCE", "CN_CZCE",
                            "CN_INE", "CN_GFEX"],
         supported_security_types=["FUTURES_MAIN_CONTINUOUS"],
         supported_fields=["open", "high", "low", "close",
                           "volume", "open_interest", "settle"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="MAIN_CONTRACT_SPLICED",
         units={"price": "UNKNOWN", "volume": "UNKNOWN",
                "amount": "UNKNOWN", "open_interest": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "authorization UNVERIFIED (sina terms "
                         "RESTRICTED per C03 record; no licence "
                         "held by this project); revision policy "
                         "UNKNOWN; main-contract rollover rule "
                         "and per-date contract identity "
                         "undisclosed, spliced series never "
                         "single-contract history (C08 rollover "
                         "evidence BLOCKED); price unit "
                         "per-product undeclared; volume/"
                         "open-interest units undeclared; no "
                         "amount field; pairwise independence "
                         "vs eastmoney republication chain not "
                         "evidenced"}),
    dict(provider_id="akshare_em_futures",
         upstream_source_id="eastmoney", source_family="eastmoney",
         data_domain="COMMODITY",
         interface="futures_hist_em", source_role="AGGREGATOR",
         source_ref="akshare 1.20.81 -> eastmoney push2his "
                    "stock/kline/get fqt=1 (adjusted "
                    "main-continuous); C20 probe 2026-12-26 "
                    "BLOCKED both egress (VM futsse-static "
                    "proxy disconnect, PC push2 rate-limited, "
                    "never retried), evidence/c20",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SHFE", "CN_DCE", "CN_CZCE",
                            "CN_INE", "CN_GFEX"],
         supported_security_types=["FUTURES_MAIN_CONTINUOUS"],
         supported_fields=["open", "high", "low", "close",
                           "volume", "amount", "open_interest",
                           "change_pct"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="MAIN_CONTRACT_ADJUSTED",
         units={"price": "UNKNOWN", "volume": "UNKNOWN",
                "amount": "UNKNOWN", "open_interest": "UNKNOWN",
                "change_pct": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "authorization UNVERIFIED; revision "
                         "policy UNKNOWN; fqt=1 adjusted "
                         "continuous basis unlike sina spliced "
                         "basis, rollover/adjustment rule "
                         "undisclosed (C08 rollover evidence "
                         "BLOCKED); price unit per-product "
                         "undeclared; volume/amount/open-"
                         "interest/change_pct units undeclared; "
                         "push2 rate-limit history; pairwise "
                         "independence vs sina republication "
                         "chain not evidenced"}),
    # SHFE is the exchange itself publishing per-contract daily
    # bars: producer-side values, SINGLE_CONTRACT basis. Sina
    # main-continuous matching the max-open-interest contract
    # evidences republication fidelity and that date's contract
    # identity, never independent production -- pairwise
    # independence stays UNKNOWN, authorization UNVERIFIED (no
    # site terms granting systematic collection evidenced).
    dict(provider_id="akshare_shfe_daily",
         upstream_source_id="shfe", source_family="shfe",
         data_domain="COMMODITY",
         interface="futures_daily_shfe", source_role="OFFICIAL",
         source_ref="akshare 1.20.81 -> tsite.shfe.com.cn "
                    "official daily per-contract bars; C20 "
                    "probe 2026-12-26 20261224/20261225 OK "
                    "312 contracts/day, evidence/c20",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_SHFE"],
         supported_security_types=["FUTURES_CONTRACT"],
         supported_fields=["open", "high", "low", "close",
                           "volume", "amount", "open_interest",
                           "settle", "pre_settle"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="SINGLE_CONTRACT",
         units={"price": "UNKNOWN", "volume": "UNKNOWN",
                "amount": "UNKNOWN", "open_interest": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "authorization UNVERIFIED (no site "
                         "terms granting systematic collection "
                         "or personal-research use evidenced; "
                         "formal admission needs owner "
                         "approval); revision policy UNKNOWN "
                         "(C20 AU2702 2026-12-25 volume differs "
                         "by 1 vs sina, timing/revision "
                         "unresolved); price unit per-product "
                         "undeclared in interface; volume/"
                         "amount/open-interest units undeclared "
                         "(turnover magnitude consistent with "
                         "10k-CNY scale, observation only); "
                         "SHFE varieties only (DCE/CZCE/INE/GFEX "
                         "official dailies registered C21, "
                         "catalog only); pairwise independence vs "
                         "aggregator republication not evidenced "
                         "as independent production"}),
    # C21 remaining exchange official dailies (2026-12-26).
    # Catalog registration only: NOT seeded into the business DB
    # and NOT formal admission (owner decision pending, as SHFE
    # in C20). CZCE/INE probed OK from VM egress, GFEX OK from
    # PC egress (VM timeout/empty), DCE BLOCKED both egress
    # (VM timeout, PC HTTP 412 anti-bot; never bypassed).
    # Sina main-continuous matching the max-open-interest
    # contract evidences republication fidelity and that date's
    # contract identity, never independent production.
    dict(provider_id="akshare_dce_daily",
         upstream_source_id="dce", source_family="dce",
         data_domain="COMMODITY",
         interface="futures_daily_dce", source_role="OFFICIAL",
         source_ref="akshare 1.20.81 -> dce.com.cn official "
                    "daily per-contract bars; C21 probe "
                    "2026-12-26 BLOCKED both egress (VM read "
                    "timeout, PC HTTP 412 anti-bot, never "
                    "bypassed/retried), evidence/c21",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_DCE"],
         supported_security_types=["FUTURES_CONTRACT"],
         supported_fields=["open", "high", "low", "close",
                           "volume", "amount", "open_interest",
                           "settle", "pre_settle"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="SINGLE_CONTRACT",
         units={"price": "UNKNOWN", "volume": "UNKNOWN",
                "amount": "UNKNOWN", "open_interest": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "BLOCKED probe: dce.com.cn anti-bot "
                         "HTTP 412 on PC egress and VM read "
                         "timeout 2026-12-26, no numeric sample "
                         "obtained, never bypassed; authorization "
                         "UNVERIFIED (no site terms granting "
                         "systematic collection evidenced; formal "
                         "admission needs owner approval); "
                         "revision policy UNKNOWN; price/volume/"
                         "amount/open-interest units undeclared "
                         "in interface; pairwise independence vs "
                         "aggregator republication not evidenced"}),
    dict(provider_id="akshare_czce_daily",
         upstream_source_id="czce", source_family="czce",
         data_domain="COMMODITY",
         interface="futures_daily_czce", source_role="OFFICIAL",
         source_ref="akshare 1.20.81 -> czce.com.cn official "
                    "daily per-contract bars; C21 probe "
                    "2026-12-26 20261224/20261225 OK 247 "
                    "contracts/day, SR705 max-OI exact vs sina "
                    "SR0 2d, evidence/c21",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_CZCE"],
         supported_security_types=["FUTURES_CONTRACT"],
         supported_fields=["open", "high", "low", "close",
                           "volume", "amount", "open_interest",
                           "settle", "pre_settle"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="SINGLE_CONTRACT",
         units={"price": "UNKNOWN", "volume": "UNKNOWN",
                "amount": "UNKNOWN", "open_interest": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "authorization UNVERIFIED (no site "
                         "terms granting systematic collection "
                         "evidenced; formal admission needs owner "
                         "approval); revision policy UNKNOWN; "
                         "price unit per-product undeclared; "
                         "volume/amount/open-interest units "
                         "undeclared (turnover magnitude "
                         "consistent with 10k-CNY scale, "
                         "observation only); pairwise "
                         "independence vs aggregator "
                         "republication not evidenced as "
                         "independent production"}),
    dict(provider_id="akshare_ine_daily",
         upstream_source_id="ine", source_family="ine",
         data_domain="COMMODITY",
         interface="futures_daily_ine", source_role="OFFICIAL",
         source_ref="akshare 1.20.81 -> ine.cn official daily "
                    "per-contract bars; C21 probe 2026-12-26 "
                    "20261224/20261225 OK 66 contracts/day, "
                    "SC2702 max-OI OHLC/settle/OI exact vs sina "
                    "SC0 2d (volume off by 2 and 5), "
                    "evidence/c21",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_INE"],
         supported_security_types=["FUTURES_CONTRACT"],
         supported_fields=["open", "high", "low", "close",
                           "volume", "amount", "open_interest",
                           "settle", "pre_settle"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="SINGLE_CONTRACT",
         units={"price": "UNKNOWN", "volume": "UNKNOWN",
                "amount": "UNKNOWN", "open_interest": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "authorization UNVERIFIED (no site "
                         "terms granting systematic collection "
                         "evidenced; formal admission needs owner "
                         "approval); revision policy UNKNOWN "
                         "(C21 SC2702 volume differs by 2 and 5 "
                         "vs sina, timing/revision unresolved); "
                         "price unit per-product undeclared; "
                         "volume/amount/open-interest units "
                         "undeclared (turnover magnitude "
                         "consistent with 10k-CNY scale, "
                         "observation only); pairwise "
                         "independence vs aggregator "
                         "republication not evidenced as "
                         "independent production"}),
    dict(provider_id="akshare_gfex_daily",
         upstream_source_id="gfex", source_family="gfex",
         data_domain="COMMODITY",
         interface="futures_daily_gfex", source_role="OFFICIAL",
         source_ref="akshare 1.20.81 -> gfex.com.cn official "
                    "daily per-contract bars; C21 probe "
                    "2026-12-26 VM timeout/empty, PC egress "
                    "20261224/20261225 OK 55 contracts/day, "
                    "SI2702 max-OI exact vs sina SI0 2d, "
                    "evidence/c21",
         authorization_status="UNVERIFIED",
         supported_markets=["CN_GFEX"],
         supported_security_types=["FUTURES_CONTRACT"],
         supported_fields=["open", "high", "low", "close",
                           "volume", "amount", "open_interest",
                           "settle", "pre_settle"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="SINGLE_CONTRACT",
         units={"price": "UNKNOWN", "volume": "UNKNOWN",
                "amount": "UNKNOWN", "open_interest": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "authorization UNVERIFIED (no site "
                         "terms granting systematic collection "
                         "evidenced; formal admission needs owner "
                         "approval); revision policy UNKNOWN; "
                         "price unit per-product undeclared; "
                         "volume/amount/open-interest units "
                         "undeclared (turnover magnitude "
                         "consistent with 10k-CNY scale, "
                         "observation only); VM egress "
                         "timeout/empty vs PC egress OK, "
                         "egress sensitivity unresolved; "
                         "pairwise independence vs aggregator "
                         "republication not evidenced as "
                         "independent production"}),
    # C22 Shenwan industry-index lineage (2026-12-26). Industry
    # classification/constituents have no lineage data_domain
    # enum yet (INDUSTRY domain would need a migration; 0033 is
    # owner-deferred and untouched), so only the industry INDEX
    # daily series is registered, under INDEX_DAILY. Catalog
    # only: NOT seeded into the business DB and NOT formal
    # admission (owner decision pending). Eastmoney industry
    # board probe was push2 rate-limited BLOCKED (never
    # retried), so no second-source industry sample exists;
    # classification basis (SW 2021 revision etc.) and
    # constituent PIT history are UNKNOWN, never backfilled.
    dict(provider_id="akshare_sw_industry_index",
         upstream_source_id="shenwan", source_family="shenwan",
         data_domain="INDEX_DAILY",
         interface="index_hist_sw",
         source_role="ORIGINAL_SUPPLIER",
         source_ref="akshare 1.20.81 -> www.swsresearch.com "
                    "Shenwan industry index history "
                    "(index_first_info_sw / index_hist_sw / "
                    "index_component_sw); C22 probe 2026-12-26 "
                    "PC egress first-level 31 industries, "
                    "801030 hist OK 6515 rows, component OK "
                    "413 rows = first-info constituent count "
                    "413, evidence/c22",
         authorization_status="UNVERIFIED",
         supported_markets=["CN"],
         supported_security_types=["INDUSTRY_INDEX"],
         supported_fields=["open", "high", "low", "close",
                           "volume", "amount"],
         time_precision="DATE", update_frequency="UNKNOWN",
         revision_policy="UNKNOWN",
         semantic_basis="PRICE_INDEX_PUBLISHER",
         units={"price": "INDEX_POINTS", "volume": "UNKNOWN",
                "amount": "UNKNOWN"},
         independence_status="UNKNOWN",
         detail={"gaps": "authorization UNVERIFIED (no site "
                         "terms granting systematic collection "
                         "evidenced; formal admission needs "
                         "owner approval); revision policy "
                         "UNKNOWN; classification version and "
                         "constituent PIT history UNKNOWN "
                         "(current component list only, never "
                         "backfilled as historical membership; "
                         "INDUSTRY lineage domain needs "
                         "migration, 0033 deferred); volume/"
                         "amount units undeclared (801030 "
                         "2026-12-25 volume 41.21646403 / "
                         "amount 484.08904527 magnitude "
                         "consistent with 100M scale, "
                         "observation only); akshare fetch "
                         "emitted unverified-HTTPS warning for "
                         "www.swsresearch.com (transport "
                         "verification gap upstream); no "
                         "second-source industry sample "
                         "(eastmoney board push2 rate-limited "
                         "BLOCKED C22, never retried); "
                         "pairwise independence not evidenced"}),
]


def _now():
    return datetime.now(timezone.utc)


def _s(v):
    return None if v is None else str(v)


def _canon_dec(v):
    d = _finite(v)
    return None if d is None else format(d.normalize(), "f")


# --- 1. source lineage / independence ---------------------------------------

def _lineage_payload(rec):
    keys = ("provider_id", "upstream_source_id", "source_family",
            "data_domain", "interface", "source_role", "source_ref",
            "authorization_status", "supported_markets",
            "supported_security_types", "supported_fields",
            "time_precision", "update_frequency", "revision_policy",
            "semantic_basis", "units", "independence_status",
            "independence_evidence_ref")
    return {k: rec.get(k) for k in keys}


def register_source_lineage(db: Session, rec: dict, *,
                            observed_at: datetime | None = None) -> dict:
    """Append one lineage version (A->B->A retained; identical to the
    latest version is idempotent). observed_at None => D-level unknown
    availability, never usable as PIT evidence."""
    if rec.get("data_domain") not in DATA_DOMAINS:
        raise ValueError(f"data_domain must be one of {DATA_DOMAINS}")
    if not rec.get("provider_id") or not rec.get("interface"):
        raise ValueError("provider_id and interface are required")
    if rec.get("independence_status") == "INDEPENDENT_EVIDENCED" and \
            (not rec.get("independence_evidence_ref")
             or not rec.get("upstream_source_id")):
        raise ValueError("INDEPENDENT_EVIDENCED requires an evidence "
                         "ref and a named upstream identity")
    payload = _lineage_payload(rec)
    # Hash binds the complete lineage claim including detail, so a
    # changed detail is a new version, never a silent duplicate.
    ph = _hash({**payload, "detail": rec.get("detail") or {}})
    existing = db.scalars(select(Quant2SourceLineageVersion).where(
        Quant2SourceLineageVersion.provider_id == rec["provider_id"],
        Quant2SourceLineageVersion.data_domain == rec["data_domain"])
        .order_by(Quant2SourceLineageVersion.created_at,
                  Quant2SourceLineageVersion.id)).all()
    latest = existing[-1] if existing else None
    if latest is not None and latest.raw_payload_hash == ph:
        return {"status": "DUPLICATE", "id": latest.id,
                "version": latest.version}
    observed = _aware(observed_at) if observed_at else None
    if observed is not None:
        # Monotonic availability: a new lineage claim may not be
        # backdated into a window an earlier registration already
        # governed, or it would rewrite historical PIT judgements.
        prior = [e for e in existing if e.available_at is not None]
        if prior and observed <= max(_aware(e.available_at)
                                     for e in prior):
            raise ValueError(
                "lineage observed_at must be strictly after every "
                "existing version's available_at (no backdating)")
    for k in ("supported_markets", "supported_security_types",
              "supported_fields"):
        payload[k] = payload.get(k) or []
    payload["units"] = payload.get("units") or {}
    row = Quant2SourceLineageVersion(
        **payload,
        observed_at=observed, available_at=observed,
        available_at_basis="FIRST_OBSERVED" if observed else "UNKNOWN",
        basis_level="B" if observed else "D",
        version=_next_version([e.version for e in existing]),
        raw_payload_hash=ph, detail=rec.get("detail") or {})
    db.add(row)
    db.commit()
    return {"status": "INSERTED", "id": row.id, "version": row.version}


def seed_source_lineage(db: Session, *,
                        observed_at: datetime | None = None) -> dict:
    observed = _aware(observed_at) if observed_at else _now()
    out = [register_source_lineage(db, rec, observed_at=observed)
           for rec in SOURCE_LINEAGE]
    return {"seeded": len(out),
            "inserted": sum(1 for o in out if o["status"] == "INSERTED"),
            "duplicates": sum(1 for o in out
                              if o["status"] == "DUPLICATE"),
            "observed_at": observed.isoformat()}


def _pit_visible(available_at, cutoff, *, basis_level=None,
                 quality_status=None) -> bool:
    """The single PIT visibility predicate for every governed object
    (source records, lineage, cross-source evidence, supersedes
    relations, governance actions): available strictly before the
    cutoff, never D-level, never invalid/quarantined quality.
    Future evidence can therefore never change a past state."""
    if available_at is None or not _aware(available_at) < cutoff:
        return False
    if basis_level is not None and basis_level not in ("A", "B"):
        return False
    if quality_status is not None and \
            quality_status not in VALID_QUALITY:
        return False
    return True


def _lineage_pick_detail(rows, cutoff):
    """Latest visible lineage version(s). Same-instant differing
    claims are a conflict: every conflicting version is returned so
    evidence can bind the complete proof, never an arbitrary pick."""
    vis = [r for r in rows if _pit_visible(
        r.available_at, cutoff, basis_level=r.basis_level)]
    if not vis:
        return None, False, []
    top = max(_aware(r.available_at) for r in vis)
    winners = sorted(
        [r for r in vis if _aware(r.available_at) == top],
        key=lambda r: r.id)
    conflict = len({r.raw_payload_hash for r in winners}) > 1
    return winners[0], conflict, winners


def _lineage_pick(rows, cutoff):
    row, conflict, _winners = _lineage_pick_detail(rows, cutoff)
    return row, conflict


def _lineage_visible_detail(db, provider_id, data_domain, cutoff):
    rows = db.scalars(select(Quant2SourceLineageVersion).where(
        Quant2SourceLineageVersion.provider_id == provider_id,
        Quant2SourceLineageVersion.data_domain == data_domain)).all()
    return _lineage_pick_detail(rows, cutoff)


def _lineage_visible(db, provider_id, data_domain, cutoff):
    row, conflict, _winners = _lineage_visible_detail(
        db, provider_id, data_domain, cutoff)
    return row, conflict


def _lineage_visible_any_detail(db, provider_id, cutoff):
    """Any-domain lineage: usable ONLY as negative evidence (same
    upstream => pseudo-independence), never to grant independence
    in a domain it does not describe."""
    rows = db.scalars(select(Quant2SourceLineageVersion).where(
        Quant2SourceLineageVersion.provider_id == provider_id)).all()
    return _lineage_pick_detail(rows, cutoff)


def _lineage_visible_any(db, provider_id, cutoff):
    row, conflict, _winners = _lineage_visible_any_detail(
        db, provider_id, cutoff)
    return row, conflict


def list_source_lineage(db: Session, cutoff: datetime | None = None):
    cutoff = _aware(cutoff) if cutoff else _now()
    keys = {(r.provider_id, r.data_domain) for r in db.scalars(
        select(Quant2SourceLineageVersion)).all()}
    items = []
    for provider_id, domain in sorted(keys):
        row, conflict = _lineage_visible(db, provider_id, domain,
                                         cutoff)
        if row is not None and not conflict:
            items.append(row)
    seeded = {(r.provider_id, r.data_domain) for r in items}
    catalog = [rec for rec in SOURCE_LINEAGE
               if (rec["provider_id"], rec["data_domain"]) not in seeded]
    return {"cutoff": cutoff.isoformat(), "items": items,
            "catalog_not_visible_at_cutoff": [
                {"provider_id": c["provider_id"],
                 "data_domain": c["data_domain"],
                 "upstream_source_id": c["upstream_source_id"]}
                for c in catalog]}


def independence_assessment(db: Session, left_source: str,
                            right_source: str, data_domain: str,
                            cutoff: datetime) -> dict:
    """Pairwise independence from lineage visible strictly before
    cutoff. Positive proof is bound to THIS data domain, the named
    upstream identities and the exact lineage versions (ids + raw
    hashes) visible at the cutoff: cross-domain lineage can only
    prove pseudo-independence (same upstream), never independence.
    Same-instant conflicting lineage claims fail closed to UNKNOWN.
    Otherwise UNKNOWN and independent_source_count stays None."""
    cutoff = _aware(cutoff)
    left, left_conflict, left_winners = _lineage_visible_detail(
        db, left_source, data_domain, cutoff)
    right, right_conflict, right_winners = _lineage_visible_detail(
        db, right_source, data_domain, cutoff)
    # Negative evidence only: any-domain lineage may show both
    # providers reach the same upstream in another domain.
    if left:
        left_any, left_any_conflict, left_any_winners = (
            left, left_conflict, left_winners)
    else:
        left_any, left_any_conflict, left_any_winners = \
            _lineage_visible_any_detail(db, left_source, cutoff)
    if right:
        right_any, right_any_conflict, right_any_winners = (
            right, right_conflict, right_winners)
    else:
        right_any, right_any_conflict, right_any_winners = \
            _lineage_visible_any_detail(db, right_source, cutoff)

    def _bind(row):
        if row is None:
            return None
        return {"id": row.id, "provider_id": row.provider_id,
                "version": row.version,
                "data_domain": row.data_domain,
                "interface": row.interface,
                "source_family": row.source_family,
                "source_role": row.source_role,
                "semantic_basis": row.semantic_basis,
                "units": row.units,
                "upstream_source_id": row.upstream_source_id,
                "independence_status": row.independence_status,
                "independence_evidence_ref":
                row.independence_evidence_ref,
                "authorization_status": row.authorization_status,
                "raw_payload_hash": row.raw_payload_hash,
                "available_at_basis": row.available_at_basis,
                "basis_level": row.basis_level,
                "available_at": _aware(row.available_at).isoformat()
                if row.available_at else None}

    conflict_records = []
    seen_conflicts = set()
    for side, conflict, winners in (
            ("left", left_conflict, left_winners),
            ("right", right_conflict, right_winners),
            ("left_any", left_any_conflict, left_any_winners),
            ("right_any", right_any_conflict, right_any_winners)):
        if conflict:
            for row in winners:
                # Domain-bound and any-domain views can surface the
                # same conflicting versions; bind each record once.
                key = (side.split("_")[0], row.id)
                if key in seen_conflicts:
                    continue
                seen_conflicts.add(key)
                conflict_records.append(
                    {"side": side, **_bind(row)})
    detail = {
        "left_source": left_source, "right_source": right_source,
        "data_domain": data_domain,
        "left_upstream": left.upstream_source_id if left else None,
        "right_upstream": right.upstream_source_id if right else None,
        "left_lineage_version": left.version if left else None,
        "right_lineage_version": right.version if right else None,
        "left_lineage": _bind(left), "right_lineage": _bind(right),
        "lineage_conflict": bool(left_conflict or right_conflict
                                 or left_any_conflict
                                 or right_any_conflict),
        "lineage_conflict_records": conflict_records,
        "lineage_visible_at_cutoff": bool(left and right)}
    same_upstream = bool(
        left_any is not None and right_any is not None
        and left_any.upstream_source_id
        and left_any.upstream_source_id
        == right_any.upstream_source_id)
    if left_source == right_source:
        status, count = "SAME_UPSTREAM", 1
        detail["reason"] = "identical provider_id"
    elif detail["lineage_conflict"]:
        status, count = "UNKNOWN", None
        detail["reason"] = ("conflicting lineage claims visible at "
                            "the same instant: fail-closed")
    elif same_upstream:
        status, count = "SAME_UPSTREAM", 1
        detail["reason"] = ("same upstream via different interface/"
                            "library/aggregator/domain: "
                            "pseudo-independence")
        detail["same_upstream_evidence"] = {
            "left": _bind(left_any), "right": _bind(right_any)}
    elif left is not None and right is not None \
            and left.data_domain == data_domain \
            and right.data_domain == data_domain \
            and left.upstream_source_id and right.upstream_source_id \
            and left.upstream_source_id != right.upstream_source_id \
            and left.independence_status == "INDEPENDENT_EVIDENCED" \
            and right.independence_status == "INDEPENDENT_EVIDENCED" \
            and left.independence_evidence_ref \
            and right.independence_evidence_ref \
            and left.authorization_status != "BLOCKED" \
            and right.authorization_status != "BLOCKED":
        status, count = "INDEPENDENT_EVIDENCED", 2
        detail["reason"] = ("distinct upstreams with domain-bound "
                            "evidence refs at bound lineage versions")
        detail["evidence_refs"] = [left.independence_evidence_ref,
                                   right.independence_evidence_ref]
    else:
        status, count = "UNKNOWN", None
        detail["reason"] = ("independence not proven for this domain "
                            "(missing domain lineage at cutoff, "
                            "unknown upstream, blocked authorization, "
                            "or no independence evidence)")
    return {"status": status, "source_count": 2,
            "independent_source_count": count, "detail": detail}


# --- 2. unit normalization / rounding evidence -------------------------------

def normalize_volume(value, unit):
    """-> shares Decimal or None (unknown unit never guessed)."""
    v = _finite(value)
    if v is None:
        return None
    if unit == "SHARES":
        return v
    if unit in ("LOTS", "HANDS"):
        return v * Decimal(100)
    return None


def normalize_amount(value, unit):
    """-> CNY Decimal or None."""
    v = _finite(value)
    if v is None:
        return None
    mult = {"CNY": Decimal(1), "CNY_THOUSAND": Decimal(1000),
            "CNY_TEN_THOUSAND": Decimal(10000)}
    return v * mult[unit] if unit in mult else None


def normalize_cash_per_share(amount, unit):
    v = _finite(amount)
    if v is None:
        return None
    if unit in ("CNY_PER_10_SHARES", "PER_10_SHARES"):
        return v / Decimal(10)
    if unit in ("CNY_PER_SHARE", "PER_SHARE"):
        return v
    return None


def _precision_evidence(record, field, expected_unit, raw_value):
    """Reported-precision evidence bound to one source record.

    Precision is NEVER inferred from the stored value (Decimal
    normalize() turns 10.00 into 1E+1 and would fabricate a 0.5
    rounding bound). It must come from explicit supplier/raw-data
    metadata in record.detail["reported_precision"][field]:
    {unit, decimal_places, evidence_ref}. The unit must equal the
    record's actual unit, the value must be representable at the
    claimed precision, and an evidence ref is mandatory. Anything
    else returns None and no rounding explanation is available."""
    detail = getattr(record, "detail", None)
    if not isinstance(detail, dict):
        return None
    entry = (detail.get("reported_precision") or {}).get(field) \
        if isinstance(detail.get("reported_precision"), dict) \
        else None
    if not isinstance(entry, dict):
        return None
    places = entry.get("decimal_places")
    if isinstance(places, bool) or not isinstance(places, int) \
            or not 0 <= places <= 12:
        return None
    if entry.get("unit") != expected_unit:
        return None
    if not entry.get("evidence_ref"):
        return None
    value = _finite(raw_value)
    if value is None:
        return None
    scaled = value * (Decimal(10) ** places)
    if scaled != scaled.to_integral_value():
        return None  # value not representable at claimed precision
    return {"field": field, "unit": expected_unit,
            "decimal_places": places,
            "evidence_ref": entry["evidence_ref"],
            "source": getattr(record, "source", None),
            "record_id": getattr(record, "id", None)}


def rounding_bound(left_evidence, right_evidence, *,
                   left_unit_factor, right_unit_factor,
                   max_bound):
    """Sum of both half-units, each converted from its own original
    unit into normalized units. None without evidence on BOTH
    sides; None (fail-closed) when the claimed bound would exceed
    the profile cap, so coarse precision claims cannot widen
    tolerance. left/right_unit_factor: normalized units per one
    original unit (e.g. CNY_PER_10_SHARES -> 1/10 per share)."""
    if not left_evidence or not right_evidence:
        return None
    bound = (Decimal(1).scaleb(-left_evidence["decimal_places"])
             / Decimal(2) * left_unit_factor
             + Decimal(1).scaleb(-right_evidence["decimal_places"])
             / Decimal(2) * right_unit_factor)
    if bound > max_bound:
        return None
    return bound


def _field_verdict(left, right, *, tolerance_abs, rounding=None):
    """EXACT (diff==0 only) / ROUNDING / WITHIN_TOLERANCE /
    CONFLICT / MISSING. A non-zero difference is never EXACT."""
    if left is None or right is None:
        return "MISSING", None
    diff = abs(left - right)
    if diff == 0:
        return "EXACT", diff
    if rounding is not None and diff <= rounding:
        return "ROUNDING", diff
    if diff <= tolerance_abs:
        return "WITHIN_TOLERANCE", diff
    return "CONFLICT", diff


def _class_for_verdict(verdict):
    return {"ROUNDING": "ROUNDING_DIFFERENCE",
            "WITHIN_TOLERANCE": "WITHIN_TOLERANCE_DIFFERENCE",
            "CONFLICT": "NUMERIC_CONFLICT",
            "MISSING": "MISSING_DATA"}.get(verdict)


# --- C17 index-daily small-sample comparison (pure, no DB) -------------------
INDEX_OHLC_FIELDS = ("open", "high", "low", "close")
INDEX_PRICE_TOLERANCE = Decimal("0.01")


def _index_rows_by_date(rows, side):
    out = {}
    for r in rows:
        raw = r.get("trade_date") if isinstance(r, dict) else None
        if raw is None:
            raise ValueError(f"{side} row missing trade_date")
        d = raw if isinstance(raw, date) else date.fromisoformat(
            str(raw)[:10])
        if d in out:
            raise ValueError(f"{side} duplicate trade_date {d}")
        out[d] = r
    return out


def compare_index_daily_sample(left_rows, right_rows, *,
                               left_source, right_source,
                               independence_status="UNKNOWN",
                               price_tolerance=INDEX_PRICE_TOLERANCE,
                               volume_units_verified=False,
                               amount_units_verified=False,
                               volume_amount_rel_tolerance=
                               Decimal("0.001")) -> dict:
    """Pure OHLC comparison of two index-daily samples (C17).

    Rows are dicts with trade_date + open/high/low/close (volume /
    amount optional). Classification per field per union date:
    EXACT (diff == 0 only; a non-zero difference is never EXACT),
    WITHIN_TOLERANCE (0 < diff <= price_tolerance), CONFLICT,
    MISSING (date or value absent on one side). Volume/amount are
    UNRESOLVED unless BOTH sides' units are verified by the caller
    from upstream declarations -- magnitude similarity is not a
    unit declaration, so unverified units never compare, however
    equal the numbers look.

    This function never grants VERIFIED: it binds no lineage
    versions and checks no authorization, so even an
    INDEPENDENT_EVIDENCED claim passed in caps at
    PENDING_VERIFICATION (the DB-bound B05 path is the only route
    to VERIFIED_*). formal_use_allowed is always False.
    """
    tol = _finite(price_tolerance)
    if tol is None or tol <= 0:
        raise ValueError("price_tolerance must be a positive number")
    rel = _finite(volume_amount_rel_tolerance)
    if rel is None or rel < 0:
        raise ValueError("volume_amount_rel_tolerance must be >= 0")
    left = _index_rows_by_date(left_rows, "left")
    right = _index_rows_by_date(right_rows, "right")
    dates = sorted(set(left) | set(right))
    fields = {}
    for f in INDEX_OHLC_FIELDS:
        counts = {"EXACT": 0, "WITHIN_TOLERANCE": 0, "CONFLICT": 0,
                  "MISSING": 0}
        max_diff = None
        conflict_dates, missing_dates = [], []
        for d in dates:
            lv = _finite(left[d].get(f)) if d in left else None
            rv = _finite(right[d].get(f)) if d in right else None
            verdict, diff = _field_verdict(lv, rv, tolerance_abs=tol)
            key = {"WITHIN_TOLERANCE": "WITHIN_TOLERANCE"}.get(
                verdict, verdict)
            counts[key] += 1
            if diff is not None and (max_diff is None
                                     or diff > max_diff):
                max_diff = diff
            if verdict == "CONFLICT":
                conflict_dates.append(d.isoformat())
            if verdict == "MISSING":
                missing_dates.append(d.isoformat())
        fields[f] = {"counts": counts,
                     "max_abs_diff": _s(max_diff),
                     "conflict_dates": conflict_dates,
                     "missing_dates": missing_dates}
    unresolved = {}
    for f, verified in (("volume", volume_units_verified),
                        ("amount", amount_units_verified)):
        if not verified:
            unresolved[f] = {"status": "UNRESOLVED",
                             "reason": "units not verified from "
                                       "upstream declarations; "
                                       "not compared",
                             "compared": 0}
            continue
        counts = {"EXACT": 0, "WITHIN_TOLERANCE": 0, "CONFLICT": 0,
                  "MISSING": 0}
        for d in dates:
            lv = _finite(left[d].get(f)) if d in left else None
            rv = _finite(right[d].get(f)) if d in right else None
            if lv is None or rv is None:
                counts["MISSING"] += 1
            elif lv == rv:
                counts["EXACT"] += 1
            elif max(abs(lv), abs(rv)) > 0 and \
                    abs(lv - rv) / max(abs(lv), abs(rv)) <= rel:
                counts["WITHIN_TOLERANCE"] += 1
            else:
                counts["CONFLICT"] += 1
        unresolved[f] = {"status": "COMPARED", "counts": counts,
                         "compared": sum(counts.values())}
    ohlc_conflict = any(fields[f]["counts"]["CONFLICT"]
                        for f in INDEX_OHLC_FIELDS)
    ohlc_missing = any(fields[f]["counts"]["MISSING"]
                       for f in INDEX_OHLC_FIELDS)
    if ohlc_conflict:
        result = "CONFLICTED"
    elif ohlc_missing or not dates:
        result = "UNRESOLVED"
    else:
        # Agreement + UNKNOWN (or even claimed-evidenced)
        # independence: pure function grants no VERIFIED.
        result = "PENDING_VERIFICATION"
    return {"left_source": left_source, "right_source": right_source,
            "data_domain": "INDEX_DAILY", "scope": "OHLC_ONLY",
            "price_tolerance": _s(tol),
            "independence_status": independence_status,
            "dates": [d.isoformat() for d in dates],
            "common_dates": [d.isoformat() for d in dates
                             if d in left and d in right],
            "missing_left_dates": [d.isoformat() for d in dates
                                   if d not in left],
            "missing_right_dates": [d.isoformat() for d in dates
                                    if d not in right],
            "fields": fields, "volume_amount": unresolved,
            "result_status": result, "verified_count": 0,
            "formal_use_allowed": False}


# --- C30 index multi-subject batch summary (pure, no DB) -------------------
# C17 compared single index pairs (sina aggregator vs the CSI/CNI
# publisher); the ETF (C28), NAV (C29) and stock (C27) domains
# each gained a batch summary, index had none. Registered pairs
# are publisher-bound by subject prefix: CSI: subjects pair
# akshare_sina_index vs akshare_csindex, SZSE: subjects pair
# akshare_sina_index vs akshare_cni. A pair naming the wrong
# publisher for its subject is a contract violation, not data.
INDEX_AGGREGATOR_SOURCE = "akshare_sina_index"
INDEX_PUBLISHER_BY_PREFIX = {"CSI": "akshare_csindex",
                             "SZSE": "akshare_cni"}


def summarize_index_multi_subject_sample(expected_subjects,
                                         subject_pairs) -> dict:
    """Aggregate per-subject index pair comparisons (C30).

    ``subject_pairs`` maps each expected subject (``CSI:000016``
    / ``SZSE:399006`` form) to its compare_index_daily_sample
    output for the registered sina-vs-publisher pair, or None /
    absent when a source was BLOCKED for that subject. The batch
    summary is deliberately weaker than its inputs: any subject
    CONFLICTED -> CONFLICTED; any subject missing/unresolved ->
    UNRESOLVED (a BLOCKED subject is never silently dropped so
    the survivors can claim batch agreement); all subjects
    PENDING_VERIFICATION -> PENDING_VERIFICATION. Sina is
    licensed redistribution of publisher values (C18), so
    agreement never evidences independent production: no input
    state -- including a forged VERIFIED pair result -- can
    raise the summary above PENDING_VERIFICATION,
    verified_count is always 0 and formal_use_allowed always
    False. Malformed input (empty/duplicate/malformed expected
    subjects, unexpected subject, wrong publisher for the
    subject prefix, non-INDEX domain, unknown result_status)
    fails closed with ValueError.
    """
    import re as _re
    subjects = list(expected_subjects or [])
    if not subjects or len(set(subjects)) != len(subjects) or \
            not all(isinstance(s, str) and
                    _re.fullmatch(r"(CSI|SZSE):\d{6}", s)
                    for s in subjects):
        raise ValueError("expected_subjects must be distinct "
                         "CSI:/SZSE: 6-digit subject ids")
    if not isinstance(subject_pairs, dict):
        raise ValueError("subject_pairs must be a dict "
                         "subject -> pair result or None")
    unexpected = sorted(set(subject_pairs) - set(subjects))
    if unexpected:
        raise ValueError(f"unexpected subjects {unexpected}")
    seen = {}
    for subject in subjects:
        pair = subject_pairs.get(subject)
        if pair is None:
            continue
        if not isinstance(pair, dict):
            raise ValueError("pair results must be dicts or None")
        if pair.get("data_domain") != "INDEX_DAILY":
            raise ValueError("pair result data_domain must be "
                             "INDEX_DAILY")
        publisher = INDEX_PUBLISHER_BY_PREFIX[
            subject.split(":", 1)[0]]
        if frozenset((pair.get("left_source"),
                      pair.get("right_source"))) != frozenset(
                          (INDEX_AGGREGATOR_SOURCE, publisher)):
            raise ValueError(
                f"pair sources for {subject} must be exactly "
                f"akshare_sina_index vs {publisher}")
        status = pair.get("result_status")
        if status not in ("PENDING_VERIFICATION", "CONFLICTED",
                          "UNRESOLVED"):
            raise ValueError(f"unknown result_status {status!r}; "
                             "pure comparisons never emit VERIFIED")
        if pair.get("verified_count") != 0 or \
                pair.get("formal_use_allowed") is not False:
            raise ValueError("pair result claims verified/formal; "
                             "refusing to aggregate")
        seen[subject] = pair
    missing_subjects = [s for s in subjects if s not in seen]
    # Standing blockers of the index domain (C17/C18): they hold
    # for every pair in the batch, compared or not.
    blockers = ["AUTHORIZATION_UNVERIFIED",
                "INDEPENDENCE_UNKNOWN",
                "REVISION_POLICY_UNKNOWN",
                "VOLUME_AMOUNT_UNITS_UNKNOWN"]
    for pair in seen.values():
        for b in pair.get("blockers") or []:
            if b not in blockers:
                blockers.append(b)
    if missing_subjects:
        blockers.append("SUBJECT_PAIR_MISSING")
    statuses = [p["result_status"] for p in seen.values()]
    if "CONFLICTED" in statuses:
        result = "CONFLICTED"
    elif missing_subjects or "UNRESOLVED" in statuses or \
            not statuses:
        result = "UNRESOLVED"
    else:
        result = "PENDING_VERIFICATION"
    totals = {k: 0 for k in ("EXACT", "WITHIN_TOLERANCE",
                             "CONFLICT", "MISSING")}
    for pair in seen.values():
        for f in INDEX_OHLC_FIELDS:
            counts = (pair.get("fields") or {}).get(f, {}) \
                .get("counts") or {}
            for k in totals:
                totals[k] += int(counts.get(k) or 0)
    return {"data_domain": "INDEX_DAILY",
            "subjects": subjects,
            "subjects_compared": len(seen),
            "missing_subjects": missing_subjects,
            "subject_statuses": {
                s: (seen[s]["result_status"] if s in seen
                    else "MISSING_PAIR") for s in subjects},
            "ohlc_cell_totals": totals,
            "blockers": blockers,
            "result_status": result,
            "verified_count": 0, "formal_use_allowed": False}


# --- C19 ETF-daily small-sample comparison (pure, no DB) --------------------
ETF_OHLC_FIELDS = INDEX_OHLC_FIELDS
ETF_PRICE_TOLERANCE = Decimal("0.01")
ETF_ADJUSTMENT_BASES = ("NONE", "FORWARD", "BACKWARD", "UNKNOWN")


def compare_etf_daily_sample(left_rows, right_rows, *,
                             left_source, right_source,
                             left_adjustment="UNKNOWN",
                             right_adjustment="UNKNOWN",
                             independence_status="UNKNOWN",
                             price_tolerance=ETF_PRICE_TOLERANCE,
                             volume_units_verified=False,
                             amount_units_verified=False,
                             volume_amount_rel_tolerance=
                             Decimal("0.001")) -> dict:
    """Pure OHLC comparison of two ETF-daily samples (C19).

    Same classification contract as compare_index_daily_sample
    (EXACT only on zero diff; volume/amount UNRESOLVED until both
    units are verified from upstream declarations -- a shares-like
    or hands-like magnitude is not a declaration), plus the ETF
    adjustment-basis gate: unless both sides carry the same known
    basis, ADJUSTMENT_BASIS_UNVERIFIED (or _MISMATCH for two known
    unlike bases) is recorded as a blocker and agreement caps at
    PENDING_VERIFICATION. This function never grants VERIFIED and
    formal_use_allowed is always False.
    """
    for side, basis in (("left", left_adjustment),
                        ("right", right_adjustment)):
        if basis not in ETF_ADJUSTMENT_BASES:
            raise ValueError(
                f"{side}_adjustment must be one of "
                f"{ETF_ADJUSTMENT_BASES}: {basis!r}")
    out = compare_index_daily_sample(
        left_rows, right_rows, left_source=left_source,
        right_source=right_source,
        independence_status=independence_status,
        price_tolerance=price_tolerance,
        volume_units_verified=volume_units_verified,
        amount_units_verified=amount_units_verified,
        volume_amount_rel_tolerance=volume_amount_rel_tolerance)
    blockers = []
    if left_adjustment == "UNKNOWN" or \
            right_adjustment == "UNKNOWN":
        basis_status = "UNKNOWN"
        blockers.append("ADJUSTMENT_BASIS_UNVERIFIED")
    elif left_adjustment != right_adjustment:
        basis_status = "MISMATCH"
        blockers.append("ADJUSTMENT_BASIS_MISMATCH")
    else:
        basis_status = "COMPARABLE"
    if independence_status != "INDEPENDENT_EVIDENCED":
        blockers.append("INDEPENDENCE_UNKNOWN")
    if not volume_units_verified:
        blockers.append("VOLUME_UNIT_UNVERIFIED")
    if not amount_units_verified:
        blockers.append("AMOUNT_UNIT_UNVERIFIED")
    out.update({"data_domain": "ETF_DAILY",
                "left_adjustment": left_adjustment,
                "right_adjustment": right_adjustment,
                "adjustment_basis_status": basis_status,
                "blockers": blockers})
    # Agreement under any blocker (or even none) never exceeds
    # PENDING_VERIFICATION from a pure function.
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    return out


# --- C20 commodity main-continuous comparison (pure, no DB) -----------------
COMMODITY_OHLC_FIELDS = INDEX_OHLC_FIELDS
COMMODITY_BASES = ("MAIN_CONTRACT_SPLICED", "MAIN_CONTRACT_ADJUSTED",
                   "SINGLE_CONTRACT", "UNKNOWN")


def compare_commodity_daily_sample(left_rows, right_rows, *,
                                   left_source, right_source,
                                   price_tolerance,
                                   left_basis="UNKNOWN",
                                   right_basis="UNKNOWN",
                                   independence_status="UNKNOWN",
                                   volume_units_verified=False,
                                   amount_units_verified=False,
                                   open_interest_units_verified=False,
                                   volume_amount_rel_tolerance=
                                   Decimal("0.001")) -> dict:
    """Pure OHLC comparison of two commodity daily samples (C20).

    Same classification contract as compare_index_daily_sample
    (EXACT only on zero diff; volume/amount UNRESOLVED until both
    units are verified from upstream declarations), plus:

    - price_tolerance is mandatory with no default: futures tick
      sizes are per-product (AU 0.02 CNY/g, RB 1 CNY/t, CU 10
      CNY/t), so a universal tolerance would manufacture either
      conflicts or agreement. The caller states the product tick
      basis; a missing/non-positive tolerance fails closed.
    - series-basis gate: MAIN_CONTRACT_SPLICED (sina) vs
      MAIN_CONTRACT_ADJUSTED (eastmoney fqt=1) are unlike bases
      (BASIS_MISMATCH); UNKNOWN on either side is
      BASIS_UNVERIFIED. Even matching spliced/adjusted bases keep
      ROLLOVER_EVIDENCE_MISSING: neither interface discloses the
      rollover rule or per-date contract identity, and C08 keeps
      rollover evidence BLOCKED without it -- a spliced series is
      never single-contract history.
    - open interest joins volume/amount as UNRESOLVED until its
      unit is verified from an upstream declaration.

    This function never grants VERIFIED and formal_use_allowed is
    always False.
    """
    for side, basis in (("left", left_basis), ("right", right_basis)):
        if basis not in COMMODITY_BASES:
            raise ValueError(
                f"{side}_basis must be one of {COMMODITY_BASES}: "
                f"{basis!r}")
    tol = _finite(price_tolerance)
    if tol is None or tol <= 0:
        raise ValueError("price_tolerance must be a positive "
                         "per-product tick basis (no default)")
    out = compare_index_daily_sample(
        left_rows, right_rows, left_source=left_source,
        right_source=right_source,
        independence_status=independence_status,
        price_tolerance=tol,
        volume_units_verified=volume_units_verified,
        amount_units_verified=amount_units_verified,
        volume_amount_rel_tolerance=volume_amount_rel_tolerance)
    blockers = []
    if left_basis == "UNKNOWN" or right_basis == "UNKNOWN":
        basis_status = "UNKNOWN"
        blockers.append("BASIS_UNVERIFIED")
    elif left_basis != right_basis:
        basis_status = "MISMATCH"
        blockers.append("BASIS_MISMATCH")
    else:
        basis_status = "COMPARABLE"
    if left_basis in ("MAIN_CONTRACT_SPLICED",
                      "MAIN_CONTRACT_ADJUSTED") or \
            right_basis in ("MAIN_CONTRACT_SPLICED",
                            "MAIN_CONTRACT_ADJUSTED"):
        # Spliced/adjusted continuous series without disclosed
        # rollover rule or per-date contract identity: C08
        # rollover evidence stays BLOCKED however well OHLC agree.
        blockers.append("ROLLOVER_EVIDENCE_MISSING")
    if independence_status != "INDEPENDENT_EVIDENCED":
        blockers.append("INDEPENDENCE_UNKNOWN")
    if not volume_units_verified:
        blockers.append("VOLUME_UNIT_UNVERIFIED")
    if not amount_units_verified:
        blockers.append("AMOUNT_UNIT_UNVERIFIED")
    if not open_interest_units_verified:
        blockers.append("OPEN_INTEREST_UNIT_UNVERIFIED")
        out["volume_amount"]["open_interest"] = {
            "status": "UNRESOLVED",
            "reason": "units not verified from upstream "
                      "declarations; not compared",
            "compared": 0}
    else:
        rel = _finite(volume_amount_rel_tolerance)
        left = _index_rows_by_date(left_rows, "left")
        right = _index_rows_by_date(right_rows, "right")
        counts = {"EXACT": 0, "WITHIN_TOLERANCE": 0, "CONFLICT": 0,
                  "MISSING": 0}
        for d in sorted(set(left) | set(right)):
            lv = _finite(left[d].get("open_interest")) \
                if d in left else None
            rv = _finite(right[d].get("open_interest")) \
                if d in right else None
            if lv is None or rv is None:
                counts["MISSING"] += 1
            elif lv == rv:
                counts["EXACT"] += 1
            elif max(abs(lv), abs(rv)) > 0 and \
                    abs(lv - rv) / max(abs(lv), abs(rv)) <= rel:
                counts["WITHIN_TOLERANCE"] += 1
            else:
                counts["CONFLICT"] += 1
        out["volume_amount"]["open_interest"] = {
            "status": "COMPARED", "counts": counts,
            "compared": sum(counts.values())}
    out.update({"data_domain": "COMMODITY",
                "left_basis": left_basis,
                "right_basis": right_basis,
                "basis_status": basis_status,
                "blockers": blockers})
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    return out


# --- C31 commodity multi-subject batch summary (pure, no DB) ---------------
# C20/C21 compared single commodity pairs (sina main-continuous
# vs the exchange-official max-open-interest contract); the
# stock (C27), ETF (C28), NAV (C29) and index (C30) domains
# each gained a batch summary, commodity had none. Registered
# pairs are exchange-bound by subject prefix: SHFE: subjects
# pair akshare_sina_futures_main vs akshare_shfe_daily, and so
# on for CZCE/INE/GFEX/DCE. DCE is bindable so a BLOCKED DCE
# subject (anti-bot 412, C21) can be carried as missing, never
# silently dropped. A pair naming the wrong exchange official
# for its subject, the eastmoney adjusted-continuous source, or
# a basis pair other than spliced-vs-single-contract is a
# contract violation, not data.
COMMODITY_AGGREGATOR_SOURCE = "akshare_sina_futures_main"
COMMODITY_OFFICIAL_BY_PREFIX = {
    "SHFE": "akshare_shfe_daily",
    "CZCE": "akshare_czce_daily",
    "INE": "akshare_ine_daily",
    "GFEX": "akshare_gfex_daily",
    "DCE": "akshare_dce_daily"}


def summarize_commodity_multi_subject_sample(expected_subjects,
                                             subject_pairs) -> dict:
    """Aggregate per-subject commodity pair comparisons (C31).

    ``subject_pairs`` maps each expected subject (``SHFE:AG`` /
    ``GFEX:LC`` form) to its compare_commodity_daily_sample
    output for the registered sina-main-continuous vs
    exchange-official pair, or None / absent when a source was
    BLOCKED for that subject. The batch summary is deliberately
    weaker than its inputs: any subject CONFLICTED ->
    CONFLICTED; any subject missing/unresolved -> UNRESOLVED
    (a BLOCKED subject is never silently dropped so the
    survivors can claim batch agreement); all subjects
    PENDING_VERIFICATION -> PENDING_VERIFICATION. Sina
    main-continuous matching the max-open-interest contract
    evidences republication fidelity and that date's contract
    identity, never independent production or a general
    rollover rule: no input state -- including a forged
    VERIFIED pair result -- can raise the summary above
    PENDING_VERIFICATION, verified_count is always 0 and
    formal_use_allowed always False. Malformed input (empty/
    duplicate/malformed expected subjects, unexpected subject,
    wrong exchange official for the subject prefix, adjusted
    or unknown basis pair, missing/non-positive per-product
    tick tolerance, non-COMMODITY domain, unknown
    result_status) fails closed with ValueError.
    """
    import re as _re
    subjects = list(expected_subjects or [])
    if not subjects or len(set(subjects)) != len(subjects) or \
            not all(isinstance(s, str) and
                    _re.fullmatch(
                        r"(SHFE|CZCE|INE|GFEX|DCE):[A-Z]{1,3}", s)
                    for s in subjects):
        raise ValueError("expected_subjects must be distinct "
                         "SHFE:/CZCE:/INE:/GFEX:/DCE: variety "
                         "subject ids")
    if not isinstance(subject_pairs, dict):
        raise ValueError("subject_pairs must be a dict "
                         "subject -> pair result or None")
    unexpected = sorted(set(subject_pairs) - set(subjects))
    if unexpected:
        raise ValueError(f"unexpected subjects {unexpected}")
    seen = {}
    for subject in subjects:
        pair = subject_pairs.get(subject)
        if pair is None:
            continue
        if not isinstance(pair, dict):
            raise ValueError("pair results must be dicts or None")
        if pair.get("data_domain") != "COMMODITY":
            raise ValueError("pair result data_domain must be "
                             "COMMODITY")
        official = COMMODITY_OFFICIAL_BY_PREFIX[
            subject.split(":", 1)[0]]
        if frozenset((pair.get("left_source"),
                      pair.get("right_source"))) != frozenset(
                          (COMMODITY_AGGREGATOR_SOURCE,
                           official)):
            raise ValueError(
                f"pair sources for {subject} must be exactly "
                f"akshare_sina_futures_main vs {official}")
        if frozenset((pair.get("left_basis"),
                      pair.get("right_basis"))) != frozenset(
                          ("MAIN_CONTRACT_SPLICED",
                           "SINGLE_CONTRACT")):
            raise ValueError(
                f"pair bases for {subject} must be exactly "
                "MAIN_CONTRACT_SPLICED vs SINGLE_CONTRACT; "
                "adjusted/unknown bases are not this batch")
        tol = _finite(pair.get("price_tolerance"))
        if tol is None or tol <= 0:
            raise ValueError(
                f"pair price_tolerance for {subject} must be "
                "a positive per-product tick basis")
        status = pair.get("result_status")
        if status not in ("PENDING_VERIFICATION", "CONFLICTED",
                          "UNRESOLVED"):
            raise ValueError(f"unknown result_status {status!r}; "
                             "pure comparisons never emit VERIFIED")
        if pair.get("verified_count") != 0 or \
                pair.get("formal_use_allowed") is not False:
            raise ValueError("pair result claims verified/formal; "
                             "refusing to aggregate")
        seen[subject] = pair
    missing_subjects = [s for s in subjects if s not in seen]
    # Standing blockers of the commodity domain (C20/C21): they
    # hold for every pair in the batch, compared or not. Pair
    # blockers (basis mismatch, rollover evidence, independence,
    # volume/amount/open-interest units) are aggregated below.
    blockers = ["AUTHORIZATION_UNVERIFIED",
                "REVISION_POLICY_UNKNOWN"]
    for pair in seen.values():
        for b in pair.get("blockers") or []:
            if b not in blockers:
                blockers.append(b)
    if missing_subjects:
        blockers.append("SUBJECT_PAIR_MISSING")
    statuses = [p["result_status"] for p in seen.values()]
    if "CONFLICTED" in statuses:
        result = "CONFLICTED"
    elif missing_subjects or "UNRESOLVED" in statuses or \
            not statuses:
        result = "UNRESOLVED"
    else:
        result = "PENDING_VERIFICATION"
    totals = {k: 0 for k in ("EXACT", "WITHIN_TOLERANCE",
                             "CONFLICT", "MISSING")}
    for pair in seen.values():
        for f in COMMODITY_OHLC_FIELDS:
            counts = (pair.get("fields") or {}).get(f, {}) \
                .get("counts") or {}
            for k in totals:
                totals[k] += int(counts.get(k) or 0)
    return {"data_domain": "COMMODITY",
            "subjects": subjects,
            "subjects_compared": len(seen),
            "missing_subjects": missing_subjects,
            "subject_statuses": {
                s: (seen[s]["result_status"] if s in seen
                    else "MISSING_PAIR") for s in subjects},
            "ohlc_cell_totals": totals,
            "blockers": blockers,
            "result_status": result,
            "verified_count": 0, "formal_use_allowed": False}


# --- C22 stock-daily small-sample comparison (pure, no DB) ------------------
STOCK_OHLC_FIELDS = INDEX_OHLC_FIELDS
STOCK_PRICE_TOLERANCE = Decimal("0.01")
STOCK_ADJUSTMENT_BASES = ETF_ADJUSTMENT_BASES


def compare_stock_daily_sample(left_rows, right_rows, *,
                               left_source, right_source,
                               left_adjustment="UNKNOWN",
                               right_adjustment="UNKNOWN",
                               independence_status="UNKNOWN",
                               price_tolerance=STOCK_PRICE_TOLERANCE,
                               volume_units_verified=False,
                               amount_units_verified=False,
                               volume_amount_rel_tolerance=
                               Decimal("0.001")) -> dict:
    """Pure OHLC comparison of two stock-daily samples (C22).

    Same classification contract as compare_index_daily_sample
    (EXACT only on zero diff; a non-zero difference is never
    EXACT; volume/amount UNRESOLVED until BOTH sides' units are
    verified from upstream declarations -- a shares-like
    magnitude or a rounded-to-100 volume is not a declaration),
    plus the adjustment-basis gate shared with ETF: unless both
    sides carry the same known basis, ADJUSTMENT_BASIS_UNVERIFIED
    (or _MISMATCH for two known unlike bases) blocks any upgrade.
    Callers state the basis they actually requested (e.g.
    adjust="" / adjustflag=3 is NONE); an unstated basis stays
    UNKNOWN and is never labelled NONE. This function never
    grants VERIFIED and formal_use_allowed is always False:
    aggregator agreement evidences republication fidelity, not
    independent production.
    """
    for side, basis in (("left", left_adjustment),
                        ("right", right_adjustment)):
        if basis not in STOCK_ADJUSTMENT_BASES:
            raise ValueError(
                f"{side}_adjustment must be one of "
                f"{STOCK_ADJUSTMENT_BASES}: {basis!r}")
    out = compare_index_daily_sample(
        left_rows, right_rows, left_source=left_source,
        right_source=right_source,
        independence_status=independence_status,
        price_tolerance=price_tolerance,
        volume_units_verified=volume_units_verified,
        amount_units_verified=amount_units_verified,
        volume_amount_rel_tolerance=volume_amount_rel_tolerance)
    blockers = []
    if left_adjustment == "UNKNOWN" or \
            right_adjustment == "UNKNOWN":
        basis_status = "UNKNOWN"
        blockers.append("ADJUSTMENT_BASIS_UNVERIFIED")
    elif left_adjustment != right_adjustment:
        basis_status = "MISMATCH"
        blockers.append("ADJUSTMENT_BASIS_MISMATCH")
    else:
        basis_status = "COMPARABLE"
    if independence_status != "INDEPENDENT_EVIDENCED":
        blockers.append("INDEPENDENCE_UNKNOWN")
    if not volume_units_verified:
        blockers.append("VOLUME_UNIT_UNVERIFIED")
    if not amount_units_verified:
        blockers.append("AMOUNT_UNIT_UNVERIFIED")
    out.update({"data_domain": "STOCK_DAILY",
                "left_adjustment": left_adjustment,
                "right_adjustment": right_adjustment,
                "adjustment_basis_status": basis_status,
                "blockers": blockers})
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    return out


# --- C27 stock three-source sample summary (pure, no DB) --------------------
def summarize_stock_three_source_sample(subject, pair_results,
                                        *, expected_sources) -> dict:
    """Aggregate the 3 pairwise stock comparisons of one subject (C27).

    ``pair_results`` are compare_stock_daily_sample outputs for the
    three unordered pairs of ``expected_sources`` (exactly 3 distinct
    sources). The summary is deliberately weaker than its inputs:
    any pair CONFLICTED -> CONFLICTED; any pair missing/unresolved
    or a pair absent (source BLOCKED) -> UNRESOLVED; all three
    pairs PENDING_VERIFICATION -> PENDING_VERIFICATION. Majority
    agreement never outvotes a conflict, a missing source is never
    silently dropped to a two-source claim, and no input state --
    including a forged VERIFIED pair result -- can raise the
    summary above PENDING_VERIFICATION: verified_count is always
    0 and formal_use_allowed always False. Malformed input
    (wrong pair set, duplicate pair, non-stock domain, unknown
    result_status) fails closed with ValueError.
    """
    sources = list(expected_sources or [])
    if len(sources) != 3 or len(set(sources)) != 3 or \
            not all(isinstance(s, str) and s for s in sources):
        raise ValueError("expected_sources must be 3 distinct "
                         "non-empty source ids")
    if not isinstance(subject, str) or not subject:
        raise ValueError("subject must be a non-empty string")
    expected_pairs = {frozenset((sources[i], sources[j]))
                      for i in range(3) for j in range(i + 1, 3)}
    seen = {}
    for pair in pair_results or []:
        if not isinstance(pair, dict):
            raise ValueError("pair_results entries must be dicts")
        if pair.get("data_domain") != "STOCK_DAILY":
            raise ValueError("pair result data_domain must be "
                             "STOCK_DAILY")
        key = frozenset((pair.get("left_source"),
                         pair.get("right_source")))
        if key not in expected_pairs:
            raise ValueError(f"unexpected pair {sorted(map(str, key))}")
        if key in seen:
            raise ValueError(f"duplicate pair {sorted(key)}")
        status = pair.get("result_status")
        if status not in ("PENDING_VERIFICATION", "CONFLICTED",
                          "UNRESOLVED"):
            raise ValueError(f"unknown result_status {status!r}; "
                             "pure comparisons never emit VERIFIED")
        if pair.get("verified_count") != 0 or \
                pair.get("formal_use_allowed") is not False:
            raise ValueError("pair result claims verified/formal; "
                             "refusing to aggregate")
        seen[key] = pair
    missing_pairs = sorted(sorted(p) for p in expected_pairs
                           if p not in seen)
    blockers = []
    for pair in seen.values():
        for b in pair.get("blockers") or []:
            if b not in blockers:
                blockers.append(b)
    if missing_pairs:
        blockers.append("SOURCE_PAIR_MISSING")
    statuses = [p["result_status"] for p in seen.values()]
    if "CONFLICTED" in statuses:
        result = "CONFLICTED"
    elif missing_pairs or "UNRESOLVED" in statuses or not statuses:
        result = "UNRESOLVED"
    else:
        result = "PENDING_VERIFICATION"
    totals = {k: 0 for k in ("EXACT", "WITHIN_TOLERANCE",
                             "CONFLICT", "MISSING")}
    for pair in seen.values():
        for f in STOCK_OHLC_FIELDS:
            counts = (pair.get("fields") or {}).get(f, {}) \
                .get("counts") or {}
            for k in totals:
                totals[k] += int(counts.get(k) or 0)
    return {"subject": subject, "data_domain": "STOCK_DAILY",
            "sources": sources,
            "pairs_compared": len(seen),
            "missing_pairs": missing_pairs,
            "pair_statuses": {
                "+".join(sorted(k)): v["result_status"]
                for k, v in sorted(seen.items(),
                                   key=lambda kv: sorted(kv[0]))},
            "ohlc_cell_totals": totals,
            "blockers": blockers,
            "result_status": result,
            "verified_count": 0, "formal_use_allowed": False}


def summarize_stock_multi_subject_sample(expected_subjects,
                                         subject_summaries,
                                         *, expected_sources) -> dict:
    """Aggregate per-subject stock three-source summaries (C34).

    ``subject_summaries`` maps each expected subject
    (``CN_SH:688981`` / ``CN_BJ:920819`` form) to its
    summarize_stock_three_source_sample output for exactly
    ``expected_sources`` (3 distinct sources), or None / absent
    when a source was BLOCKED for that subject. The batch
    summary is deliberately weaker than its inputs: any subject
    CONFLICTED -> CONFLICTED; any subject missing/unresolved ->
    UNRESOLVED (a BLOCKED subject, e.g. a board a source does
    not cover, is never silently dropped so the survivors can
    claim batch agreement); all subjects PENDING_VERIFICATION
    -> PENDING_VERIFICATION. No input state -- including a
    forged VERIFIED subject summary, a summary whose subject
    or source set does not match its key / expected_sources,
    or a PENDING summary with missing pairs -- can raise the
    summary above PENDING_VERIFICATION: verified_count is
    always 0 and formal_use_allowed always False. Malformed
    input fails closed with ValueError.
    """
    import re as _re
    subjects = list(expected_subjects or [])
    if not subjects or len(set(subjects)) != len(subjects) or \
            not all(isinstance(s, str) and
                    _re.fullmatch(r"CN_(SH|SZ|BJ):\d{6}", s)
                    for s in subjects):
        raise ValueError("expected_subjects must be distinct "
                         "CN_SH:/CN_SZ:/CN_BJ: 6-digit subject ids")
    sources = list(expected_sources or [])
    if len(sources) != 3 or len(set(sources)) != 3 or \
            not all(isinstance(s, str) and s for s in sources):
        raise ValueError("expected_sources must be 3 distinct "
                         "non-empty source ids")
    if not isinstance(subject_summaries, dict):
        raise ValueError("subject_summaries must be a dict "
                         "subject -> summary or None")
    unexpected = sorted(set(subject_summaries) - set(subjects))
    if unexpected:
        raise ValueError(f"unexpected subjects {unexpected}")
    seen = {}
    for subject in subjects:
        summary = subject_summaries.get(subject)
        if summary is None:
            continue
        if not isinstance(summary, dict):
            raise ValueError("subject summaries must be dicts "
                             "or None")
        if summary.get("data_domain") != "STOCK_DAILY":
            raise ValueError("subject summary data_domain must "
                             "be STOCK_DAILY")
        if summary.get("subject") != subject:
            raise ValueError(
                f"subject summary for {subject} names "
                f"{summary.get('subject')!r}; refusing to "
                "aggregate a mismatched subject")
        if sorted(summary.get("sources") or []) != sorted(sources):
            raise ValueError(
                f"subject summary sources for {subject} must be "
                f"exactly {sorted(sources)}")
        status = summary.get("result_status")
        if status not in ("PENDING_VERIFICATION", "CONFLICTED",
                          "UNRESOLVED"):
            raise ValueError(f"unknown result_status {status!r}; "
                             "pure comparisons never emit VERIFIED")
        if summary.get("verified_count") != 0 or \
                summary.get("formal_use_allowed") is not False:
            raise ValueError("subject summary claims "
                             "verified/formal; refusing to "
                             "aggregate")
        if status == "PENDING_VERIFICATION" and (
                summary.get("missing_pairs") or
                summary.get("pairs_compared") != 3):
            raise ValueError(
                f"PENDING summary for {subject} has missing "
                "pairs or pairs_compared != 3; inconsistent "
                "summary refused")
        seen[subject] = summary
    missing_subjects = [s for s in subjects if s not in seen]
    blockers = []
    for summary in seen.values():
        for b in summary.get("blockers") or []:
            if b not in blockers:
                blockers.append(b)
    if missing_subjects:
        blockers.append("SUBJECT_SUMMARY_MISSING")
    statuses = [s["result_status"] for s in seen.values()]
    if "CONFLICTED" in statuses:
        result = "CONFLICTED"
    elif missing_subjects or "UNRESOLVED" in statuses or \
            not statuses:
        result = "UNRESOLVED"
    else:
        result = "PENDING_VERIFICATION"
    totals = {k: 0 for k in ("EXACT", "WITHIN_TOLERANCE",
                             "CONFLICT", "MISSING")}
    for summary in seen.values():
        counts = summary.get("ohlc_cell_totals") or {}
        for k in totals:
            totals[k] += int(counts.get(k) or 0)
    return {"data_domain": "STOCK_DAILY",
            "subjects": subjects,
            "subjects_compared": len(seen),
            "missing_subjects": missing_subjects,
            "subject_statuses": {
                s: (seen[s]["result_status"] if s in seen
                    else "MISSING_SUMMARY") for s in subjects},
            "sources": sources,
            "ohlc_cell_totals": totals,
            "blockers": blockers,
            "result_status": result,
            "verified_count": 0, "formal_use_allowed": False}


# --- C28 ETF multi-subject sample summary (pure, no DB) --------------------
ETF_PAIR_SOURCES = frozenset(("akshare_em_etf", "akshare_sina_etf"))
# C32: tencent ETF daily (stock_zh_a_hist_tx) vs sina. The
# tencent ETF source has no lineage catalog record yet (probe
# only; formal admission needs owner approval), so its batch
# summary always carries SOURCE_LINEAGE_UNREGISTERED.
ETF_TX_SINA_PAIR_SOURCES = frozenset(
    ("akshare_tx_etf", "akshare_sina_etf"))


def summarize_etf_multi_subject_sample(expected_subjects,
                                       subject_pairs) -> dict:
    return _summarize_etf_multi_subject_sample(
        expected_subjects, subject_pairs, ETF_PAIR_SOURCES)


def summarize_etf_tx_sina_multi_subject_sample(
        expected_subjects, subject_pairs) -> dict:
    """C32 batch summary for the tencent-vs-sina ETF pair.

    Same aggregation contract as the eastmoney-vs-sina summary
    (conflict never masked, BLOCKED subject never dropped,
    PENDING_VERIFICATION cap, verified_count 0, formal False),
    bound to exactly akshare_tx_etf vs akshare_sina_etf pair
    results -- an eastmoney pair result is rejected, so the
    still-UNRESOLVED eastmoney batch (C28/C32 push2 rate limit)
    can never be silently relabelled as completed by tencent
    agreement. SOURCE_LINEAGE_UNREGISTERED is always recorded:
    akshare_tx_etf has no lineage catalog record and no owner
    admission; agreement is probe evidence only.
    """
    out = _summarize_etf_multi_subject_sample(
        expected_subjects, subject_pairs,
        ETF_TX_SINA_PAIR_SOURCES)
    if "SOURCE_LINEAGE_UNREGISTERED" not in out["blockers"]:
        out["blockers"].append("SOURCE_LINEAGE_UNREGISTERED")
    return out


def _summarize_etf_multi_subject_sample(expected_subjects,
                                        subject_pairs,
                                        pair_sources) -> dict:
    """Aggregate per-subject ETF pair comparisons of one batch (C28).

    ``subject_pairs`` maps each expected subject (``CN_SH:510500``
    form) to its compare_etf_daily_sample output for the registered
    akshare_em_etf vs akshare_sina_etf pair, or None / absent when a
    source was BLOCKED for that subject (e.g. eastmoney push2 rate
    limit). The batch summary is deliberately weaker than its
    inputs: any subject CONFLICTED -> CONFLICTED; any subject
    missing/unresolved -> UNRESOLVED (a BLOCKED subject is never
    silently dropped so the survivors can claim batch agreement);
    all subjects PENDING_VERIFICATION -> PENDING_VERIFICATION.
    No input state -- including a forged VERIFIED pair result --
    can raise the summary above PENDING_VERIFICATION:
    verified_count is always 0 and formal_use_allowed always
    False. Malformed input (empty/duplicate/malformed expected
    subjects, unexpected subject, wrong pair sources, non-ETF
    domain, unknown result_status) fails closed with ValueError.
    """
    import re as _re
    subjects = list(expected_subjects or [])
    if not subjects or len(set(subjects)) != len(subjects) or \
            not all(isinstance(s, str) and
                    _re.fullmatch(r"CN_(SH|SZ):\d{6}", s)
                    for s in subjects):
        raise ValueError("expected_subjects must be distinct "
                         "CN_SH:/CN_SZ: 6-digit subject ids")
    if not isinstance(subject_pairs, dict):
        raise ValueError("subject_pairs must be a dict "
                         "subject -> pair result or None")
    unexpected = sorted(set(subject_pairs) - set(subjects))
    if unexpected:
        raise ValueError(f"unexpected subjects {unexpected}")
    seen = {}
    for subject in subjects:
        pair = subject_pairs.get(subject)
        if pair is None:
            continue
        if not isinstance(pair, dict):
            raise ValueError("pair results must be dicts or None")
        if pair.get("data_domain") != "ETF_DAILY":
            raise ValueError("pair result data_domain must be "
                             "ETF_DAILY")
        if frozenset((pair.get("left_source"),
                      pair.get("right_source"))) != pair_sources:
            raise ValueError("pair sources must be exactly "
                             f"{sorted(pair_sources)}")
        status = pair.get("result_status")
        if status not in ("PENDING_VERIFICATION", "CONFLICTED",
                          "UNRESOLVED"):
            raise ValueError(f"unknown result_status {status!r}; "
                             "pure comparisons never emit VERIFIED")
        if pair.get("verified_count") != 0 or \
                pair.get("formal_use_allowed") is not False:
            raise ValueError("pair result claims verified/formal; "
                             "refusing to aggregate")
        seen[subject] = pair
    missing_subjects = [s for s in subjects if s not in seen]
    blockers = []
    for pair in seen.values():
        for b in pair.get("blockers") or []:
            if b not in blockers:
                blockers.append(b)
    if missing_subjects:
        blockers.append("SUBJECT_PAIR_MISSING")
    statuses = [p["result_status"] for p in seen.values()]
    if "CONFLICTED" in statuses:
        result = "CONFLICTED"
    elif missing_subjects or "UNRESOLVED" in statuses or \
            not statuses:
        result = "UNRESOLVED"
    else:
        result = "PENDING_VERIFICATION"
    totals = {k: 0 for k in ("EXACT", "WITHIN_TOLERANCE",
                             "CONFLICT", "MISSING")}
    for pair in seen.values():
        for f in ETF_OHLC_FIELDS:
            counts = (pair.get("fields") or {}).get(f, {}) \
                .get("counts") or {}
            for k in totals:
                totals[k] += int(counts.get(k) or 0)
    return {"data_domain": "ETF_DAILY",
            "subjects": subjects,
            "subjects_compared": len(seen),
            "missing_subjects": missing_subjects,
            "subject_statuses": {
                s: (seen[s]["result_status"] if s in seen
                    else "MISSING_PAIR") for s in subjects},
            "ohlc_cell_totals": totals,
            "blockers": blockers,
            "result_status": result,
            "verified_count": 0, "formal_use_allowed": False}


# --- C29 fund-NAV second-source comparison (pure, no DB) ------------------
# Until C29 the eastmoney-vs-manager NAV reconciliation lived only
# in probe scripts (C03/C24); this is its engineering form, with
# the same classification contract as the index/ETF/stock pure
# comparisons. Registered pair: eastmoney_fund_nav (aggregator
# republication) vs one manager-official NAV source. Agreement
# caps at PENDING_VERIFICATION: eastmoney's production chain vs
# the manager disclosure is not evidenced (full agreement does
# not prove independent production), authorization is UNVERIFIED
# on every side and revision policies are UNKNOWN.
NAV_FIELDS = ("unit_nav", "accumulated_nav")
NAV_TOLERANCE = Decimal("0.00005")  # half of the 4dp NAV quantum
NAV_AGGREGATOR_SOURCE = "eastmoney_fund_nav"
NAV_MANAGER_SOURCES = frozenset((
    "efunds_official_nav", "foresightfund_official_nav",
    "nffund_official_nav"))


def _nav_rows_by_date(rows, side):
    out = {}
    for r in rows:
        raw = r.get("nav_date") if isinstance(r, dict) else None
        if raw is None:
            raise ValueError(f"{side} row missing nav_date")
        d = raw if isinstance(raw, date) else date.fromisoformat(
            str(raw)[:10])
        if d in out:
            raise ValueError(f"{side} duplicate nav_date {d}")
        for f in NAV_FIELDS:
            if r.get(f) is not None:
                v = _finite(r.get(f))
                if v is None or v <= 0:
                    raise ValueError(
                        f"{side} {f} on {d} must be a positive "
                        f"finite NAV, got {r.get(f)!r}")
        out[d] = r
    return out


def compare_fund_nav_sample(left_rows, right_rows, *,
                            left_source, right_source,
                            independence_status="UNKNOWN",
                            nav_tolerance=NAV_TOLERANCE) -> dict:
    """Pure unit/accumulated NAV comparison of one fund (C29).

    Rows are dicts with nav_date + unit_nav (+ accumulated_nav).
    Classification per field per union date: EXACT (diff == 0
    only; a non-zero difference, however small -- e.g. an
    eastmoney float-representation 3.9878999999999998 vs the
    manager 3.9879 -- is WITHIN_TOLERANCE, never EXACT),
    WITHIN_TOLERANCE (0 < diff <= nav_tolerance, default half
    the 4-decimal NAV quantum), CONFLICT, MISSING (date or
    value absent on one side). A present but non-positive or
    non-finite NAV fails closed with ValueError: parse garbage
    must not reconcile. Any CONFLICT -> CONFLICTED; any MISSING
    (including a missing accumulated NAV) or no dates ->
    UNRESOLVED; otherwise PENDING_VERIFICATION. This function
    never grants VERIFIED and formal_use_allowed is always
    False, whatever independence claim is passed in.
    """
    tol = _finite(nav_tolerance)
    if tol is None or tol <= 0:
        raise ValueError("nav_tolerance must be a positive number")
    if left_source != NAV_AGGREGATOR_SOURCE or \
            right_source not in NAV_MANAGER_SOURCES:
        raise ValueError(
            "NAV pair must be eastmoney_fund_nav vs a registered "
            f"manager-official source {sorted(NAV_MANAGER_SOURCES)}")
    left = _nav_rows_by_date(left_rows, "left")
    right = _nav_rows_by_date(right_rows, "right")
    dates = sorted(set(left) | set(right))
    fields = {}
    for f in NAV_FIELDS:
        counts = {"EXACT": 0, "WITHIN_TOLERANCE": 0,
                  "CONFLICT": 0, "MISSING": 0}
        max_diff = None
        conflict_dates, missing_dates = [], []
        for d in dates:
            lv = _finite(left[d].get(f)) if d in left else None
            rv = _finite(right[d].get(f)) if d in right else None
            verdict, diff = _field_verdict(lv, rv,
                                           tolerance_abs=tol)
            counts[verdict] += 1
            if diff is not None and (max_diff is None
                                     or diff > max_diff):
                max_diff = diff
            if verdict == "CONFLICT":
                conflict_dates.append(d.isoformat())
            if verdict == "MISSING":
                missing_dates.append(d.isoformat())
        fields[f] = {"counts": counts,
                     "max_abs_diff": _s(max_diff),
                     "conflict_dates": conflict_dates,
                     "missing_dates": missing_dates}
    blockers = []
    if independence_status != "INDEPENDENT_EVIDENCED":
        blockers.append("INDEPENDENCE_UNKNOWN")
    blockers.append("AUTHORIZATION_UNVERIFIED")
    blockers.append("REVISION_POLICY_UNKNOWN")
    if fields["accumulated_nav"]["counts"]["MISSING"]:
        blockers.append("ACC_NAV_MISSING")
    if any(fields[f]["counts"]["CONFLICT"] for f in NAV_FIELDS):
        result = "CONFLICTED"
    elif not dates or any(fields[f]["counts"]["MISSING"]
                          for f in NAV_FIELDS):
        result = "UNRESOLVED"
    else:
        result = "PENDING_VERIFICATION"
    return {"left_source": left_source,
            "right_source": right_source,
            "data_domain": "FUND_NAV", "scope": "NAV_ONLY",
            "nav_tolerance": _s(tol),
            "independence_status": independence_status,
            "dates": [d.isoformat() for d in dates],
            "common_dates": [d.isoformat() for d in dates
                             if d in left and d in right],
            "missing_left_dates": [d.isoformat() for d in dates
                                   if d not in left],
            "missing_right_dates": [d.isoformat() for d in dates
                                    if d not in right],
            "fields": fields, "blockers": blockers,
            "result_status": result, "verified_count": 0,
            "formal_use_allowed": False}


def summarize_nav_multi_fund_sample(expected_subjects,
                                    subject_pairs) -> dict:
    """Aggregate per-fund NAV pair comparisons of one batch (C29).

    ``subject_pairs`` maps each expected subject (6-digit fund
    code) to its compare_fund_nav_sample output (eastmoney vs
    that fund's manager-official source; managers may differ
    across subjects), or None / absent when a source was
    BLOCKED for that fund (e.g. manager interface rejecting the
    request or truncating its download). The batch summary is
    deliberately weaker than its inputs: any fund CONFLICTED ->
    CONFLICTED; any fund missing/unresolved -> UNRESOLVED (a
    BLOCKED fund is never silently dropped so the survivors
    can claim batch agreement); all funds
    PENDING_VERIFICATION -> PENDING_VERIFICATION. No input
    state -- including a forged VERIFIED pair result -- can
    raise the summary above PENDING_VERIFICATION:
    verified_count is always 0 and formal_use_allowed always
    False. Malformed input fails closed with ValueError.
    """
    import re as _re
    subjects = list(expected_subjects or [])
    if not subjects or len(set(subjects)) != len(subjects) or \
            not all(isinstance(s, str)
                    and _re.fullmatch(r"\d{6}", s)
                    for s in subjects):
        raise ValueError("expected_subjects must be distinct "
                         "6-digit fund codes")
    if not isinstance(subject_pairs, dict):
        raise ValueError("subject_pairs must be a dict "
                         "subject -> pair result or None")
    unexpected = sorted(set(subject_pairs) - set(subjects))
    if unexpected:
        raise ValueError(f"unexpected subjects {unexpected}")
    seen = {}
    for subject in subjects:
        pair = subject_pairs.get(subject)
        if pair is None:
            continue
        if not isinstance(pair, dict):
            raise ValueError("pair results must be dicts or None")
        if pair.get("data_domain") != "FUND_NAV":
            raise ValueError("pair result data_domain must be "
                             "FUND_NAV")
        if pair.get("left_source") != NAV_AGGREGATOR_SOURCE or \
                pair.get("right_source") not in NAV_MANAGER_SOURCES:
            raise ValueError(
                "pair sources must be eastmoney_fund_nav vs a "
                "registered manager-official NAV source")
        status = pair.get("result_status")
        if status not in ("PENDING_VERIFICATION", "CONFLICTED",
                          "UNRESOLVED"):
            raise ValueError(f"unknown result_status {status!r}; "
                             "pure comparisons never emit VERIFIED")
        if pair.get("verified_count") != 0 or \
                pair.get("formal_use_allowed") is not False:
            raise ValueError("pair result claims verified/formal; "
                             "refusing to aggregate")
        seen[subject] = pair
    missing_subjects = [s for s in subjects if s not in seen]
    blockers = []
    for pair in seen.values():
        for b in pair.get("blockers") or []:
            if b not in blockers:
                blockers.append(b)
    if missing_subjects:
        blockers.append("SUBJECT_PAIR_MISSING")
    statuses = [p["result_status"] for p in seen.values()]
    if "CONFLICTED" in statuses:
        result = "CONFLICTED"
    elif missing_subjects or "UNRESOLVED" in statuses or \
            not statuses:
        result = "UNRESOLVED"
    else:
        result = "PENDING_VERIFICATION"
    totals = {k: 0 for k in ("EXACT", "WITHIN_TOLERANCE",
                             "CONFLICT", "MISSING")}
    for pair in seen.values():
        for f in NAV_FIELDS:
            counts = (pair.get("fields") or {}).get(f, {}) \
                .get("counts") or {}
            for k in totals:
                totals[k] += int(counts.get(k) or 0)
    return {"data_domain": "FUND_NAV",
            "subjects": subjects,
            "subjects_compared": len(seen),
            "missing_subjects": missing_subjects,
            "subject_statuses": {
                s: (seen[s]["result_status"] if s in seen
                    else "MISSING_PAIR") for s in subjects},
            "nav_cell_totals": totals,
            "blockers": blockers,
            "result_status": result,
            "verified_count": 0, "formal_use_allowed": False}


# --- C35 dividend dual-view comparison (pure, no DB) -----------------------
# Until C35 the cninfo-vs-sina dividend reconciliation lived only as
# row counts in probe summaries (C23: 600519 cninfo 31 rows vs sina
# 32 rows, never cell-compared). Registered pair only:
# akshare_cninfo_dividend (cninfo secondary view, NOT the official
# announcement original) vs akshare_sina_dividend (sina view,
# announcement stage undeclared). eastmoney fhps stays out (rate-
# limit history, collection not wired). Key is ex_date; cash/bonus/
# capitalization are per-10-shares as both views report them. A
# present-but-blank ratio (cninfo NaN where sina prints explicit 0)
# is MISSING, never inferred as zero: blank-vs-zero semantics are
# undeclared. Agreement caps at PENDING_VERIFICATION; announcement
# originals remain missing, so this never grants VERIFIED.
DIVIDEND_FIELDS = ("cash_per_10", "bonus_per_10",
                   "capitalization_per_10")
# dividend-cash-per-share-v2 rounding bound 0.0001/share = 0.001/10.
DIVIDEND_CASH_TOLERANCE_PER_10 = Decimal("0.001")
DIVIDEND_RATIO_TOLERANCE_PER_10 = Decimal("0.0001")
DIVIDEND_SOURCES = ("akshare_cninfo_dividend",
                    "akshare_sina_dividend")


def _dividend_rows_by_ex_date(rows, side):
    out = {}
    for r in rows:
        raw = r.get("ex_date") if isinstance(r, dict) else None
        if raw is None:
            raise ValueError(f"{side} row missing ex_date")
        d = raw if isinstance(raw, date) else date.fromisoformat(
            str(raw)[:10])
        if d in out:
            raise ValueError(f"{side} duplicate ex_date {d}")
        for f in DIVIDEND_FIELDS:
            if r.get(f) is not None:
                v = _finite(r.get(f))
                if v is None or v < 0:
                    raise ValueError(
                        f"{side} {f} on {d} must be a non-negative "
                        f"finite per-10 value, got {r.get(f)!r}")
        rec = r.get("record_date")
        if rec is not None and not isinstance(rec, date):
            date.fromisoformat(str(rec)[:10])
        out[d] = r
    return out


def compare_dividend_sample(left_rows, right_rows, *,
                            left_source, right_source,
                            independence_status="UNKNOWN") -> dict:
    """Pure cninfo-vs-sina dividend comparison of one stock (C35).

    Rows are dicts with ex_date + cash_per_10 / bonus_per_10 /
    capitalization_per_10 (+ optional record_date). Per field per
    union ex_date: EXACT (diff == 0 only), WITHIN_TOLERANCE
    (cash <= 0.001 per 10 shares, the evidenced rounding bound;
    ratios <= 0.0001 per 10), CONFLICT, MISSING (event or value
    absent/blank on one side -- blank is never read as zero).
    record_date is compared as a date cell (EXACT/CONFLICT/
    MISSING). Any CONFLICT -> CONFLICTED; any MISSING or no
    events -> UNRESOLVED; otherwise PENDING_VERIFICATION.
    Never VERIFIED, formal_use_allowed always False.
    """
    if (left_source, right_source) != DIVIDEND_SOURCES:
        raise ValueError(
            "dividend pair must be akshare_cninfo_dividend vs "
            "akshare_sina_dividend (registered pair only)")
    left = _dividend_rows_by_ex_date(left_rows, "left")
    right = _dividend_rows_by_ex_date(right_rows, "right")
    dates = sorted(set(left) | set(right))
    tolerances = {"cash_per_10": DIVIDEND_CASH_TOLERANCE_PER_10,
                  "bonus_per_10": DIVIDEND_RATIO_TOLERANCE_PER_10,
                  "capitalization_per_10":
                      DIVIDEND_RATIO_TOLERANCE_PER_10}
    fields = {}
    for f in DIVIDEND_FIELDS:
        counts = {"EXACT": 0, "WITHIN_TOLERANCE": 0,
                  "CONFLICT": 0, "MISSING": 0}
        max_diff = None
        conflict_dates, missing_dates = [], []
        for d in dates:
            lv = _finite(left[d].get(f)) if d in left else None
            rv = _finite(right[d].get(f)) if d in right else None
            verdict, diff = _field_verdict(
                lv, rv, tolerance_abs=tolerances[f])
            counts[verdict] += 1
            if diff is not None and (max_diff is None
                                     or diff > max_diff):
                max_diff = diff
            if verdict == "CONFLICT":
                conflict_dates.append(d.isoformat())
            if verdict == "MISSING":
                missing_dates.append(d.isoformat())
        fields[f] = {"counts": counts,
                     "max_abs_diff": _s(max_diff),
                     "conflict_dates": conflict_dates,
                     "missing_dates": missing_dates}
    rec_counts = {"EXACT": 0, "WITHIN_TOLERANCE": 0,
                  "CONFLICT": 0, "MISSING": 0}
    for d in dates:
        def _rec(side_rows):
            if d not in side_rows:
                return None
            v = side_rows[d].get("record_date")
            if v is None:
                return None
            return v if isinstance(v, date) else \
                date.fromisoformat(str(v)[:10])
        lv, rv = _rec(left), _rec(right)
        if lv is None or rv is None:
            rec_counts["MISSING"] += 1
        elif lv == rv:
            rec_counts["EXACT"] += 1
        else:
            rec_counts["CONFLICT"] += 1
    fields["record_date"] = {"counts": rec_counts,
                             "max_abs_diff": None,
                             "conflict_dates": [],
                             "missing_dates": []}
    blockers = []
    if independence_status != "INDEPENDENT_EVIDENCED":
        blockers.append("INDEPENDENCE_UNKNOWN")
    blockers += ["AUTHORIZATION_UNVERIFIED",
                 "REVISION_POLICY_UNKNOWN",
                 "ANNOUNCEMENT_ORIGINAL_MISSING"]
    all_fields = DIVIDEND_FIELDS + ("record_date",)
    if any(fields[f]["counts"]["CONFLICT"] for f in all_fields):
        result = "CONFLICTED"
    elif not dates or any(fields[f]["counts"]["MISSING"]
                          for f in all_fields):
        result = "UNRESOLVED"
    else:
        result = "PENDING_VERIFICATION"
    return {"left_source": left_source,
            "right_source": right_source,
            "data_domain": "CORPORATE_ACTION",
            "scope": "DIVIDEND_ONLY",
            "independence_status": independence_status,
            "ex_dates": [d.isoformat() for d in dates],
            "common_ex_dates": [d.isoformat() for d in dates
                                if d in left and d in right],
            "missing_left_ex_dates": [d.isoformat() for d in dates
                                      if d not in left],
            "missing_right_ex_dates": [d.isoformat() for d in dates
                                       if d not in right],
            "fields": fields, "blockers": blockers,
            "result_status": result, "verified_count": 0,
            "formal_use_allowed": False}


def summarize_dividend_multi_subject_sample(expected_subjects,
                                            subject_pairs) -> dict:
    """Aggregate per-stock dividend pair comparisons (C35).

    Subjects are CN_SH:/CN_SZ: 6-digit codes. A subject mapped to
    None / absent (a view BLOCKED) is never dropped: any
    CONFLICTED -> CONFLICTED; any missing/UNRESOLVED ->
    UNRESOLVED; all PENDING -> PENDING_VERIFICATION ceiling.
    Forged VERIFIED/formal inputs fail closed with ValueError.
    """
    import re as _re
    subjects = list(expected_subjects or [])
    if not subjects or len(set(subjects)) != len(subjects) or \
            not all(isinstance(s, str) and _re.fullmatch(
                r"CN_(SH|SZ):\d{6}", s) for s in subjects):
        raise ValueError("expected_subjects must be distinct "
                         "CN_SH:/CN_SZ: 6-digit subjects")
    if not isinstance(subject_pairs, dict):
        raise ValueError("subject_pairs must be a dict")
    unexpected = sorted(set(subject_pairs) - set(subjects))
    if unexpected:
        raise ValueError(f"unexpected subjects {unexpected}")
    seen = {}
    for subject in subjects:
        pair = subject_pairs.get(subject)
        if pair is None:
            continue
        if not isinstance(pair, dict):
            raise ValueError("pair results must be dicts or None")
        if pair.get("data_domain") != "CORPORATE_ACTION":
            raise ValueError("pair data_domain must be "
                             "CORPORATE_ACTION")
        if (pair.get("left_source"),
                pair.get("right_source")) != DIVIDEND_SOURCES:
            raise ValueError("pair sources must be the registered "
                             "cninfo-vs-sina dividend pair")
        status = pair.get("result_status")
        if status not in ("PENDING_VERIFICATION", "CONFLICTED",
                          "UNRESOLVED"):
            raise ValueError(f"unknown result_status {status!r}; "
                             "pure comparisons never emit VERIFIED")
        if pair.get("verified_count") != 0 or \
                pair.get("formal_use_allowed") is not False:
            raise ValueError("pair result claims verified/formal; "
                             "refusing to aggregate")
        seen[subject] = pair
    missing_subjects = [s for s in subjects if s not in seen]
    blockers = []
    for pair in seen.values():
        for b in pair.get("blockers") or []:
            if b not in blockers:
                blockers.append(b)
    if missing_subjects:
        blockers.append("SUBJECT_PAIR_MISSING")
    statuses = [p["result_status"] for p in seen.values()]
    if "CONFLICTED" in statuses:
        result = "CONFLICTED"
    elif missing_subjects or "UNRESOLVED" in statuses or \
            not statuses:
        result = "UNRESOLVED"
    else:
        result = "PENDING_VERIFICATION"
    totals = {k: 0 for k in ("EXACT", "WITHIN_TOLERANCE",
                             "CONFLICT", "MISSING")}
    for pair in seen.values():
        for f in DIVIDEND_FIELDS + ("record_date",):
            counts = (pair.get("fields") or {}).get(f, {}) \
                .get("counts") or {}
            for k in totals:
                totals[k] += int(counts.get(k) or 0)
    return {"data_domain": "CORPORATE_ACTION",
            "subjects": subjects,
            "subjects_compared": len(seen),
            "missing_subjects": missing_subjects,
            "subject_statuses": {
                s: (seen[s]["result_status"] if s in seen
                    else "MISSING_PAIR") for s in subjects},
            "dividend_cell_totals": totals,
            "blockers": blockers,
            "result_status": result,
            "verified_count": 0, "formal_use_allowed": False}


# --- 3. complete bound-record manifest (D02-B05-R2) ---------------------------
#
# Every record that participated in a comparison is bound explicitly:
# both main records, factor prev records, every corporate-action event
# in an aggregate, same-instant version-conflict records, intermediate
# factor steps, date-revision/cancellation/lag proof records, source
# lineage versions (including same-upstream and conflict proof) and
# B04 factor-verification proof. Absence is also explicit: a missing
# side is a manifest entry with an absent_reason, never an omitted
# binding. Reading, superseding, governance and coverage all share
# _evidence_binding_problems(), which re-checks every entry against
# the database (id, source_record_id, version, raw hash, available_at,
# basis and quality) instead of trusting embedded timestamps.

_BOUND_KIND_MODELS = {
    "STOCK_DAILY": Quant2StockDailyVersion,
    "ADJUST_FACTOR": Quant2StockAdjustFactor,
    "CORPORATE_ACTION": Quant2CorporateActionVersion,
    "SOURCE_LINEAGE": Quant2SourceLineageVersion,
    "B04_FACTOR_VERIFICATION": Quant2FactorVerificationEvidence,
}
_BOUND_TIMINGS = ("VERIFICATION_CUTOFF", "CURRENT_SAFETY",
                  "CURRENT_SOURCE_LAG_PROOF")


def _dt_iso(value):
    return _aware(value).isoformat() if value is not None else None


def _parse_dt(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return _aware(value)
    if not isinstance(value, str):
        return None
    try:
        return _aware(datetime.fromisoformat(
            value.replace("Z", "+00:00")))
    except ValueError:
        return None


def _canonical_bound_entry(role, kind, source, row,
                           timing="VERIFICATION_CUTOFF"):
    """Manifest entry generated from one database row. The same
    generator is used at write time and to re-derive the expected
    entry at read time, so any tampered field mismatches."""
    if kind == "SOURCE_LINEAGE":
        return {
            "role": role, "record_kind": kind, "source": source,
            "timing": timing, "record_id": row.id,
            "provider_id": row.provider_id,
            "data_domain": row.data_domain,
            "interface": row.interface,
            "source_family": row.source_family,
            "source_role": row.source_role,
            "semantic_basis": row.semantic_basis,
            "units": row.units,
            "upstream_source_id": row.upstream_source_id,
            "independence_status": row.independence_status,
            "independence_evidence_ref":
                row.independence_evidence_ref,
            "authorization_status": row.authorization_status,
            "version": row.version,
            "raw_payload_hash": row.raw_payload_hash,
            "available_at": _dt_iso(row.available_at),
            "available_at_basis": row.available_at_basis,
            "basis_level": row.basis_level,
            "quality_status": None}
    if kind == "B04_FACTOR_VERIFICATION":
        return {
            "role": role, "record_kind": kind, "source": source,
            "timing": timing, "record_id": row.id,
            "security_id": row.security_id,
            "effective_date": _s(row.factor_effective_date),
            "verification_cutoff": _dt_iso(row.verification_cutoff),
            "verified_at": _dt_iso(row.verified_at),
            "available_at": _dt_iso(row.verified_at),
            "dimensions": {
                "convention": row.dim_convention,
                "effective_date": row.dim_effective_date,
                "event_mapping": row.dim_event_mapping,
                "numeric": row.dim_numeric,
                "source_authenticity": row.dim_source_authenticity,
                "historical_availability":
                    row.dim_historical_availability,
                "revision_completeness":
                    row.dim_revision_completeness},
            "scope_current_semantics": row.scope_current_semantics,
            "scope_current_visible": row.scope_current_visible,
            "scope_historical_pit": row.scope_historical_pit,
            "numeric_rel_diff": _s(row.numeric_rel_diff),
            "tolerance": _s(row.tolerance),
            "formal_research_eligible":
                bool(row.formal_research_eligible),
            "factor_version_id": row.factor_version_id,
            "prev_factor_version_id": row.prev_factor_version_id,
            "event_version_ids": list(row.event_version_ids or []),
            "version": None,
            "raw_payload_hash": row.evidence_hash,
            "evidence_hash": row.evidence_hash,
            "available_at_basis": "B04_VERIFIED_AT",
            "basis_level": None, "quality_status": None}
    entry = {
        "role": role, "record_kind": kind, "source": source,
        "timing": timing, "record_id": row.id,
        "security_id": row.security_id,
        "source_record_id": row.source_record_id,
        "version": row.version,
        "raw_payload_hash": row.raw_payload_hash,
        "available_at": _dt_iso(row.available_at),
        "available_at_basis": row.available_at_basis,
        "basis_level": row.basis_level,
        "quality_status": row.quality_status}
    if kind == "STOCK_DAILY":
        entry.update({
            "trade_date": _s(row.trade_date),
            "adjustment": row.adjustment,
            "currency": row.currency,
            "volume_unit": row.volume_unit,
            "amount_unit": row.amount_unit})
    elif kind == "ADJUST_FACTOR":
        entry.update({
            "effective_date": _s(row.effective_date),
            "factor_convention": row.factor_convention,
            "base_date": _s(row.base_date),
            "verification_status": row.verification_status})
    elif kind == "CORPORATE_ACTION":
        entry.update({
            "ex_date": _s(row.ex_date),
            "announcement_date": _s(row.announcement_date),
            "record_date": _s(row.record_date),
            "implementation_date": _s(row.implementation_date),
            "payment_date": _s(row.payment_date),
            "event_type": row.event_type,
            "event_subtype": row.event_subtype,
            "event_status": row.event_status,
            "cash_currency": row.cash_currency,
            "cash_unit": row.cash_unit,
            "ratio_unit": row.ratio_unit,
            "verification_status": row.verification_status})
    return entry


def _bound_entry(role, kind, source, row=None, *,
                 timing="VERIFICATION_CUTOFF", absent_reason=None):
    if row is None:
        return {"role": role, "record_kind": kind, "source": source,
                "timing": timing, "record_id": None,
                "absent_reason": absent_reason or "MISSING_AT_CUTOFF"}
    return _canonical_bound_entry(role, kind, source, row, timing)


def _entry_from_bind(role, kind, source, bind, timing):
    """Manifest entry from an independence/B04 detail bind dict.
    Validation re-derives the canonical entry from the database, so
    a bind that was tampered with after creation mismatches."""
    if not bind:
        return _bound_entry(role, kind, source, timing=timing,
                            absent_reason="NOT_VISIBLE_AT_CUTOFF")
    entry = {"role": role, "record_kind": kind, "source": source,
             "timing": timing, "record_id": bind.get("id")}
    for key in ("provider_id", "data_domain", "interface",
                "source_family", "source_role", "semantic_basis",
                "units", "upstream_source_id", "independence_status",
                "independence_evidence_ref", "authorization_status",
                "version", "raw_payload_hash", "available_at",
                "available_at_basis", "basis_level"):
        if key in bind:
            entry[key] = bind[key]
    entry.setdefault("quality_status", None)
    return entry


def _b04_detail_ids(detail_b04):
    if not isinstance(detail_b04, dict):
        return []
    ids = detail_b04.get("evidence_ids")
    if isinstance(ids, list) and ids:
        return [i for i in ids if isinstance(i, str)]
    one = detail_b04.get("evidence_id")
    return [one] if isinstance(one, str) and one else []


def _proof_bound_entries(ev, db=None):
    """Lineage + B04 manifest entries derived from the evidence's
    own independence/detail claims. The stored manifest must match
    this derivation exactly: deleting a proof entry, or deleting
    the claim it proves, both fail validation. With db, entries are
    expanded to the full canonical binding from the database row;
    without db only role/record/kind/timing are derived."""
    entries = []
    indep = ev.get("independence_detail") or {}
    for side, source in (("left", ev.get("left_source")),
                         ("right", ev.get("right_source"))):
        entries.append(_entry_from_bind(
            f"{side.upper()}_LINEAGE", "SOURCE_LINEAGE", source,
            indep.get(f"{side}_lineage"), "VERIFICATION_CUTOFF"))
    same = indep.get("same_upstream_evidence") or {}
    if isinstance(same, dict):
        for side, source in (("left", ev.get("left_source")),
                             ("right", ev.get("right_source"))):
            if same.get(side):
                entries.append(_entry_from_bind(
                    f"{side.upper()}_SAME_UPSTREAM_LINEAGE",
                    "SOURCE_LINEAGE", source, same.get(side),
                    "VERIFICATION_CUTOFF"))
    conflicts = indep.get("lineage_conflict_records") or []
    if isinstance(conflicts, list):
        counters = {}
        for bind in conflicts:
            if not isinstance(bind, dict):
                continue
            side = bind.get("side") or "left"
            counters[side] = counters.get(side, 0) + 1
            source = ev.get("left_source") if side.startswith("left") \
                else ev.get("right_source")
            entries.append(_entry_from_bind(
                f"{side.upper()}_LINEAGE_CONFLICT_{counters[side]}",
                "SOURCE_LINEAGE", source, bind,
                "VERIFICATION_CUTOFF"))
    if ev.get("data_domain") == "ADJUST_FACTOR":
        detail = ev.get("detail") or {}
        hist = detail.get("historical_b04")
        if isinstance(hist, dict):
            ids = _b04_detail_ids(hist)
            if ids:
                for i, eid in enumerate(ids, 1):
                    role = "HISTORICAL_B04" if len(ids) == 1 \
                        else f"HISTORICAL_B04_{i}"
                    entries.append({
                        "role": role,
                        "record_kind": "B04_FACTOR_VERIFICATION",
                        "source": "B04_FACTOR_VERIFICATION",
                        "timing": "VERIFICATION_CUTOFF",
                        "record_id": eid})
            else:
                entries.append(_bound_entry(
                    "HISTORICAL_B04", "B04_FACTOR_VERIFICATION",
                    "B04_FACTOR_VERIFICATION",
                    absent_reason="NO_B04_EVIDENCE_VISIBLE_AT_CUTOFF"))
        if ev.get("comparison_scope") == "CURRENT":
            gate = detail.get("current_safety_gate")
            if isinstance(gate, dict):
                ids = _b04_detail_ids(gate.get("b04")) \
                    or _b04_detail_ids(gate)
                if ids:
                    for i, eid in enumerate(ids, 1):
                        role = "CURRENT_SAFETY_B04" if len(ids) == 1 \
                            else f"CURRENT_SAFETY_B04_{i}"
                        entries.append({
                            "role": role,
                            "record_kind": "B04_FACTOR_VERIFICATION",
                            "source": "B04_FACTOR_VERIFICATION",
                            "timing": "CURRENT_SAFETY",
                            "record_id": eid})
                else:
                    entries.append(_bound_entry(
                        "CURRENT_SAFETY_B04",
                        "B04_FACTOR_VERIFICATION",
                        "B04_FACTOR_VERIFICATION",
                        timing="CURRENT_SAFETY",
                        absent_reason=
                        "NO_B04_EVIDENCE_VISIBLE_AT_OBSERVED"))
    if db is not None:
        expanded = []
        for entry in entries:
            if entry.get("record_id"):
                model = _BOUND_KIND_MODELS.get(entry["record_kind"])
                row = db.get(model, entry["record_id"]) \
                    if model is not None else None
                if row is not None:
                    expanded.append(_canonical_bound_entry(
                        entry["role"], entry["record_kind"],
                        entry.get("source"), row, entry["timing"]))
                    continue
            expanded.append(entry)
        return expanded
    return entries


def _legacy_manifest_records(db, ev):
    """Reconstruct the bound-record manifest for pre-R2 evidence
    (rule cross-source-v2, no stored manifest) from its columns and
    detail. Reconstruction never invents a binding: a secondary
    record that was not bound in the legacy detail stays unbound,
    and any bound ref that mismatches the database fails."""
    domain = ev.get("data_domain")
    detail = ev.get("detail") or {}
    entries = []

    def from_ref(role, kind, source, ref):
        if not ref or not ref.get("record_id"):
            return _bound_entry(role, kind, source,
                                absent_reason="MISSING_AT_CUTOFF")
        model = _BOUND_KIND_MODELS[kind]
        row = db.get(model, ref["record_id"])
        if row is None:
            return {"role": role, "record_kind": kind,
                    "source": source, "timing": "VERIFICATION_CUTOFF",
                    "record_id": ref["record_id"],
                    "source_record_id": ref.get("source_record_id"),
                    "version": ref.get("version"),
                    "raw_payload_hash": ref.get("raw_payload_hash"),
                    "available_at": ref.get("available_at"),
                    "basis_level": ref.get("basis_level"),
                    "quality_status": ref.get("quality_status"),
                    "security_id": ev.get("security_id")}
        entry = _canonical_bound_entry(role, kind, source, row)
        # Keep the legacy claim visible to validation: if the stored
        # ref disagrees with the database row, validation must fail
        # rather than silently adopt the database values.
        for key in ("source_record_id", "version",
                    "raw_payload_hash", "basis_level",
                    "quality_status"):
            if ref.get(key) is not None and \
                    ref.get(key) != entry.get(key):
                entry[key] = ref[key]
        ref_avail = _parse_dt(ref.get("available_at"))
        if ref_avail is not None and \
                ref_avail != _parse_dt(entry.get("available_at")):
            entry["available_at"] = ref.get("available_at")
        return entry

    def main_ref(side):
        return {"record_id": ev.get(f"{side}_record_id"),
                "source_record_id":
                    ev.get(f"{side}_source_record_id"),
                "version": ev.get(f"{side}_version"),
                "raw_payload_hash":
                    ev.get(f"{side}_raw_payload_hash"),
                "available_at": _dt_iso(ev.get(f"{side}_available_at"))}

    if domain == "STOCK_DAILY":
        for side in ("left", "right"):
            entries.append(from_ref(
                f"{side.upper()}_MAIN", domain,
                ev.get(f"{side}_source"), main_ref(side)))
    elif domain == "CORPORATE_ACTION":
        for side in ("left", "right"):
            records = detail.get(f"{side}_records")
            source = ev.get(f"{side}_source")
            if isinstance(records, list) and records:
                for i, ref in enumerate(records, 1):
                    entries.append(from_ref(
                        f"{side.upper()}_EVENT_{i}", domain,
                        source, ref))
            elif ev.get(f"{side}_record_id"):
                entries.append(from_ref(
                    f"{side.upper()}_EVENT_1", domain, source,
                    main_ref(side)))
            else:
                entries.append(_bound_entry(
                    f"{side.upper()}_ABSENT", domain, source,
                    absent_reason="MISSING_AT_CUTOFF"))
    elif domain == "ADJUST_FACTOR":
        bound = detail.get("bound_records") or {}
        role_map = {"left_current": "LEFT_CURRENT",
                    "left_prev": "LEFT_PREV",
                    "right_current": "RIGHT_CURRENT",
                    "right_prev": "RIGHT_PREV"}
        for key, role in role_map.items():
            side = key.split("_")[0]
            ref = bound.get(key) if isinstance(bound, dict) else None
            if ref is None and key.endswith("_current"):
                ref = main_ref(side)
            entries.append(from_ref(
                role, domain, ev.get(f"{side}_source"), ref))
        # Legacy B04 claim: timing is derived from the B04 row
        # itself. A historical-scope row whose B04 proof only became
        # available after the verification cutoff mixed current
        # safety into the historical conclusion and fails closed.
        b04_id = detail.get("b04_evidence_id")
        if b04_id:
            row = db.get(Quant2FactorVerificationEvidence, b04_id)
            cutoff = _aware(ev["verification_cutoff"])

            def _b04_entry(role, timing):
                if row is not None:
                    return _canonical_bound_entry(
                        role, "B04_FACTOR_VERIFICATION",
                        "B04_FACTOR_VERIFICATION", row, timing)
                return {"role": role,
                        "record_kind": "B04_FACTOR_VERIFICATION",
                        "source": "B04_FACTOR_VERIFICATION",
                        "timing": timing, "record_id": b04_id}

            if row is not None and _aware(row.verified_at) < cutoff \
                    and _aware(row.verification_cutoff) < cutoff:
                entries.append(_b04_entry(
                    "HISTORICAL_B04", "VERIFICATION_CUTOFF"))
                if ev.get("comparison_scope") == "CURRENT":
                    entries.append(_b04_entry(
                        "CURRENT_SAFETY_B04", "CURRENT_SAFETY"))
            else:
                entries.append(_b04_entry(
                    "CURRENT_SAFETY_B04", "CURRENT_SAFETY"))
                entries.append(_bound_entry(
                    "HISTORICAL_B04", "B04_FACTOR_VERIFICATION",
                    "B04_FACTOR_VERIFICATION",
                    absent_reason="LEGACY_B04_NOT_HISTORICAL"))
        else:
            entries.append(_bound_entry(
                "HISTORICAL_B04", "B04_FACTOR_VERIFICATION",
                "B04_FACTOR_VERIFICATION",
                absent_reason="NO_B04_EVIDENCE_VISIBLE_AT_CUTOFF"))
            if ev.get("comparison_scope") == "CURRENT":
                entries.append(_bound_entry(
                    "CURRENT_SAFETY_B04", "B04_FACTOR_VERIFICATION",
                    "B04_FACTOR_VERIFICATION",
                    timing="CURRENT_SAFETY",
                    absent_reason="LEGACY_NO_CURRENT_SAFETY_RECORD"))
    proof = _proof_bound_entries(
        {**ev, "detail": {k: v for k, v in detail.items()
                          if k not in ("historical_b04",
                                       "current_safety_gate")}})
    for entry in proof:
        if entry.get("record_id"):
            row = db.get(Quant2SourceLineageVersion,
                         entry["record_id"])
            if row is not None:
                canon = _canonical_bound_entry(
                    entry["role"], entry["record_kind"],
                    entry["source"], row, entry["timing"])
                for key, value in entry.items():
                    if key not in ("role", "record_kind", "timing",
                                   "source") and value is not None:
                        canon[key] = value
                entry = canon
        entries.append(entry)
    return entries


def _b04_linked_problems(db, row):
    """A B04 proof is only as good as the factor/event versions it
    binds: every linked record must exist, belong to the same
    security, and have been available before the B04 cutoff."""
    problems = []
    cutoff = _aware(row.verification_cutoff)
    if row.factor_version_id:
        factor = db.get(Quant2StockAdjustFactor,
                        row.factor_version_id)
        if factor is None or factor.security_id != row.security_id \
                or factor.effective_date != \
                row.factor_effective_date \
                or not _pit_visible(
                    factor.available_at, cutoff,
                    basis_level=factor.basis_level,
                    quality_status=factor.quality_status):
            problems.append("B04 factor_version_id proof invalid")
    if row.prev_factor_version_id:
        prev = db.get(Quant2StockAdjustFactor,
                      row.prev_factor_version_id)
        if prev is None or prev.security_id != row.security_id \
                or row.factor_effective_date is None \
                or not prev.effective_date < \
                row.factor_effective_date \
                or not _pit_visible(
                    prev.available_at, cutoff,
                    basis_level=prev.basis_level,
                    quality_status=prev.quality_status):
            problems.append("B04 prev_factor_version_id proof invalid")
    for eid in row.event_version_ids or []:
        event = db.get(Quant2CorporateActionVersion, eid)
        if event is None or event.security_id != row.security_id \
                or event.ex_date != row.factor_effective_date \
                or not _pit_visible(
                    event.available_at, cutoff,
                    basis_level=event.basis_level,
                    quality_status=event.quality_status):
            problems.append("B04 event_version_ids proof invalid")
            break
    return problems


def _evidence_dict(row):
    return {c.name: getattr(row, c.name)
            for c in row.__table__.columns}


def _main_manifest_entry(entries, ev, side):
    domain = ev.get("data_domain")
    roles = {"STOCK_DAILY": f"{side.upper()}_MAIN",
             "ADJUST_FACTOR": f"{side.upper()}_CURRENT"}
    if domain in roles:
        for e in entries:
            if e.get("role") == roles[domain]:
                return e
        return None
    if domain == "CORPORATE_ACTION":
        events = [e for e in entries
                  if e.get("role", "").startswith(
                      f"{side.upper()}_EVENT_")]
        if events:
            return sorted(events, key=lambda e: e["role"])[0]
        for e in entries:
            if e.get("role") == f"{side.upper()}_ABSENT":
                return e
    return None


def _evidence_binding_problems(db, ev, *, verify_hash=True,
                               _seen=None):
    """Complete bound-record validation shared by evidence reading,
    supersedes, governance and coverage. Returns a list of problems;
    empty means every participating record is bound, present in the
    database with matching id/version/hash/available_at/basis/
    quality, and PIT-legal for its timing class."""
    problems = []
    seen = set(_seen or ())
    if ev.get("id"):
        if ev["id"] in seen:
            return ["supersedes cycle"]
        seen.add(ev["id"])
    domain = ev.get("data_domain")
    scope = ev.get("comparison_scope")
    cutoff = ev.get("verification_cutoff")
    observed = ev.get("observed_at")
    if domain not in EVIDENCE_DOMAINS:
        problems.append(f"unsupported evidence domain {domain}")
    if scope not in ("CURRENT", "HISTORICAL_PIT"):
        problems.append("invalid comparison scope")
    if cutoff is None or observed is None:
        problems.append("missing verification cutoff/observed_at")
        return problems
    cutoff, observed = _aware(cutoff), _aware(observed)
    if not cutoff < observed:
        problems.append(
            "verification_cutoff must be strictly before observed_at")
    if ev.get("available_at") is None or \
            _aware(ev["available_at"]) != observed:
        problems.append("evidence available_at must equal observed_at")
    try:
        market, code = parse_stock_identity(ev.get("security_id"))
        if ev.get("market") != market or ev.get("code") != code:
            problems.append("security identity mismatch")
    except (ValueError, AttributeError):
        problems.append("invalid security identity")
    if ev.get("formal_research_eligible"):
        problems.append("formal_research_eligible must be false")
    profile = TOLERANCE_PROFILES.get(ev.get("tolerance_profile"))
    if profile is None or profile.get("domain") != domain:
        problems.append("tolerance profile/domain mismatch")
    else:
        stored = ev.get("tolerance_detail") or {}
        for key, value in profile.items():
            if key in ("source", "conditions"):
                continue
            if stored.get(key) != value:
                problems.append("tolerance detail mismatch")
                break
    classes = ev.get("difference_classes") or []
    if classes != sorted(set(classes)) or \
            any(c not in DIFFERENCE_CLASSES for c in classes):
        problems.append("difference classes invalid")
    if ev.get("result_status") not in RESULT_STATUSES:
        problems.append("result status invalid")
    if ev.get("comparability_status") not in (
            "COMPARABLE", "NOT_COMPARABLE", "UNKNOWN"):
        problems.append("comparability status invalid")

    detail = ev.get("detail") or {}
    if not isinstance(detail, dict):
        problems.append("detail must be an object")
        detail = {}
    manifest = detail.get("bound_record_manifest")
    legacy = ev.get("rule_version") in LEGACY_RULE_VERSIONS
    if ev.get("rule_version") not in (RULE_VERSION,) + \
            LEGACY_RULE_VERSIONS:
        problems.append("unknown rule version")
    if isinstance(manifest, dict):
        if manifest.get("version") != BOUND_MANIFEST_VERSION:
            problems.append("bound manifest version invalid")
        entries = manifest.get("records")
        if not isinstance(entries, list) or not entries:
            problems.append("bound manifest records missing")
            entries = []
        elif manifest.get("manifest_hash") != _hash(entries):
            problems.append("bound manifest hash mismatch")
    elif legacy:
        entries = _legacy_manifest_records(db, ev)
    else:
        problems.append("bound record manifest missing")
        entries = []

    # Logical key: domain prefix + security + logical date.
    logical_date = None
    try:
        parts = decode_source_record_id(ev.get("logical_key") or "")
        prefix = {"STOCK_DAILY": "stock_daily",
                  "CORPORATE_ACTION": "corporate_action",
                  "ADJUST_FACTOR": "adjust_factor"}.get(domain)
        if len(parts) != 3 or parts[0] != prefix or \
                parts[1] != ev.get("security_id"):
            problems.append("logical key mismatch")
        else:
            logical_date = date.fromisoformat(parts[2])
    except (ValueError, AssertionError, IndexError):
        problems.append("logical key undecodable")

    roles = [e.get("role") for e in entries if isinstance(e, dict)]
    if len(roles) != len(set(roles)):
        problems.append("duplicate bound manifest role")
    by_role = {e.get("role"): e for e in entries
               if isinstance(e, dict)}

    def require(role):
        if role not in by_role:
            problems.append(f"bound record missing: {role}")
        return by_role.get(role)

    if domain == "STOCK_DAILY":
        require("LEFT_MAIN")
        require("RIGHT_MAIN")
    elif domain == "ADJUST_FACTOR":
        for role in ("LEFT_CURRENT", "LEFT_PREV", "RIGHT_CURRENT",
                     "RIGHT_PREV"):
            require(role)
        if not any(r == "HISTORICAL_B04" or
                   (r or "").startswith("HISTORICAL_B04_")
                   for r in roles):
            problems.append("bound record missing: HISTORICAL_B04")
        if scope == "CURRENT" and not any(
                r == "CURRENT_SAFETY_B04" or
                (r or "").startswith("CURRENT_SAFETY_B04_")
                for r in roles):
            problems.append(
                "bound record missing: CURRENT_SAFETY_B04")
        if scope == "HISTORICAL_PIT" and any(
                (r or "").startswith("CURRENT_SAFETY_B04")
                for r in roles):
            problems.append(
                "current safety proof mixed into historical evidence")
    elif domain == "CORPORATE_ACTION":
        for side in ("LEFT", "RIGHT"):
            has_event = any((r or "").startswith(f"{side}_EVENT_")
                            for r in roles)
            has_absent = f"{side}_ABSENT" in by_role
            if has_event == has_absent:
                problems.append(
                    f"{side} aggregate binding must be events xor "
                    "explicit absent")
    require("LEFT_LINEAGE")
    require("RIGHT_LINEAGE")

    # Proof entries derived from independence/detail claims must be
    # present in the manifest with identical role/record binding.
    expected_proof = _proof_bound_entries(ev)
    if legacy and domain == "ADJUST_FACTOR":
        expected_proof = [e for e in expected_proof
                          if e["record_kind"] == "SOURCE_LINEAGE"]
    for exp in expected_proof:
        got = by_role.get(exp["role"])
        if got is None:
            problems.append(f"proof binding missing: {exp['role']}")
        elif got.get("record_id") != exp.get("record_id") or \
                got.get("record_kind") != exp.get("record_kind") or \
                got.get("timing") != exp.get("timing"):
            problems.append(f"proof binding mismatch: {exp['role']}")
    proof_roles = {e["role"] for e in expected_proof}
    for e in entries:
        if e.get("record_kind") in ("SOURCE_LINEAGE",) and \
                e.get("role") not in proof_roles:
            problems.append(
                f"unclaimed lineage binding: {e.get('role')}")
        if e.get("record_kind") == "B04_FACTOR_VERIFICATION" and \
                not legacy and e.get("role") not in proof_roles:
            problems.append(
                f"unclaimed B04 binding: {e.get('role')}")

    # Per-entry database validation.
    for e in entries:
        if not isinstance(e, dict):
            problems.append("bound manifest entry not an object")
            continue
        role, kind = e.get("role"), e.get("record_kind")
        timing = e.get("timing")
        if kind not in _BOUND_KIND_MODELS:
            problems.append(f"{role}: unknown record kind")
            continue
        if timing not in _BOUND_TIMINGS:
            problems.append(f"{role}: unknown timing class")
            continue
        if timing == "CURRENT_SAFETY" and not (
                kind == "B04_FACTOR_VERIFICATION"
                and scope == "CURRENT"):
            problems.append(f"{role}: current-safety timing illegal")
        if timing == "CURRENT_SOURCE_LAG_PROOF" and \
                scope != "CURRENT":
            problems.append(f"{role}: lag proof in historical scope")
        side_source = None
        if (role or "").startswith("LEFT"):
            side_source = ev.get("left_source")
        elif (role or "").startswith("RIGHT"):
            side_source = ev.get("right_source")
        if kind in EVIDENCE_DOMAINS and side_source is not None \
                and e.get("source") != side_source:
            problems.append(f"{role}: source mismatch")
        if kind == "SOURCE_LINEAGE" and side_source is not None \
                and e.get("source") != side_source:
            problems.append(f"{role}: lineage provider mismatch")
        if e.get("record_id") is None:
            if not e.get("absent_reason"):
                problems.append(f"{role}: absent without reason")
            if e.get("raw_payload_hash") or e.get("version") or \
                    e.get("available_at"):
                problems.append(f"{role}: absent entry carries data")
            continue
        for key in ("version", "raw_payload_hash", "available_at",
                    "basis_level"):
            if kind == "B04_FACTOR_VERIFICATION" and key in (
                    "version", "basis_level"):
                continue
            if e.get(key) is None:
                problems.append(f"{role}: binding field missing {key}")
        if kind in EVIDENCE_DOMAINS:
            for key in ("security_id", "source_record_id",
                        "available_at_basis", "quality_status"):
                if e.get(key) is None:
                    problems.append(
                        f"{role}: binding field missing {key}")
            if e.get("security_id") != ev.get("security_id"):
                problems.append(f"{role}: security mismatch")
            if e.get("basis_level") not in ("A", "B"):
                problems.append(f"{role}: basis not A/B")
            if e.get("quality_status") not in VALID_QUALITY:
                problems.append(f"{role}: quality not valid")
        avail = _parse_dt(e.get("available_at"))
        if avail is None:
            problems.append(f"{role}: available_at unparsable")
            continue
        if timing == "VERIFICATION_CUTOFF" and not avail < cutoff:
            problems.append(
                f"{role}: bound record not available before "
                "verification cutoff")
        if timing == "CURRENT_SAFETY" and not avail < observed:
            problems.append(
                f"{role}: current safety proof not available "
                "before observed_at")
        if timing == "CURRENT_SOURCE_LAG_PROOF" and not (
                cutoff <= avail < observed):
            problems.append(
                f"{role}: lag proof timing inconsistent")
        row = db.get(_BOUND_KIND_MODELS[kind], e["record_id"])
        if row is None:
            problems.append(f"{role}: bound record not in database")
            continue
        canon = _canonical_bound_entry(
            role, kind, e.get("source"), row, timing)
        for key in canon:
            if key not in e:
                problems.append(
                    f"{role}: binding field missing {key}")
        for key, value in e.items():
            if key in ("role", "record_kind", "timing"):
                continue
            if key == "available_at":
                if _parse_dt(value) != _parse_dt(canon.get(key)):
                    problems.append(f"{role}: available_at mismatch")
            elif canon.get(key) != value:
                problems.append(f"{role}: {key} mismatch")
        if kind in EVIDENCE_DOMAINS and row.source != e.get("source"):
            problems.append(f"{role}: database source mismatch")
        if kind == "SOURCE_LINEAGE":
            if row.provider_id != e.get("source"):
                problems.append(f"{role}: database provider mismatch")
            if row.basis_level not in ("A", "B"):
                problems.append(f"{role}: lineage basis not A/B")
            if role in ("LEFT_LINEAGE", "RIGHT_LINEAGE") and \
                    e.get("record_id") is not None and \
                    row.data_domain != domain:
                problems.append(f"{role}: lineage domain mismatch")
        if kind == "B04_FACTOR_VERIFICATION":
            if row.security_id != ev.get("security_id") or \
                    row.factor_effective_date != logical_date:
                problems.append(f"{role}: B04 identity mismatch")
            if timing == "VERIFICATION_CUTOFF" and not (
                    _aware(row.verification_cutoff) < cutoff
                    and _aware(row.verified_at) < cutoff):
                problems.append(
                    f"{role}: B04 proof not historical at cutoff")
            if timing == "CURRENT_SAFETY" and not (
                    _aware(row.verification_cutoff) < observed
                    and _aware(row.verified_at) < observed):
                problems.append(
                    f"{role}: B04 proof not current at observed_at")
            problems.extend(
                f"{role}: {p}" for p in _b04_linked_problems(db, row))
        # Logical-date consistency per role.
        if logical_date is not None and kind == domain:
            if domain == "STOCK_DAILY" and \
                    e.get("trade_date") != logical_date.isoformat():
                problems.append(f"{role}: trade_date mismatch")
            if domain == "ADJUST_FACTOR":
                prev_date = detail.get("prev_effective_date")
                if role in ("LEFT_CURRENT", "RIGHT_CURRENT") and \
                        e.get("effective_date") != \
                        logical_date.isoformat():
                    problems.append(f"{role}: effective_date mismatch")
                if role in ("LEFT_PREV", "RIGHT_PREV") and \
                        e.get("record_id") is not None:
                    if prev_date and e.get("effective_date") != \
                            prev_date:
                        problems.append(
                            f"{role}: prev effective_date mismatch")
                    if not e.get("effective_date") or \
                            e["effective_date"] >= \
                            logical_date.isoformat():
                        problems.append(
                            f"{role}: prev date not strictly before")
                if "INTERMEDIATE" in (role or ""):
                    eff = e.get("effective_date") or ""
                    if not prev_date or not prev_date < eff < \
                            logical_date.isoformat():
                        problems.append(
                            f"{role}: intermediate date out of range")
            if domain == "CORPORATE_ACTION":
                if "_EVENT_" in (role or "") and \
                        e.get("ex_date") != logical_date.isoformat():
                    problems.append(f"{role}: ex_date mismatch")
                if "_REVISION_PRIOR_" in (role or "") and \
                        e.get("ex_date") != logical_date.isoformat():
                    problems.append(
                        f"{role}: revision prior ex_date mismatch")
                if "_LAG_PROOF_" in (role or "") and not (
                        e.get("ex_date")
                        and e["ex_date"] < logical_date.isoformat()):
                    problems.append(f"{role}: lag proof ex_date wrong")

    # Main columns must match the manifest main entries.
    for side in ("left", "right"):
        main = _main_manifest_entry(entries, ev, side)
        if main is None:
            problems.append(f"{side} main binding missing")
            continue
        if main.get("record_id") != ev.get(f"{side}_record_id"):
            problems.append(f"{side} main record_id mismatch")
        if main.get("record_id") is not None:
            if main.get("source_record_id") != \
                    ev.get(f"{side}_source_record_id"):
                problems.append(f"{side} main source_record_id "
                                "mismatch")
            if main.get("version") != ev.get(f"{side}_version"):
                problems.append(f"{side} main version mismatch")
            if main.get("raw_payload_hash") != \
                    ev.get(f"{side}_raw_payload_hash"):
                problems.append(f"{side} main hash mismatch")
            if _parse_dt(main.get("available_at")) != \
                    _parse_dt(ev.get(f"{side}_available_at")):
                problems.append(f"{side} main available_at mismatch")
        elif ev.get(f"{side}_source_record_id") or \
                ev.get(f"{side}_version") or \
                ev.get(f"{side}_raw_payload_hash") or \
                ev.get(f"{side}_available_at"):
            problems.append(f"{side} absent main carries binding data")

    # evidence_refs: every bound source record, nothing else.
    source_ids = [e["record_id"] for e in entries
                  if e.get("record_kind") in EVIDENCE_DOMAINS
                  and e.get("record_id")]
    refs = ev.get("evidence_refs") or []
    if legacy and domain == "STOCK_DAILY" and refs == []:
        pass  # pre-R2 stock evidence bound mains in columns only
    elif list(refs) != source_ids:
        problems.append("evidence_refs do not match bound records")

    # Independence claim consistency.
    indep = ev.get("independence_detail") or {}
    if indep.get("left_source") != ev.get("left_source") or \
            indep.get("right_source") != ev.get("right_source") or \
            indep.get("data_domain") != domain:
        problems.append("independence detail identity mismatch")
    if ev.get("source_count") != 2:
        problems.append("source_count must be 2")
    status = ev.get("independence_status")
    count = ev.get("independent_source_count")
    left_lin = indep.get("left_lineage")
    right_lin = indep.get("right_lineage")
    if status == "INDEPENDENT_EVIDENCED":
        if count != 2 or indep.get("lineage_conflict"):
            problems.append("independent claim count/conflict wrong")
        for bind, source in ((left_lin, ev.get("left_source")),
                             (right_lin, ev.get("right_source"))):
            if not bind or bind.get("provider_id") not in (
                    None, source) or \
                    bind.get("data_domain") != domain or \
                    not bind.get("upstream_source_id") or \
                    bind.get("independence_status") != \
                    "INDEPENDENT_EVIDENCED" or \
                    not bind.get("independence_evidence_ref") or \
                    bind.get("authorization_status") == "BLOCKED":
                problems.append("independent lineage proof invalid")
                break
        if left_lin and right_lin and \
                left_lin.get("upstream_source_id") == \
                right_lin.get("upstream_source_id"):
            problems.append("independent upstreams identical")
    elif status == "SAME_UPSTREAM":
        if count != 1:
            problems.append("same-upstream count must be 1")
        same = indep.get("same_upstream_evidence") or {}
        same_ok = ev.get("left_source") == ev.get("right_source") or (
            isinstance(same, dict) and same.get("left")
            and same.get("right")
            and same["left"].get("upstream_source_id")
            and same["left"].get("upstream_source_id")
            == same["right"].get("upstream_source_id"))
        if not same_ok:
            problems.append("same-upstream proof invalid")
    elif status == "UNKNOWN":
        if count is not None:
            problems.append("unknown independence count must be null")
    else:
        problems.append("independence status invalid")
    if indep.get("lineage_conflict") and status != "UNKNOWN":
        problems.append("lineage conflict must fail closed UNKNOWN")
    if not legacy and indep.get("lineage_conflict") and not \
            indep.get("lineage_conflict_records"):
        problems.append("lineage conflict records not bound")

    # Result/classes/B04-gate consistency: a forged VERIFIED over a
    # conflict, unknown independence, non-comparable caliber or a
    # blocking B04 FAIL never validates.
    hard = {"NUMERIC_CONFLICT", "VERSION_CONFLICT",
            "EVENT_GRANULARITY_MISMATCH"}
    unresolved = {"MISSING_DATA", "SOURCE_LAG", "TEMPORAL_MISMATCH",
                  "UNIT_MISMATCH", "SEMANTIC_MISMATCH", "UNRESOLVED"}
    result = ev.get("result_status")
    if hard & set(classes) and result != "CONFLICTED":
        problems.append("hard conflict class without CONFLICTED")
    if result == "CONFLICTED" and not hard & set(classes):
        problems.append("CONFLICTED without hard conflict class")
    if unresolved & set(classes) and not hard & set(classes) and \
            result not in ("UNRESOLVED", "PENDING_VERIFICATION"):
        # PENDING_VERIFICATION is the B04-gate outcome: numeric
        # agreement exists but a blocking B04 FAIL (historical or
        # current safety) leaves verification pending.
        problems.append("unresolved class without UNRESOLVED")
    if ev.get("comparability_status") == "NOT_COMPARABLE" and \
            result not in ("CONFLICTED", "UNRESOLVED"):
        problems.append("not-comparable result must not verify")
    if "EXACT_MATCH" in classes:
        diffs = ev.get("field_differences") or {}
        if any(isinstance(d, dict) and d.get("verdict") not in (
                "EXACT", None) for d in diffs.values()):
            problems.append("EXACT_MATCH with non-exact field verdict")
        if set(classes) - {"EXACT_MATCH",
                           "SOURCE_INDEPENDENCE_UNKNOWN",
                           "UNRESOLVED"}:
            problems.append("EXACT_MATCH with other difference class")
    b04_fail_roles = []
    for e in entries:
        if e.get("record_kind") != "B04_FACTOR_VERIFICATION" or \
                not e.get("record_id"):
            continue
        dims = e.get("dimensions") or {}
        if any(v == "FAIL" for v in dims.values()):
            b04_fail_roles.append(e.get("role"))
    if result in ("VERIFIED_CURRENT", "VERIFIED_HISTORICAL_PIT"):
        if status != "INDEPENDENT_EVIDENCED":
            problems.append("VERIFIED without evidenced independence")
        if ev.get("comparability_status") != "COMPARABLE":
            problems.append("VERIFIED without comparable caliber")
        if hard & set(classes) or unresolved & set(classes):
            problems.append("VERIFIED with blocking difference class")
        if "SOURCE_INDEPENDENCE_UNKNOWN" in classes:
            problems.append("VERIFIED with independence unknown class")
        if any((r or "").startswith("HISTORICAL_B04")
               for r in b04_fail_roles):
            problems.append("VERIFIED despite historical B04 FAIL")
        if scope == "CURRENT" and any(
                (r or "").startswith("CURRENT_SAFETY_B04")
                for r in b04_fail_roles):
            problems.append("VERIFIED_CURRENT despite current B04 FAIL")
        if scope == "HISTORICAL_PIT" and \
                result != "VERIFIED_HISTORICAL_PIT":
            problems.append("historical scope verified as current")
        if scope == "CURRENT" and result != "VERIFIED_CURRENT":
            problems.append("current scope verified as historical")
    if result == "VERIFIED_HISTORICAL_PIT":
        participating = [e for e in entries
                         if e.get("record_kind") in EVIDENCE_DOMAINS
                         and e.get("record_id")
                         and ("_MAIN" in e["role"]
                              or "_EVENT_" in e["role"]
                              or e["role"].endswith(
                                  ("_CURRENT", "_PREV")))]
        if not participating or any(
                e.get("basis_level") != "A" for e in participating):
            problems.append(
                "VERIFIED_HISTORICAL_PIT without all-A records")
    if domain == "ADJUST_FACTOR" and not legacy:
        hist = detail.get("historical_b04")
        if not isinstance(hist, dict):
            problems.append("historical_b04 detail missing")
        elif _parse_dt(hist.get("query_verification_cutoff")) \
                != cutoff:
            problems.append(
                "historical_b04 not queried at verification cutoff")
        if scope == "CURRENT":
            gate = detail.get("current_safety_gate")
            if not isinstance(gate, dict):
                problems.append("current_safety_gate detail missing")
            elif _parse_dt(gate.get("as_of")) != observed:
                problems.append("current safety gate as_of mismatch")
        elif "current_safety_gate" in detail:
            problems.append(
                "current safety gate stored in historical evidence")

    # Selected candidate on the evidence row must be the bound main.
    if ev.get("selected_candidate_source") is not None:
        side = "left" if ev["selected_candidate_source"] == \
            ev.get("left_source") else "right" if \
            ev["selected_candidate_source"] == \
            ev.get("right_source") else None
        if side is None or ev.get("selected_candidate_record_id") \
                != ev.get(f"{side}_record_id") or \
                not ev.get("selection_basis") or \
                not ev.get("selection_scope"):
            problems.append("selected candidate binding invalid")

    # Supersedes target must itself be fully bound and well-formed.
    target_id = ev.get("supersedes_evidence_id")
    if target_id:
        target = db.get(Quant2CrossSourceEvidence, target_id)
        if target is None:
            problems.append("supersedes target not found")
        else:
            problems.extend(
                "supersedes: " + p for p in _supersedes_problems(
                    target, security_id=ev.get("security_id"),
                    data_domain=domain,
                    logical_key=ev.get("logical_key"), scope=scope,
                    left_source=ev.get("left_source"),
                    right_source=ev.get("right_source"),
                    cutoff=cutoff, observed_at=observed))
            problems.extend(
                "supersedes target: " + p
                for p in _evidence_binding_problems(
                    db, _evidence_dict(target),
                    verify_hash=verify_hash, _seen=seen))

    if verify_hash:
        def ref_for(side):
            main = _main_manifest_entry(entries, ev, side)
            if not main or not main.get("record_id"):
                return {"source": ev.get(f"{side}_source"),
                        "record_id": None, "source_record_id": None,
                        "version": None, "raw_payload_hash": None,
                        "available_at": None}
            return {"source": ev.get(f"{side}_source"),
                    "record_id": main["record_id"],
                    "source_record_id": main.get("source_record_id"),
                    "version": main.get("version"),
                    "raw_payload_hash": main.get("raw_payload_hash"),
                    "basis_level": main.get("basis_level"),
                    "quality_status": main.get("quality_status"),
                    "available_at": _parse_dt(
                        main.get("available_at"))}
        payload = {
            "security_id": ev.get("security_id"),
            "data_domain": domain,
            "logical_key": ev.get("logical_key"), "scope": scope,
            "cutoff": cutoff.isoformat(),
            "observed_at": observed.isoformat(),
            "left": ref_for("left"), "right": ref_for("right"),
            "independence": status,
            "comparability": ev.get("comparability_status"),
            "classes": classes, "result": result,
            "rule_version": ev.get("rule_version"),
            "tolerance_profile": ev.get("tolerance_profile"),
            "normalized_left": ev.get("normalized_left"),
            "normalized_right": ev.get("normalized_right"),
            "field_differences": ev.get("field_differences"),
            "comparability_detail": ev.get("comparability_detail"),
            "independence_detail": ev.get("independence_detail"),
            "tolerance_detail": ev.get("tolerance_detail"),
            "evidence_refs": refs,
            "supersedes_evidence_id": target_id,
            "detail": detail}
        if _hash(payload) != ev.get("evidence_hash"):
            problems.append("evidence hash mismatch")
    return problems


# --- 3. evidence persistence --------------------------------------------------

def _supersedes_problems(target, *, security_id, data_domain,
                         logical_key, scope, left_source,
                         right_source, cutoff, observed_at):
    """A supersedes relation is valid only for the same security,
    data domain, logical key, source pair and comparison scope,
    with strict time order (target cutoff and availability both
    strictly before the new evidence). Anything else is rejected
    at write time and ignored at read time."""
    problems = []
    if target.security_id != security_id:
        problems.append("security identity mismatch")
    if target.data_domain != data_domain:
        problems.append("data domain mismatch")
    if target.logical_key != logical_key:
        problems.append("logical key mismatch")
    if target.comparison_scope != scope:
        problems.append("comparison scope mismatch")
    if {target.left_source, target.right_source} != \
            {left_source, right_source}:
        problems.append("source pair mismatch")
    if not _aware(target.verification_cutoff) < cutoff:
        problems.append("target verification_cutoff not strictly "
                        "before new cutoff")
    if not _aware(target.available_at) < observed_at:
        problems.append("target available_at not strictly before "
                        "new observed_at")
    return problems


def _supersedes_valid_at(db, new_row, old_row, cutoff) -> bool:
    """Read-path validation: both the superseding and superseded
    evidence must be PIT-visible at the query cutoff with complete
    bound-record validation, and the relation must be well-formed.
    A future, mismatched or incompletely bound row never supersedes
    and never changes the old evidence state."""
    if new_row.id == old_row.id:
        return False
    if new_row.supersedes_evidence_id != old_row.id:
        return False
    if not _evidence_row_visible(db, new_row, cutoff):
        return False
    if not _evidence_row_visible(db, old_row, cutoff):
        return False
    return not _supersedes_problems(
        old_row, security_id=new_row.security_id,
        data_domain=new_row.data_domain,
        logical_key=new_row.logical_key,
        scope=new_row.comparison_scope,
        left_source=new_row.left_source,
        right_source=new_row.right_source,
        cutoff=_aware(new_row.verification_cutoff),
        observed_at=_aware(new_row.observed_at))


def _persist_evidence(db, *, security_id, data_domain, logical_key,
                      scope, cutoff, observed_at, left, right,
                      independence, comparability_status, classes,
                      result_status, tolerance_profile, normalized_left,
                      normalized_right, field_differences,
                      comparability_detail, bound_records,
                      evidence_refs=None,
                      supersedes_evidence_id=None, detail=None):
    """Persist one evidence row only after complete bound-record
    validation. bound_records must explicitly bind every participating
    source record (absence included); lineage and B04 proof entries
    are derived from the independence/detail claims and appended.
    Any missing, future, mismatched or unclaimed binding rejects the
    write: no evidence row is created."""
    market, code = parse_stock_identity(security_id)
    cutoff, observed_at = _aware(cutoff), _aware(observed_at)
    classes = sorted(set(classes))
    bad = [c for c in classes if c not in DIFFERENCE_CLASSES]
    if bad:
        raise ValueError(f"unknown difference classes {bad}")
    if result_status not in RESULT_STATUSES:
        raise ValueError(f"result_status must be one of {RESULT_STATUSES}")
    if tolerance_profile not in TOLERANCE_PROFILES:
        raise ValueError(f"unknown tolerance profile {tolerance_profile}")
    if data_domain not in EVIDENCE_DOMAINS:
        raise ValueError(f"unsupported evidence domain {data_domain}")
    if not cutoff < observed_at:
        raise ValueError(
            "verification_cutoff must be strictly before observed_at")
    if not bound_records:
        raise ValueError("bound_records manifest is required")
    detail = dict(detail or {})
    if "bound_record_manifest" in detail:
        raise ValueError(
            "bound_record_manifest is derived by _persist_evidence")
    ev_claim = {
        "security_id": security_id, "data_domain": data_domain,
        "comparison_scope": scope,
        "left_source": left["source"], "right_source": right["source"],
        "independence_detail": independence["detail"],
        "detail": detail}
    entries = list(bound_records) + _proof_bound_entries(
            ev_claim, db)
    detail["bound_record_manifest"] = {
        "version": BOUND_MANIFEST_VERSION,
        "records": entries,
        "manifest_hash": _hash(entries)}
    derived_refs = [e["record_id"] for e in entries
                    if e.get("record_kind") in EVIDENCE_DOMAINS
                    and e.get("record_id")]
    if evidence_refs is not None and list(evidence_refs) != derived_refs:
        raise ValueError(
            "evidence_refs do not match bound source records")
    evidence_refs = derived_refs
    candidate = {
        "id": None, "security_id": security_id, "market": market,
        "code": code, "data_domain": data_domain,
        "logical_key": logical_key, "comparison_scope": scope,
        "verification_cutoff": cutoff, "observed_at": observed_at,
        "available_at": observed_at,
        "left_source": left["source"],
        "left_record_id": left.get("record_id"),
        "left_source_record_id": left.get("source_record_id"),
        "left_version": left.get("version"),
        "left_raw_payload_hash": left.get("raw_payload_hash"),
        "left_available_at": left.get("available_at"),
        "right_source": right["source"],
        "right_record_id": right.get("record_id"),
        "right_source_record_id": right.get("source_record_id"),
        "right_version": right.get("version"),
        "right_raw_payload_hash": right.get("raw_payload_hash"),
        "right_available_at": right.get("available_at"),
        "source_count": independence["source_count"],
        "independent_source_count":
            independence["independent_source_count"],
        "independence_status": independence["status"],
        "comparability_status": comparability_status,
        "difference_classes": classes, "result_status": result_status,
        "rule_version": RULE_VERSION,
        "tolerance_profile": tolerance_profile,
        "tolerance_detail": TOLERANCE_PROFILES[tolerance_profile],
        "normalized_left": normalized_left,
        "normalized_right": normalized_right,
        "field_differences": field_differences,
        "comparability_detail": comparability_detail,
        "independence_detail": independence["detail"],
        "evidence_refs": evidence_refs,
        "formal_research_eligible": False,
        "selected_candidate_source": None,
        "selected_candidate_record_id": None,
        "selection_basis": None, "selection_scope": None,
        "supersedes_evidence_id": supersedes_evidence_id,
        "evidence_hash": None, "detail": detail}
    problems = _evidence_binding_problems(
        db, candidate, verify_hash=False)
    if problems:
        raise ValueError(
            "bound-record validation failed: " + "; ".join(problems))
    payload = {
        "security_id": security_id, "data_domain": data_domain,
        "logical_key": logical_key, "scope": scope,
        "cutoff": cutoff.isoformat(),
        "observed_at": observed_at.isoformat(),
        "left": left, "right": right,
        "independence": independence["status"],
        "comparability": comparability_status, "classes": classes,
        "result": result_status, "rule_version": RULE_VERSION,
        "tolerance_profile": tolerance_profile,
        "normalized_left": normalized_left,
        "normalized_right": normalized_right,
        "field_differences": field_differences,
        "comparability_detail": comparability_detail,
        "independence_detail": independence["detail"],
        "tolerance_detail": TOLERANCE_PROFILES[tolerance_profile],
        "evidence_refs": evidence_refs,
        "supersedes_evidence_id": supersedes_evidence_id,
        "detail": detail}
    row = Quant2CrossSourceEvidence(
        security_id=security_id, market=market, code=code,
        data_domain=data_domain, logical_key=logical_key,
        comparison_scope=scope, verification_cutoff=cutoff,
        observed_at=observed_at, available_at=observed_at,
        left_source=left["source"], left_record_id=left.get("record_id"),
        left_source_record_id=left.get("source_record_id"),
        left_version=left.get("version"),
        left_raw_payload_hash=left.get("raw_payload_hash"),
        left_available_at=left.get("available_at"),
        right_source=right["source"],
        right_record_id=right.get("record_id"),
        right_source_record_id=right.get("source_record_id"),
        right_version=right.get("version"),
        right_raw_payload_hash=right.get("raw_payload_hash"),
        right_available_at=right.get("available_at"),
        source_count=independence["source_count"],
        independent_source_count=independence["independent_source_count"],
        independence_status=independence["status"],
        comparability_status=comparability_status,
        difference_classes=classes, result_status=result_status,
        rule_version=RULE_VERSION, tolerance_profile=tolerance_profile,
        tolerance_detail=TOLERANCE_PROFILES[tolerance_profile],
        normalized_left=normalized_left,
        normalized_right=normalized_right,
        field_differences=field_differences,
        comparability_detail=comparability_detail,
        independence_detail=independence["detail"],
        evidence_refs=evidence_refs,
        formal_research_eligible=False,
        supersedes_evidence_id=supersedes_evidence_id,
        evidence_hash=_hash(payload), detail=detail)
    db.add(row)
    db.flush()
    problems = _evidence_binding_problems(
        db, _evidence_dict(row), verify_hash=True)
    if problems:
        db.rollback()
        raise ValueError(
            "bound-record validation failed: " + "; ".join(problems))
    db.commit()
    return row


def _result_for(classes, independence_status, scope, *,
                historical_basis_ok=False):
    """Result state from difference classes. VERIFIED_* requires
    evidenced independence; agreement of unknown/same-upstream sources
    stays PENDING_VERIFICATION. Historical PIT additionally requires
    A-level timely availability on both sides."""
    hard = {"NUMERIC_CONFLICT", "VERSION_CONFLICT",
            "EVENT_GRANULARITY_MISMATCH"}
    if hard & set(classes):
        return "CONFLICTED"
    if {"MISSING_DATA", "SOURCE_LAG", "TEMPORAL_MISMATCH",
            "UNIT_MISMATCH", "SEMANTIC_MISMATCH",
            "UNRESOLVED"} & set(classes):
        return "UNRESOLVED"
    if independence_status != "INDEPENDENT_EVIDENCED":
        return "PENDING_VERIFICATION"
    if scope == "HISTORICAL_PIT":
        return ("VERIFIED_HISTORICAL_PIT" if historical_basis_ok
                else "PENDING_VERIFICATION")
    return "VERIFIED_CURRENT"


def _visible_record_detail(rows, cutoff):
    """Latest version per source visible strictly before cutoff.
    Same-instant differing payloads => version conflict, with every
    conflicting version returned for complete evidence binding."""
    vis = [r for r in rows if _pit_visible(
        r.available_at, cutoff, basis_level=r.basis_level,
        quality_status=r.quality_status)]
    if not vis:
        return None, False, []
    top = max(_aware(r.available_at) for r in vis)
    winners = sorted(
        [r for r in vis if _aware(r.available_at) == top],
        key=lambda r: r.id)
    conflict = len({r.raw_payload_hash for r in winners}) > 1
    return winners[0], conflict, winners


def _visible_record(rows, cutoff):
    row, conflict, _winners = _visible_record_detail(rows, cutoff)
    return row, conflict


def _record_ref(source, row):
    if row is None:
        return {"source": source, "record_id": None,
                "source_record_id": None, "version": None,
                "raw_payload_hash": None, "available_at": None}
    return {"source": source, "record_id": row.id,
            "source_record_id": row.source_record_id,
            "version": row.version,
            "raw_payload_hash": row.raw_payload_hash,
            "basis_level": row.basis_level,
            "quality_status": row.quality_status,
            "available_at": _aware(row.available_at)
            if row.available_at else None}


def _record_ref_json(source, row):
    ref = _record_ref(source, row)
    if ref.get("available_at") is not None:
        ref["available_at"] = ref["available_at"].isoformat()
    return ref


# --- 4. stock daily comparison -------------------------------------------------

def compare_stock_daily(db: Session, security_id: str, trade_date: date,
                        left_source: str, right_source: str,
                        cutoff: datetime, *, scope: str = "CURRENT",
                        observed_at: datetime | None = None,
                        persist: bool = True,
                        supersedes_evidence_id: str | None = None) -> dict:
    parse_stock_identity(security_id)
    cutoff, observed = _aware(cutoff), _aware(observed_at) \
        if observed_at else _now()
    if scope not in ("CURRENT", "HISTORICAL_PIT"):
        raise ValueError("scope must be CURRENT or HISTORICAL_PIT")
    indep = independence_assessment(db, left_source, right_source,
                                    "STOCK_DAILY", cutoff)
    sides, classes, comp = {}, [], {"checks": {}}
    bound_records = []
    for label, source in (("left", left_source), ("right", right_source)):
        rows = db.scalars(select(Quant2StockDailyVersion).where(
            Quant2StockDailyVersion.security_id == security_id,
            Quant2StockDailyVersion.trade_date == trade_date,
            Quant2StockDailyVersion.source == source)).all()
        row, vconflict, winners = _visible_record_detail(rows, cutoff)
        sides[label] = row
        bound_records.append(_bound_entry(
            f"{label.upper()}_MAIN", "STOCK_DAILY", source, row))
        if vconflict:
            classes.append("VERSION_CONFLICT")
            for i, conflict_row in enumerate(winners, 1):
                bound_records.append(_bound_entry(
                    f"{label.upper()}_VERSION_CONFLICT_{i}",
                    "STOCK_DAILY", source, conflict_row))
        if row is None:
            classes.append("MISSING_DATA")
            # Lag proof only from records visible by observed_at in
            # CURRENT scope; historical scope never peeks at the
            # future. The proof record is bound with its own timing
            # class: it was NOT knowable at the verification cutoff.
            lag_rows = [r for r in rows
                        if r.available_at is not None
                        and cutoff <= _aware(r.available_at) < observed
                        and r.basis_level in ("A", "B")
                        and r.quality_status in VALID_QUALITY]
            if scope == "CURRENT" and lag_rows:
                classes.append("SOURCE_LAG")
                lag_row = sorted(
                    lag_rows,
                    key=lambda r: (_aware(r.available_at), r.id))[0]
                bound_records.append(_bound_entry(
                    f"{label.upper()}_SOURCE_LAG_PROOF",
                    "STOCK_DAILY", source, lag_row,
                    timing="CURRENT_SOURCE_LAG_PROOF"))
    left, right = sides["left"], sides["right"]
    normalized = {"left": {}, "right": {}}
    for label, row in (("left", left), ("right", right)):
        if row is not None:
            for field in ("open", "high", "low", "close"):
                normalized[label][field] = _canon_dec(
                    _finite(getattr(row, field)))
            normalized[label]["volume"] = _canon_dec(normalize_volume(
                row.volume, row.volume_unit))
            normalized[label]["amount"] = _canon_dec(normalize_amount(
                row.amount, row.amount_unit))
    diffs = {}
    comparability = "UNKNOWN"
    if left is not None and right is not None:
        # Unadjusted comparison only: forward/backward-adjusted bars
        # never enter it, even when both sides share that basis.
        checks = {
            "identity": left.security_id == right.security_id
            == security_id,
            "market": left.market == right.market,
            "trade_date": left.trade_date == right.trade_date
            == trade_date,
            "currency": left.currency == right.currency
            and left.currency not in ("UNKNOWN", "UNK", "")
            and len(left.currency or "") == 3,
            "profile_currency_cny": left.currency == "CNY"
            and right.currency == "CNY",
            "adjustment_basis": left.adjustment == "NONE"
            and right.adjustment == "NONE",
            "shared_cutoff": True}
        comp["checks"] = checks
        comp["adjustment"] = {"left": left.adjustment,
                              "right": right.adjustment}
        comp["currency"] = {"left": left.currency,
                            "right": right.currency}
        # Lineage-declared price unit, when known, must agree with
        # the record currency; an unprovable unit stays UNKNOWN.
        for label, row in (("left", left), ("right", right)):
            lin = indep["detail"].get(f"{label}_lineage")
            if lin:
                lrow, lconflict = _lineage_visible(
                    db, row.source, "STOCK_DAILY", cutoff)
                declared = (lrow.units or {}).get("price") \
                    if lrow and not lconflict else None
                if declared and declared != "UNKNOWN" \
                        and declared != row.currency:
                    checks[f"{label}_lineage_price_unit"] = False
                    classes.append("UNIT_MISMATCH")
        if not checks["adjustment_basis"] or not checks["currency"] \
                or not checks["profile_currency_cny"]:
            classes.append("SEMANTIC_MISMATCH")
        if not all(checks.values()):
            comparability = "NOT_COMPARABLE"
        else:
            comparability = "COMPARABLE"
            profile = TOLERANCE_PROFILES["stock-daily-cny-v2"]
            price_tol = Decimal(profile["price_abs"])
            verdicts = []
            for field in ("open", "high", "low", "close"):
                lv, rv = _finite(getattr(left, field)), \
                    _finite(getattr(right, field))
                normalized["left"][field] = _canon_dec(lv)
                normalized["right"][field] = _canon_dec(rv)
                lev = _precision_evidence(left, field, left.currency,
                                          getattr(left, field))
                rev = _precision_evidence(right, field,
                                          right.currency,
                                          getattr(right, field))
                bound = rounding_bound(
                    lev, rev, left_unit_factor=Decimal(1),
                    right_unit_factor=Decimal(1),
                    max_bound=Decimal(
                        profile["price_max_rounding_bound"]))
                verdict, diff = _field_verdict(
                    lv, rv, tolerance_abs=price_tol, rounding=bound)
                verdicts.append(verdict)
                diffs[field] = {
                    "verdict": verdict, "diff": _s(diff),
                    "rounding_bound": _s(bound),
                    "precision_evidence": {
                        "left": lev, "right": rev}}
                cls = _class_for_verdict(verdict)
                if cls:
                    classes.append(cls)
            unit_factors = {
                "volume": {"SHARES": Decimal(1),
                           "LOTS": Decimal(100),
                           "HANDS": Decimal(100)},
                "amount": {"CNY": Decimal(1),
                           "CNY_THOUSAND": Decimal(1000),
                           "CNY_TEN_THOUSAND": Decimal(10000)}}
            for field, unit_field, normalizer, tol_key, cap_key in (
                    ("volume", "volume_unit", normalize_volume,
                     "volume_abs_shares",
                     "volume_max_rounding_bound_shares"),
                    ("amount", "amount_unit", normalize_amount,
                     "amount_abs_cny",
                     "amount_max_rounding_bound_cny")):
                lunit = getattr(left, unit_field)
                runit = getattr(right, unit_field)
                lv = normalizer(getattr(left, field), lunit)
                rv = normalizer(getattr(right, field), runit)
                normalized["left"][field] = _canon_dec(lv)
                normalized["right"][field] = _canon_dec(rv)
                if getattr(left, field) is None or \
                        getattr(right, field) is None:
                    diffs[field] = {"verdict": "MISSING", "diff": None}
                    verdicts.append("MISSING")
                    classes.append("MISSING_DATA")
                elif lv is None or rv is None:
                    diffs[field] = {"verdict": "UNIT_UNKNOWN",
                                    "diff": None,
                                    "left_unit": lunit,
                                    "right_unit": runit}
                    verdicts.append("UNIT_UNKNOWN")
                    classes.append("UNIT_MISMATCH")
                else:
                    tol = Decimal(profile[tol_key])
                    if field == "amount":
                        # Versioned relative component, applied as
                        # documented in the profile (never ad hoc).
                        tol = max(tol, Decimal(profile["amount_rel"])
                                  * max(abs(lv), abs(rv)))
                    lev = _precision_evidence(
                        left, field, lunit, getattr(left, field))
                    rev = _precision_evidence(
                        right, field, runit, getattr(right, field))
                    bound = rounding_bound(
                        lev, rev,
                        left_unit_factor=unit_factors[field][lunit],
                        right_unit_factor=unit_factors[field][runit],
                        max_bound=Decimal(profile[cap_key]))
                    verdict, diff = _field_verdict(
                        lv, rv, tolerance_abs=tol, rounding=bound)
                    verdicts.append(verdict)
                    diffs[field] = {
                        "verdict": verdict, "diff": _s(diff),
                        "tolerance_abs": _s(tol),
                        "rounding_bound": _s(bound),
                        "precision_evidence": {
                            "left": lev, "right": rev}}
                    cls = _class_for_verdict(verdict)
                    if cls:
                        classes.append(cls)
            # EXACT_MATCH only when every compared field is exactly
            # equal; any non-zero difference keeps its own class.
            if verdicts and all(v == "EXACT" for v in verdicts) \
                    and not classes:
                classes.append("EXACT_MATCH")
    if indep["status"] != "INDEPENDENT_EVIDENCED":
        classes.append("SOURCE_INDEPENDENCE_UNKNOWN")
    hist_ok = bool(left and right and left.basis_level == "A"
                   and right.basis_level == "A")
    result = _result_for(classes, indep["status"], scope,
                         historical_basis_ok=hist_ok)
    if comparability == "NOT_COMPARABLE" and result not in (
            "CONFLICTED",):
        result = "UNRESOLVED"
    out = {"security_id": security_id, "trade_date": str(trade_date),
           "left_source": left_source, "right_source": right_source,
           "independence": indep, "comparability_status": comparability,
           "difference_classes": sorted(set(classes)),
           "result_status": result, "field_differences": diffs,
           "normalized": normalized,
           "formal_research_eligible": False}
    if persist:
        row = _persist_evidence(
            db, security_id=security_id, data_domain="STOCK_DAILY",
            logical_key=encode_source_record_id(
                ["stock_daily", security_id, trade_date.isoformat()]),
            scope=scope, cutoff=cutoff, observed_at=observed,
            left=_record_ref(left_source, left),
            right=_record_ref(right_source, right),
            independence=indep, comparability_status=comparability,
            classes=classes, result_status=result,
            tolerance_profile="stock-daily-cny-v2",
            normalized_left=normalized["left"],
            normalized_right=normalized["right"],
            field_differences=diffs, comparability_detail=comp,
            bound_records=bound_records,
            supersedes_evidence_id=supersedes_evidence_id)
        out["evidence_id"] = row.id
        out["evidence_hash"] = row.evidence_hash
    return out


# --- 5. corporate-action comparison ---------------------------------------------

def _corp_explicit_id(row):
    """Trusted explicit logical event identity, or (None, invalid).

    Only a non-empty string detail.logical_event_id counts. A
    present-but-invalid value (empty / non-string) is not silently
    ignored: it marks the identity uncertain."""
    detail = row.detail if isinstance(row.detail, dict) else {}
    if "logical_event_id" not in detail:
        return None, False
    logical = detail.get("logical_event_id")
    if isinstance(logical, str) and logical.strip():
        return logical, False
    return None, True


def _corp_identity_keys(row):
    """STRONG identity keys linking versions of one logical
    corporate action (R3). Exactly one tier applies per row:
    - explicit detail.logical_event_id: trusted supplier identity,
      takes precedence over every derived key; two rows with
      different explicit ids are different events and must never
      merge, whatever else they share;
    - otherwise source_record_id (B04 logical identity:
      security + anchor date + subtype).
    announcement_date + event_subtype is a WEAK key: same
    announcement date, event type and subtype never prove a
    revision relation, so it is never a merging key (the R2
    union-find over it silently merged distinct explicit events
    and distorted aggregation). Weak keys are used only to detect
    identity ambiguity (see _events_visible)."""
    logical, _invalid = _corp_explicit_id(row)
    if logical:
        return [("logical_event", logical)]
    return [("source_record", row.source_record_id)]


def _corp_weak_key(row):
    """Weak similarity key, for ambiguity detection ONLY. Sharing
    it proves nothing about identity or revision relations."""
    if row.announcement_date is not None and row.event_subtype:
        return (row.announcement_date.isoformat(),
                row.event_subtype)
    return None


def _events_visible(db, security_id, source, ex_date, cutoff):
    """Corporate-action versions knowable at one shared PIT cutoff.

    Selection order is the R2 fix: FIRST group every visible version
    by logical event identity and select the latest version per
    event, THEN filter by ex_date. Filtering ex_date first (the old
    order) let a superseded old-date version keep participating
    after a date revision A->B became effective. Historical
    versions are retained in the database and reported as revision
    proof; they never overwrite or silently disappear.

    Identity grouping is the R3 fix. Explicit logical_event_id
    groups first and never merges across different explicit ids.
    Rows without an explicit id group by source_record_id; such a
    group joins an explicit group only when exactly one explicit
    identity carries that source_record_id (an earlier version
    collected before the id was known). When two or more explicit
    identities share the source_record_id, the unidentified rows
    stay a separate group: they must not bridge distinct explicit
    events, and no latest-version choice is made for them.
    announcement_date + subtype never merges anything; distinct
    groups sharing that weak key, where at least one group lacks
    an explicit identity, are identity-uncertain (the unidentified
    group might be a revision of the other, or a distinct event;
    neither is provable), which blocks VERIFIED for any ex_date
    the ambiguity touches.

    Returns a dict: events (latest versions at ex_date, same-instant
    conflicts excluded), latest_ex (max ex_date among latest
    non-cancelled versions), conflict_records, revision_states
    (DATE_CHANGED / CANCELLED with prior+current proof records),
    lag_proof / absence_proof records explaining a missing side,
    identity_uncertain / identity_uncertain_records /
    identity_uncertainty detail for ambiguity touching ex_date."""
    rows = db.scalars(select(Quant2CorporateActionVersion).where(
        Quant2CorporateActionVersion.security_id == security_id,
        Quant2CorporateActionVersion.source == source)).all()
    vis = [r for r in rows if _pit_visible(
        r.available_at, cutoff, basis_level=r.basis_level,
        quality_status=r.quality_status)]
    explicit_groups, plain_groups = {}, {}
    srid_explicit_ids = {}
    invalid_ids = set()
    for r in vis:
        logical, invalid = _corp_explicit_id(r)
        if invalid:
            invalid_ids.add(r.id)
        if logical:
            explicit_groups.setdefault(logical, []).append(r)
            srid_explicit_ids.setdefault(
                r.source_record_id, set()).add(logical)
        else:
            plain_groups.setdefault(r.source_record_id,
                                    []).append(r)
    # Each group: rows, explicit_id (or None), uncertainty reasons.
    groups = [{"rows": rs, "explicit_id": logical,
               "reasons": set()}
              for logical, rs in explicit_groups.items()]
    by_explicit = {g["explicit_id"]: g for g in groups}
    for srid, rs in plain_groups.items():
        ids = srid_explicit_ids.get(srid, set())
        if len(ids) == 1:
            by_explicit[next(iter(ids))]["rows"].extend(rs)
            continue
        reasons = set()
        if len(ids) > 1:
            reasons.add("UNIDENTIFIED_BRIDGE_BETWEEN_EXPLICIT_IDS")
        if any(r.id in invalid_ids for r in rs):
            reasons.add("INVALID_LOGICAL_EVENT_ID")
        groups.append({"rows": rs, "explicit_id": None,
                       "reasons": reasons})
    # Weak-key ambiguity: distinct groups sharing announcement
    # date + subtype, not all explicitly identified. All-explicit
    # groups are proven distinct and stay certain.
    weak_to_groups = {}
    for idx, g in enumerate(groups):
        for r in g["rows"]:
            weak = _corp_weak_key(r)
            if weak:
                weak_to_groups.setdefault(weak, set()).add(idx)
    for idxs in weak_to_groups.values():
        if len(idxs) > 1 and not all(
                groups[i]["explicit_id"] for i in idxs):
            for i in idxs:
                groups[i]["reasons"].add(
                    "WEAK_IDENTITY_AMBIGUITY")

    events, conflict_records, revision_states = [], [], []
    selected_latest = []
    for g in groups:
        group = g["rows"]
        group = sorted(group,
                       key=lambda r: (_aware(r.available_at), r.id))
        top_avail = _aware(group[-1].available_at)
        winners = [r for r in group
                   if _aware(r.available_at) == top_avail]
        g["proof_records"] = winners
        if len({r.raw_payload_hash for r in winners}) > 1:
            # Same-instant differing versions: conflict, excluded
            # from aggregation, every version bound as proof.
            conflict_records.extend(winners)
            if any(r.ex_date == ex_date for r in group):
                revision_states.append({
                    "state": "VERSION_CONFLICT",
                    "prior": None, "current": None,
                    "conflict_records": winners})
            continue
        latest = winners[0]
        g["proof_records"] = [latest]
        selected_latest.append(latest)
        prior_at = [r for r in group[:-1] if r.ex_date == ex_date]
        prior = prior_at[-1] if prior_at else None
        if latest.ex_date == ex_date:
            events.append(latest)
            if latest.event_status == "CANCELLED":
                revision_states.append({
                    "state": "CANCELLED", "prior": prior,
                    "current": latest, "conflict_records": []})
        elif prior is not None:
            # The event used to sit on the requested ex_date and the
            # latest visible version moved or cancelled it: the old
            # date must not keep participating.
            revision_states.append({
                "state": "CANCELLED"
                if latest.event_status == "CANCELLED"
                else "DATE_CHANGED",
                "prior": prior, "current": latest,
                "conflict_records": []})
    events.sort(key=lambda r: (r.source_record_id, r.id))
    live_latest = [r for r in selected_latest
                   if r.event_status != "CANCELLED" and r.ex_date]
    latest_ex = max((r.ex_date for r in live_latest), default=None)
    lag_proof, absence_proof = [], []
    if not events and not revision_states:
        if latest_ex is not None and latest_ex < ex_date:
            lag_proof = [r for r in live_latest
                         if r.ex_date == latest_ex]
        elif live_latest:
            nearest = min(
                (r.ex_date for r in live_latest if r.ex_date > ex_date),
                default=None)
            if nearest is not None:
                absence_proof = [r for r in live_latest
                                 if r.ex_date == nearest]
    # Identity uncertainty matters only where it touches the
    # queried ex_date: an uncertain group with a version on that
    # date, plus every uncertain counterpart sharing its weak key
    # (the possible revision / distinct-event alternative).
    relevant = {i for i, g in enumerate(groups) if g["reasons"]
                and any(r.ex_date == ex_date for r in g["rows"])}
    involved = set(relevant)
    for idxs in weak_to_groups.values():
        if idxs & relevant:
            involved |= {i for i in idxs if groups[i]["reasons"]}
    uncertain_records, uncertainty_detail = [], []
    seen_records = set()
    for i in sorted(involved):
        g = groups[i]
        uncertainty_detail.append({
            "reasons": sorted(g["reasons"]),
            "explicit_logical_event_id": g["explicit_id"],
            "source_record_ids": sorted(
                {r.source_record_id for r in g["rows"]}),
            "record_ids": sorted(r.id for r in g["rows"])})
        for r in g.get("proof_records", []):
            if r.id not in seen_records:
                seen_records.add(r.id)
                uncertain_records.append(r)
    uncertain_records.sort(key=lambda r: (r.source_record_id, r.id))
    return {"events": events, "latest_ex": latest_ex, "rows": rows,
            "conflict": bool(conflict_records),
            "conflict_records": conflict_records,
            "revision_states": revision_states,
            "selected_latest": selected_latest,
            "lag_proof": lag_proof, "absence_proof": absence_proof,
            "identity_uncertain": bool(relevant),
            "identity_uncertain_records": uncertain_records,
            "identity_uncertainty": uncertainty_detail}


def _per_share_factor(unit):
    return {"CNY_PER_10_SHARES": Decimal(1) / Decimal(10),
            "PER_10_SHARES": Decimal(1) / Decimal(10),
            "CNY_PER_SHARE": Decimal(1),
            "PER_SHARE": Decimal(1)}.get(unit)


def compare_corporate_actions(db: Session, security_id: str,
                              ex_date: date, left_source: str,
                              right_source: str, cutoff: datetime, *,
                              scope: str = "CURRENT",
                              observed_at: datetime | None = None,
                              persist: bool = True,
                              supersedes_evidence_id: str | None = None
                              ) -> dict:
    """Aggregate same-ex-date events per source (verified aggregation:
    B04 _aggregate_events, unknown components poison, never zero-fill)
    and compare cash/share/rights components. Currency, units, event
    status, component composition and event granularity are checked
    before any numeric verdict; unprovable caliber stays UNRESOLVED,
    never VERIFIED. Rounding requires reported-precision evidence."""
    parse_stock_identity(security_id)
    cutoff, observed = _aware(cutoff), _aware(observed_at) \
        if observed_at else _now()
    if scope not in ("CURRENT", "HISTORICAL_PIT"):
        raise ValueError("scope must be CURRENT or HISTORICAL_PIT")
    indep = independence_assessment(db, left_source, right_source,
                                    "CORPORATE_ACTION", cutoff)
    sides, classes, comp = {}, [], {"checks": {}}
    bound_records = []
    revision_detail = {}
    identity_detail = {}
    for label, source in (("left", left_source), ("right", right_source)):
        view = _events_visible(db, security_id, source, ex_date, cutoff)
        events, latest_ex = view["events"], view["latest_ex"]
        sides[label] = (events, latest_ex)
        side = label.upper()
        if events:
            for i, event in enumerate(events, 1):
                bound_records.append(_bound_entry(
                    f"{side}_EVENT_{i}", "CORPORATE_ACTION",
                    source, event))
        else:
            bound_records.append(_bound_entry(
                f"{side}_ABSENT", "CORPORATE_ACTION", source,
                absent_reason="NO_EVENT_AT_EX_DATE_AT_CUTOFF"))
        for i, conflict_row in enumerate(view["conflict_records"], 1):
            bound_records.append(_bound_entry(
                f"{side}_VERSION_CONFLICT_{i}", "CORPORATE_ACTION",
                source, conflict_row))
        states = []
        for i, state in enumerate(view["revision_states"], 1):
            states.append({
                "state": state["state"],
                "prior_record_id": state["prior"].id
                if state["prior"] else None,
                "prior_ex_date": _s(state["prior"].ex_date)
                if state["prior"] else None,
                "current_record_id": state["current"].id
                if state["current"] else None,
                "current_ex_date": _s(state["current"].ex_date)
                if state["current"] else None,
                "current_status": state["current"].event_status
                if state["current"] else None})
            if state["prior"] is not None:
                bound_records.append(_bound_entry(
                    f"{side}_REVISION_PRIOR_{i}",
                    "CORPORATE_ACTION", source, state["prior"]))
            if state["current"] is not None and \
                    state["current"] not in events:
                bound_records.append(_bound_entry(
                    f"{side}_REVISION_CURRENT_{i}",
                    "CORPORATE_ACTION", source, state["current"]))
        revision_detail[label] = states
        for i, proof in enumerate(view["lag_proof"], 1):
            bound_records.append(_bound_entry(
                f"{side}_LAG_PROOF_{i}", "CORPORATE_ACTION",
                source, proof))
        for i, proof in enumerate(view["absence_proof"], 1):
            bound_records.append(_bound_entry(
                f"{side}_ABSENCE_PROOF_{i}", "CORPORATE_ACTION",
                source, proof))
        if view["identity_uncertain"]:
            # Unprovable identity / revision relation touching
            # this ex_date: fail closed, never VERIFIED, and bind
            # every ambiguous counterpart as proof.
            classes.append("UNRESOLVED")
            bound_ids = {e.get("record_id")
                         for e in bound_records}
            n = 0
            for proof in view["identity_uncertain_records"]:
                if proof.id in bound_ids:
                    continue
                n += 1
                bound_records.append(_bound_entry(
                    f"{side}_IDENTITY_UNCERTAIN_{n}",
                    "CORPORATE_ACTION", source, proof))
            identity_detail[label] = \
                view["identity_uncertainty"]
        if view["conflict"]:
            classes.append("VERSION_CONFLICT")
        if not events:
            classes.append("MISSING_DATA")
            if any(s["state"] == "DATE_CHANGED" for s in states):
                classes.append("TEMPORAL_MISMATCH")
            if any(s["state"] == "CANCELLED" for s in states):
                classes.append("SEMANTIC_MISMATCH")
            if view["lag_proof"]:
                classes.append("SOURCE_LAG")
        elif any(s["state"] == "CANCELLED" for s in states):
            classes.append("SEMANTIC_MISMATCH")
    comp["revision_states"] = revision_detail
    comp["identity_uncertainty"] = identity_detail
    (lev, lex), (rev, rex) = sides["left"], sides["right"]
    normalized = {"left": {}, "right": {}}
    diffs, comparability = {}, "UNKNOWN"
    if lev and rev:
        currencies = {e.cash_currency for e in lev + rev}
        cash_units = {e.cash_unit for e in lev + rev}
        ratio_units = {e.ratio_unit for e in lev + rev}
        statuses = {e.event_status for e in lev + rev}
        def _ann_semantics(event):
            detail = event.detail if isinstance(event.detail, dict) \
                else {}
            if detail.get("announcement_semantics"):
                return detail["announcement_semantics"]
            meta = SOURCE_INTERFACES.get(event.source) or {}
            return meta.get("announcement_semantics", "UNKNOWN")

        left_subtypes = [e.event_subtype for e in lev]
        right_subtypes = [e.event_subtype for e in rev]
        subtype_known = all(left_subtypes) and all(right_subtypes)
        # Known subtype composition must match when granularity is
        # the same; an unknown subtype on one side (e.g. sina) is
        # recorded, not treated as a different event. Different
        # counts are granularity, handled separately below.
        subtype_match = (sorted(left_subtypes)
                         == sorted(right_subtypes)) \
            if subtype_known and len(lev) == len(rev) else None
        left_types = sorted(e.event_type for e in lev)
        right_types = sorted(e.event_type for e in rev)
        type_known = "UNKNOWN" not in left_types + right_types
        type_match = (left_types == right_types) \
            if type_known and len(lev) == len(rev) else None
        left_sem = sorted({_ann_semantics(e) for e in lev})
        right_sem = sorted({_ann_semantics(e) for e in rev})
        # Announcement dates are only comparable under the same
        # known announcement semantics; differing semantics (cninfo
        # implementation announcement vs sina unspecified stage)
        # never block the ex-date cash comparison itself.
        ann_comparable = left_sem == right_sem and \
            left_sem != ["UNKNOWN"]
        checks = {
            "identity": all(e.security_id == security_id
                            for e in lev + rev),
            "ex_date": all(e.ex_date == ex_date for e in lev + rev),
            "cash_currency": len(currencies) == 1
            and currencies != {"UNKNOWN"},
            "profile_currency_cny": currencies == {"CNY"},
            "cash_unit_known": all(_per_share_factor(u) is not None
                                   for u in cash_units),
            "ratio_unit_known": all(_per_share_factor(u) is not None
                                    for u in ratio_units),
            "event_status_implemented": statuses == {"IMPLEMENTED"},
            "event_type_known": type_known,
            "event_type_match": type_match,
            "subtype_known": subtype_known,
            "subtype_match": subtype_match,
            "announcement_date_comparable": ann_comparable,
            "event_count": {"left": len(lev), "right": len(rev)},
            "subtypes": {"left": left_subtypes,
                         "right": right_subtypes},
            "event_types": {"left": left_types,
                            "right": right_types},
            "announcement_semantics": {"left": left_sem,
                                       "right": right_sem}}
        comp["checks"] = checks
        comp["cash_currency"] = sorted(currencies)
        comp["event_status"] = sorted(statuses)
        if len(lev) != len(rev):
            classes.append("EVENT_GRANULARITY_MISMATCH")
        if ann_comparable and \
                {e.announcement_date for e in lev} != \
                {e.announcement_date for e in rev}:
            classes.append("TEMPORAL_MISMATCH")
            comp["checks"]["announcement_date"] = {
                "left": [_s(e.announcement_date) for e in lev],
                "right": [_s(e.announcement_date) for e in rev]}
        for field in ("record_date", "implementation_date",
                      "payment_date"):
            if {getattr(e, field) for e in lev} != \
                    {getattr(e, field) for e in rev}:
                classes.append("TEMPORAL_MISMATCH")
                comp["checks"][field] = {
                    "left": [_s(getattr(e, field)) for e in lev],
                    "right": [_s(getattr(e, field)) for e in rev]}
        # Event type is derived from components (rights present =>
        # COMBINED vs CASH_DIVIDEND): a type difference is judged
        # by the component verdicts below, never pre-blocked, or a
        # rights difference could not surface as numeric conflict.
        hard_checks = ("identity", "ex_date", "cash_currency",
                       "profile_currency_cny", "cash_unit_known",
                       "ratio_unit_known",
                       "event_status_implemented")
        if not checks["cash_unit_known"] or \
                not checks["ratio_unit_known"]:
            classes.append("UNIT_MISMATCH")
        if not checks["cash_currency"] or \
                not checks["profile_currency_cny"] or \
                not checks["event_status_implemented"] or \
                checks["subtype_match"] is False:
            classes.append("SEMANTIC_MISMATCH")
        la, ra = _aggregate_events(lev), _aggregate_events(rev)
        for label, agg in (("left", la), ("right", ra)):
            normalized[label] = {
                "cash_per_share": _canon_dec(agg["cash_per_share"]),
                "share_ratio": _canon_dec(agg["share_ratio"]),
                "rights_ratio": _canon_dec(agg["rights_ratio"]),
                "rights_price": _canon_dec(agg["rights_price"]),
                "unknown": agg["unknown"]}
        if not all(checks[k] for k in hard_checks) or \
                checks["subtype_match"] is False:
            comparability = "NOT_COMPARABLE"
        else:
            comparability = "COMPARABLE"
            profile = TOLERANCE_PROFILES["dividend-cash-per-share-v2"]
            verdicts = []
            # Cash rounding bound: every cash-bearing event on both
            # sides must carry precision evidence in its original
            # unit; bound is the sum of converted half-units, capped.
            evidences, bound = [], Decimal(0)
            for e in lev + rev:
                if e.cash_amount is None:
                    continue
                ev = _precision_evidence(e, "cash_amount",
                                         e.cash_unit, e.cash_amount)
                evidences.append(ev)
                if ev is not None:
                    bound += (Decimal(1).scaleb(
                        -ev["decimal_places"]) / Decimal(2)
                        * _per_share_factor(e.cash_unit))
            if not evidences or any(ev is None for ev in evidences) \
                    or bound > Decimal(
                        profile["cash_max_rounding_bound_per_share"]):
                bound = None
            verdict, diff = _field_verdict(
                la["cash_per_share"], ra["cash_per_share"],
                tolerance_abs=Decimal(profile["cash_abs_per_share"]),
                rounding=bound)
            verdicts.append(verdict)
            diffs["cash_per_share"] = {
                "verdict": verdict, "diff": _s(diff),
                "rounding_bound": _s(bound),
                "precision_evidence": evidences}
            cls = _class_for_verdict(verdict)
            if cls:
                classes.append(cls)
            # Component composition: bonus / capitalization / split
            # must agree separately, not only in total.
            for comp_field in ("bonus_ratio", "capitalization_ratio",
                               "split_ratio"):
                sums = []
                for events in (lev, rev):
                    total = Decimal(0)
                    for e in events:
                        v = _finite(getattr(e, comp_field))
                        if v is None:
                            total = None
                            break
                        total += v * _per_share_factor(e.ratio_unit)
                    sums.append(total)
                verdict, diff = _field_verdict(
                    sums[0], sums[1],
                    tolerance_abs=Decimal(profile["share_ratio_abs"]))
                verdicts.append(verdict)
                diffs[comp_field] = {"verdict": verdict,
                                     "diff": _s(diff)}
                if verdict == "CONFLICT":
                    classes.append("SEMANTIC_MISMATCH")
                elif verdict == "MISSING":
                    classes.append("MISSING_DATA")
                elif verdict == "WITHIN_TOLERANCE":
                    classes.append("WITHIN_TOLERANCE_DIFFERENCE")
            verdict, diff = _field_verdict(
                la["share_ratio"], ra["share_ratio"],
                tolerance_abs=Decimal(profile["share_ratio_abs"]))
            verdicts.append(verdict)
            diffs["share_ratio"] = {"verdict": verdict,
                                    "diff": _s(diff)}
            cls = _class_for_verdict(verdict)
            if cls:
                classes.append(cls)
            # Rights components are part of the event; differing
            # rights can never hide behind matching cash.
            for field, tol in (("rights_ratio",
                                Decimal(profile["share_ratio_abs"])),
                               ("rights_price", Decimal("0.01"))):
                verdict, diff = _field_verdict(
                    la[field], ra[field], tolerance_abs=tol)
                # Both-absent rights aggregate to 0/None in B04:
                # ratio 0==0 is exact; price None==None is absence,
                # not missing data, when neither side has rights.
                if la["rights_ratio"] == 0 and ra["rights_ratio"] == 0:
                    verdict, diff = "EXACT", Decimal(0)
                verdicts.append(verdict)
                diffs[field] = {"verdict": verdict, "diff": _s(diff)}
                cls = _class_for_verdict(verdict)
                if cls:
                    classes.append(cls)
            if verdicts and all(v == "EXACT" for v in verdicts) \
                    and not classes:
                classes.append("EXACT_MATCH")
    if indep["status"] != "INDEPENDENT_EVIDENCED":
        classes.append("SOURCE_INDEPENDENCE_UNKNOWN")
    hist_ok = bool(lev and rev
                   and all(e.basis_level == "A" for e in lev + rev))
    result = _result_for(classes, indep["status"], scope,
                         historical_basis_ok=hist_ok)
    if comparability == "NOT_COMPARABLE" and result != "CONFLICTED":
        result = "UNRESOLVED"
    out = {"security_id": security_id, "ex_date": str(ex_date),
           "left_source": left_source, "right_source": right_source,
           "independence": indep, "comparability_status": comparability,
           "difference_classes": sorted(set(classes)),
           "result_status": result, "field_differences": diffs,
           "normalized": normalized,
           "revision_states": revision_detail,
           "identity_uncertainty": identity_detail,
           "formal_research_eligible": False}
    if persist:
        lref = _record_ref(left_source, lev[0] if lev else None)
        rref = _record_ref(right_source, rev[0] if rev else None)
        row = _persist_evidence(
            db, security_id=security_id, data_domain="CORPORATE_ACTION",
            logical_key=encode_source_record_id(
                ["corporate_action", security_id, ex_date.isoformat()]),
            scope=scope, cutoff=cutoff, observed_at=observed,
            left=lref, right=rref, independence=indep,
            comparability_status=comparability, classes=classes,
            result_status=result,
            tolerance_profile="dividend-cash-per-share-v2",
            normalized_left=normalized["left"],
            normalized_right=normalized["right"],
            field_differences=diffs, comparability_detail=comp,
            bound_records=bound_records,
            supersedes_evidence_id=supersedes_evidence_id,
            detail={"left_event_ids": [e.id for e in lev],
                    "right_event_ids": [e.id for e in rev],
                    "left_records": [_record_ref_json(left_source, e)
                                     for e in lev],
                    "right_records": [_record_ref_json(right_source, e)
                                      for e in rev],
                    "revision_states": revision_detail,
                    "identity_uncertainty": identity_detail,
                    "left_latest_ex_date": _s(lex),
                    "right_latest_ex_date": _s(rex)})
        out["evidence_id"] = row.id
        out["evidence_hash"] = row.evidence_hash
    return out


# --- 6. adjustment-factor comparison ---------------------------------------------

def compare_adjust_factors(db: Session, security_id: str,
                           effective_date: date, left_source: str,
                           right_source: str, cutoff: datetime, *,
                           prev_effective_date: date | None = None,
                           scope: str = "CURRENT",
                           observed_at: datetime | None = None,
                           persist: bool = True,
                           supersedes_evidence_id: str | None = None
                           ) -> dict:
    """Factor comparison. Absolute cumulative values compare only
    under identical convention AND identical known base; different
    bases compare the step ratio (prev -> effective) only when all
    four participating records pass identity/time/version/caliber/
    availability checks and are fully bound into the evidence.
    Historical PIT requires A-level evidence on every participating
    record. A visible B04 seven-dimension FAIL blocks any VERIFIED
    result here: cross-source agreement never bypasses B04."""
    parse_stock_identity(security_id)
    cutoff, observed = _aware(cutoff), _aware(observed_at) \
        if observed_at else _now()
    if scope not in ("CURRENT", "HISTORICAL_PIT"):
        raise ValueError("scope must be CURRENT or HISTORICAL_PIT")
    if prev_effective_date is not None and \
            not prev_effective_date < effective_date:
        raise ValueError(
            "prev_effective_date must be strictly before "
            "effective_date")
    indep = independence_assessment(db, left_source, right_source,
                                    "ADJUST_FACTOR", cutoff)
    sides, classes, bound_records = {}, [], []
    for label, source in (("left", left_source), ("right", right_source)):
        def _at(eff, source=source):
            rows = db.scalars(select(Quant2StockAdjustFactor).where(
                Quant2StockAdjustFactor.security_id == security_id,
                Quant2StockAdjustFactor.effective_date == eff,
                Quant2StockAdjustFactor.source == source)).all()
            return _visible_record_detail(rows, cutoff)
        cur, cur_conflict, cur_winners = _at(effective_date)
        if prev_effective_date:
            prev, prev_conflict, prev_winners = _at(
                prev_effective_date)
        else:
            prev, prev_conflict, prev_winners = None, False, []
        sides[label] = (cur, prev)
        side = label.upper()
        bound_records.append(_bound_entry(
            f"{side}_CURRENT", "ADJUST_FACTOR", source, cur,
            absent_reason=None if cur else
            "NO_RECORD_VISIBLE_AT_CUTOFF"))
        if prev_effective_date is None:
            bound_records.append(_bound_entry(
                f"{side}_PREV", "ADJUST_FACTOR", source,
                absent_reason="PREV_NOT_REQUESTED"))
        else:
            bound_records.append(_bound_entry(
                f"{side}_PREV", "ADJUST_FACTOR", source, prev,
                absent_reason=None if prev else
                "NO_RECORD_VISIBLE_AT_CUTOFF"))
        for role, conflict, winners in (
                ("CURRENT", cur_conflict, cur_winners),
                ("PREV", prev_conflict, prev_winners)):
            if conflict:
                for i, conflict_row in enumerate(winners, 1):
                    bound_records.append(_bound_entry(
                        f"{side}_{role}_VERSION_CONFLICT_{i}",
                        "ADJUST_FACTOR", source, conflict_row))
        if cur_conflict or prev_conflict:
            classes.append("VERSION_CONFLICT")
        if cur is None:
            classes.append("MISSING_DATA")
        if prev_effective_date and prev is None:
            classes.append("MISSING_DATA")
    (lc, lp), (rc, rp) = sides["left"], sides["right"]
    normalized = {"left": {}, "right": {}}
    diffs, comp, comparability = {}, {"checks": {}}, "UNKNOWN"
    participating = [r for r in (lc, lp, rc, rp) if r is not None]
    if lc is not None and rc is not None:
        comp["checks"] = {
            "identity": all(r.security_id == security_id
                            for r in participating),
            "effective_date": lc.effective_date
            == rc.effective_date == effective_date,
            "prev_effective_date": str(prev_effective_date)
            if prev_effective_date else None,
            "convention": {"left": lc.factor_convention,
                           "right": rc.factor_convention},
            "base_date": {"left": _s(lc.base_date),
                          "right": _s(rc.base_date)}}
        normalized["left"]["factor"] = _canon_dec(lc.factor)
        normalized["right"]["factor"] = _canon_dec(rc.factor)
        same_basis = lc.factor_convention == rc.factor_convention \
            == "CUMULATIVE" and lc.base_date is not None \
            and lc.base_date == rc.base_date
        rel_tol = Decimal(TOLERANCE_PROFILES["factor-ratio-v2"]
                          ["ratio_rel"])

        def _rel_verdict(lv, rv):
            if lv is None or rv is None or lv <= 0 or rv <= 0:
                return "MISSING", None
            rel = abs(lv - rv) / rv
            if rel == 0:
                return "EXACT", rel
            return ("WITHIN_TOLERANCE" if rel <= rel_tol
                    else "CONFLICT"), rel

        if lc.factor_convention != "CUMULATIVE" or \
                rc.factor_convention != "CUMULATIVE":
            classes.append("SEMANTIC_MISMATCH")
            comparability = "NOT_COMPARABLE"
        elif same_basis:
            comparability = "COMPARABLE"
            verdict, rel = _rel_verdict(_finite(lc.factor),
                                        _finite(rc.factor))
            diffs["factor"] = {"verdict": verdict,
                               "rel_diff": _s(rel)}
            cls = _class_for_verdict(verdict)
            if cls:
                classes.append(cls)
            if verdict == "EXACT" and not classes:
                classes.append("EXACT_MATCH")
        else:
            # Different bases: step ratio only, with every one of
            # the four records checked for comparable caliber.
            comp["checks"]["absolute_comparison"] = \
                "REFUSED_DIFFERENT_OR_UNKNOWN_BASE"
            step_problems = []
            for label, cur, prev, source in (
                    ("left", lc, lp, left_source),
                    ("right", rc, rp, right_source)):
                if prev is None:
                    step_problems.append(f"{label}: prev record missing")
                    continue
                if prev.effective_date != prev_effective_date or \
                        not prev.effective_date < cur.effective_date:
                    step_problems.append(
                        f"{label}: prev date not strictly before")
                if prev.factor_convention != "CUMULATIVE" or \
                        cur.factor_convention != "CUMULATIVE":
                    step_problems.append(
                        f"{label}: convention not CUMULATIVE on both")
                if prev.base_date is None or cur.base_date is None \
                        or prev.base_date != cur.base_date:
                    step_problems.append(
                        f"{label}: prev/current base not proven equal")
                if _finite(prev.factor) is None or \
                        _finite(cur.factor) is None or \
                        _finite(prev.factor) <= 0 or \
                        _finite(cur.factor) <= 0:
                    step_problems.append(
                        f"{label}: factor missing/non-positive")
                # No intermediate step may hide inside the ratio.
                between = [r for r in db.scalars(
                    select(Quant2StockAdjustFactor).where(
                        Quant2StockAdjustFactor.security_id
                        == security_id,
                        Quant2StockAdjustFactor.source == source)).all()
                    if prev_effective_date < r.effective_date
                    < effective_date
                    and _pit_visible(
                        r.available_at, cutoff,
                        basis_level=r.basis_level,
                        quality_status=r.quality_status)]
                if between:
                    step_problems.append(
                        f"{label}: intermediate factor step visible "
                        "between prev and effective date")
                    for i, mid in enumerate(sorted(
                            between,
                            key=lambda r: (r.effective_date, r.id)),
                            1):
                        bound_records.append(_bound_entry(
                            f"{label.upper()}_INTERMEDIATE_{i}",
                            "ADJUST_FACTOR", source, mid))
            comp["checks"]["step_problems"] = step_problems
            if step_problems:
                comparability = "NOT_COMPARABLE"
                classes.append("SEMANTIC_MISMATCH")
                diffs["step_ratio"] = {"verdict": "MISSING",
                                       "diff": None}
            else:
                comparability = "COMPARABLE"
                ratios = {
                    "left": _finite(lc.factor) / _finite(lp.factor),
                    "right": _finite(rc.factor) / _finite(rp.factor)}
                normalized["left"]["step_ratio"] = _canon_dec(
                    ratios["left"])
                normalized["right"]["step_ratio"] = _canon_dec(
                    ratios["right"])
                verdict, rel = _rel_verdict(ratios["left"],
                                            ratios["right"])
                diffs["step_ratio"] = {"verdict": verdict,
                                       "rel_diff": _s(rel)}
                cls = _class_for_verdict(verdict)
                if cls:
                    classes.append(cls)
                if verdict == "EXACT" and not classes:
                    classes.append("EXACT_MATCH")
    if indep["status"] != "INDEPENDENT_EVIDENCED":
        classes.append("SOURCE_INDEPENDENCE_UNKNOWN")
    # Historical PIT: EVERY participating record needs A-level
    # evidence (current and prev, both sources).
    hist_ok = bool(lc and rc and lc.basis_level == "A"
                   and rc.basis_level == "A"
                   and (prev_effective_date is None or bool(
                       lp and rp and lp.basis_level == "A"
                       and rp.basis_level == "A")))
    result = _result_for(classes, indep["status"], scope,
                         historical_basis_ok=hist_ok)
    if comparability == "NOT_COMPARABLE" and result != "CONFLICTED":
        result = "UNRESOLVED"
    # B04 historical verification vs current safety gate (R2):
    # the historical conclusion may only use B04 evidence visible
    # at the SAME verification_cutoff as the factor records. The
    # latest B04 state at observed_at is a separate current safety
    # gate: it blocks VERIFIED_CURRENT in CURRENT scope and is
    # reported alongside historical evidence, but it is never
    # written into historical evidence and never rewrites the
    # historical conclusion. A FAIL in either view is never
    # bypassed (300750 numeric FAIL retained, tolerance unchanged).
    historical_b04 = {**factor_b04_status(
        db, security_id, effective_date, cutoff),
        "query_verification_cutoff": cutoff.isoformat()}
    current_b04 = factor_b04_status(
        db, security_id, effective_date, observed)
    current_safety_gate = _current_safety_gate(current_b04, observed)

    def _b04_blocks(view):
        return view.get("status") in (
            "B04_EVIDENCE_CONFLICT", "B04_EVIDENCE_INVALID") or (
            view.get("status") == "B04_EVIDENCE" and any(
                v == "FAIL"
                for v in view.get("dimensions", {}).values()))

    if _b04_blocks(historical_b04) and result in (
            "VERIFIED_CURRENT", "VERIFIED_HISTORICAL_PIT"):
        result = "PENDING_VERIFICATION"
        if "UNRESOLVED" not in classes:
            classes.append("UNRESOLVED")
    if scope == "CURRENT" and \
            current_safety_gate["status"] == "BLOCKED" and \
            result == "VERIFIED_CURRENT":
        result = "PENDING_VERIFICATION"
        if "UNRESOLVED" not in classes:
            classes.append("UNRESOLVED")
    out = {"security_id": security_id,
           "effective_date": str(effective_date),
           "left_source": left_source, "right_source": right_source,
           "independence": indep, "comparability_status": comparability,
           "difference_classes": sorted(set(classes)),
           "result_status": result, "field_differences": diffs,
           "normalized": normalized,
           "formal_research_eligible": False,
           "b04_status": historical_b04.get("status"),
           "historical_b04": historical_b04,
           "current_safety_gate": current_safety_gate,
           "b04_gate": "cross-source match never substitutes B04 "
                       "seven-dimension factor verification"}
    if persist:
        bound_json = {
            "left_current": _record_ref_json(left_source, lc),
            "left_prev": _record_ref_json(left_source, lp),
            "right_current": _record_ref_json(right_source, rc),
            "right_prev": _record_ref_json(right_source, rp)}
        detail = {"bound_records": bound_json,
                  "prev_effective_date": str(prev_effective_date)
                  if prev_effective_date else None,
                  "b04_status": historical_b04.get("status"),
                  "b04_evidence_id":
                  historical_b04.get("evidence_id"),
                  "historical_b04": historical_b04}
        if scope == "CURRENT":
            # Only current-scope evidence stores the current safety
            # gate; historical evidence must stay reproducible from
            # its own cutoff alone.
            detail["current_safety_gate"] = current_safety_gate
        row = _persist_evidence(
            db, security_id=security_id, data_domain="ADJUST_FACTOR",
            logical_key=encode_source_record_id(
                ["adjust_factor", security_id,
                 effective_date.isoformat()]),
            scope=scope, cutoff=cutoff, observed_at=observed,
            left=_record_ref(left_source, lc),
            right=_record_ref(right_source, rc),
            independence=indep, comparability_status=comparability,
            classes=classes, result_status=result,
            tolerance_profile="factor-ratio-v2",
            normalized_left=normalized["left"],
            normalized_right=normalized["right"],
            field_differences=diffs, comparability_detail=comp,
            bound_records=bound_records,
            supersedes_evidence_id=supersedes_evidence_id,
            detail=detail)
        out["evidence_id"] = row.id
        out["evidence_hash"] = row.evidence_hash
    return out


def _current_safety_gate(current_b04, observed):
    """Current safety gate derived from the latest B04 view at
    observed_at. Absence of an evidenced FAIL is NOT a pass: the
    gate only ever says BLOCKED or NOT_BLOCKED_BY_EVIDENCED_FAIL."""
    blocked = current_b04.get("status") in (
        "B04_EVIDENCE_CONFLICT", "B04_EVIDENCE_INVALID") or (
        current_b04.get("status") == "B04_EVIDENCE" and any(
            v == "FAIL"
            for v in current_b04.get("dimensions", {}).values()))
    return {"status": "BLOCKED" if blocked
            else "NOT_BLOCKED_BY_EVIDENCED_FAIL",
            "as_of": _s(observed), "b04": current_b04,
            "formal_research_eligible": False}


def factor_b04_status(db: Session, security_id: str,
                      effective_date: date, cutoff: datetime) -> dict:
    """Read-only view of B04 seven-dimension evidence visible at
    cutoff (verified_at and verification_cutoff both strictly
    before the query cutoff). B05 never upgrades these dimensions.
    Same-instant differing B04 versions are a conflict and invalid
    linked factor/event proof makes the evidence invalid; both
    fail closed instead of picking an arbitrary winner."""
    parse_stock_identity(security_id)
    cutoff = _aware(cutoff)
    rows = [r for r in db.scalars(
        select(Quant2FactorVerificationEvidence).where(
            Quant2FactorVerificationEvidence.security_id == security_id,
            Quant2FactorVerificationEvidence.factor_effective_date
            == effective_date)).all()
        if _aware(r.verified_at) < cutoff
        and _aware(r.verification_cutoff) < cutoff]
    if not rows:
        return {"status": "NO_B04_EVIDENCE_VISIBLE_AT_CUTOFF",
                "formal_research_eligible": False}
    top_at = max(_aware(r.verified_at) for r in rows)
    winners = sorted(
        [r for r in rows if _aware(r.verified_at) == top_at],
        key=lambda x: x.id)
    if len({r.evidence_hash for r in winners}) > 1:
        return {"status": "B04_EVIDENCE_CONFLICT",
                "evidence_ids": [r.id for r in winners],
                "verified_at": _s(top_at),
                "formal_research_eligible": False}
    r = winners[0]
    linked = _b04_linked_problems(db, r)
    if linked:
        return {"status": "B04_EVIDENCE_INVALID",
                "evidence_id": r.id,
                "evidence_ids": [r.id],
                "linked_problems": linked,
                "formal_research_eligible": False}
    return {"status": "B04_EVIDENCE", "evidence_id": r.id,
            "evidence_ids": [r.id],
            "verification_cutoff": _s(r.verification_cutoff),
            "verified_at": _s(r.verified_at),
            "dimensions": {
                "convention": r.dim_convention,
                "effective_date": r.dim_effective_date,
                "event_mapping": r.dim_event_mapping,
                "numeric": r.dim_numeric,
                "source_authenticity": r.dim_source_authenticity,
                "historical_availability":
                r.dim_historical_availability,
                "revision_completeness": r.dim_revision_completeness},
            "scope_current_semantics": r.scope_current_semantics,
            "scope_historical_pit": r.scope_historical_pit,
            "numeric_rel_diff": _s(r.numeric_rel_diff),
            "formal_research_eligible": r.formal_research_eligible}


# --- 7. PIT status / conflicts / governance --------------------------------------

def _evidence_row_visible(db, row, cutoff) -> bool:
    """Evidence visibility under the unified PIT predicate AND the
    complete bound-record validation (R2): the evidence itself,
    its verification cutoff and observed time must precede the
    query cutoff, and every participating record — mains, factor
    prev records, every corporate-action aggregate event, lineage
    versions and B04 proof — must pass ID/version/hash/available/
    basis/quality binding checks. Checking only the two main
    records' available_at is explicitly not sufficient."""
    cutoff = _aware(cutoff)
    if not _pit_visible(row.available_at, cutoff):
        return False
    if not _aware(row.verification_cutoff) < cutoff:
        return False
    if not _aware(row.observed_at) < cutoff:
        return False
    return not _evidence_binding_problems(db, _evidence_dict(row))


def _evidence_partition(db, cutoff, security_id=None,
                        data_domain=None):
    """Split PIT-time-visible evidence into fully bound-valid rows
    and excluded invalid rows. Invalid evidence never affects
    result counts, conflicts, verified coverage, superseded state
    or governance; its count is reported for audit."""
    q = select(Quant2CrossSourceEvidence)
    if security_id:
        q = q.where(Quant2CrossSourceEvidence.security_id == security_id)
    if data_domain:
        q = q.where(Quant2CrossSourceEvidence.data_domain == data_domain)
    cutoff = _aware(cutoff)
    valid, invalid = [], []
    for row in db.scalars(q).all():
        if not (_pit_visible(row.available_at, cutoff)
                and _aware(row.verification_cutoff) < cutoff
                and _aware(row.observed_at) < cutoff):
            continue
        if _evidence_binding_problems(db, _evidence_dict(row)):
            invalid.append(row)
        else:
            valid.append(row)
    valid.sort(key=lambda r: (_aware(r.available_at), r.id))
    invalid.sort(key=lambda r: (_aware(r.available_at), r.id))
    return valid, invalid


def _evidence_visible(db, cutoff, security_id=None, data_domain=None):
    valid, _invalid = _evidence_partition(
        db, cutoff, security_id, data_domain)
    return valid


def _governance_visible(db, evidence_row, cutoff):
    """Governance actions visible at cutoff for one evidence row.
    An action counts only if it is PIT-visible, strictly after the
    evidence became available, and its prev-action chain is intact
    in strict time order. Backdated or future actions never appear
    in a historical state."""
    rows = db.scalars(select(Quant2ConflictGovernanceVersion).where(
        Quant2ConflictGovernanceVersion.evidence_id
        == evidence_row.id)).all()
    rows = sorted(rows, key=lambda r: (_aware(r.available_at), r.id))
    visible, prev = [], None
    for r in rows:
        if not _pit_visible(r.available_at, cutoff):
            continue
        if not _aware(r.available_at) > \
                _aware(evidence_row.available_at):
            continue  # governance cannot predate its evidence
        expected_prev = prev.id if prev else None
        if r.prev_action_id != expected_prev:
            continue  # broken/forged chain: fail-closed
        if prev is not None and not _aware(r.available_at) > \
                _aware(prev.available_at):
            continue
        visible.append(r)
        prev = r
    return visible


def evidence_out(db, row, cutoff):
    cutoff = _aware(cutoff)
    superseded = any(
        _supersedes_valid_at(db, e, row, cutoff)
        for e in db.scalars(select(Quant2CrossSourceEvidence).where(
            Quant2CrossSourceEvidence.supersedes_evidence_id
            == row.id)).all())
    actions = _governance_visible(db, row, cutoff)
    binding_problems = _evidence_binding_problems(
        db, _evidence_dict(row))
    safety_at_query = None
    if row.data_domain == "ADJUST_FACTOR":
        parts = decode_source_record_id(row.logical_key)
        if len(parts) == 3:
            try:
                eff = date.fromisoformat(parts[2])
            except ValueError:
                eff = None
            if eff is not None:
                # Separate from the stored historical conclusion:
                # latest B04 state knowable at the query cutoff.
                safety_at_query = _current_safety_gate(
                    factor_b04_status(db, row.security_id, eff,
                                      cutoff), cutoff)
    return {
        "id": row.id, "security_id": row.security_id,
        "data_domain": row.data_domain, "logical_key": row.logical_key,
        "comparison_scope": row.comparison_scope,
        "verification_cutoff": _aware(row.verification_cutoff)
        .isoformat(),
        "available_at": _aware(row.available_at).isoformat(),
        "left_source": row.left_source,
        "left_record_id": row.left_record_id,
        "left_version": row.left_version,
        "left_raw_payload_hash": row.left_raw_payload_hash,
        "right_source": row.right_source,
        "right_record_id": row.right_record_id,
        "right_version": row.right_version,
        "right_raw_payload_hash": row.right_raw_payload_hash,
        "source_count": row.source_count,
        "independent_source_count": row.independent_source_count,
        "independence_status": row.independence_status,
        "comparability_status": row.comparability_status,
        "difference_classes": row.difference_classes,
        "result_status": "SUPERSEDED" if superseded
        else row.result_status,
        "stored_result_status": row.result_status,
        "rule_version": row.rule_version,
        "tolerance_profile": row.tolerance_profile,
        "normalized_left": row.normalized_left,
        "normalized_right": row.normalized_right,
        "field_differences": row.field_differences,
        "comparability_detail": row.comparability_detail,
        "independence_detail": row.independence_detail,
        "evidence_refs": row.evidence_refs,
        "detail": row.detail,
        "formal_research_eligible": False,
        "selected_candidate_source": row.selected_candidate_source,
        "selection_basis": row.selection_basis,
        "selection_scope": row.selection_scope,
        "supersedes_evidence_id": row.supersedes_evidence_id,
        "evidence_hash": row.evidence_hash,
        "binding_valid": not binding_problems,
        "binding_problems": binding_problems,
        "current_safety_gate_at_query_cutoff": safety_at_query,
        "governance_actions": [{
            "id": a.id, "action": a.action, "actor": a.actor,
            "basis": a.basis, "scope": a.scope,
            "selected_candidate_source": a.selected_candidate_source,
            "selected_candidate_record_id":
            a.selected_candidate_record_id,
            "prev_action_id": a.prev_action_id,
            "available_at": _aware(a.available_at).isoformat()}
            for a in actions]}


def _counts(items, key):
    out = {}
    for i in items:
        out[i[key]] = out.get(i[key], 0) + 1
    return out


def status_at_cutoff(db: Session, security_id: str, cutoff: datetime,
                     data_domain: str | None = None) -> dict:
    """Verification state reproducible at a historical cutoff: only
    evidence (and governance) PIT-visible at cutoff. Effective
    (current-at-cutoff) results and stored audit results are
    counted separately; superseded rows are audit history, not
    current state."""
    parse_stock_identity(security_id)
    cutoff = _aware(cutoff)
    rows, invalid = _evidence_partition(
        db, cutoff, security_id, data_domain)
    items = [evidence_out(db, r, cutoff) for r in rows]
    return {"security_id": security_id, "cutoff": cutoff.isoformat(),
            "evidence_visible": len(items),
            "invalid_evidence_excluded": len(invalid),
            "by_result": _counts(items, "result_status"),
            "audit_by_stored_result":
            _counts(items, "stored_result_status"),
            "superseded": sum(1 for i in items
                              if i["result_status"] == "SUPERSEDED"),
            "items": items, "formal_research_eligible": False,
            "formal_blocker": "CROSS_SOURCE_NECESSARY_NOT_SUFFICIENT"}


def validate_evidence_at_cutoff(db: Session, row, cutoff: datetime) -> dict:
    """Public B05 adapter for downstream governance (D02-B06-R2).

    This is the ONLY supported way for another module to decide
    whether cross-source evidence is valid: it runs the complete
    sealed B05 checks -- PIT visibility of the evidence itself,
    verification_cutoff and observed_at strictly before cutoff,
    _evidence_binding_problems over every bound record (mains,
    factor prev records, corporate-action aggregate events, lineage
    versions, B04 proof: ID/version/raw hash/available_at/basis/
    quality), evidence hash + manifest, supersedes validity at the
    cutoff and the governance action chain. Stored status strings
    alone never grant validity. VERIFIED_CURRENT and
    VERIFIED_HISTORICAL_PIT stay distinct in the result.
    """
    cutoff = _aware(cutoff)
    problems = _evidence_binding_problems(db, _evidence_dict(row))
    visible = _evidence_row_visible(db, row, cutoff)
    out = evidence_out(db, row, cutoff)
    effective = out["result_status"]
    return {
        "evidence_id": row.id,
        "binding_valid": not problems,
        "binding_problems": problems,
        "visible_at_cutoff": visible,
        "stored_result_status": row.result_status,
        "effective_result_status": effective,
        "superseded_at_cutoff": effective == "SUPERSEDED",
        "governance_actions": out["governance_actions"],
        "evidence_hash": row.evidence_hash,
        "verified_current": bool(visible and not problems
                                 and effective == "VERIFIED_CURRENT"),
        "verified_historical_pit": bool(
            visible and not problems
            and effective == "VERIFIED_HISTORICAL_PIT"),
        "formal_research_eligible": False,
    }


def partition_evidence_at_cutoff(db: Session, cutoff: datetime,
                                 security_id=None, data_domain=None):
    """Public wrapper over the sealed B05 partition: (fully
    bound-valid PIT-visible rows, excluded invalid rows)."""
    return _evidence_partition(db, cutoff, security_id, data_domain)


def corporate_action_identity(row) -> dict:
    """Public B05-R3 corporate-action identity for downstream use:
    explicit logical_event_id takes precedence, otherwise the
    source_record_id; announcement+subtype is only a weak
    ambiguity key, never a merging key. Identity is scoped by
    security and source by the caller."""
    logical, invalid = _corp_explicit_id(row)
    return {"explicit_logical_event_id": logical,
            "invalid_logical_event_id": invalid,
            "identity_keys": _corp_identity_keys(row),
            "weak_key": _corp_weak_key(row)}


def list_conflicts(db: Session, cutoff: datetime | None = None,
                   security_id: str | None = None) -> dict:
    """Current-at-cutoff conflicts only; superseded conflicts are
    reported separately as audit history."""
    cutoff = _aware(cutoff) if cutoff else _now()
    rows, invalid = _evidence_partition(db, cutoff, security_id)
    items = [evidence_out(db, r, cutoff) for r in rows]
    current = [i for i in items if i["result_status"] in
               ("CONFLICTED", "UNRESOLVED")]
    superseded = [i for i in items
                  if i["result_status"] == "SUPERSEDED"
                  and i["stored_result_status"] in
                  ("CONFLICTED", "UNRESOLVED")]
    return {"cutoff": cutoff.isoformat(), "conflicts": current,
            "count": len(current),
            "invalid_evidence_excluded": len(invalid),
            "superseded_conflicts": superseded,
            "superseded_count": len(superseded)}


GOVERNANCE_SCOPES = ("CURRENT", "HISTORICAL_PIT",
                     "CURRENT_DISPLAY_ONLY")


def record_governance_action(db: Session, evidence_id: str, action: str,
                             *, actor: str, basis: str, scope: str,
                             selected_candidate_source: str | None = None,
                             selected_candidate_record_id: str | None
                             = None,
                             observed_at: datetime | None = None) -> dict:
    """Append a governance action. Candidate selection may only
    choose a record actually bound by this evidence (source and
    record id must match the binding), records basis + scope and
    retains originals; it never changes the evidence result or
    formal eligibility, and never deletes. Time order is strict:
    observed_at must be after the evidence availability and after
    every prior action; no time-offset tolerance is applied."""
    if action not in GOVERNANCE_ACTIONS:
        raise ValueError(f"action must be one of {GOVERNANCE_ACTIONS}")
    if not actor or not basis or not scope:
        raise ValueError("actor, basis and scope are required")
    if scope not in GOVERNANCE_SCOPES:
        raise ValueError(f"scope must be one of {GOVERNANCE_SCOPES}")
    ev = db.get(Quant2CrossSourceEvidence, evidence_id)
    if ev is None:
        raise ValueError(f"evidence {evidence_id} not found")
    binding_problems = _evidence_binding_problems(
        db, _evidence_dict(ev))
    if binding_problems:
        raise ValueError(
            "evidence binding validation failed; governance refused: "
            + "; ".join(binding_problems))
    if action == "SELECTED_CANDIDATE" and \
            ev.data_domain == "CORPORATE_ACTION":
        detail = ev.detail if isinstance(ev.detail, dict) else {}
        manifest = detail.get("bound_record_manifest") or {}
        records = manifest.get("records") or []
        for side in ("LEFT", "RIGHT"):
            events = [r for r in records
                      if str(r.get("role", "")).startswith(
                          f"{side}_EVENT_")]
            if len(events) > 1:
                raise ValueError(
                    "multi-event corporate-action aggregate cannot "
                    "be represented by a single candidate record; "
                    "selection refused")
    bound = {ev.left_source: ev.left_record_id,
             ev.right_source: ev.right_record_id}
    if action == "SELECTED_CANDIDATE":
        if not selected_candidate_source:
            raise ValueError("SELECTED_CANDIDATE requires a source")
        if selected_candidate_source not in bound:
            raise ValueError("selected candidate must be a compared "
                             "source")
        bound_id = bound[selected_candidate_source]
        if bound_id is None:
            raise ValueError("selected candidate side has no bound "
                             "record to select")
        if selected_candidate_record_id is not None and \
                selected_candidate_record_id != bound_id:
            raise ValueError("selected candidate record is not the "
                             "record bound by this evidence")
        selected_candidate_record_id = bound_id
    elif selected_candidate_source is not None or \
            selected_candidate_record_id is not None:
        if selected_candidate_source not in bound or \
                selected_candidate_record_id != \
                bound.get(selected_candidate_source):
            raise ValueError("candidate selection must match the "
                             "evidence binding")
    observed = _aware(observed_at) if observed_at else _now()
    if not observed > _aware(ev.available_at):
        raise ValueError("governance observed_at must be strictly "
                         "after evidence available_at")
    prior = db.scalars(select(Quant2ConflictGovernanceVersion).where(
        Quant2ConflictGovernanceVersion.evidence_id
        == evidence_id)).all()
    if prior and not observed > max(_aware(a.available_at)
                                    for a in prior):
        raise ValueError("governance observed_at must be strictly "
                         "after every prior action (no backdating, "
                         "no time-offset tolerance)")
    # Strictly-before predicate: prior actions only, no offset.
    prev = _governance_visible(db, ev, observed)
    row = Quant2ConflictGovernanceVersion(
        evidence_id=evidence_id, security_id=ev.security_id,
        market=ev.market, code=ev.code, action=action, actor=actor,
        basis=basis, scope=scope,
        selected_candidate_source=selected_candidate_source,
        selected_candidate_record_id=selected_candidate_record_id,
        observed_at=observed, available_at=observed,
        prev_action_id=prev[-1].id if prev else None,
        action_hash=_hash({
            "evidence_id": evidence_id,
            "evidence_hash": ev.evidence_hash, "action": action,
            "actor": actor, "basis": basis, "scope": scope,
            "selected_candidate_source": selected_candidate_source,
            "selected_candidate_record_id":
            selected_candidate_record_id,
            "prev_action_id": prev[-1].id if prev else None,
            "observed_at": observed.isoformat()}),
        detail={"evidence_result_status": ev.result_status,
                "formal_research_eligible": False})
    db.add(row)
    db.commit()
    return {"id": row.id, "evidence_id": evidence_id, "action": action,
            "selected_candidate_source": selected_candidate_source,
            "selected_candidate_record_id":
            selected_candidate_record_id,
            "available_at": observed.isoformat(),
            "formal_research_eligible": False}


def coverage_report(db: Session, cutoff: datetime | None = None) -> dict:
    """Coverage at cutoff under the unified PIT predicate. Effective
    current-at-cutoff results and stored audit results are separate;
    superseded evidence never inflates verified coverage."""
    cutoff = _aware(cutoff) if cutoff else _now()
    lineage = list_source_lineage(db, cutoff)
    rows, invalid = _evidence_partition(db, cutoff)
    items = [evidence_out(db, r, cutoff) for r in rows]
    by_result = _counts(items, "result_status")
    return {
        "cutoff": cutoff.isoformat(),
        "lineage_versions_visible": len(lineage["items"]),
        "catalog_not_visible_at_cutoff":
        lineage["catalog_not_visible_at_cutoff"],
        "evidence_visible": len(items),
        "invalid_evidence_excluded": len(invalid),
        "by_result": by_result,
        "audit_by_stored_result":
        _counts(items, "stored_result_status"),
        "superseded": by_result.get("SUPERSEDED", 0),
        "verified_current": by_result.get("VERIFIED_CURRENT", 0),
        "verified_historical_pit":
        by_result.get("VERIFIED_HISTORICAL_PIT", 0),
        "conflicted": by_result.get("CONFLICTED", 0),
        "unresolved": by_result.get("UNRESOLVED", 0),
        "data_coverage_gate": "PARTIAL",
        "cross_source_verified_gate": "BLOCKED",
        "source_independence_gate": "UNKNOWN",
        "authoritative_calendar_gate": "UNKNOWN",
        "formal_research_gate": "BLOCKED"}


# --- 8. controlled small-sample validation task ----------------------------------

def run_small_sample_validation(db: Session, provider, security_id: str,
                                *, limit_recent: int = 10) -> dict:
    """Allowlisted 3-sample controlled task: seed lineage, collect
    sina/tx unadjusted bars + cninfo/sina dividends + sina factors via
    the existing governed collectors (failures recorded, never
    fabricated, no retry storm), then compare at cutoff=now.
    Eastmoney/BaoStock are NOT hammered here: their 2026-12-18
    rate-limit / connection-reset evidence stands until a separate
    low-frequency probe is authorized."""
    parse_stock_identity(security_id)
    if security_id not in SAMPLE_ALLOWLIST:
        raise ValueError(
            f"controlled sample allowlist {SAMPLE_ALLOWLIST}; "
            f"{security_id} refused (no bulk collection in B05)")
    seed = seed_source_lineage(db)
    steps = {}
    steps["sina_daily"] = collect_stock(
        db, provider, security_id, source_kind="akshare_sina",
        limit_recent=limit_recent)
    steps["tx_daily"] = collect_stock(
        db, provider, security_id, source_kind="akshare_tx",
        limit_recent=limit_recent)
    steps["cninfo_dividend"] = collect_corporate_actions(
        db, provider, security_id,
        source_kind="akshare_cninfo_dividend", limit_recent=40)
    steps["sina_dividend"] = collect_corporate_actions(
        db, provider, security_id,
        source_kind="akshare_sina_dividend", limit_recent=40)
    steps["sina_factor"] = collect_adjust_factors(
        db, provider, security_id)
    cutoff = _now() + timedelta(seconds=1)
    observed = cutoff + timedelta(seconds=1)
    comparisons = []
    bars = db.scalars(select(Quant2StockDailyVersion).where(
        Quant2StockDailyVersion.security_id == security_id,
        Quant2StockDailyVersion.source == "akshare_sina")).all()
    if bars:
        latest = max(r.trade_date for r in bars)
        comparisons.append(compare_stock_daily(
            db, security_id, latest, "akshare_sina", "akshare_tx",
            cutoff, observed_at=observed))
    events = db.scalars(select(Quant2CorporateActionVersion).where(
        Quant2CorporateActionVersion.security_id == security_id)).all()
    ex_dates = sorted({r.ex_date for r in events if r.ex_date})
    if ex_dates:
        comparisons.append(compare_corporate_actions(
            db, security_id, ex_dates[-1], "akshare_cninfo_dividend",
            "akshare_sina_dividend", cutoff, observed_at=observed))
    return {"security_id": security_id, "seed": seed, "steps": steps,
            "comparisons": comparisons,
            "formal_research_eligible": False}
