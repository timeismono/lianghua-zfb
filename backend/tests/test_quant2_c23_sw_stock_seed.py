"""C23 Shenwan+stock lineage seed scope + L2/corp-action probe.

Owner approval (2026-12-27): akshare_sw_industry_index +
akshare_sina / akshare_tx / baostock seed into the business DB
(prior 12 -> 16) -- UNVERIFIED/UNKNOWN unchanged, no VERIFIED,
no formal use, no collection admission. akshare_em (push2
rate-limited, no sample), tushare (BLOCKED, no registration
decision) and adjust-factor / corporate-action / fund-NAV
records stay catalog-only (10 of 26). C23 probe (PC egress
2026-12-26): Shenwan second/third-level info returned 0 rows
(empty, BLOCKED_EMPTY, never retried -- L2 classification not
feasible via this interface); cninfo dividend 600519 OK 31
rows (latest ex 2026-06-26) and sina dividend OK 32 rows, both
aggregator secondary views, never announcement originals.
Agreement never grants VERIFIED; formal_use_allowed False.
"""
from datetime import datetime, timedelta, timezone

from app.quant2.services import cross_source_service as xs

UTC = timezone.utc
T0 = datetime(2026, 12, 26, 17, 0, tzinfo=UTC)
C23_SEED_IDS = ("akshare_sw_industry_index", "akshare_sina",
                "akshare_tx", "baostock")
PRIOR_SEEDED = ("akshare_sina_index", "akshare_csindex",
                "akshare_cni", "akshare_em_etf",
                "akshare_sina_etf",
                "akshare_sina_futures_main",
                "akshare_em_futures", "akshare_shfe_daily",
                "akshare_dce_daily", "akshare_czce_daily",
                "akshare_ine_daily", "akshare_gfex_daily")
CATALOG_ONLY = ("akshare_em", "tushare", "akshare_sina_factor",
                "akshare_cninfo_dividend",
                "akshare_sina_dividend", "akshare_em_fhps",
                "eastmoney_fund_nav", "efunds_official_nav",
                "foresightfund_official_nav",
                "nffund_official_nav")


def _rec(pid):
    return {r["provider_id"]: r for r in xs.SOURCE_LINEAGE}[pid]


def test_c23_catalog_unchanged_26():
    assert len(xs.SOURCE_LINEAGE) == 26
    ids = {r["provider_id"] for r in xs.SOURCE_LINEAGE}
    assert ids == (set(PRIOR_SEEDED) | set(C23_SEED_IDS)
                   | set(CATALOG_ONLY))
    assert len(PRIOR_SEEDED) + len(C23_SEED_IDS) == 16
    assert len(CATALOG_ONLY) == 10


def test_c23_seed_records_unknowns():
    for pid in C23_SEED_IDS:
        rec = _rec(pid)
        assert rec["authorization_status"] == "UNVERIFIED", pid
        assert rec["independence_status"] == "UNKNOWN", pid
        assert rec["revision_policy"] == "UNKNOWN", pid
        assert not rec.get("independence_evidence_ref"), pid
    assert _rec("akshare_sw_industry_index")[
        "data_domain"] == "INDEX_DAILY"
    for pid in ("akshare_sina", "akshare_tx", "baostock"):
        assert _rec(pid)["data_domain"] == "STOCK_DAILY", pid
    # Units exactly as catalogued; never upgraded by the seed.
    assert _rec("akshare_sina")["units"] == {
        "price": "CNY", "volume": "SHARES", "amount": "CNY"}
    for pid in ("akshare_tx", "baostock",
                "akshare_sw_industry_index"):
        assert _rec(pid)["units"]["volume"] == "UNKNOWN", pid
        assert _rec(pid)["units"]["amount"] == "UNKNOWN", pid


def test_c23_excluded_records_stay_catalog_only():
    # Eastmoney stock: push2 rate-limited, no sample. Tushare:
    # BLOCKED without a registration/token decision. Neither is
    # seeded by the Shenwan+stock approval.
    assert _rec("akshare_em")["authorization_status"] == \
        "UNVERIFIED"
    assert "rate-limited" in _rec("akshare_em")["detail"]["probe"]
    assert _rec("tushare")["authorization_status"] == "BLOCKED"
    for pid in CATALOG_ONLY:
        assert pid not in C23_SEED_IDS
        assert pid not in PRIOR_SEEDED


def test_c23_seed_idempotent_pairs_unknown(db_session_factory):
    with db_session_factory() as db:
        first = xs.seed_source_lineage(db, observed_at=T0)
        assert first["seeded"] == 26 and first["inserted"] == 26
        second = xs.seed_source_lineage(
            db, observed_at=T0 + timedelta(hours=1))
        assert second["inserted"] == 0
        assert second["duplicates"] == 26
        cutoff = T0 + timedelta(hours=2)
        for left, right, domain in (
                ("akshare_sina", "akshare_tx", "STOCK_DAILY"),
                ("akshare_sina", "baostock", "STOCK_DAILY"),
                ("akshare_tx", "baostock", "STOCK_DAILY"),
                ("akshare_sw_industry_index", "akshare_csindex",
                 "INDEX_DAILY"),
                ("akshare_sw_industry_index", "akshare_sina_index",
                 "INDEX_DAILY")):
            pair = xs.independence_assessment(
                db, left, right, domain, cutoff)
            assert pair["status"] == "UNKNOWN", (left, right)
            assert pair["independent_source_count"] is None


def test_c23_probe_honesty_l2_empty_dividend_secondary():
    # Probe facts live in evidence/c23; catalog claims must not
    # overstate them: cninfo dividend is a secondary view, sina
    # dividend stage unspecified, Shenwan classification PIT
    # history UNKNOWN (L2/L3 empty in C23, never backfilled).
    cninfo = _rec("akshare_cninfo_dividend")
    assert "not official announcement original" in \
        cninfo["source_ref"]
    assert cninfo["authorization_status"] == "UNVERIFIED"
    sina_div = _rec("akshare_sina_dividend")
    assert sina_div["semantic_basis"] == \
        "ANNOUNCEMENT_DATE_UNSPECIFIED_STAGE"
    sw = _rec("akshare_sw_industry_index")
    assert "constituent PIT history UNKNOWN" in \
        sw["detail"]["gaps"]
    assert "0033 deferred" in sw["detail"]["gaps"]


def test_c23_business_seed_scope_is_sixteen():
    # 12 prior + 4 C23 = 16 business-DB lineage rows after the
    # seed; the remaining 10 catalog records need separate
    # owner decisions per domain.
    assert not (set(PRIOR_SEEDED) & set(C23_SEED_IDS))
    assert not (set(CATALOG_ONLY) & set(C23_SEED_IDS))
    assert len(PRIOR_SEEDED) + len(C23_SEED_IDS) \
        + len(CATALOG_ONLY) == len(xs.SOURCE_LINEAGE)
