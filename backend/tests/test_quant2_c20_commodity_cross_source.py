"""C20 commodity main-continuous cross-source small sample.

Lineage registration (COMMODITY x3, independence UNKNOWN,
authorization UNVERIFIED, price/volume/amount/open-interest units
UNKNOWN, sina MAIN_CONTRACT_SPLICED vs eastmoney
MAIN_CONTRACT_ADJUSTED fqt=1) + pure comparison with the
series-basis gate, the C08 rollover-evidence blocker and a
mandatory per-product tick tolerance. Agreement in synthetic rows
never grants VERIFIED: the pure function binds no lineage versions
and the seeded pair assesses UNKNOWN. Business DB is never
touched (isolated fixture only); commodity lineage seed into the
business DB is NOT approved this round.
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.quant2.services import cross_source_service as xs

UTC = timezone.utc
T0 = datetime(2026, 12, 26, 15, 0, tzinfo=UTC)
C20_IDS = ("akshare_sina_futures_main", "akshare_em_futures",
           "akshare_shfe_daily")


def _c20():
    return {r["provider_id"]: r for r in xs.SOURCE_LINEAGE
            if r["provider_id"] in C20_IDS}


def _rows(*specs):
    return [{"trade_date": d, "open": o, "high": h, "low": lo,
             "close": c, "volume": v, "amount": a,
             "open_interest": oi}
            for d, o, h, lo, c, v, a, oi in specs]


def test_c20_lineage_catalog_commodity_unknowns():
    assert len(xs.SOURCE_LINEAGE) == 26  # 18 prior + 3 C20 +4 C21 +1 C22 sw
    recs = _c20()
    assert set(recs) == set(C20_IDS)
    # C20 3 + C21 4 exchange-official records carry COMMODITY.
    assert {r["provider_id"] for r in xs.SOURCE_LINEAGE
            if r["data_domain"] == "COMMODITY"} == set(C20_IDS) | {
        "akshare_dce_daily", "akshare_czce_daily",
        "akshare_ine_daily", "akshare_gfex_daily"}
    upstreams = {"akshare_sina_futures_main": "sina",
                 "akshare_em_futures": "eastmoney",
                 "akshare_shfe_daily": "shfe"}
    for pid, rec in recs.items():
        assert rec["upstream_source_id"] == upstreams[pid]
        assert rec["source_role"] == (
            "OFFICIAL" if pid == "akshare_shfe_daily"
            else "AGGREGATOR")
        assert rec["authorization_status"] == "UNVERIFIED"
        assert rec["independence_status"] == "UNKNOWN"
        assert rec["revision_policy"] == "UNKNOWN"
        for unit in ("price", "volume", "amount", "open_interest"):
            assert rec["units"][unit] == "UNKNOWN", (pid, unit)
        assert "gaps" in rec["detail"]
        if pid != "akshare_shfe_daily":
            # Aggregator spliced/adjusted series: rollover rule
            # undisclosed (C08 blocker). SHFE single-contract
            # record carries no rollover claim instead.
            assert "rollover" in rec["detail"]["gaps"]
        assert not rec.get("independence_evidence_ref")
    # Series bases are unlike and stay that way: spliced raw main
    # continuous vs fqt=1 adjusted continuous.
    assert recs["akshare_sina_futures_main"]["semantic_basis"] == \
        "MAIN_CONTRACT_SPLICED"
    assert recs["akshare_em_futures"]["semantic_basis"] == \
        "MAIN_CONTRACT_ADJUSTED"
    assert recs["akshare_sina_futures_main"]["interface"] == \
        "futures_main_sina"
    assert recs["akshare_em_futures"]["interface"] == \
        "futures_hist_em"
    # SHFE official per-contract basis is SINGLE_CONTRACT.
    assert recs["akshare_shfe_daily"]["semantic_basis"] == \
        "SINGLE_CONTRACT"
    assert recs["akshare_shfe_daily"]["interface"] == \
        "futures_daily_shfe"


def test_c20_seed_idempotent_and_pair_unknown(db_session_factory):
    with db_session_factory() as db:
        first = xs.seed_source_lineage(db, observed_at=T0)
        assert first["seeded"] == 26 and first["inserted"] == 26
        second = xs.seed_source_lineage(
            db, observed_at=T0 + timedelta(hours=1))
        assert second["inserted"] == 0
        assert second["duplicates"] == 26
        cutoff = T0 + timedelta(hours=2)
        for left, right in (
                ("akshare_sina_futures_main", "akshare_em_futures"),
                ("akshare_sina_futures_main", "akshare_shfe_daily"),
                ("akshare_em_futures", "akshare_shfe_daily")):
            pair = xs.independence_assessment(
                db, left, right, "COMMODITY", cutoff)
            assert pair["status"] == "UNKNOWN", (left, right)
            assert pair["independent_source_count"] is None
        # Same upstream under stock-domain labels is negative
        # evidence only, never a second independent source.
        for stock_label, comm_label in (
                ("akshare_sina", "akshare_sina_futures_main"),
                ("akshare_em", "akshare_em_futures")):
            same = xs.independence_assessment(
                db, stock_label, comm_label, "COMMODITY", cutoff)
            assert same["status"] == "SAME_UPSTREAM"
            assert same["independent_source_count"] == 1


def test_c20_compare_exact_within_conflict_missing():
    # RB rebar tick basis 1 CNY/t stated by the caller.
    left = _rows(
        ("2026-12-23", "3200", "3220", "3180", "3210",
         "900000", None, "1500000"),
        ("2026-12-24", "3210", "3230", "3190", "3200",
         "800000", None, "1480000"),
        ("2026-12-25", "3202", "3226", "3178", "3178",
         "936467", None, "1450000"))
    right = _rows(
        ("2026-12-23", "3200", "3221", "3180", "3210",
         "900000", "2880000000", "1500000"),
        ("2026-12-24", "3210", "3230", "3190", "3202",
         "800000", "2560000000", "1480000"))
    out = xs.compare_commodity_daily_sample(
        left, right, left_source="akshare_sina_futures_main",
        right_source="akshare_em_futures",
        price_tolerance=Decimal("1"),
        left_basis="MAIN_CONTRACT_SPLICED",
        right_basis="MAIN_CONTRACT_ADJUSTED")
    assert out["data_domain"] == "COMMODITY"
    assert out["fields"]["open"]["counts"] == {
        "EXACT": 2, "WITHIN_TOLERANCE": 0, "CONFLICT": 0,
        "MISSING": 1}
    # Non-zero diff of exactly one tick is WITHIN_TOLERANCE,
    # never EXACT.
    assert out["fields"]["high"]["counts"]["WITHIN_TOLERANCE"] == 1
    assert out["fields"]["high"]["counts"]["EXACT"] == 1
    # Two ticks is a CONFLICT at this tick basis.
    assert out["fields"]["close"]["counts"]["CONFLICT"] == 1
    assert out["result_status"] == "CONFLICTED"
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False


def test_c20_basis_gate_and_rollover_blockers():
    rows = _rows(("2026-12-25", "900", "910", "890", "905",
                  "1000", "900000", "5000"))
    # Spliced vs adjusted: unlike bases + rollover evidence
    # missing; full OHLC agreement still caps at PENDING.
    out = xs.compare_commodity_daily_sample(
        rows, rows, left_source="akshare_sina_futures_main",
        right_source="akshare_em_futures",
        price_tolerance=Decimal("0.02"),
        left_basis="MAIN_CONTRACT_SPLICED",
        right_basis="MAIN_CONTRACT_ADJUSTED")
    assert out["basis_status"] == "MISMATCH"
    assert "BASIS_MISMATCH" in out["blockers"]
    assert "ROLLOVER_EVIDENCE_MISSING" in out["blockers"]
    assert "INDEPENDENCE_UNKNOWN" in out["blockers"]
    assert out["result_status"] == "PENDING_VERIFICATION"
    assert out["verified_count"] == 0
    # Matching spliced bases are comparable as series, but the
    # undisclosed rollover rule keeps the C08 blocker.
    out2 = xs.compare_commodity_daily_sample(
        rows, rows, left_source="a", right_source="b",
        price_tolerance=Decimal("0.02"),
        left_basis="MAIN_CONTRACT_SPLICED",
        right_basis="MAIN_CONTRACT_SPLICED")
    assert out2["basis_status"] == "COMPARABLE"
    assert "BASIS_MISMATCH" not in out2["blockers"]
    assert "ROLLOVER_EVIDENCE_MISSING" in out2["blockers"]
    assert out2["result_status"] == "PENDING_VERIFICATION"
    # UNKNOWN basis fails closed as unverified.
    out3 = xs.compare_commodity_daily_sample(
        rows, rows, left_source="a", right_source="b",
        price_tolerance=Decimal("0.02"))
    assert out3["basis_status"] == "UNKNOWN"
    assert "BASIS_UNVERIFIED" in out3["blockers"]
    # Single-contract vs single-contract: no rollover blocker,
    # still never VERIFIED from a pure function.
    out4 = xs.compare_commodity_daily_sample(
        rows, rows, left_source="a", right_source="b",
        price_tolerance=Decimal("0.02"),
        left_basis="SINGLE_CONTRACT",
        right_basis="SINGLE_CONTRACT",
        independence_status="INDEPENDENT_EVIDENCED",
        volume_units_verified=True, amount_units_verified=True,
        open_interest_units_verified=True)
    assert out4["basis_status"] == "COMPARABLE"
    assert out4["blockers"] == []
    assert out4["result_status"] == "PENDING_VERIFICATION"
    assert out4["verified_count"] == 0
    assert out4["formal_use_allowed"] is False


def test_c20_volume_amount_open_interest_unresolved_until_verified():
    rows = _rows(("2026-12-25", "900", "910", "890", "905",
                  "1000", "900000", "5000"))
    out = xs.compare_commodity_daily_sample(
        rows, rows, left_source="a", right_source="b",
        price_tolerance=Decimal("0.02"),
        left_basis="MAIN_CONTRACT_SPLICED",
        right_basis="MAIN_CONTRACT_ADJUSTED")
    # Numerically identical volume/amount/open-interest still do
    # not compare while units are unverified.
    for field in ("volume", "amount", "open_interest"):
        assert out["volume_amount"][field]["status"] == "UNRESOLVED"
        assert out["volume_amount"][field]["compared"] == 0
    assert "VOLUME_UNIT_UNVERIFIED" in out["blockers"]
    assert "AMOUNT_UNIT_UNVERIFIED" in out["blockers"]
    assert "OPEN_INTEREST_UNIT_UNVERIFIED" in out["blockers"]
    out2 = xs.compare_commodity_daily_sample(
        rows, rows, left_source="a", right_source="b",
        price_tolerance=Decimal("0.02"),
        left_basis="MAIN_CONTRACT_SPLICED",
        right_basis="MAIN_CONTRACT_ADJUSTED",
        volume_units_verified=True, amount_units_verified=True,
        open_interest_units_verified=True)
    for field in ("volume", "amount", "open_interest"):
        assert out2["volume_amount"][field]["status"] == "COMPARED"
        assert out2["volume_amount"][field]["counts"]["EXACT"] == 1


def test_c20_compare_missing_only_unresolved():
    left = _rows(("2026-12-25", "900", "910", "890", "905",
                  "1000", None, "5000"))
    out = xs.compare_commodity_daily_sample(
        left, [], left_source="a", right_source="b",
        price_tolerance=Decimal("0.02"),
        left_basis="MAIN_CONTRACT_SPLICED",
        right_basis="MAIN_CONTRACT_ADJUSTED")
    assert out["result_status"] == "UNRESOLVED"
    assert out["missing_right_dates"] == ["2026-12-25"]
    assert out["verified_count"] == 0
    empty = xs.compare_commodity_daily_sample(
        [], [], left_source="a", right_source="b",
        price_tolerance=Decimal("0.02"))
    assert empty["result_status"] == "UNRESOLVED"
    assert empty["dates"] == []


def test_c20_compare_input_contracts_fail_closed():
    rows = _rows(("2026-12-25", "900", "910", "890", "905",
                  "1000", None, "5000"))
    # No universal tolerance: missing tick basis is a TypeError,
    # non-positive / non-finite values are rejected.
    with pytest.raises(TypeError):
        xs.compare_commodity_daily_sample(
            rows, rows, left_source="a", right_source="b")
    for bad_tol in (Decimal("0"), Decimal("-1"), None, "abc"):
        with pytest.raises(ValueError):
            xs.compare_commodity_daily_sample(
                rows, rows, left_source="a", right_source="b",
                price_tolerance=bad_tol)
    with pytest.raises(ValueError):
        xs.compare_commodity_daily_sample(
            rows, rows, left_source="a", right_source="b",
            price_tolerance=Decimal("1"), left_basis="ADJUSTED")
    dup = rows + rows
    with pytest.raises(ValueError):
        xs.compare_commodity_daily_sample(
            dup, rows, left_source="a", right_source="b",
            price_tolerance=Decimal("1"))
    with pytest.raises(ValueError):
        xs.compare_commodity_daily_sample(
            [{"open": "1"}], rows, left_source="a",
            right_source="b", price_tolerance=Decimal("1"))
