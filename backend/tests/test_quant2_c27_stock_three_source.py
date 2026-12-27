"""C27 stock second-sample expansion: three-source summary.

C22 covered sh600519 x 10 days (sina vs tencent / baostock pairs).
C27 expands to sz000001 + sz300750 x last-60-common-dates, all
three pairwise comparisons per subject, aggregated by
summarize_stock_three_source_sample: majority agreement never
outvotes a conflict, a BLOCKED source is never dropped to a
two-source claim, and no input can raise the summary above
PENDING_VERIFICATION (verified_count 0, formal False always).
Probe evidence: docs/quant/d02/evidence/c27/ (counts/hashes/
classification only). Lineage catalog unchanged (26; business DB
23 seeded prior rounds, no new seed this round).
"""
import pytest

from app.quant2.services import cross_source_service as xs

SOURCES = ("akshare_sina", "akshare_tx", "baostock")


def _rows(offset=0.0, days=3, skip_last=False):
    out = []
    for i in range(days):
        if skip_last and i == days - 1:
            continue
        base = 10.0 + i + offset
        out.append({"trade_date": f"2026-12-{21 + i:02d}",
                    "open": base, "high": base + 1,
                    "low": base - 1, "close": base + 0.5,
                    "volume": 1000, "amount": 10000})
    return out


def _pair(left_rows, right_rows, left, right):
    return xs.compare_stock_daily_sample(
        left_rows, right_rows, left_source=left,
        right_source=right, left_adjustment="NONE",
        right_adjustment="NONE")


def _all_pairs(sina=None, tx=None, bs=None):
    sina = _rows() if sina is None else sina
    tx = _rows() if tx is None else tx
    bs = _rows() if bs is None else bs
    return [_pair(sina, tx, "akshare_sina", "akshare_tx"),
            _pair(sina, bs, "akshare_sina", "baostock"),
            _pair(tx, bs, "akshare_tx", "baostock")]


def test_c27_all_agree_caps_at_pending():
    out = xs.summarize_stock_three_source_sample(
        "CN_SZ:000001", _all_pairs(), expected_sources=SOURCES)
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    assert out["pairs_compared"] == 3
    assert out["missing_pairs"] == []
    # 3 pairs x 3 days x 4 OHLC fields, all exact
    assert out["ohlc_cell_totals"] == {
        "EXACT": 36, "WITHIN_TOLERANCE": 0,
        "CONFLICT": 0, "MISSING": 0}
    assert "INDEPENDENCE_UNKNOWN" in out["blockers"]
    assert "VOLUME_UNIT_UNVERIFIED" in out["blockers"]


def test_c27_one_conflict_pair_not_outvoted():
    # baostock shifted: sina-tx agree, both baostock pairs conflict.
    # 1 agreeing pair must not outvote the conflicts.
    out = xs.summarize_stock_three_source_sample(
        "CN_SZ:300750", _all_pairs(bs=_rows(offset=5.0)),
        expected_sources=SOURCES)
    assert out["result_status"] == "CONFLICTED"
    assert out["ohlc_cell_totals"]["CONFLICT"] == 24
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False


def test_c27_missing_source_pair_unresolved_not_two_source():
    # Only sina-tx compared (baostock BLOCKED): summary must stay
    # UNRESOLVED with explicit missing pairs, never a two-source
    # PENDING claim.
    pairs = _all_pairs()[:1]
    out = xs.summarize_stock_three_source_sample(
        "CN_SZ:000001", pairs, expected_sources=SOURCES)
    assert out["result_status"] == "UNRESOLVED"
    assert out["pairs_compared"] == 1
    assert len(out["missing_pairs"]) == 2
    assert "SOURCE_PAIR_MISSING" in out["blockers"]
    assert out["verified_count"] == 0


def test_c27_missing_dates_unresolved():
    out = xs.summarize_stock_three_source_sample(
        "CN_SZ:000001", _all_pairs(bs=_rows(skip_last=True)),
        expected_sources=SOURCES)
    assert out["result_status"] == "UNRESOLVED"
    assert out["ohlc_cell_totals"]["MISSING"] == 8
    assert out["formal_use_allowed"] is False


def test_c27_forged_verified_pair_rejected():
    pairs = _all_pairs()
    forged = dict(pairs[0], result_status="VERIFIED",
                  verified_count=1, formal_use_allowed=True)
    with pytest.raises(ValueError):
        xs.summarize_stock_three_source_sample(
            "CN_SZ:000001", [forged] + pairs[1:],
            expected_sources=SOURCES)
    # Even a PENDING label with verified_count smuggled in fails.
    smuggled = dict(pairs[0], verified_count=3)
    with pytest.raises(ValueError):
        xs.summarize_stock_three_source_sample(
            "CN_SZ:000001", [smuggled] + pairs[1:],
            expected_sources=SOURCES)


def test_c27_input_contract_fail_closed():
    pairs = _all_pairs()
    with pytest.raises(ValueError):  # duplicate pair
        xs.summarize_stock_three_source_sample(
            "CN_SZ:000001", pairs + [pairs[0]],
            expected_sources=SOURCES)
    with pytest.raises(ValueError):  # unexpected source
        xs.summarize_stock_three_source_sample(
            "CN_SZ:000001",
            [_pair(_rows(), _rows(), "akshare_sina", "tushare")],
            expected_sources=SOURCES)
    with pytest.raises(ValueError):  # not exactly 3 sources
        xs.summarize_stock_three_source_sample(
            "CN_SZ:000001", pairs,
            expected_sources=("akshare_sina", "akshare_tx"))
    with pytest.raises(ValueError):  # empty subject
        xs.summarize_stock_three_source_sample(
            "", pairs, expected_sources=SOURCES)
    with pytest.raises(ValueError):  # wrong domain
        xs.summarize_stock_three_source_sample(
            "CN_SZ:000001",
            [dict(pairs[0], data_domain="INDEX_DAILY")],
            expected_sources=SOURCES)
    # No pairs at all: UNRESOLVED, never PENDING on zero evidence.
    out = xs.summarize_stock_three_source_sample(
        "CN_SZ:000001", [], expected_sources=SOURCES)
    assert out["result_status"] == "UNRESOLVED"
    assert out["pairs_compared"] == 0
    assert len(out["missing_pairs"]) == 3


def test_c27_catalog_unchanged_stock_sources_seeded_prior():
    # No new lineage record / seed this round: catalog stays 26,
    # the three stock sources keep UNVERIFIED/UNKNOWN.
    assert len(xs.SOURCE_LINEAGE) == 26
    recs = {r["provider_id"]: r for r in xs.SOURCE_LINEAGE}
    for pid in SOURCES:
        assert recs[pid]["data_domain"] == "STOCK_DAILY", pid
        assert recs[pid]["authorization_status"] == \
            "UNVERIFIED", pid
        assert recs[pid]["independence_status"] == "UNKNOWN", pid
