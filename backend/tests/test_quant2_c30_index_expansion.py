"""C30 index expansion: multi-subject batch summary.

C17 compared CSI:000300/000905 and SZSE:399001 x 60 days (sina
vs CSI/CNI publisher). C30 expands to new index families
(CSI:000016 SSE 50, CSI:000688 STAR 50, SZSE:399006 ChiNext)
and adds summarize_index_multi_subject_sample, the batch
summary the index domain lacked (stock C27 / ETF C28 / NAV C29
already had one): one conflicted subject is never masked by
agreeing subjects, a BLOCKED subject is never dropped so
survivors can claim batch agreement, the publisher is bound by
subject prefix (CSI: -> csindex, SZSE: -> cni), and no input
can raise the summary above PENDING_VERIFICATION
(verified_count 0, formal False always; sina is licensed
redistribution per C18, so agreement is not independence).
Probe evidence: docs/quant/d02/evidence/c30/ (counts/hashes/
classification only). Lineage catalog unchanged (26; index
trio seeded in business DB in prior rounds, no new seed).
"""
import pytest

from app.quant2.services import cross_source_service as xs

SUBJECTS = ("CSI:000016", "CSI:000688", "SZSE:399006")
PUBLISHER = {"CSI:000016": "akshare_csindex",
             "CSI:000688": "akshare_csindex",
             "SZSE:399006": "akshare_cni"}


def _rows(offset=0.0, days=3, skip_last=False):
    out = []
    for i in range(days):
        if skip_last and i == days - 1:
            continue
        base = 3000.0 + i * 10 + offset
        out.append({"trade_date": f"2026-12-{21 + i:02d}",
                    "open": base, "high": base + 5,
                    "low": base - 5, "close": base + 2,
                    "volume": 1000, "amount": 10000})
    return out


def _pair(subject, sina=None, official=None):
    return xs.compare_index_daily_sample(
        _rows() if sina is None else sina,
        _rows() if official is None else official,
        left_source="akshare_sina_index",
        right_source=PUBLISHER[subject])


def _all_pairs(**overrides):
    return {s: overrides.get(s, _pair(s)) for s in SUBJECTS}


def test_c30_all_agree_caps_at_pending():
    out = xs.summarize_index_multi_subject_sample(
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
    for blocker in ("AUTHORIZATION_UNVERIFIED",
                    "INDEPENDENCE_UNKNOWN",
                    "REVISION_POLICY_UNKNOWN",
                    "VOLUME_AMOUNT_UNITS_UNKNOWN"):
        assert blocker in out["blockers"]


def test_c30_within_tolerance_never_exact():
    # Publisher rounds to 2dp, sina carries 3dp: a 0.005 diff
    # is WITHIN_TOLERANCE, never EXACT (C17/C30 observation).
    pairs = _all_pairs(**{
        "CSI:000016": _pair("CSI:000016",
                            official=_rows(offset=0.005))})
    out = xs.summarize_index_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["ohlc_cell_totals"]["EXACT"] == 24
    assert out["ohlc_cell_totals"]["WITHIN_TOLERANCE"] == 12
    assert out["ohlc_cell_totals"]["CONFLICT"] == 0


def test_c30_conflict_not_masked_by_agreeing_subjects():
    pairs = _all_pairs(**{
        "SZSE:399006": _pair("SZSE:399006",
                             official=_rows(offset=1.0))})
    out = xs.summarize_index_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "CONFLICTED"
    assert out["subject_statuses"]["SZSE:399006"] == "CONFLICTED"
    assert out["ohlc_cell_totals"]["CONFLICT"] == 12
    assert out["verified_count"] == 0


def test_c30_blocked_subject_not_dropped():
    pairs = _all_pairs()
    pairs["CSI:000688"] = None  # source BLOCKED for subject
    out = xs.summarize_index_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "UNRESOLVED"
    assert out["missing_subjects"] == ["CSI:000688"]
    assert out["subject_statuses"]["CSI:000688"] == \
        "MISSING_PAIR"
    assert "SUBJECT_PAIR_MISSING" in out["blockers"]
    # Survivors' cells still counted, batch not upgraded.
    assert out["ohlc_cell_totals"]["EXACT"] == 24
    # Absent key behaves the same as explicit None.
    del pairs["CSI:000688"]
    out2 = xs.summarize_index_multi_subject_sample(
        SUBJECTS, pairs)
    assert out2["result_status"] == "UNRESOLVED"
    assert out2["missing_subjects"] == ["CSI:000688"]


def test_c30_missing_day_unresolved():
    pairs = _all_pairs(**{
        "CSI:000016": _pair("CSI:000016",
                            official=_rows(skip_last=True))})
    out = xs.summarize_index_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "UNRESOLVED"
    assert out["ohlc_cell_totals"]["MISSING"] == 4


def test_c30_forged_verified_and_wrong_publisher_rejected():
    forged = _pair("CSI:000016")
    forged["result_status"] = "VERIFIED"
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CSI:000016": forged}))
    forged2 = _pair("CSI:000016")
    forged2["verified_count"] = 1
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CSI:000016": forged2}))
    forged3 = _pair("CSI:000016")
    forged3["formal_use_allowed"] = True
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CSI:000016": forged3}))
    # CSI subject paired with the CNI publisher: contract
    # violation, refused even though both are index sources.
    wrong = xs.compare_index_daily_sample(
        _rows(), _rows(), left_source="akshare_sina_index",
        right_source="akshare_cni")
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CSI:000016": wrong}))
    # Two aggregators / same source twice likewise refused.
    same = xs.compare_index_daily_sample(
        _rows(), _rows(), left_source="akshare_sina_index",
        right_source="akshare_sina_index")
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"SZSE:399006": same}))


def test_c30_input_contract_fail_closed_and_catalog():
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample((), {})
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            ("CSI:000016", "CSI:000016"), {})
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            ("CN_SH:000016",), {})
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, {"CSI:999999": _pair("CSI:000016")})
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, {"CSI:000016": "not-a-dict"})
    wrong_domain = _pair("CSI:000016")
    wrong_domain["data_domain"] = "ETF_DAILY"
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CSI:000016": wrong_domain}))
    # Zero compared subjects: UNRESOLVED, never agreement.
    out = xs.summarize_index_multi_subject_sample(SUBJECTS, {})
    assert out["result_status"] == "UNRESOLVED"
    assert out["subjects_compared"] == 0
    assert out["missing_subjects"] == list(SUBJECTS)
    # Catalog unchanged; index trio stays UNVERIFIED/UNKNOWN.
    catalog = xs.SOURCE_LINEAGE
    assert len(catalog) == 26
    by_id = {e["provider_id"]: e for e in catalog}
    for pid in ("akshare_sina_index", "akshare_csindex",
                "akshare_cni"):
        assert by_id[pid]["authorization_status"] == "UNVERIFIED"
        assert by_id[pid]["independence_status"] == "UNKNOWN"
        assert by_id[pid]["data_domain"] == "INDEX_DAILY"
