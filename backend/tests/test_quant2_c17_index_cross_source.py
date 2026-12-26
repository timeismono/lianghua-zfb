"""C17 index-daily cross-source small sample.

Lineage registration (INDEX_DAILY x3, independence UNKNOWN,
authorization UNVERIFIED, units UNKNOWN) + pure comparison
classification. Numeric agreement never grants VERIFIED here:
the pure function binds no lineage versions, and the seeded
pairs assess UNKNOWN, so VERIFIED stays 0 and formal stays
False. Business DB is never touched (isolated fixture only).
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.quant2.services import cross_source_service as xs
from app.quant2.services import index_foundation_service as idx

UTC = timezone.utc
T0 = datetime(2026, 12, 26, 7, 10, tzinfo=UTC)
C17_IDS = ("akshare_sina_index", "akshare_csindex", "akshare_cni")


def _c17():
    return {r["provider_id"]: r for r in xs.SOURCE_LINEAGE
            if r["provider_id"] in C17_IDS}


def _rows(*specs):
    return [{"trade_date": d, "open": o, "high": h, "low": lo,
             "close": c, "volume": v, "amount": a}
            for d, o, h, lo, c, v, a in specs]


def test_c17_lineage_catalog_index_daily_unknowns():
    assert len(xs.SOURCE_LINEAGE) == 26  # 13+3 C17+2 C19+3 C20 +4 C21 +1 C22 sw
    recs = _c17()
    assert set(recs) == set(C17_IDS)
    upstreams = {"akshare_sina_index": "sina",
                 "akshare_csindex": "csindex",
                 "akshare_cni": "cni"}
    for pid, rec in recs.items():
        assert rec["data_domain"] == "INDEX_DAILY"
        assert rec["upstream_source_id"] == upstreams[pid]
        assert rec["authorization_status"] == "UNVERIFIED"
        assert rec["independence_status"] == "UNKNOWN"
        assert rec["revision_policy"] == "UNKNOWN"
        assert rec["units"]["volume"] == "UNKNOWN"
        assert rec["units"]["amount"] == "UNKNOWN"
        assert "gaps" in rec["detail"]
        # index_foundation source mapping agrees on upstream.
        assert idx.upstream_of(pid) == upstreams[pid]
        assert idx.SOURCE_INTERFACES[pid]["interface"] == \
            rec["interface"]
        assert idx.SOURCE_INTERFACES[pid]["volume_unit"] == "UNKNOWN"
    assert recs["akshare_csindex"]["source_role"] == "OFFICIAL"
    assert recs["akshare_cni"]["source_role"] == "OFFICIAL"
    assert recs["akshare_sina_index"]["source_role"] == "AGGREGATOR"
    # No C17 record claims evidenced independence.
    assert all("independence_evidence_ref" not in r
               or not r["independence_evidence_ref"]
               for r in recs.values())


def test_c17_seed_idempotent_and_pairs_unknown(db_session_factory):
    with db_session_factory() as db:
        first = xs.seed_source_lineage(db, observed_at=T0)
        assert first["seeded"] == 26 and first["inserted"] == 26
        second = xs.seed_source_lineage(
            db, observed_at=T0 + timedelta(hours=1))
        assert second["inserted"] == 0
        assert second["duplicates"] == 26
        cutoff = T0 + timedelta(hours=2)
        for left, right in (("akshare_sina_index",
                             "akshare_csindex"),
                            ("akshare_sina_index", "akshare_cni"),
                            ("akshare_csindex", "akshare_cni")):
            a = xs.independence_assessment(
                db, left, right, "INDEX_DAILY", cutoff)
            assert a["status"] == "UNKNOWN"
            assert a["independent_source_count"] is None
        # Same upstream via stock-domain sina label: pseudo-
        # independence is negative evidence only.
        same = xs.independence_assessment(
            db, "akshare_sina", "akshare_sina_index",
            "INDEX_DAILY", cutoff)
        assert same["status"] == "SAME_UPSTREAM"
        assert same["independent_source_count"] == 1


def test_c17_compare_exact_within_conflict_missing():
    left = _rows(
        ("2026-12-23", "100.00", "101.00", "99.00", "100.50",
         "1000", None),
        ("2026-12-24", "100.50", "102.00", "100.00", "101.00",
         "1100", None),
        ("2026-12-25", "101.00", "103.00", "100.50", "102.00",
         "1200", None))
    right = _rows(
        ("2026-12-23", "100.000", "101.005", "99.00", "100.50",
         "1000", "5.0"),
        ("2026-12-24", "100.50", "102.00", "100.00", "101.02",
         "1100", "5.5"))
    out = xs.compare_index_daily_sample(
        left, right, left_source="akshare_sina_index",
        right_source="akshare_csindex")
    assert out["fields"]["open"]["counts"] == {
        "EXACT": 2, "WITHIN_TOLERANCE": 0, "CONFLICT": 0,
        "MISSING": 1}
    # Non-zero diff (0.005) is WITHIN_TOLERANCE, never EXACT.
    assert out["fields"]["high"]["counts"]["WITHIN_TOLERANCE"] == 1
    assert out["fields"]["high"]["counts"]["EXACT"] == 1
    assert out["fields"]["close"]["counts"]["CONFLICT"] == 1
    assert out["fields"]["close"]["conflict_dates"] == ["2026-12-24"]
    assert out["missing_right_dates"] == ["2026-12-25"]
    assert out["result_status"] == "CONFLICTED"
    assert out["verified_count"] == 0
    assert out["formal_use_allowed"] is False


def test_c17_compare_missing_only_unresolved():
    left = _rows(("2026-12-25", "1", "2", "1", "2", "10", None))
    out = xs.compare_index_daily_sample(
        left, [], left_source="akshare_sina_index",
        right_source="akshare_cni")
    assert out["result_status"] == "UNRESOLVED"
    assert out["fields"]["close"]["counts"]["MISSING"] == 1
    empty = xs.compare_index_daily_sample(
        [], [], left_source="a", right_source="b")
    assert empty["result_status"] == "UNRESOLVED"
    assert empty["verified_count"] == 0


def test_c17_volume_amount_unresolved_until_units_verified():
    rows = _rows(("2026-12-25", "100", "101", "99", "100",
                  "12940137400", "3054.81"))
    out = xs.compare_index_daily_sample(
        rows, rows, left_source="akshare_sina_index",
        right_source="akshare_csindex")
    # Numerically identical volume still does not compare:
    # magnitude equality is not a unit declaration.
    assert out["volume_amount"]["volume"]["status"] == "UNRESOLVED"
    assert out["volume_amount"]["amount"]["status"] == "UNRESOLVED"
    assert out["result_status"] == "PENDING_VERIFICATION"
    verified = xs.compare_index_daily_sample(
        rows, rows, left_source="akshare_sina_index",
        right_source="akshare_csindex",
        volume_units_verified=True, amount_units_verified=True)
    assert verified["volume_amount"]["volume"]["counts"][
        "EXACT"] == 1
    assert verified["volume_amount"]["amount"]["counts"][
        "EXACT"] == 1


def test_c17_agreement_never_verified_even_if_claimed_evidenced():
    rows = _rows(
        ("2026-12-24", "100.00", "101.00", "99.00", "100.50",
         "1000", "5"),
        ("2026-12-25", "100.50", "102.00", "100.00", "101.00",
         "1100", "6"))
    for status in ("UNKNOWN", "SAME_UPSTREAM",
                   "INDEPENDENT_EVIDENCED"):
        out = xs.compare_index_daily_sample(
            rows, rows, left_source="akshare_sina_index",
            right_source="akshare_csindex",
            independence_status=status)
        assert out["result_status"] == "PENDING_VERIFICATION"
        assert out["verified_count"] == 0
        assert out["formal_use_allowed"] is False


def test_c17_compare_input_contracts_fail_closed():
    dup = _rows(("2026-12-25", "1", "2", "1", "2", "10", None),
                ("2026-12-25", "1", "2", "1", "2", "10", None))
    with pytest.raises(ValueError):
        xs.compare_index_daily_sample(
            dup, [], left_source="a", right_source="b")
    with pytest.raises(ValueError):
        xs.compare_index_daily_sample(
            [], [], left_source="a", right_source="b",
            price_tolerance=Decimal("0"))
    with pytest.raises(ValueError):
        xs.compare_index_daily_sample(
            [{"open": "1"}], [], left_source="a", right_source="b")
    # Tolerance boundary: diff == 0.01 is WITHIN, above conflicts.
    left = _rows(("2026-12-25", "100.00", "100.00", "100.00",
                  "100.00", "1", None))
    at = _rows(("2026-12-25", "100.01", "100.00", "100.00",
                "100.00", "1", None))
    over = _rows(("2026-12-25", "100.011", "100.00", "100.00",
                  "100.00", "1", None))
    assert xs.compare_index_daily_sample(
        left, at, left_source="a", right_source="b"
    )["fields"]["open"]["counts"]["WITHIN_TOLERANCE"] == 1
    assert xs.compare_index_daily_sample(
        left, over, left_source="a", right_source="b"
    )["fields"]["open"]["counts"]["CONFLICT"] == 1
