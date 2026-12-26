"""C19 ETF-daily cross-source small sample.

Lineage registration (ETF_DAILY x2, independence UNKNOWN,
authorization UNVERIFIED, volume/amount units UNKNOWN, sina
adjustment UNKNOWN vs eastmoney NONE) + pure comparison
classification with the adjustment-basis gate. C19 probe
2026-12-26: sina 510300/159915/510500 OK, eastmoney push2
rate-limited from VM egress and not retried -- so no numeric
pair agreement is claimed this round. Agreement in synthetic
rows still never grants VERIFIED: the pure function binds no
lineage versions and the seeded pair assesses UNKNOWN.
Business DB is never touched (isolated fixture only).
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.quant2.services import cross_source_service as xs
from app.quant2.services import etf_foundation_service as etf

UTC = timezone.utc
T0 = datetime(2026, 12, 26, 13, 20, tzinfo=UTC)
C19_IDS = ("akshare_em_etf", "akshare_sina_etf")


def _c19():
    return {r["provider_id"]: r for r in xs.SOURCE_LINEAGE
            if r["provider_id"] in C19_IDS}


def _rows(*specs):
    return [{"trade_date": d, "open": o, "high": h, "low": lo,
             "close": c, "volume": v, "amount": a}
            for d, o, h, lo, c, v, a in specs]


def test_c19_lineage_catalog_etf_daily_unknowns():
    assert len(xs.SOURCE_LINEAGE) == 26  # 16+2 C19 ETF+3 C20 commodity +4 C21 +1 C22 sw
    recs = _c19()
    assert set(recs) == set(C19_IDS)
    upstreams = {"akshare_em_etf": "eastmoney",
                 "akshare_sina_etf": "sina"}
    for pid, rec in recs.items():
        assert rec["data_domain"] == "ETF_DAILY"
        assert rec["upstream_source_id"] == upstreams[pid]
        assert rec["source_role"] == "AGGREGATOR"
        assert rec["authorization_status"] == "UNVERIFIED"
        assert rec["independence_status"] == "UNKNOWN"
        assert rec["revision_policy"] == "UNKNOWN"
        assert rec["units"]["volume"] == "UNKNOWN"
        assert rec["units"]["amount"] == "UNKNOWN"
        assert "gaps" in rec["detail"]
        assert not rec.get("independence_evidence_ref")
        # etf_foundation mapping agrees on interface/units/basis.
        meta = etf.SOURCE_INTERFACES[pid]
        assert meta["interface"] == rec["interface"]
        assert meta["volume_unit"] == "UNKNOWN"
        assert meta["amount_unit"] == "UNKNOWN"
        assert meta["upstream_authorisation"] == "UNVERIFIED"
        # Alias claims identical to the B02 source key.
        base = etf.SOURCE_INTERFACES[
            rec["detail"]["etf_foundation_source_key"]]
        assert meta == base
    # Adjustment bases are unlike and stay that way.
    assert etf.SOURCE_INTERFACES["akshare_em_etf"][
        "adjustment"] == "NONE"
    assert etf.SOURCE_INTERFACES["akshare_sina_etf"][
        "adjustment"] == "UNKNOWN"
    assert recs["akshare_sina_etf"]["semantic_basis"] == \
        "ADJUSTMENT_UNKNOWN"


def test_c19_seed_idempotent_and_pair_unknown(db_session_factory):
    with db_session_factory() as db:
        first = xs.seed_source_lineage(db, observed_at=T0)
        assert first["seeded"] == 26 and first["inserted"] == 26
        second = xs.seed_source_lineage(
            db, observed_at=T0 + timedelta(hours=1))
        assert second["inserted"] == 0
        assert second["duplicates"] == 26
        cutoff = T0 + timedelta(hours=2)
        pair = xs.independence_assessment(
            db, "akshare_em_etf", "akshare_sina_etf",
            "ETF_DAILY", cutoff)
        assert pair["status"] == "UNKNOWN"
        assert pair["independent_source_count"] is None
        # Same upstream under stock-domain labels is negative
        # evidence only, never a second independent source.
        for stock_label, etf_label in (
                ("akshare_sina", "akshare_sina_etf"),
                ("akshare_em", "akshare_em_etf")):
            same = xs.independence_assessment(
                db, stock_label, etf_label, "ETF_DAILY", cutoff)
            assert same["status"] == "SAME_UPSTREAM"
            assert same["independent_source_count"] == 1


def test_c19_compare_exact_within_conflict_missing():
    left = _rows(
        ("2026-12-23", "4.000", "4.020", "3.980", "4.010",
         "900000000", "3600000000"),
        ("2026-12-24", "4.010", "4.030", "3.990", "4.000",
         "800000000", "3200000000"),
        ("2026-12-25", "4.002", "4.026", "3.978", "3.978",
         "936467332", "3720000000"))
    right = _rows(
        ("2026-12-23", "4.000", "4.021", "3.980", "4.010",
         "9000000", None),
        ("2026-12-24", "4.010", "4.030", "3.990", "4.020",
         "8000000", None))
    out = xs.compare_etf_daily_sample(
        left, right, left_source="akshare_em_etf",
        right_source="akshare_sina_etf",
        left_adjustment="NONE", right_adjustment="UNKNOWN")
    assert out["data_domain"] == "ETF_DAILY"
    assert out["fields"]["open"]["counts"] == {
        "EXACT": 2, "WITHIN_TOLERANCE": 0, "CONFLICT": 0,
        "MISSING": 1}
    # Non-zero diff (0.001) is WITHIN_TOLERANCE, never EXACT.
    assert out["fields"]["high"]["counts"][
        "WITHIN_TOLERANCE"] == 1
    assert out["fields"]["close"]["counts"]["CONFLICT"] == 1
    assert out["fields"]["close"]["conflict_dates"] == \
        ["2026-12-24"]
    assert out["missing_right_dates"] == ["2026-12-25"]
    assert out["result_status"] == "CONFLICTED"
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False


def test_c19_adjustment_basis_gate_blockers():
    rows = _rows(("2026-12-25", "4.002", "4.026", "3.978",
                  "3.978", "936467332", None))
    unknown = xs.compare_etf_daily_sample(
        rows, rows, left_source="akshare_em_etf",
        right_source="akshare_sina_etf",
        left_adjustment="NONE", right_adjustment="UNKNOWN")
    assert unknown["adjustment_basis_status"] == "UNKNOWN"
    assert "ADJUSTMENT_BASIS_UNVERIFIED" in unknown["blockers"]
    assert unknown["result_status"] == "PENDING_VERIFICATION"
    mismatch = xs.compare_etf_daily_sample(
        rows, rows, left_source="a", right_source="b",
        left_adjustment="NONE", right_adjustment="FORWARD")
    assert mismatch["adjustment_basis_status"] == "MISMATCH"
    assert "ADJUSTMENT_BASIS_MISMATCH" in mismatch["blockers"]
    comparable = xs.compare_etf_daily_sample(
        rows, rows, left_source="a", right_source="b",
        left_adjustment="NONE", right_adjustment="NONE")
    assert comparable["adjustment_basis_status"] == "COMPARABLE"
    assert not any(b.startswith("ADJUSTMENT")
                   for b in comparable["blockers"])
    # Even comparable + claimed-evidenced never grants VERIFIED.
    claimed = xs.compare_etf_daily_sample(
        rows, rows, left_source="a", right_source="b",
        left_adjustment="NONE", right_adjustment="NONE",
        independence_status="INDEPENDENT_EVIDENCED",
        volume_units_verified=True, amount_units_verified=True)
    assert claimed["blockers"] == []
    assert claimed["result_status"] == "PENDING_VERIFICATION"
    assert claimed["verified_count"] == 0
    assert claimed["formal_use_allowed"] is False


def test_c19_volume_amount_unresolved_until_units_verified():
    # Shares-like sina magnitude vs hands-like em magnitude:
    # ratio 100 is an observation, not a unit declaration, so
    # volume/amount never compare while units are UNKNOWN --
    # even when the numbers happen to be identical.
    left = _rows(("2026-12-25", "4.002", "4.026", "3.978",
                  "3.978", "9364673", "3720000000"))
    right = _rows(("2026-12-25", "4.002", "4.026", "3.978",
                   "3.978", "936467332", None))
    out = xs.compare_etf_daily_sample(
        left, right, left_source="akshare_em_etf",
        right_source="akshare_sina_etf",
        left_adjustment="NONE", right_adjustment="UNKNOWN")
    assert out["volume_amount"]["volume"]["status"] == \
        "UNRESOLVED"
    assert out["volume_amount"]["volume"]["compared"] == 0
    assert out["volume_amount"]["amount"]["status"] == \
        "UNRESOLVED"
    assert "VOLUME_UNIT_UNVERIFIED" in out["blockers"]
    assert "AMOUNT_UNIT_UNVERIFIED" in out["blockers"]
    same = xs.compare_etf_daily_sample(
        right, right, left_source="a", right_source="b")
    assert same["volume_amount"]["volume"]["status"] == \
        "UNRESOLVED"


def test_c19_compare_missing_only_unresolved():
    left = _rows(("2026-12-25", "4.002", "4.026", "3.978",
                  "3.978", "936467332", None))
    out = xs.compare_etf_daily_sample(
        left, [], left_source="akshare_sina_etf",
        right_source="akshare_em_etf",
        left_adjustment="UNKNOWN", right_adjustment="NONE")
    assert out["result_status"] == "UNRESOLVED"
    assert out["fields"]["close"]["counts"]["MISSING"] == 1
    assert out["verified_count"] == 0
    empty = xs.compare_etf_daily_sample(
        [], [], left_source="a", right_source="b")
    assert empty["result_status"] == "UNRESOLVED"
    assert empty["formal_use_allowed"] is False


def test_c19_compare_input_contracts_fail_closed():
    dup = _rows(("2026-12-25", "1", "2", "1", "2", "10", None),
                ("2026-12-25", "1", "2", "1", "2", "10", None))
    with pytest.raises(ValueError):
        xs.compare_etf_daily_sample(
            dup, [], left_source="a", right_source="b")
    with pytest.raises(ValueError):
        xs.compare_etf_daily_sample(
            [], [], left_source="a", right_source="b",
            price_tolerance=Decimal("0"))
    with pytest.raises(ValueError):
        xs.compare_etf_daily_sample(
            [], [], left_source="a", right_source="b",
            left_adjustment="QFQ")
    with pytest.raises(ValueError):
        xs.compare_etf_daily_sample(
            [{"open": "1"}], [], left_source="a", right_source="b")
    # Tolerance boundary: diff == 0.01 WITHIN, above conflicts.
    left = _rows(("2026-12-25", "4.000", "4.000", "4.000",
                  "4.000", "1", None))
    at = _rows(("2026-12-25", "4.010", "4.000", "4.000",
                "4.000", "1", None))
    over = _rows(("2026-12-25", "4.011", "4.000", "4.000",
                  "4.000", "1", None))
    assert xs.compare_etf_daily_sample(
        left, at, left_source="a", right_source="b"
    )["fields"]["open"]["counts"]["WITHIN_TOLERANCE"] == 1
    assert xs.compare_etf_daily_sample(
        left, over, left_source="a", right_source="b"
    )["fields"]["open"]["counts"]["CONFLICT"] == 1
