"""C28 ETF expansion: multi-subject batch summary.

C19 covered 510300/159915 x 60 days (eastmoney vs sina); 510500
was BLOCKED by the eastmoney push2 rate limit. C28 completes
510500 and expands strata to a bond ETF (511010) and a
cross-border ETF (513100), aggregated by
summarize_etf_multi_subject_sample: one conflicted subject is
never masked by agreeing subjects, a BLOCKED subject is never
dropped so survivors can claim batch agreement, and no input
can raise the summary above PENDING_VERIFICATION
(verified_count 0, formal False always).
Probe evidence: docs/quant/d02/evidence/c28/ (counts/hashes/
classification only). Lineage catalog unchanged (26; ETF pair
seeded in business DB in prior rounds, no new seed this round).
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


def _pair(em=None, sina=None):
    return xs.compare_etf_daily_sample(
        _rows() if em is None else em,
        _rows() if sina is None else sina,
        left_source="akshare_em_etf",
        right_source="akshare_sina_etf",
        left_adjustment="NONE", right_adjustment="UNKNOWN")


def _all_pairs(**overrides):
    return {s: overrides.get(s, _pair()) for s in SUBJECTS}


def test_c28_all_agree_caps_at_pending():
    out = xs.summarize_etf_multi_subject_sample(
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
    assert "ADJUSTMENT_BASIS_UNVERIFIED" in out["blockers"]
    assert "INDEPENDENCE_UNKNOWN" in out["blockers"]
    assert "VOLUME_UNIT_UNVERIFIED" in out["blockers"]


def test_c28_one_conflict_subject_not_masked():
    pairs = _all_pairs(**{"CN_SH:513100": _pair(
        sina=_rows(offset=0.5))})
    out = xs.summarize_etf_multi_subject_sample(SUBJECTS, pairs)
    assert out["result_status"] == "CONFLICTED"
    assert out["subject_statuses"]["CN_SH:513100"] == "CONFLICTED"
    assert out["ohlc_cell_totals"]["CONFLICT"] == 12
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False


def test_c28_blocked_subject_unresolved_not_dropped():
    # eastmoney rate-limited on 513100: pair absent. The two
    # agreeing subjects must not claim batch agreement.
    pairs = _all_pairs()
    pairs["CN_SH:513100"] = None
    out = xs.summarize_etf_multi_subject_sample(SUBJECTS, pairs)
    assert out["result_status"] == "UNRESOLVED"
    assert out["missing_subjects"] == ["CN_SH:513100"]
    assert out["subject_statuses"]["CN_SH:513100"] == "MISSING_PAIR"
    assert "SUBJECT_PAIR_MISSING" in out["blockers"]
    assert out["subjects_compared"] == 2
    # absent key behaves identically to explicit None
    del pairs["CN_SH:513100"]
    out2 = xs.summarize_etf_multi_subject_sample(SUBJECTS, pairs)
    assert out2["result_status"] == "UNRESOLVED"
    assert out2["missing_subjects"] == ["CN_SH:513100"]


def test_c28_missing_dates_unresolved():
    pairs = _all_pairs(**{"CN_SH:511010": _pair(
        sina=_rows(skip_last=True))})
    out = xs.summarize_etf_multi_subject_sample(SUBJECTS, pairs)
    assert out["result_status"] == "UNRESOLVED"
    assert out["ohlc_cell_totals"]["MISSING"] == 4
    assert out["verified_count"] == 0


def test_c28_forged_verified_pair_rejected():
    forged = _pair()
    forged["result_status"] = "VERIFIED"
    with pytest.raises(ValueError):
        xs.summarize_etf_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CN_SH:510500": forged}))
    forged2 = _pair()
    forged2["verified_count"] = 1
    with pytest.raises(ValueError):
        xs.summarize_etf_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CN_SH:510500": forged2}))
    forged3 = _pair()
    forged3["formal_use_allowed"] = True
    with pytest.raises(ValueError):
        xs.summarize_etf_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CN_SH:510500": forged3}))


def test_c28_input_contract_fail_closed():
    with pytest.raises(ValueError):
        xs.summarize_etf_multi_subject_sample([], {})
    with pytest.raises(ValueError):
        xs.summarize_etf_multi_subject_sample(
            ("CN_SH:510500", "CN_SH:510500"), {})
    with pytest.raises(ValueError):
        xs.summarize_etf_multi_subject_sample(("510500",), {})
    with pytest.raises(ValueError):
        xs.summarize_etf_multi_subject_sample(SUBJECTS, [])
    with pytest.raises(ValueError):  # unexpected subject
        xs.summarize_etf_multi_subject_sample(
            SUBJECTS, {**_all_pairs(), "CN_SZ:159915": _pair()})
    wrong_sources = xs.compare_etf_daily_sample(
        _rows(), _rows(), left_source="akshare_em",
        right_source="akshare_sina_etf")
    with pytest.raises(ValueError):  # unregistered pair sources
        xs.summarize_etf_multi_subject_sample(
            SUBJECTS,
            _all_pairs(**{"CN_SH:510500": wrong_sources}))
    stock_pair = xs.compare_stock_daily_sample(
        _rows(), _rows(), left_source="akshare_em_etf",
        right_source="akshare_sina_etf")
    with pytest.raises(ValueError):  # non-ETF domain
        xs.summarize_etf_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CN_SH:510500": stock_pair}))
    # zero pairs compared: UNRESOLVED, never PENDING
    out = xs.summarize_etf_multi_subject_sample(SUBJECTS, {})
    assert out["result_status"] == "UNRESOLVED"
    assert out["subjects_compared"] == 0
    assert len(out["missing_subjects"]) == 3


def test_c28_catalog_unchanged_etf_pair_registered():
    assert len(xs.SOURCE_LINEAGE) == 26
    etf = {r["provider_id"]: r for r in xs.SOURCE_LINEAGE
           if r["data_domain"] == "ETF_DAILY"}
    assert set(etf) == {"akshare_em_etf", "akshare_sina_etf"}
    for rec in etf.values():
        assert rec["authorization_status"] == "UNVERIFIED"
        assert rec["independence_status"] == "UNKNOWN"
        assert not rec.get("formal_use_allowed")
