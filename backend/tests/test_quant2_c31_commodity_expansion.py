"""C31 commodity expansion: multi-subject batch summary.

C20 compared SHFE AU/RB/CU and C21 CZCE SR / INE SC / GFEX SI
(sina main-continuous vs exchange-official max-open-interest
contract, 2 days each; DCE BLOCKED anti-bot). C31 expands to
new varieties (SHFE:AG silver, CZCE:MA methanol, INE:NR TSR20
rubber, GFEX:LC lithium carbonate, 3 days) and adds
summarize_commodity_multi_subject_sample, the batch summary
the commodity domain lacked (stock C27 / ETF C28 / NAV C29 /
index C30 already had one): one conflicted subject is never
masked by agreeing subjects, a BLOCKED subject (incl. DCE) is
never dropped so survivors can claim batch agreement, the
exchange official is bound by subject prefix, the
eastmoney adjusted-continuous basis is refused, and no input
can raise the summary above PENDING_VERIFICATION
(verified_count 0, formal False always; sina republication
agreement is not independence and not a rollover rule).
Probe evidence: docs/quant/d02/evidence/c31/ (counts/hashes/
classification only). Lineage catalog unchanged (26; commodity
seven registered, no new seed this round).
"""
from decimal import Decimal

import pytest

from app.quant2.services import cross_source_service as xs

SUBJECTS = ("SHFE:AG", "CZCE:MA", "INE:NR", "GFEX:LC")
OFFICIAL = {"SHFE:AG": "akshare_shfe_daily",
            "CZCE:MA": "akshare_czce_daily",
            "INE:NR": "akshare_ine_daily",
            "GFEX:LC": "akshare_gfex_daily",
            "DCE:M": "akshare_dce_daily"}
TICK = {"SHFE:AG": Decimal("1"), "CZCE:MA": Decimal("1"),
        "INE:NR": Decimal("5"), "GFEX:LC": Decimal("50"),
        "DCE:M": Decimal("1")}


def _rows(offset=0.0, days=3, skip_last=False):
    out = []
    for i in range(days):
        if skip_last and i == days - 1:
            continue
        base = 5000.0 + i * 10 + offset
        out.append({"trade_date": f"2026-12-{23 + i:02d}",
                    "open": base, "high": base + 5,
                    "low": base - 5, "close": base + 2,
                    "volume": 1000, "amount": 10000,
                    "open_interest": 2000})
    return out


def _pair(subject, sina=None, official=None, **kw):
    return xs.compare_commodity_daily_sample(
        _rows() if sina is None else sina,
        _rows() if official is None else official,
        left_source="akshare_sina_futures_main",
        right_source=OFFICIAL[subject],
        price_tolerance=TICK[subject],
        left_basis="MAIN_CONTRACT_SPLICED",
        right_basis="SINGLE_CONTRACT", **kw)


def _all_pairs(**overrides):
    return {s: overrides.get(s, _pair(s)) for s in SUBJECTS}


def test_c31_all_agree_caps_at_pending():
    out = xs.summarize_commodity_multi_subject_sample(
        SUBJECTS, _all_pairs())
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    assert out["subjects_compared"] == 4
    assert out["missing_subjects"] == []
    # 4 subjects x 3 days x 4 OHLC fields, all exact
    assert out["ohlc_cell_totals"] == {
        "EXACT": 48, "WITHIN_TOLERANCE": 0,
        "CONFLICT": 0, "MISSING": 0}
    for blocker in ("AUTHORIZATION_UNVERIFIED",
                    "REVISION_POLICY_UNKNOWN",
                    "BASIS_MISMATCH",
                    "ROLLOVER_EVIDENCE_MISSING",
                    "INDEPENDENCE_UNKNOWN",
                    "VOLUME_UNIT_UNVERIFIED",
                    "AMOUNT_UNIT_UNVERIFIED",
                    "OPEN_INTEREST_UNIT_UNVERIFIED"):
        assert blocker in out["blockers"]


def test_c31_within_tick_tolerance_never_exact():
    # A half-tick diff is WITHIN_TOLERANCE, never EXACT; a
    # diff beyond the per-product tick is CONFLICT (tick
    # tolerance is per variety: NR 5, LC 50, AG/MA 1).
    pairs = _all_pairs(**{
        "INE:NR": _pair("INE:NR", official=_rows(offset=2.5))})
    out = xs.summarize_commodity_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["ohlc_cell_totals"]["EXACT"] == 36
    assert out["ohlc_cell_totals"]["WITHIN_TOLERANCE"] == 12
    assert out["ohlc_cell_totals"]["CONFLICT"] == 0


def test_c31_conflict_not_masked_by_agreeing_subjects():
    pairs = _all_pairs(**{
        "GFEX:LC": _pair("GFEX:LC",
                         official=_rows(offset=100.0))})
    out = xs.summarize_commodity_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "CONFLICTED"
    assert out["subject_statuses"]["GFEX:LC"] == "CONFLICTED"
    assert out["ohlc_cell_totals"]["CONFLICT"] == 12
    assert out["verified_count"] == 0


def test_c31_blocked_subject_not_dropped():
    pairs = _all_pairs()
    pairs["CZCE:MA"] = None  # source BLOCKED for subject
    out = xs.summarize_commodity_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "UNRESOLVED"
    assert out["missing_subjects"] == ["CZCE:MA"]
    assert out["subject_statuses"]["CZCE:MA"] == "MISSING_PAIR"
    assert "SUBJECT_PAIR_MISSING" in out["blockers"]
    # Survivors' cells still counted, batch not upgraded.
    assert out["ohlc_cell_totals"]["EXACT"] == 36
    # Absent key behaves the same as explicit None.
    del pairs["CZCE:MA"]
    out2 = xs.summarize_commodity_multi_subject_sample(
        SUBJECTS, pairs)
    assert out2["result_status"] == "UNRESOLVED"
    assert out2["missing_subjects"] == ["CZCE:MA"]
    # DCE (anti-bot BLOCKED since C21) is carried the same
    # way: bindable as expected subject, missing pair explicit.
    out3 = xs.summarize_commodity_multi_subject_sample(
        SUBJECTS + ("DCE:M",), _all_pairs())
    assert out3["result_status"] == "UNRESOLVED"
    assert out3["missing_subjects"] == ["DCE:M"]


def test_c31_missing_day_unresolved():
    pairs = _all_pairs(**{
        "SHFE:AG": _pair("SHFE:AG",
                         official=_rows(skip_last=True))})
    out = xs.summarize_commodity_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "UNRESOLVED"
    assert out["ohlc_cell_totals"]["MISSING"] == 4


def test_c31_forged_verified_and_wrong_official_rejected():
    forged = _pair("SHFE:AG")
    forged["result_status"] = "VERIFIED"
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"SHFE:AG": forged}))
    forged2 = _pair("SHFE:AG")
    forged2["verified_count"] = 1
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"SHFE:AG": forged2}))
    forged3 = _pair("SHFE:AG")
    forged3["formal_use_allowed"] = True
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"SHFE:AG": forged3}))
    # SHFE subject paired with the CZCE official: contract
    # violation, refused even though both are exchange
    # officials.
    wrong = xs.compare_commodity_daily_sample(
        _rows(), _rows(),
        left_source="akshare_sina_futures_main",
        right_source="akshare_czce_daily",
        price_tolerance=Decimal("1"),
        left_basis="MAIN_CONTRACT_SPLICED",
        right_basis="SINGLE_CONTRACT")
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"SHFE:AG": wrong}))
    # Eastmoney adjusted-continuous pair is not this batch,
    # even against the right exchange official.
    adjusted = xs.compare_commodity_daily_sample(
        _rows(), _rows(),
        left_source="akshare_em_futures",
        right_source="akshare_shfe_daily",
        price_tolerance=Decimal("1"),
        left_basis="MAIN_CONTRACT_ADJUSTED",
        right_basis="SINGLE_CONTRACT")
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"SHFE:AG": adjusted}))
    # Spliced-vs-spliced (no single-contract side) likewise.
    spliced = _pair("SHFE:AG")
    spliced["right_basis"] = "MAIN_CONTRACT_SPLICED"
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"SHFE:AG": spliced}))
    # Missing/non-positive tick tolerance fails closed.
    notol = _pair("SHFE:AG")
    notol["price_tolerance"] = None
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"SHFE:AG": notol}))


def test_c31_input_contract_fail_closed_and_catalog():
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample((), {})
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            ("SHFE:AG", "SHFE:AG"), {})
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            ("CN_SHFE:AG",), {})
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            ("SHFE:ag",), {})
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            SUBJECTS, {"SHFE:CU": _pair("SHFE:AG")})
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            SUBJECTS, {"SHFE:AG": "not-a-dict"})
    wrong_domain = _pair("SHFE:AG")
    wrong_domain["data_domain"] = "INDEX_DAILY"
    with pytest.raises(ValueError):
        xs.summarize_commodity_multi_subject_sample(
            SUBJECTS, _all_pairs(**{"SHFE:AG": wrong_domain}))
    # Zero compared subjects: UNRESOLVED, never agreement.
    out = xs.summarize_commodity_multi_subject_sample(
        SUBJECTS, {})
    assert out["result_status"] == "UNRESOLVED"
    assert out["subjects_compared"] == 0
    assert out["missing_subjects"] == list(SUBJECTS)
    # Catalog unchanged; commodity seven stays
    # UNVERIFIED/UNKNOWN (DCE BLOCKED record included).
    catalog = xs.SOURCE_LINEAGE
    assert len(catalog) == 26
    by_id = {e["provider_id"]: e for e in catalog}
    for pid in ("akshare_sina_futures_main",
                "akshare_em_futures", "akshare_shfe_daily",
                "akshare_dce_daily", "akshare_czce_daily",
                "akshare_ine_daily", "akshare_gfex_daily"):
        assert by_id[pid]["authorization_status"] == "UNVERIFIED"
        assert by_id[pid]["independence_status"] == "UNKNOWN"
        assert by_id[pid]["data_domain"] == "COMMODITY"
