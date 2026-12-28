"""C32 ETF tencent-vs-sina completion batch summary.

C28's eastmoney-vs-sina batch for 510500/511010/513100 stayed
UNRESOLVED: eastmoney push2 rate-limited the PC egress IP, and
the next-day retry (C32, 2026-12-28) was rate-limited again on
the first call; the fundf10 holdings/fee fallback also failed
(SSL EOF). Tencent ETF daily (stock_zh_a_hist_tx, adjust="")
vs sina completed the cross-source reconciliation for the same
three subjects: last 60 common dates x 4 OHLC = 720/720 EXACT
PENDING. summarize_etf_tx_sina_multi_subject_sample aggregates
that pair only: an eastmoney pair result is rejected so the
UNRESOLVED eastmoney batch can never be relabelled completed,
a BLOCKED subject is never dropped, agreement caps at
PENDING_VERIFICATION, and SOURCE_LINEAGE_UNREGISTERED is always
recorded (akshare_tx_etf has no lineage record / owner
admission; probe evidence only). verified_count 0, formal
False always. Probe evidence: docs/quant/d02/evidence/c32/
(counts/hashes/classification only). Lineage catalog unchanged
(26; no seed this round, business DB unwritten).
"""
import pytest

from app.quant2.services import cross_source_service as xs

SUBJECTS = ("CN_SH:510500", "CN_SH:511010", "CN_SH:513100")


def _rows(offset=0.0, days=3, skip_last=False):
    out = []
    for i in range(days):
        if skip_last and i == days - 1:
            continue
        base = 2.0 + i * 0.1 + offset
        out.append({"trade_date": f"2026-12-{21 + i:02d}",
                    "open": base, "high": base + 0.05,
                    "low": base - 0.05, "close": base + 0.02,
                    "volume": 1000, "amount": 10000})
    return out


def _pair(tx=None, sina=None):
    return xs.compare_etf_daily_sample(
        _rows() if tx is None else tx,
        _rows() if sina is None else sina,
        left_source="akshare_tx_etf",
        right_source="akshare_sina_etf",
        left_adjustment="NONE", right_adjustment="UNKNOWN")


def _all_pairs(**overrides):
    return {s: overrides.get(s, _pair()) for s in SUBJECTS}


def test_c32_all_agree_caps_at_pending():
    out = xs.summarize_etf_tx_sina_multi_subject_sample(
        SUBJECTS, _all_pairs())
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    assert out["subjects_compared"] == 3
    assert out["missing_subjects"] == []
    # 3 subjects x 3 days x 4 OHLC fields, all exact
    assert out["ohlc_cell_totals"] == {
        "EXACT": 36, "WITHIN_TOLERANCE": 0,
        "CONFLICT": 0, "MISSING": 0}
    assert "SOURCE_LINEAGE_UNREGISTERED" in out["blockers"]
    assert "ADJUSTMENT_BASIS_UNVERIFIED" in out["blockers"]
    assert "INDEPENDENCE_UNKNOWN" in out["blockers"]
    assert "VOLUME_UNIT_UNVERIFIED" in out["blockers"]
    assert "AMOUNT_UNIT_UNVERIFIED" in out["blockers"]


def test_c32_within_tolerance_never_exact():
    # Half-tick (0.005) tencent rounding: WITHIN_TOLERANCE,
    # never EXACT (non-zero difference is not exact agreement).
    pairs = _all_pairs(**{"CN_SH:510500": _pair(
        tx=_rows(offset=0.005))})
    out = xs.summarize_etf_tx_sina_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["ohlc_cell_totals"]["EXACT"] == 24
    assert out["ohlc_cell_totals"]["WITHIN_TOLERANCE"] == 12
    assert out["ohlc_cell_totals"]["CONFLICT"] == 0
    assert out["verified_count"] == 0


def test_c32_conflict_not_masked_by_agreeing_subjects():
    pairs = _all_pairs(**{"CN_SH:513100": _pair(
        sina=_rows(offset=0.5))})
    out = xs.summarize_etf_tx_sina_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "CONFLICTED"
    assert out["subject_statuses"]["CN_SH:513100"] == "CONFLICTED"
    assert out["ohlc_cell_totals"]["CONFLICT"] == 12
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False


def test_c32_blocked_subject_not_dropped():
    pairs = _all_pairs()
    pairs["CN_SH:511010"] = None
    out = xs.summarize_etf_tx_sina_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "UNRESOLVED"
    assert out["missing_subjects"] == ["CN_SH:511010"]
    assert out["subject_statuses"]["CN_SH:511010"] == "MISSING_PAIR"
    assert "SUBJECT_PAIR_MISSING" in out["blockers"]
    assert "SOURCE_LINEAGE_UNREGISTERED" in out["blockers"]
    assert out["subjects_compared"] == 2
    del pairs["CN_SH:511010"]
    out2 = xs.summarize_etf_tx_sina_multi_subject_sample(
        SUBJECTS, pairs)
    assert out2["result_status"] == "UNRESOLVED"
    assert out2["missing_subjects"] == ["CN_SH:511010"]


def test_c32_missing_dates_unresolved():
    pairs = _all_pairs(**{"CN_SH:510500": _pair(
        sina=_rows(skip_last=True))})
    out = xs.summarize_etf_tx_sina_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "UNRESOLVED"
    assert out["ohlc_cell_totals"]["MISSING"] == 4
    assert out["verified_count"] == 0


def test_c32_forged_verified_and_eastmoney_pair_rejected():
    forged = _pair()
    forged["result_status"] = "VERIFIED"
    with pytest.raises(ValueError):
        xs.summarize_etf_tx_sina_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CN_SH:510500": forged}))
    forged2 = _pair()
    forged2["verified_count"] = 1
    with pytest.raises(ValueError):
        xs.summarize_etf_tx_sina_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CN_SH:510500": forged2}))
    forged3 = _pair()
    forged3["formal_use_allowed"] = True
    with pytest.raises(ValueError):
        xs.summarize_etf_tx_sina_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CN_SH:510500": forged3}))
    # An eastmoney-vs-sina pair result must not complete this
    # batch, and vice versa: the two batches stay distinct.
    em_pair = xs.compare_etf_daily_sample(
        _rows(), _rows(), left_source="akshare_em_etf",
        right_source="akshare_sina_etf",
        left_adjustment="NONE", right_adjustment="UNKNOWN")
    with pytest.raises(ValueError):
        xs.summarize_etf_tx_sina_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CN_SH:510500": em_pair}))
    with pytest.raises(ValueError):
        xs.summarize_etf_multi_subject_sample(
            SUBJECTS, _all_pairs())


def test_c32_input_contract_fail_closed_and_catalog():
    with pytest.raises(ValueError):
        xs.summarize_etf_tx_sina_multi_subject_sample([], {})
    with pytest.raises(ValueError):
        xs.summarize_etf_tx_sina_multi_subject_sample(
            ("CN_SH:510500", "CN_SH:510500"), {})
    with pytest.raises(ValueError):
        xs.summarize_etf_tx_sina_multi_subject_sample(
            ("510500",), {})
    with pytest.raises(ValueError):
        xs.summarize_etf_tx_sina_multi_subject_sample(SUBJECTS, [])
    with pytest.raises(ValueError):  # unexpected subject
        xs.summarize_etf_tx_sina_multi_subject_sample(
            SUBJECTS, {**_all_pairs(), "CN_SZ:159915": _pair()})
    stock_pair = xs.compare_stock_daily_sample(
        _rows(), _rows(), left_source="akshare_tx_etf",
        right_source="akshare_sina_etf")
    with pytest.raises(ValueError):  # non-ETF domain
        xs.summarize_etf_tx_sina_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CN_SH:510500": stock_pair}))
    # zero pairs compared: UNRESOLVED, never PENDING
    out = xs.summarize_etf_tx_sina_multi_subject_sample(
        SUBJECTS, {})
    assert out["result_status"] == "UNRESOLVED"
    assert out["subjects_compared"] == 0
    assert len(out["missing_subjects"]) == 3
    # catalog unchanged: tencent ETF is probe-only, unregistered
    assert len(xs.SOURCE_LINEAGE) == 26
    etf = {r["provider_id"]: r for r in xs.SOURCE_LINEAGE
           if r["data_domain"] == "ETF_DAILY"}
    assert set(etf) == {"akshare_em_etf", "akshare_sina_etf"}
    assert "akshare_tx_etf" not in {
        r["provider_id"] for r in xs.SOURCE_LINEAGE}
    for rec in etf.values():
        assert rec["authorization_status"] == "UNVERIFIED"
        assert rec["independence_status"] == "UNKNOWN"
        assert not rec.get("formal_use_allowed")
