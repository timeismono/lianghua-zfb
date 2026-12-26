"""C22 exchange-official seed scope + industry/stock probes.

Owner approval (2026-12-27): the 4 C21 exchange-official
COMMODITY lineage records (dce/czce/ine/gfex; DCE has no numeric
sample, anti-bot BLOCKED, registered honestly as such) seed into
the business DB -- UNVERIFIED/UNKNOWN unchanged, no VERIFIED.
Industry/stock probes (PC egress 2026-12-26): Shenwan first-level
31 industries / 801030 hist 6515 rows / component 413 rows OK,
eastmoney industry board push2 rate-limited BLOCKED (never
retried); sina vs tencent vs baostock sh600519 10d OHLC exact
40/40 per pair. Shenwan lineage is catalog-only (26th record,
INDEX_DAILY; INDUSTRY domain needs a migration, 0033 deferred);
stock lineage stays catalog-only this round. Agreement never
grants VERIFIED; formal_use_allowed stays False.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.quant2.services import cross_source_service as xs

UTC = timezone.utc
T0 = datetime(2026, 12, 26, 16, 30, tzinfo=UTC)
C22_SEED_IDS = ("akshare_dce_daily", "akshare_czce_daily",
                "akshare_ine_daily", "akshare_gfex_daily")
PRIOR_SEEDED = ("akshare_sina_index", "akshare_csindex",
                "akshare_cni", "akshare_em_etf",
                "akshare_sina_etf", "akshare_sina_futures_main",
                "akshare_em_futures", "akshare_shfe_daily")


def _rec(pid):
    return {r["provider_id"]: r for r in xs.SOURCE_LINEAGE}[pid]


def _rows(specs):
    return [{"trade_date": d, "open": o, "high": h, "low": lo,
             "close": c, "volume": v, "amount": a}
            for d, o, h, lo, c, v, a in specs]


# Probe values 2026-12-14..25 sh600519 unadjusted (evidence/c22).
SINA = _rows([
    ("2026-12-14", "1535.0", "1549.89", "1533.01", "1539.8", "2760865.0", "4262662515.0"),
    ("2026-12-15", "1535.8", "1558.73", "1520.9", "1525.0", "3688737.0", "5667197701.0"),
    ("2026-12-16", "1521.11", "1528.85", "1503.88", "1514.02", "2820869.0", "4272482854.0"),
    ("2026-12-17", "1508.0", "1524.1", "1506.06", "1512.0", "2390963.0", "3616596255.0"),
    ("2026-12-18", "1490.0", "1522.0", "1486.6", "1516.44", "3347004.0", "5044425977.0"),
    ("2026-12-21", "1517.17", "1526.5", "1492.1", "1500.93", "2917421.0", "4398782221.0"),
    ("2026-12-22", "1500.0", "1533.0", "1494.0", "1530.0", "3748828.0", "5685363588.0"),
    ("2026-12-23", "1527.0", "1539.75", "1519.11", "1535.84", "3046139.0", "4667534844.0"),
    ("2026-12-24", "1529.57", "1538.0", "1518.0", "1526.75", "2036232.0", "3107973162.0"),
    ("2026-12-25", "1518.75", "1537.7", "1518.0", "1531.49", "2068055.0", "3166580645.0"),
])
TX = _rows([
    ("2026-12-14", "1535.0", "1549.89", "1533.01", "1539.8", "2760900.0", "4262662500.0"),
    ("2026-12-15", "1535.8", "1558.73", "1520.9", "1525.0", "3688700.0", "5667197700.0"),
    ("2026-12-16", "1521.11", "1528.85", "1503.88", "1514.02", "2820900.0", "4272482900.0"),
    ("2026-12-17", "1508.0", "1524.1", "1506.06", "1512.0", "2391000.0", "3616596300.0"),
    ("2026-12-18", "1490.0", "1522.0", "1486.6", "1516.44", "3347000.0", "5044426000.0"),
    ("2026-12-21", "1517.17", "1526.5", "1492.1", "1500.93", "2917400.0", "4398782200.0"),
    ("2026-12-22", "1500.0", "1533.0", "1494.0", "1530.0", "3748800.0", "5685363600.0"),
    ("2026-12-23", "1527.0", "1539.75", "1519.11", "1535.84", "3046100.0", "4667534800.0"),
    ("2026-12-24", "1529.57", "1538.0", "1518.0", "1526.75", "2036200.0", "3107973200.0"),
    ("2026-12-25", "1518.75", "1537.7", "1518.0", "1531.49", "2068100.0", "3166580600.0"),
])
BAOSTOCK = _rows([
    ("2026-12-14", "1535.0000", "1549.8900", "1533.0100", "1539.8000", "2760865", "4262662515.3200"),
    ("2026-12-15", "1535.8000", "1558.7300", "1520.9000", "1525.0000", "3688737", "5667197700.8900"),
    ("2026-12-16", "1521.1100", "1528.8500", "1503.8800", "1514.0200", "2820869", "4272482854.4700"),
    ("2026-12-17", "1508.0000", "1524.1000", "1506.0600", "1512.0000", "2390963", "3616596254.8400"),
    ("2026-12-18", "1490.0000", "1522.0000", "1486.6000", "1516.4400", "3347004", "5044425977.2100"),
    ("2026-12-21", "1517.1700", "1526.5000", "1492.1000", "1500.9300", "2917421", "4398782220.5700"),
    ("2026-12-22", "1500.0000", "1533.0000", "1494.0000", "1530.0000", "3748828", "5685363588.1200"),
    ("2026-12-23", "1527.0000", "1539.7500", "1519.1100", "1535.8400", "3046139", "4667534843.5000"),
    ("2026-12-24", "1529.5700", "1538.0000", "1518.0000", "1526.7500", "2036232", "3107973161.9800"),
    ("2026-12-25", "1518.7500", "1537.7000", "1518.0000", "1531.4900", "2068055", "3166580645.0800"),
])


def test_c22_catalog_sw_industry_unknowns():
    assert len(xs.SOURCE_LINEAGE) == 26  # 25 prior + 1 C22 sw
    rec = _rec("akshare_sw_industry_index")
    assert rec["upstream_source_id"] == "shenwan"
    assert rec["interface"] == "index_hist_sw"
    assert rec["data_domain"] == "INDEX_DAILY"
    assert rec["source_role"] == "ORIGINAL_SUPPLIER"
    assert rec["authorization_status"] == "UNVERIFIED"
    assert rec["independence_status"] == "UNKNOWN"
    assert rec["revision_policy"] == "UNKNOWN"
    assert rec["units"]["volume"] == "UNKNOWN"
    assert rec["units"]["amount"] == "UNKNOWN"
    assert "31 industries" in rec["source_ref"]
    assert "413" in rec["source_ref"]
    assert "formal admission needs owner" in rec["detail"]["gaps"]
    assert "0033 deferred" in rec["detail"]["gaps"]
    assert "rate-limited" in rec["detail"]["gaps"]
    assert not rec.get("independence_evidence_ref")


def test_c22_stock_probe_records_honest():
    tx = _rec("akshare_tx")
    assert "C22 probe" in tx["source_ref"]
    assert "40/40" in tx["source_ref"]
    assert tx["authorization_status"] == "UNVERIFIED"
    assert tx["independence_status"] == "UNKNOWN"
    assert tx["units"]["volume"] == "UNKNOWN"
    assert "not" in tx["detail"]["probe"]
    bao = _rec("baostock")
    assert "C22 probe" in bao["source_ref"]
    assert "adjustflag=3" in bao["source_ref"]
    assert bao["authorization_status"] == "UNVERIFIED"
    assert bao["independence_status"] == "UNKNOWN"
    assert bao["units"]["volume"] == "UNKNOWN"
    # DCE still carries no numeric sample into the seed.
    dce = _rec("akshare_dce_daily")
    assert "BLOCKED" in dce["source_ref"]
    assert "no numeric sample" in dce["detail"]["gaps"]


def test_c22_seed_idempotent_pairs_unknown(db_session_factory):
    with db_session_factory() as db:
        first = xs.seed_source_lineage(db, observed_at=T0)
        assert first["seeded"] == 26 and first["inserted"] == 26
        second = xs.seed_source_lineage(
            db, observed_at=T0 + timedelta(hours=1))
        assert second["inserted"] == 0
        assert second["duplicates"] == 26
        cutoff = T0 + timedelta(hours=2)
        for official in C22_SEED_IDS:
            pair = xs.independence_assessment(
                db, "akshare_sina_futures_main", official,
                "COMMODITY", cutoff)
            assert pair["status"] == "UNKNOWN", official
            assert pair["independent_source_count"] is None
        for left, right, domain in (
                ("akshare_sina", "akshare_tx", "STOCK_DAILY"),
                ("akshare_sina", "baostock", "STOCK_DAILY"),
                ("akshare_tx", "baostock", "STOCK_DAILY"),
                ("akshare_sw_industry_index", "akshare_csindex",
                 "INDEX_DAILY")):
            pair = xs.independence_assessment(
                db, left, right, domain, cutoff)
            assert pair["status"] == "UNKNOWN", (left, right)
            assert pair["independent_source_count"] is None


def test_c22_compare_stock_sina_tx_exact_pending():
    out = xs.compare_stock_daily_sample(
        SINA, TX, left_source="akshare_sina",
        right_source="akshare_tx",
        left_adjustment="NONE", right_adjustment="NONE")
    for field in ("open", "high", "low", "close"):
        assert out["fields"][field]["counts"]["EXACT"] == 10
        assert Decimal(out["fields"][field]["max_abs_diff"]) == 0
    assert out["data_domain"] == "STOCK_DAILY"
    assert out["adjustment_basis_status"] == "COMPARABLE"
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    assert "INDEPENDENCE_UNKNOWN" in out["blockers"]
    # Tencent volume is rounded to the nearest 100 (diff <=45):
    # retained in evidence, UNRESOLVED, never EXACT by tolerance.
    assert out["volume_amount"]["volume"]["status"] == \
        "UNRESOLVED"
    assert out["volume_amount"]["amount"]["status"] == \
        "UNRESOLVED"
    diffs = [abs(Decimal(a["volume"]) - Decimal(b["volume"]))
             for a, b in zip(SINA, TX)]
    assert max(diffs) == Decimal("45")
    assert all(d != 0 for d in diffs)


def test_c22_compare_stock_sina_baostock_exact_pending():
    out = xs.compare_stock_daily_sample(
        SINA, BAOSTOCK, left_source="akshare_sina",
        right_source="baostock",
        left_adjustment="NONE", right_adjustment="NONE")
    for field in ("open", "high", "low", "close"):
        assert out["fields"][field]["counts"]["EXACT"] == 10
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    # Volume numerically exact 10/10 and amount within 0.50, yet
    # units are undeclared upstream: still UNRESOLVED.
    assert all(Decimal(a["volume"]) == Decimal(b["volume"])
               for a, b in zip(SINA, BAOSTOCK))
    assert max(abs(Decimal(a["amount"]) - Decimal(b["amount"]))
               for a, b in zip(SINA, BAOSTOCK)) == Decimal("0.5")
    assert out["volume_amount"]["volume"]["status"] == \
        "UNRESOLVED"
    # Unstated basis is never labelled NONE.
    unknown = xs.compare_stock_daily_sample(
        SINA, BAOSTOCK, left_source="akshare_sina",
        right_source="baostock")
    assert unknown["adjustment_basis_status"] == "UNKNOWN"
    assert "ADJUSTMENT_BASIS_UNVERIFIED" in unknown["blockers"]
    assert unknown["result_status"] == "PENDING_VERIFICATION"


def test_c22_business_seed_scope_is_four_official_only():
    # Owner approval this round seeds exactly the 4 exchange-
    # official records on top of the prior 8 (3 index + 2 ETF +
    # 3 commodity); Shenwan/stock lineage stays catalog-only
    # pending a separate decision, DCE seeded without a sample.
    commodity = {r["provider_id"] for r in xs.SOURCE_LINEAGE
                 if r["data_domain"] == "COMMODITY"}
    assert commodity == {
        "akshare_sina_futures_main", "akshare_em_futures",
        "akshare_shfe_daily"} | set(C22_SEED_IDS)
    assert not (set(PRIOR_SEEDED) & set(C22_SEED_IDS))
    assert len(PRIOR_SEEDED) + len(C22_SEED_IDS) == 12
    for pid in ("akshare_sw_industry_index", "akshare_sina",
                "akshare_tx", "baostock"):
        assert pid not in C22_SEED_IDS
        assert pid not in PRIOR_SEEDED
