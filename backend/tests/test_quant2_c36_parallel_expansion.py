"""C36 parallel expansion merge: index new subjects + blocked
commodity/stock domains.

Parallel probes (2026-12-28): index domain succeeded from the
VM egress (CSI:000010 SSE 180 / CSI:000903 CSI 100 /
SZSE:399673 ChiNext 50, 60 days x 4 OHLC = 720 cells,
EXACT 87 / WITHIN_TOLERANCE 633 / CONFLICT 0 / MISSING 0,
window 2026-09-28 -> 2026-12-25); commodity (AL/TA/BC/PS)
and stock (601318/002594/300124) probes were BLOCKED when
the PC SSH session dropped mid-run -- no cells, no result
files, scripts left in an isolated PC directory for resume.
This round reuses the existing pure batch summaries only
(no new function): the index batch caps at
PENDING_VERIFICATION, and the two BLOCKED domains aggregate
to UNRESOLVED with every subject explicitly missing, never
dropped so a partial round can claim agreement.
verified_count 0 and formal False always (sina is licensed
redistribution per C18; agreement is not independence).
Evidence: docs/quant/d02/evidence/c36/ (counts/hashes/
classification only). Lineage catalog unchanged (26).
"""
import pytest

from app.quant2.services import cross_source_service as xs

SUBJECTS = ("CSI:000010", "CSI:000903", "SZSE:399673")
PUBLISHER = {"CSI:000010": "akshare_csindex",
             "CSI:000903": "akshare_csindex",
             "SZSE:399673": "akshare_cni"}
COMMODITY_SUBJECTS = ("SHFE:AL", "CZCE:TA", "INE:BC",
                      "GFEX:PS")
STOCK_SUBJECTS = ("CN_SH:601318", "CN_SZ:002594",
                  "CN_SZ:300124")
STOCK_SOURCES = ("akshare_sina", "akshare_tx", "baostock")


def _rows(offset=0.0, days=3):
    out = []
    for i in range(days):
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


def test_c36_index_new_subjects_cap_at_pending():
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


def test_c36_within_tolerance_never_exact():
    # Probe max diff on the csindex pairs was 0.005 (publisher
    # 2dp vs sina 3dp): WITHIN_TOLERANCE, never EXACT.
    pairs = _all_pairs(**{
        "CSI:000010": _pair("CSI:000010",
                            official=_rows(offset=0.005))})
    out = xs.summarize_index_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["ohlc_cell_totals"]["EXACT"] == 24
    assert out["ohlc_cell_totals"]["WITHIN_TOLERANCE"] == 12
    assert out["ohlc_cell_totals"]["CONFLICT"] == 0


def test_c36_conflict_not_masked_by_agreeing_subjects():
    pairs = _all_pairs(**{
        "SZSE:399673": _pair("SZSE:399673",
                             official=_rows(offset=1.0))})
    out = xs.summarize_index_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "CONFLICTED"
    assert out["subject_statuses"]["SZSE:399673"] == \
        "CONFLICTED"
    assert out["ohlc_cell_totals"]["CONFLICT"] == 12
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False


def test_c36_commodity_blocked_domain_unresolved():
    # PC SSH dropped mid-probe: no pair for any subject.
    # Explicit None and absent key behave the same; no subject
    # is dropped and zero cells never read as agreement.
    out = xs.summarize_commodity_multi_subject_sample(
        COMMODITY_SUBJECTS,
        {"SHFE:AL": None, "CZCE:TA": None})
    assert out["result_status"] == "UNRESOLVED"
    assert out["subjects_compared"] == 0
    assert out["missing_subjects"] == list(COMMODITY_SUBJECTS)
    assert set(out["subject_statuses"].values()) == \
        {"MISSING_PAIR"}
    assert out["ohlc_cell_totals"] == {
        "EXACT": 0, "WITHIN_TOLERANCE": 0,
        "CONFLICT": 0, "MISSING": 0}
    assert "SUBJECT_PAIR_MISSING" in out["blockers"]
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False


def test_c36_stock_blocked_domain_unresolved():
    out = xs.summarize_stock_multi_subject_sample(
        STOCK_SUBJECTS, {"CN_SH:601318": None},
        expected_sources=STOCK_SOURCES)
    assert out["result_status"] == "UNRESOLVED"
    assert out["subjects_compared"] == 0
    assert out["missing_subjects"] == list(STOCK_SUBJECTS)
    assert set(out["subject_statuses"].values()) == \
        {"MISSING_SUMMARY"}
    assert out["ohlc_cell_totals"] == {
        "EXACT": 0, "WITHIN_TOLERANCE": 0,
        "CONFLICT": 0, "MISSING": 0}
    assert "SUBJECT_SUMMARY_MISSING" in out["blockers"]
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False


def test_c36_forged_verified_and_wrong_publisher_rejected():
    forged = _pair("CSI:000010")
    forged["result_status"] = "VERIFIED"
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CSI:000010": forged}))
    forged2 = _pair("CSI:000903")
    forged2["verified_count"] = 1
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CSI:000903": forged2}))
    forged3 = _pair("SZSE:399673")
    forged3["formal_use_allowed"] = True
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"SZSE:399673": forged3}))
    # CSI subject paired with the CNI publisher: refused even
    # though both are index sources.
    wrong = xs.compare_index_daily_sample(
        _rows(), _rows(), left_source="akshare_sina_index",
        right_source="akshare_cni")
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"CSI:000010": wrong}))


def test_c36_input_contract_fail_closed_and_catalog():
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample((), {})
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            ("CSI:000010", "CSI:000010"), {})
    with pytest.raises(ValueError):
        xs.summarize_index_multi_subject_sample(
            SUBJECTS, {"CSI:999999": _pair("CSI:000010")})
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            COMMODITY_SUBJECTS, {"SHFE:XX": None})
    with pytest.raises(ValueError):
        xs.summarize_stock_multi_subject_sample(
            STOCK_SUBJECTS, {"CN_SH:999999": None},
            expected_sources=STOCK_SOURCES)
    # Catalog unchanged; index trio stays UNVERIFIED/UNKNOWN.
    catalog = xs.SOURCE_LINEAGE
    assert len(catalog) == 26
    by_id = {e["provider_id"]: e for e in catalog}
    for pid in ("akshare_sina_index", "akshare_csindex",
                "akshare_cni"):
        assert by_id[pid]["authorization_status"] == "UNVERIFIED"
        assert by_id[pid]["independence_status"] == "UNKNOWN"
        assert by_id[pid]["data_domain"] == "INDEX_DAILY"
