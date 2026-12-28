"""C35 dividend dual-view expansion: cninfo vs sina cell compare.

C23 only counted rows (600519 cninfo 31 vs sina 32, never cell-
compared); the corporate-action domain had DB-bound comparison
but no pure sample function. C35 adds compare_dividend_sample +
summarize_dividend_multi_subject_sample (registered pair only)
and probes 000001/300750/600519. Blank-vs-zero is MISSING, never
inferred; no input raises above PENDING_VERIFICATION
(verified_count 0, formal False; announcement originals still
missing). Probe evidence: docs/quant/d02/evidence/c35/.
Catalog unchanged (26; business DB 23 seeded prior rounds).
"""
import pytest

from app.quant2.services import cross_source_service as xs

LEFT, RIGHT = xs.DIVIDEND_SOURCES
SUBJECTS = ("CN_SZ:000001", "CN_SZ:300750", "CN_SH:600519")


def _rows(cash="2.49", bonus="0", cap="0"):
    return [{"ex_date": "2026-09-24", "record_date": "2026-09-23",
             "cash_per_10": cash, "bonus_per_10": bonus,
             "capitalization_per_10": cap},
            {"ex_date": "2025-09-25", "record_date": "2025-09-24",
             "cash_per_10": "2.36", "bonus_per_10": "0",
             "capitalization_per_10": "0"}]


def _pair(left=None, right=None):
    return xs.compare_dividend_sample(
        _rows() if left is None else left,
        _rows() if right is None else right,
        left_source=LEFT, right_source=RIGHT)


def test_c35_all_agree_caps_at_pending():
    out = _pair()
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    # 2 events x (3 numeric + record_date), all exact
    for f in xs.DIVIDEND_FIELDS + ("record_date",):
        assert out["fields"][f]["counts"]["EXACT"] == 2, f
    assert "ANNOUNCEMENT_ORIGINAL_MISSING" in out["blockers"]
    assert "INDEPENDENCE_UNKNOWN" in out["blockers"]
    # Claimed independence never upgrades to VERIFIED.
    out2 = xs.compare_dividend_sample(
        _rows(), _rows(), left_source=LEFT, right_source=RIGHT,
        independence_status="INDEPENDENT_EVIDENCED")
    assert out2["result_status"] == "PENDING_VERIFICATION"
    assert out2["verified_count"] == 0


def test_c35_rounding_within_tolerance_never_exact():
    # cninfo 4dp vs sina 3dp per-10: diff 0.0004 <= 0.001 bound.
    out = _pair(right=_rows(cash="2.4896"))
    counts = out["fields"]["cash_per_10"]["counts"]
    assert counts["WITHIN_TOLERANCE"] == 1
    assert counts["EXACT"] == 1
    assert out["result_status"] == "PENDING_VERIFICATION"


def test_c35_conflict_and_record_date_conflict():
    out = _pair(right=_rows(cash="3.49"))
    assert out["result_status"] == "CONFLICTED"
    assert out["fields"]["cash_per_10"]["conflict_dates"] == \
        ["2026-09-24"]
    bad_rec = _rows()
    bad_rec[0]["record_date"] = "2026-09-22"
    out2 = _pair(right=bad_rec)
    assert out2["result_status"] == "CONFLICTED"
    assert out2["fields"]["record_date"]["counts"]["CONFLICT"] == 1


def test_c35_blank_vs_zero_and_missing_event_unresolved():
    # cninfo blank bonus (None) vs sina explicit 0: MISSING,
    # never inferred zero (the real C35 probe shape).
    out = _pair(left=_rows(bonus=None))
    assert out["result_status"] == "UNRESOLVED"
    assert out["fields"]["bonus_per_10"]["counts"]["MISSING"] == 1
    # Event only on one side (sina special dividend ahead of
    # cninfo lag): missing side explicit, batch not agreement.
    extra = _rows() + [{"ex_date": "2026-12-18",
                        "record_date": "2026-12-17",
                        "cash_per_10": "256.0",
                        "bonus_per_10": "0",
                        "capitalization_per_10": "0"}]
    out2 = _pair(right=extra)
    assert out2["result_status"] == "UNRESOLVED"
    assert out2["missing_left_ex_dates"] == ["2026-12-18"]
    assert _pair(left=[], right=[])["result_status"] == \
        "UNRESOLVED"


def test_c35_batch_missing_subject_not_dropped():
    pairs = {s: _pair() for s in SUBJECTS}
    out = xs.summarize_dividend_multi_subject_sample(
        SUBJECTS, pairs)
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["dividend_cell_totals"]["EXACT"] == 3 * 2 * 4
    assert out["verified_count"] == 0
    pairs[SUBJECTS[1]] = None  # a view BLOCKED for one subject
    out2 = xs.summarize_dividend_multi_subject_sample(
        SUBJECTS, pairs)
    assert out2["result_status"] == "UNRESOLVED"
    assert out2["missing_subjects"] == [SUBJECTS[1]]
    assert "SUBJECT_PAIR_MISSING" in out2["blockers"]
    # Conflict in one subject is not masked by agreeing others.
    pairs[SUBJECTS[1]] = _pair(right=_rows(cash="9.99"))
    out3 = xs.summarize_dividend_multi_subject_sample(
        SUBJECTS, pairs)
    assert out3["result_status"] == "CONFLICTED"


def test_c35_input_contract_fail_closed():
    with pytest.raises(ValueError):  # unregistered pair (em fhps)
        xs.compare_dividend_sample(
            _rows(), _rows(), left_source=LEFT,
            right_source="akshare_em_fhps")
    with pytest.raises(ValueError):  # duplicate ex_date
        _pair(left=_rows() + _rows()[:1])
    with pytest.raises(ValueError):  # negative cash
        _pair(left=_rows(cash="-1"))
    with pytest.raises(ValueError):  # missing ex_date
        _pair(left=[{"cash_per_10": "1"}])
    pairs = {s: _pair() for s in SUBJECTS}
    forged = dict(pairs[SUBJECTS[0]],
                  result_status="VERIFIED", verified_count=1)
    with pytest.raises(ValueError):
        xs.summarize_dividend_multi_subject_sample(
            SUBJECTS, dict(pairs, **{SUBJECTS[0]: forged}))
    with pytest.raises(ValueError):  # unexpected subject
        xs.summarize_dividend_multi_subject_sample(
            SUBJECTS, dict(pairs, **{"CN_SH:688981": _pair()}))
    with pytest.raises(ValueError):  # zero subjects malformed
        xs.summarize_dividend_multi_subject_sample((), {})
    out = xs.summarize_dividend_multi_subject_sample(
        SUBJECTS, {})
    assert out["result_status"] == "UNRESOLVED"
    assert out["subjects_compared"] == 0


def test_c35_catalog_unchanged_dividend_pair_registered():
    assert len(xs.SOURCE_LINEAGE) == 26
    recs = {r["provider_id"]: r for r in xs.SOURCE_LINEAGE}
    for pid in xs.DIVIDEND_SOURCES:
        assert recs[pid]["data_domain"] == "CORPORATE_ACTION", pid
        assert recs[pid]["authorization_status"] == \
            "UNVERIFIED", pid
        assert recs[pid]["independence_status"] == "UNKNOWN", pid
    # eastmoney fhps stays catalogued but out of the pair.
    assert "akshare_em_fhps" in recs
