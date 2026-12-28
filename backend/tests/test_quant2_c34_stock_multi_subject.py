"""C34 stock new-tier expansion: multi-subject batch summary.

C22/C27 covered sh600519 / sz000001 / sz300750 (main board +
ChiNext) with per-subject three-source summaries only; the
stock domain had no batch summary unlike index/ETF/commodity/
NAV. C34 adds summarize_stock_multi_subject_sample and probes
new tiers (STAR sh688981, BSE bj920819) sina/tencent/baostock.
A board a source does not cover stays UNRESOLVED -- never
dropped so survivors claim batch agreement -- and no input
can raise the batch above PENDING_VERIFICATION
(verified_count 0, formal False always). Probe evidence:
docs/quant/d02/evidence/c34/ (counts/hashes/classification
only). Lineage catalog unchanged (26; business DB 23 seeded
prior rounds, no new seed this round).
"""
import pytest

from app.quant2.services import cross_source_service as xs

SOURCES = ("akshare_sina", "akshare_tx", "baostock")
SUBJECTS = ("CN_SH:688981", "CN_BJ:920819")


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


def _summary(subject, sina=None, tx=None, bs=None):
    sina = _rows() if sina is None else sina
    tx = _rows() if tx is None else tx
    bs = _rows() if bs is None else bs
    pairs = [
        xs.compare_stock_daily_sample(
            sina, tx, left_source="akshare_sina",
            right_source="akshare_tx", left_adjustment="NONE",
            right_adjustment="NONE"),
        xs.compare_stock_daily_sample(
            sina, bs, left_source="akshare_sina",
            right_source="baostock", left_adjustment="NONE",
            right_adjustment="NONE"),
        xs.compare_stock_daily_sample(
            tx, bs, left_source="akshare_tx",
            right_source="baostock", left_adjustment="NONE",
            right_adjustment="NONE"),
    ]
    return xs.summarize_stock_three_source_sample(
        subject, pairs, expected_sources=SOURCES)


def _batch(summaries, subjects=SUBJECTS):
    return xs.summarize_stock_multi_subject_sample(
        subjects, summaries, expected_sources=SOURCES)


def test_c34_all_agree_caps_at_pending():
    out = _batch({s: _summary(s) for s in SUBJECTS})
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    assert out["subjects_compared"] == 2
    assert out["missing_subjects"] == []
    # 2 subjects x 3 pairs x 3 days x 4 OHLC fields, all exact
    assert out["ohlc_cell_totals"] == {
        "EXACT": 72, "WITHIN_TOLERANCE": 0,
        "CONFLICT": 0, "MISSING": 0}
    assert "INDEPENDENCE_UNKNOWN" in out["blockers"]


def test_c34_conflict_not_masked_by_agreeing_subject():
    out = _batch({
        SUBJECTS[0]: _summary(SUBJECTS[0]),
        SUBJECTS[1]: _summary(SUBJECTS[1], bs=_rows(offset=5.0)),
    })
    assert out["result_status"] == "CONFLICTED"
    assert out["ohlc_cell_totals"]["CONFLICT"] == 24
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False


def test_c34_blocked_subject_not_dropped():
    # BSE subject absent (source does not cover the board) or
    # explicitly None: batch stays UNRESOLVED, never a
    # single-subject PENDING claim.
    for summaries in (
            {SUBJECTS[0]: _summary(SUBJECTS[0])},
            {SUBJECTS[0]: _summary(SUBJECTS[0]),
             SUBJECTS[1]: None}):
        out = _batch(summaries)
        assert out["result_status"] == "UNRESOLVED"
        assert out["missing_subjects"] == [SUBJECTS[1]]
        assert out["subject_statuses"][SUBJECTS[1]] == \
            "MISSING_SUMMARY"
        assert "SUBJECT_SUMMARY_MISSING" in out["blockers"]
        assert out["verified_count"] == 0


def test_c34_unresolved_subject_propagates():
    out = _batch({
        SUBJECTS[0]: _summary(SUBJECTS[0]),
        SUBJECTS[1]: _summary(SUBJECTS[1],
                              bs=_rows(skip_last=True)),
    })
    assert out["result_status"] == "UNRESOLVED"
    assert out["ohlc_cell_totals"]["MISSING"] == 8
    assert out["formal_use_allowed"] is False


def test_c34_forged_or_mismatched_summary_rejected():
    good = _summary(SUBJECTS[0])
    forged = dict(good, result_status="VERIFIED",
                  verified_count=1, formal_use_allowed=True)
    with pytest.raises(ValueError):
        _batch({SUBJECTS[0]: forged,
                SUBJECTS[1]: _summary(SUBJECTS[1])})
    # Summary naming a different subject under this key.
    with pytest.raises(ValueError):
        _batch({SUBJECTS[0]: _summary(SUBJECTS[1]),
                SUBJECTS[1]: _summary(SUBJECTS[1])})
    # Source set not exactly the expected three.
    with pytest.raises(ValueError):
        _batch({SUBJECTS[0]: dict(
                    good, sources=["akshare_sina",
                                   "akshare_tx", "tushare"]),
                SUBJECTS[1]: _summary(SUBJECTS[1])})
    # PENDING label with missing pairs is inconsistent.
    with pytest.raises(ValueError):
        _batch({SUBJECTS[0]: dict(
                    good, missing_pairs=[["akshare_sina",
                                          "baostock"]]),
                SUBJECTS[1]: _summary(SUBJECTS[1])})


def test_c34_input_contract_fail_closed():
    summaries = {s: _summary(s) for s in SUBJECTS}
    with pytest.raises(ValueError):  # duplicate subject
        _batch(summaries, subjects=(SUBJECTS[0], SUBJECTS[0]))
    with pytest.raises(ValueError):  # malformed subject id
        _batch(summaries, subjects=("688981", SUBJECTS[1]))
    with pytest.raises(ValueError):  # unexpected subject
        _batch(dict(summaries,
                    **{"CN_SZ:000001": _summary("CN_SZ:000001")}))
    with pytest.raises(ValueError):  # not exactly 3 sources
        xs.summarize_stock_multi_subject_sample(
            SUBJECTS, summaries,
            expected_sources=("akshare_sina", "akshare_tx"))
    with pytest.raises(ValueError):  # wrong domain
        _batch({SUBJECTS[0]: dict(summaries[SUBJECTS[0]],
                                  data_domain="INDEX_DAILY"),
                SUBJECTS[1]: summaries[SUBJECTS[1]]})
    # Zero subjects / zero summaries: never PENDING on no
    # evidence (empty expected list is malformed input).
    with pytest.raises(ValueError):
        _batch({}, subjects=())
    out = _batch({})
    assert out["result_status"] == "UNRESOLVED"
    assert out["subjects_compared"] == 0
    assert out["missing_subjects"] == list(SUBJECTS)


def test_c34_catalog_unchanged_stock_sources_seeded_prior():
    # No new lineage record / seed this round: catalog stays
    # 26, the three stock sources keep UNVERIFIED/UNKNOWN.
    assert len(xs.SOURCE_LINEAGE) == 26
    recs = {r["provider_id"]: r for r in xs.SOURCE_LINEAGE}
    for pid in SOURCES:
        assert recs[pid]["data_domain"] == "STOCK_DAILY", pid
        assert recs[pid]["authorization_status"] == \
            "UNVERIFIED", pid
        assert recs[pid]["independence_status"] == "UNKNOWN", pid
