"""C29 fund-NAV second-source expansion.

C03/C24 reconciled eastmoney vs manager-official NAV only in
probe scripts (E Fund 110011/005827/110022 x 60d, Foresight
008969 x ~20d; China Southern BLOCKED, no successful
observation). C29 gives the reconciliation its engineering
form -- compare_fund_nav_sample + summarize_nav_multi_fund_sample
-- and expands the sample: E Fund 110005/110009/110013 new
subjects (60 common dates each, 360 cells, 0 conflicts),
Foresight 008969/008970 BLOCKED (official interface now
rejects the bare request, "request source illegal"; no
Referer forgery to circumvent), China Southern 160119 single
retry still truncated at exactly 4096 bytes (BLOCKED
retained). Batch summary therefore UNRESOLVED: BLOCKED funds
are never dropped so survivors can claim agreement.
Probe evidence: docs/quant/d02/evidence/c29/ (counts/hashes/
classification only). Lineage catalog unchanged (26; NAV
sources seeded in business DB in C24, Southern still unseeded
for lack of a successful observation, no new seed this round).
"""
import pytest

from app.quant2.services import cross_source_service as xs

SUBJECTS = ("110005", "110009", "110013",
            "008969", "008970", "160119")


def _rows(unit="1.2345", acc="2.3456", days=3, skip_last=False,
          drop_acc=False):
    out = []
    for i in range(days):
        if skip_last and i == days - 1:
            continue
        row = {"nav_date": f"2026-12-{21 + i:02d}",
               "unit_nav": unit}
        if not drop_acc:
            row["accumulated_nav"] = acc
        out.append(row)
    return out


def _pair(em=None, mgr=None, right="efunds_official_nav"):
    return xs.compare_fund_nav_sample(
        _rows() if em is None else em,
        _rows() if mgr is None else mgr,
        left_source="eastmoney_fund_nav", right_source=right)


def test_c29_all_agree_caps_at_pending():
    out = _pair()
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    assert out["fields"]["unit_nav"]["counts"]["EXACT"] == 3
    assert "INDEPENDENCE_UNKNOWN" in out["blockers"]
    # Even a claimed-evidenced independence cannot raise a pure
    # comparison above PENDING_VERIFICATION.
    claimed = xs.compare_fund_nav_sample(
        _rows(), _rows(), left_source="eastmoney_fund_nav",
        right_source="efunds_official_nav",
        independence_status="INDEPENDENT_EVIDENCED")
    assert claimed["result_status"] == "PENDING_VERIFICATION"
    assert claimed["verified_count"] == 0


def test_c29_float_representation_diff_never_exact():
    # C24/C29 retained observation: eastmoney float repr
    # 3.9878999999999998 vs manager 3.9879 (diff 2E-16).
    em = _rows(unit="3.9878999999999998", acc="3.9879")
    mgr = _rows(unit="3.9879", acc="3.9879")
    out = _pair(em=em, mgr=mgr)
    counts = out["fields"]["unit_nav"]["counts"]
    assert counts["EXACT"] == 0
    assert counts["WITHIN_TOLERANCE"] == 3
    assert counts["CONFLICT"] == 0
    assert out["result_status"] == "PENDING_VERIFICATION"


def test_c29_conflict_and_missing_unresolved():
    conflict = _pair(mgr=_rows(unit="1.2400"))
    assert conflict["result_status"] == "CONFLICTED"
    assert conflict["fields"]["unit_nav"]["counts"][
        "CONFLICT"] == 3
    missing_date = _pair(mgr=_rows(skip_last=True))
    assert missing_date["result_status"] == "UNRESOLVED"
    assert missing_date["missing_right_dates"] == ["2026-12-23"]
    missing_acc = _pair(mgr=_rows(drop_acc=True))
    assert missing_acc["result_status"] == "UNRESOLVED"
    assert "ACC_NAV_MISSING" in missing_acc["blockers"]
    empty = _pair(em=[], mgr=[])
    assert empty["result_status"] == "UNRESOLVED"


def test_c29_batch_blocked_subjects_not_dropped():
    # C29 probe shape: 3 E Fund subjects reconciled, Foresight
    # pair + Southern BLOCKED (absent pairs).
    pairs = {s: _pair() for s in SUBJECTS[:3]}
    out = xs.summarize_nav_multi_fund_sample(SUBJECTS, pairs)
    assert out["result_status"] == "UNRESOLVED"
    assert out["missing_subjects"] == ["008969", "008970",
                                       "160119"]
    assert out["subjects_compared"] == 3
    assert out["nav_cell_totals"]["EXACT"] == 18
    assert "SUBJECT_PAIR_MISSING" in out["blockers"]
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False
    # All present and agreeing (mixed managers) caps at PENDING.
    full = {s: _pair(right=r) for s, r in zip(
        SUBJECTS,
        ["efunds_official_nav"] * 3
        + ["foresightfund_official_nav"] * 2
        + ["nffund_official_nav"])}
    out = xs.summarize_nav_multi_fund_sample(SUBJECTS, full)
    assert out["result_status"] == "PENDING_VERIFICATION"
    # One conflicted fund is never masked by agreeing funds.
    full["110009"] = _pair(mgr=_rows(unit="9.9999"))
    out = xs.summarize_nav_multi_fund_sample(SUBJECTS, full)
    assert out["result_status"] == "CONFLICTED"


def test_c29_forged_verified_pair_rejected():
    forged = _pair()
    forged["result_status"] = "VERIFIED"
    with pytest.raises(ValueError):
        xs.summarize_nav_multi_fund_sample(
            SUBJECTS, {SUBJECTS[0]: forged})
    forged = _pair()
    forged["verified_count"] = 1
    with pytest.raises(ValueError):
        xs.summarize_nav_multi_fund_sample(
            SUBJECTS, {SUBJECTS[0]: forged})
    forged = _pair()
    forged["formal_use_allowed"] = True
    with pytest.raises(ValueError):
        xs.summarize_nav_multi_fund_sample(
            SUBJECTS, {SUBJECTS[0]: forged})


def test_c29_input_contract_fail_closed():
    with pytest.raises(ValueError):  # unregistered manager
        _pair(right="some_blog_nav")
    with pytest.raises(ValueError):  # aggregator must be left
        xs.compare_fund_nav_sample(
            _rows(), _rows(), left_source="efunds_official_nav",
            right_source="eastmoney_fund_nav")
    with pytest.raises(ValueError):  # duplicate nav_date
        _pair(em=_rows() + _rows(days=1))
    with pytest.raises(ValueError):  # non-positive NAV garbage
        _pair(mgr=_rows(unit="0"))
    with pytest.raises(ValueError):  # non-finite NAV garbage
        _pair(mgr=_rows(unit="nan"))
    with pytest.raises(ValueError):  # bad tolerance
        xs.compare_fund_nav_sample(
            _rows(), _rows(),
            left_source="eastmoney_fund_nav",
            right_source="efunds_official_nav", nav_tolerance=0)
    with pytest.raises(ValueError):  # empty subjects
        xs.summarize_nav_multi_fund_sample([], {})
    with pytest.raises(ValueError):  # duplicate subjects
        xs.summarize_nav_multi_fund_sample(
            ("110005", "110005"), {})
    with pytest.raises(ValueError):  # malformed subject
        xs.summarize_nav_multi_fund_sample(("11005",), {})
    with pytest.raises(ValueError):  # unexpected subject
        xs.summarize_nav_multi_fund_sample(
            SUBJECTS, {"999999": _pair()})
    with pytest.raises(ValueError):  # wrong domain pair
        xs.summarize_nav_multi_fund_sample(
            SUBJECTS, {SUBJECTS[0]: {"data_domain": "ETF_DAILY"}})


def test_c29_catalog_unchanged_nav_sources_registered():
    catalog = xs.SOURCE_LINEAGE
    assert len(catalog) == 26
    by_id = {e["provider_id"]: e for e in catalog}
    for pid in ("eastmoney_fund_nav", "efunds_official_nav",
                "foresightfund_official_nav",
                "nffund_official_nav"):
        entry = by_id[pid]
        assert entry["data_domain"] == "FUND_NAV"
        assert entry["authorization_status"] == "UNVERIFIED"
        assert entry["independence_status"] == "UNKNOWN"
        assert entry["revision_policy"] == "UNKNOWN"
    # Southern still has no successful observation (C03 + C29
    # retry both BLOCKED); its catalog entry must keep saying
    # so -- agreement elsewhere never upgrades it.
    assert "BLOCKED" in by_id["nffund_official_nav"][
        "source_ref"]
