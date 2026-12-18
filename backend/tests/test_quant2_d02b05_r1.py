"""D02-B05-R1 regression tests: deterministic business-date clock,
evidence-based numeric precision, factor step-ratio binding, PIT
supersedes/governance integrity, independence and caliber hardening.
Every case here is a defect shape that the B05 candidate allowed."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select

from app.quant2.services import corporate_action_service as ca
from app.quant2.services import cross_source_service as xs
from app.quant2.services import etf_foundation_service as etf
from app.quant2.services import stock_adjustment_service as st
from tests.test_quant2_d02b05_cross_source import (
    CUTOFF, FETCH, FETCH_LATE, OBSERVED, SEED_AT, SID, TD, _bar,
    _event, _evidenced_pair, _factor, _lineage)

UTC = timezone.utc


def _bar_precision(db, source, close, places, unit="CNY"):
    c = Decimal(close)
    prec = {f: {"unit": unit, "decimal_places": places,
                "evidence_ref": "probe://raw-reported-text"}
            for f in ("open", "high", "low", "close")}
    return st.ingest_stock_daily(
        db, SID, [{"trade_date": TD, "open": c, "high": c, "low": c,
                   "close": c, "volume": Decimal("10000"),
                   "amount": Decimal("100000"),
                   "reported_precision": prec}],
        source=source, fetched_at=FETCH, adjustment="NONE",
        volume_unit="SHARES", amount_unit="CNY")


from contextlib import contextmanager


@contextmanager
def _fresh_db():
    """Independent empty DB per scenario (db_session_factory is one
    DB per test; reusing it across scenarios would create same-
    instant version conflicts between scenarios)."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.database import Base
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False},
        poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)
    with session() as db:
        yield db
    engine.dispose()


# --- 1. deterministic clock / business date -----------------------------------

def test_b05r1_business_date_shanghai_utc_boundaries(
        db_session_factory):
    # Shanghai cross-day: 16:00Z == 00:00 CST next day.
    assert etf.business_date(
        datetime(2026, 12, 18, 15, 59, 59, tzinfo=UTC)) == \
        date(2026, 12, 18)
    assert etf.business_date(
        datetime(2026, 12, 18, 16, 0, 0, tzinfo=UTC)) == \
        date(2026, 12, 19)
    # UTC cross-day does not move the Shanghai business date.
    assert etf.business_date(
        datetime(2026, 12, 18, 23, 59, 59, tzinfo=UTC)) == \
        date(2026, 12, 19)
    assert etf.business_date(
        datetime(2026, 12, 19, 0, 0, 0, tzinfo=UTC)) == \
        date(2026, 12, 19)
    with pytest.raises(ValueError):
        etf.business_date(datetime(2026, 12, 19, 0, 30))  # naive
    with db_session_factory() as db:
        observed = datetime(2026, 12, 18, 16, 30, tzinfo=UTC)
        etf.register_mapping(
            db, "CN_SH:510300", index_id=None,
            relation_type="UNKNOWN", evidence_source="unverified",
            source="manual_evidence", observed_at=observed)
        # Historical query before valid_from: MISSING, not UNKNOWN.
        out = etf.mapping_pit(db, "CN_SH:510300", date(2026, 12, 18),
                              observed + timedelta(days=1))
        assert out["status"] == "MISSING"
        # On the Shanghai business date: explicit UNKNOWN.
        out = etf.mapping_pit(db, "CN_SH:510300", date(2026, 12, 19),
                              observed + timedelta(days=1))
        assert out["status"] == "UNKNOWN"
        # Strict PIT cutoff: available_at == cutoff is not visible.
        out = etf.mapping_pit(db, "CN_SH:510300", date(2026, 12, 19),
                              observed)
        assert out["status"] == "MISSING"


# --- 2. numeric precision / tolerance ------------------------------------------

def test_b05r1_price_1000_vs_1040_never_rounding(db_session_factory):
    with _fresh_db() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", close="10.00")
        _bar(db, source="src_b", close="10.40")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert cmp["result_status"] == "CONFLICTED"
        assert "NUMERIC_CONFLICT" in cmp["difference_classes"]
        assert "ROUNDING_DIFFERENCE" not in cmp["difference_classes"]
        assert "EXACT_MATCH" not in cmp["difference_classes"]
        assert cmp["field_differences"]["close"]["verdict"] == \
            "CONFLICT"
    with _fresh_db() as db:
        # Malicious coarse precision claim (0dp) cannot widen the
        # 0.01 CNY price tolerance: bound exceeds the profile cap.
        _evidenced_pair(db)
        _bar_precision(db, "src_a", "10.00", 0)
        _bar_precision(db, "src_b", "10.40", 2)
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert cmp["result_status"] == "CONFLICTED"
        assert cmp["field_differences"]["close"][
            "rounding_bound"] is None


def test_b05r1_rounding_requires_precision_evidence(
        db_session_factory):
    ex = date(2026, 6, 26)
    cutoff = datetime(2026, 12, 21, tzinfo=UTC)
    with _fresh_db() as db:
        xs.seed_source_lineage(db, observed_at=SEED_AT)
        ca.ingest_corporate_actions(
            db, SID, [_event("280.2423", ex, "年度分红|2025年报",
                             record=date(2026, 6, 25))],
            source="akshare_cninfo_dividend", fetched_at=FETCH_LATE)
        ca.ingest_corporate_actions(
            db, SID, [_event("280.242", ex, None,
                             record=date(2026, 6, 25))],
            source="akshare_sina_dividend", fetched_at=FETCH_LATE)
        cmp = xs.compare_corporate_actions(
            db, SID, ex, "akshare_cninfo_dividend",
            "akshare_sina_dividend", cutoff,
            observed_at=cutoff + timedelta(hours=1))
        # No precision evidence: no ROUNDING class is manufactured
        # from the values' decimal places.
        assert "ROUNDING_DIFFERENCE" not in cmp["difference_classes"]
        assert "EXACT_MATCH" not in cmp["difference_classes"]
        assert cmp["field_differences"]["cash_per_share"][
            "rounding_bound"] is None
    with _fresh_db() as db:
        xs.seed_source_lineage(db, observed_at=SEED_AT)
        ca.ingest_corporate_actions(
            db, SID, [_event("280.2423", ex, "年度分红|2025年报",
                             record=date(2026, 6, 25),
                             precision_places=4)],
            source="akshare_cninfo_dividend", fetched_at=FETCH_LATE)
        ca.ingest_corporate_actions(
            db, SID, [_event("280.242", ex, None,
                             record=date(2026, 6, 25),
                             precision_places=3)],
            source="akshare_sina_dividend", fetched_at=FETCH_LATE)
        cmp = xs.compare_corporate_actions(
            db, SID, ex, "akshare_cninfo_dividend",
            "akshare_sina_dividend", cutoff,
            observed_at=cutoff + timedelta(hours=1))
        assert "ROUNDING_DIFFERENCE" in cmp["difference_classes"]
        # (0.00005 + 0.0005) per 10 shares = 0.000055 per share.
        assert cmp["field_differences"]["cash_per_share"][
            "rounding_bound"] == "0.000055"


def test_b05r1_precision_evidence_unit_and_representability(
        db_session_factory):
    ex = date(2026, 6, 26)
    cutoff = datetime(2026, 12, 21, tzinfo=UTC)

    def run(left_detail):
        with _fresh_db() as db:
            xs.seed_source_lineage(db, observed_at=SEED_AT)
            ev = _event("280.2423", ex, "年度分红|2025年报",
                        record=date(2026, 6, 25))
            ev["detail"] = left_detail
            ca.ingest_corporate_actions(
                db, SID, [ev], source="akshare_cninfo_dividend",
                fetched_at=FETCH_LATE)
            ca.ingest_corporate_actions(
                db, SID, [_event("280.242", ex, None,
                                 record=date(2026, 6, 25),
                                 precision_places=3)],
                source="akshare_sina_dividend", fetched_at=FETCH_LATE)
            return xs.compare_corporate_actions(
                db, SID, ex, "akshare_cninfo_dividend",
                "akshare_sina_dividend", cutoff,
                observed_at=cutoff + timedelta(hours=1))

    # Unit mismatch: evidence claims per-share, record is per-10.
    cmp = run({"reported_precision": {"cash_amount": {
        "unit": "CNY_PER_SHARE", "decimal_places": 4,
        "evidence_ref": "probe://x"}}})
    assert "ROUNDING_DIFFERENCE" not in cmp["difference_classes"]
    # Unrepresentable: 280.2423 is not a 2dp reported value.
    cmp = run({"reported_precision": {"cash_amount": {
        "unit": "CNY_PER_10_SHARES", "decimal_places": 2,
        "evidence_ref": "probe://x"}}})
    assert "ROUNDING_DIFFERENCE" not in cmp["difference_classes"]
    # Missing evidence ref.
    cmp = run({"reported_precision": {"cash_amount": {
        "unit": "CNY_PER_10_SHARES", "decimal_places": 4}}})
    assert "ROUNDING_DIFFERENCE" not in cmp["difference_classes"]


def test_b05r1_rounding_converts_each_original_unit(
        db_session_factory):
    ex = date(2026, 6, 26)
    cutoff = datetime(2026, 12, 21, tzinfo=UTC)
    with db_session_factory() as db:
        _lineage(db, "corp_a", "up_a", domain="CORPORATE_ACTION",
                 evidenced=True)
        _lineage(db, "corp_b", "up_b", domain="CORPORATE_ACTION",
                 evidenced=True)
        left = _event("100.001", ex, record=date(2026, 6, 25),
                      precision_places=3)  # per 10 shares
        right = _event("10.00014", ex, record=date(2026, 6, 25))
        right["cash_unit"] = "CNY_PER_SHARE"
        right["detail"] = {"reported_precision": {"cash_amount": {
            "unit": "CNY_PER_SHARE", "decimal_places": 5,
            "evidence_ref": "probe://per-share-raw"}}}
        ca.ingest_corporate_actions(db, SID, [left], source="corp_a",
                                    fetched_at=FETCH_LATE)
        ca.ingest_corporate_actions(db, SID, [right], source="corp_b",
                                    fetched_at=FETCH_LATE)
        cmp = xs.compare_corporate_actions(
            db, SID, ex, "corp_a", "corp_b", cutoff,
            observed_at=cutoff + timedelta(hours=1))
        # bound = 0.0005/10 + 0.000005 = 0.000055; diff = 0.00004
        assert cmp["field_differences"]["cash_per_share"][
            "rounding_bound"] == "0.000055"
        assert cmp["field_differences"]["cash_per_share"][
            "verdict"] == "ROUNDING"


def test_b05r1_nonzero_within_tolerance_not_exact(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", close="1516.44")
        _bar(db, source="src_b", close="1516.45")  # one tick
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert "WITHIN_TOLERANCE_DIFFERENCE" in \
            cmp["difference_classes"]
        assert "EXACT_MATCH" not in cmp["difference_classes"]
        assert cmp["field_differences"]["close"]["verdict"] == \
            "WITHIN_TOLERANCE"


def test_b05r1_amount_relative_tolerance_profile(db_session_factory):
    with _fresh_db() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", amount="5000000000")
        _bar(db, source="src_b", amount="5000004000")  # rel 8e-7
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert cmp["field_differences"]["amount"]["verdict"] == \
            "WITHIN_TOLERANCE"
        assert "EXACT_MATCH" not in cmp["difference_classes"]
    with _fresh_db() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", amount="5000000000")
        _bar(db, source="src_b", amount="5001000000")  # rel 2e-4
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert cmp["field_differences"]["amount"]["verdict"] == \
            "CONFLICT"
        assert cmp["result_status"] == "CONFLICTED"


# --- 3. factor step ratio -------------------------------------------------------

def _factor_pair(db, base_a=date(2020, 1, 1), base_b=date(2015, 1, 1)):
    _lineage(db, "fac_a", "up_a", domain="ADJUST_FACTOR",
             evidenced=True)
    _lineage(db, "fac_b", "up_b", domain="ADJUST_FACTOR",
             evidenced=True)
    prev, eff = date(2026, 1, 1), date(2026, 6, 26)
    _factor(db, SID, "fac_a", prev, "2.0", base=base_a)
    _factor(db, SID, "fac_a", eff, "2.2", base=base_a)
    _factor(db, SID, "fac_b", prev, "5.0", base=base_b)
    _factor(db, SID, "fac_b", eff, "5.5", base=base_b)
    return prev, eff


def test_b05r1_factor_prev_date_must_precede(db_session_factory):
    with db_session_factory() as db:
        prev, eff = _factor_pair(db)
        cutoff = datetime(2026, 12, 21, tzinfo=UTC)
        for bad_prev in (eff, eff + timedelta(days=1)):
            with pytest.raises(ValueError):
                xs.compare_adjust_factors(
                    db, SID, eff, "fac_a", "fac_b", cutoff,
                    prev_effective_date=bad_prev,
                    observed_at=cutoff + timedelta(hours=1))


def test_b05r1_factor_prev_version_conflict_blocks(
        db_session_factory):
    with db_session_factory() as db:
        prev, eff = _factor_pair(db)
        from app.models import Quant2StockAdjustFactor
        row = db.scalars(select(Quant2StockAdjustFactor).where(
            Quant2StockAdjustFactor.source == "fac_b",
            Quant2StockAdjustFactor.effective_date == prev)).one()
        clone = Quant2StockAdjustFactor(
            security_id=row.security_id, market=row.market,
            code=row.code, effective_date=row.effective_date,
            factor=Decimal("9.9"), factor_convention="CUMULATIVE",
            base_date=row.base_date, source=row.source,
            source_record_id=row.source_record_id, version="vX",
            raw_payload_hash="e" * 64, fetched_at=row.fetched_at,
            available_at=row.available_at,
            available_at_basis=row.available_at_basis,
            basis_level=row.basis_level,
            evidence_class=row.evidence_class,
            quality_status=row.quality_status, detail={})
        db.add(clone)
        db.commit()
        cutoff = datetime(2026, 12, 21, tzinfo=UTC)
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", cutoff,
            prev_effective_date=prev,
            observed_at=cutoff + timedelta(hours=1))
        assert "VERSION_CONFLICT" in cmp["difference_classes"]
        assert cmp["result_status"] == "CONFLICTED"


def test_b05r1_factor_step_caliber_binding_and_intermediate(
        db_session_factory):
    cutoff = datetime(2026, 12, 21, tzinfo=UTC)
    with _fresh_db() as db:
        prev, eff = _factor_pair(db)
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", cutoff,
            prev_effective_date=prev,
            observed_at=cutoff + timedelta(hours=1))
        assert cmp["result_status"] == "VERIFIED_CURRENT"
        status = xs.status_at_cutoff(
            db, SID, cutoff + timedelta(hours=2), "ADJUST_FACTOR")
        bound = status["items"][0]["detail"]["bound_records"]
        assert set(bound) == {"left_current", "left_prev",
                              "right_current", "right_prev"}
        for ref in bound.values():
            assert ref["record_id"] and ref["version"]
            assert ref["raw_payload_hash"] and ref["available_at"]
        assert len(status["items"][0]["evidence_refs"]) == 4
    with _fresh_db() as db:
        # Prev/current base not proven equal within a source.
        _lineage(db, "fac_a", "up_a", domain="ADJUST_FACTOR",
                 evidenced=True)
        _lineage(db, "fac_b", "up_b", domain="ADJUST_FACTOR",
                 evidenced=True)
        prev, eff = date(2026, 1, 1), date(2026, 6, 26)
        _factor(db, SID, "fac_a", prev, "2.0", base=date(2020, 1, 1))
        _factor(db, SID, "fac_a", eff, "2.2", base=date(2021, 1, 1))
        _factor(db, SID, "fac_b", prev, "5.0", base=date(2015, 1, 1))
        _factor(db, SID, "fac_b", eff, "5.5", base=date(2015, 1, 1))
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", cutoff,
            prev_effective_date=prev,
            observed_at=cutoff + timedelta(hours=1))
        assert cmp["comparability_status"] == "NOT_COMPARABLE"
        assert cmp["result_status"] == "UNRESOLVED"
    with _fresh_db() as db:
        # An intermediate step inside the ratio blocks it.
        prev, eff = _factor_pair(db)
        _factor(db, SID, "fac_a", date(2026, 3, 1), "2.1",
                base=date(2020, 1, 1))
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", cutoff,
            prev_effective_date=prev,
            observed_at=cutoff + timedelta(hours=1))
        assert cmp["comparability_status"] == "NOT_COMPARABLE"
        assert cmp["result_status"] == "UNRESOLVED"


def test_b05r1_factor_historical_requires_all_a(db_session_factory):
    cutoff = datetime(2026, 12, 21, tzinfo=UTC)
    with _fresh_db() as db:
        # Prev records are late backfill (B): current agreement must
        # not upgrade to historical PIT.
        prev, eff = _factor_pair(db)
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", cutoff,
            prev_effective_date=prev, scope="HISTORICAL_PIT",
            observed_at=cutoff + timedelta(hours=1))
        assert cmp["result_status"] == "PENDING_VERIFICATION"
    with _fresh_db() as db:
        _lineage(db, "fac_a", "up_a", domain="ADJUST_FACTOR",
                 evidenced=True,
                 observed=datetime(2026, 6, 1, tzinfo=UTC))
        _lineage(db, "fac_b", "up_b", domain="ADJUST_FACTOR",
                 evidenced=True,
                 observed=datetime(2026, 6, 1, tzinfo=UTC))
        prev, eff = date(2026, 6, 24), date(2026, 6, 26)
        for source, base, pv, cv in (
                ("fac_a", date(2020, 1, 1), "2.0", "2.2"),
                ("fac_b", date(2015, 1, 1), "5.0", "5.5")):
            _factor(db, SID, source, prev, pv, base=base,
                    fetched=datetime(2026, 6, 25, 9, tzinfo=UTC))
            _factor(db, SID, source, eff, cv, base=base,
                    fetched=datetime(2026, 6, 26, 9, tzinfo=UTC))
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b",
            datetime(2026, 6, 27, tzinfo=UTC),
            prev_effective_date=prev, scope="HISTORICAL_PIT",
            observed_at=datetime(2026, 6, 27, 1, tzinfo=UTC))
        assert cmp["result_status"] == "VERIFIED_HISTORICAL_PIT"
        assert cmp["formal_research_eligible"] is False


def test_b05r1_factor_b04_fail_blocks_verified(db_session_factory):
    with db_session_factory() as db:
        prev, eff = _factor_pair(db)
        from app.models import Quant2FactorVerificationEvidence
        db.add(Quant2FactorVerificationEvidence(
            security_id=SID, market="CN_SH", code="600519",
            factor_effective_date=eff,
            verification_cutoff=datetime(2026, 12, 20, tzinfo=UTC),
            verified_at=datetime(2026, 12, 20, 1, tzinfo=UTC),
            dim_convention="PASS", dim_effective_date="PASS",
            dim_event_mapping="PASS", dim_numeric="FAIL",
            dim_source_authenticity="UNKNOWN",
            dim_historical_availability="BLOCKED",
            dim_revision_completeness="UNKNOWN",
            formal_research_eligible=False,
            tolerance=Decimal("0.000001"), evidence_hash="b" * 64,
            detail={}))
        db.commit()
        cutoff = datetime(2026, 12, 21, tzinfo=UTC)
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", cutoff,
            prev_effective_date=prev,
            observed_at=cutoff + timedelta(hours=1))
        assert cmp["result_status"] == "PENDING_VERIFICATION"
        assert cmp["formal_research_eligible"] is False
        assert cmp["b04_status"] == "B04_EVIDENCE"


# --- 4. PIT supersedes / governance ---------------------------------------------

def _conflict_evidence(db):
    _evidenced_pair(db)
    _bar(db, source="src_a", close="1516.44")
    _bar(db, source="src_b", close="1517.44")
    return xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                  CUTOFF, observed_at=OBSERVED)


def test_b05r1_supersedes_relation_validation(db_session_factory):
    with db_session_factory() as db:
        c1 = _conflict_evidence(db)
        later = datetime(2026, 12, 21, tzinfo=UTC)
        # Nonexistent target.
        with pytest.raises(ValueError):
            xs.compare_stock_daily(
                db, SID, TD, "src_a", "src_b", later,
                observed_at=later + timedelta(hours=1),
                supersedes_evidence_id="no-such-evidence")
        # Different security / logical key.
        _bar(db, sid="CN_SZ:000001", source="src_a", close="11.70")
        _bar(db, sid="CN_SZ:000001", source="src_b", close="11.70")
        with pytest.raises(ValueError):
            xs.compare_stock_daily(
                db, "CN_SZ:000001", TD, "src_a", "src_b", later,
                observed_at=later + timedelta(hours=1),
                supersedes_evidence_id=c1["evidence_id"])
        # Different comparison scope.
        with pytest.raises(ValueError):
            xs.compare_stock_daily(
                db, SID, TD, "src_a", "src_b", later,
                scope="HISTORICAL_PIT",
                observed_at=later + timedelta(hours=1),
                supersedes_evidence_id=c1["evidence_id"])
        # Different source pair.
        _lineage(db, "src_c", "upstream_c", evidenced=True)
        _bar(db, source="src_c", close="1516.44")
        with pytest.raises(ValueError):
            xs.compare_stock_daily(
                db, SID, TD, "src_a", "src_c", later,
                observed_at=later + timedelta(hours=1),
                supersedes_evidence_id=c1["evidence_id"])
        # No strict time order (same cutoff).
        with pytest.raises(ValueError):
            xs.compare_stock_daily(
                db, SID, TD, "src_a", "src_b", CUTOFF,
                observed_at=OBSERVED + timedelta(hours=1),
                supersedes_evidence_id=c1["evidence_id"])


def test_b05r1_forged_future_supersedes_never_rewrites(
        db_session_factory):
    with db_session_factory() as db:
        c1 = _conflict_evidence(db)
        from app.models import Quant2CrossSourceEvidence
        forged = Quant2CrossSourceEvidence(
            security_id="CN_SZ:000001", market="CN_SZ", code="000001",
            data_domain="STOCK_DAILY", logical_key="forged",
            comparison_scope="CURRENT",
            verification_cutoff=datetime(2026, 12, 20, tzinfo=UTC),
            observed_at=datetime(2026, 12, 20, 1, tzinfo=UTC),
            available_at=datetime(2026, 12, 20, 1, tzinfo=UTC),
            left_source="x", right_source="y", source_count=2,
            independence_status="UNKNOWN",
            comparability_status="COMPARABLE",
            difference_classes=["EXACT_MATCH"],
            result_status="PENDING_VERIFICATION",
            rule_version=xs.RULE_VERSION,
            tolerance_profile="stock-daily-cny-v2",
            supersedes_evidence_id=c1["evidence_id"],
            evidence_hash="f" * 64, detail={})
        db.add(forged)
        db.commit()
        # Before and after the forged row's availability, the real
        # conflict stays current: mismatched supersedes is ignored.
        for query in (OBSERVED + timedelta(hours=1),
                      datetime(2026, 12, 22, tzinfo=UTC)):
            status = xs.status_at_cutoff(db, SID, query)
            item = [i for i in status["items"]
                    if i["id"] == c1["evidence_id"]][0]
            assert item["result_status"] == "CONFLICTED"
        assert xs.list_conflicts(
            db, datetime(2026, 12, 22, tzinfo=UTC), SID)["count"] == 1


def test_b05r1_governance_bound_candidate_and_strict_time(
        db_session_factory):
    with db_session_factory() as db:
        c1 = _conflict_evidence(db)
        status = xs.status_at_cutoff(db, SID,
                                     OBSERVED + timedelta(hours=1))
        bound_id = status["items"][0]["left_record_id"]
        # Arbitrary / future record cannot be selected.
        with pytest.raises(ValueError):
            xs.record_governance_action(
                db, c1["evidence_id"], "SELECTED_CANDIDATE",
                actor="owner", basis="x", scope="CURRENT",
                selected_candidate_source="src_a",
                selected_candidate_record_id="some-future-record",
                observed_at=OBSERVED + timedelta(hours=1))
        # Backdated governance (before evidence availability).
        with pytest.raises(ValueError):
            xs.record_governance_action(
                db, c1["evidence_id"], "ACKNOWLEDGED", actor="owner",
                basis="x", scope="CURRENT", observed_at=OBSERVED)
        out = xs.record_governance_action(
            db, c1["evidence_id"], "SELECTED_CANDIDATE",
            actor="owner", basis="bound record chosen",
            scope="CURRENT_DISPLAY_ONLY",
            selected_candidate_source="src_a",
            observed_at=OBSERVED + timedelta(hours=1))
        assert out["selected_candidate_record_id"] == bound_id
        # Same-instant second action: no time-offset tolerance.
        with pytest.raises(ValueError):
            xs.record_governance_action(
                db, c1["evidence_id"], "ACKNOWLEDGED", actor="owner",
                basis="x", scope="CURRENT",
                observed_at=OBSERVED + timedelta(hours=1))


def test_b05r1_governance_forged_chain_hidden_at_cutoff(
        db_session_factory):
    with db_session_factory() as db:
        c1 = _conflict_evidence(db)
        from app.models import Quant2ConflictGovernanceVersion
        # Forged: prev chain broken and available before evidence.
        for avail, prev_id in (
                (OBSERVED - timedelta(hours=1), None),
                (OBSERVED + timedelta(hours=1), "forged-prev")):
            db.add(Quant2ConflictGovernanceVersion(
                evidence_id=c1["evidence_id"], security_id=SID,
                market="CN_SH", code="600519", action="ACKNOWLEDGED",
                actor="forger", basis="x", scope="CURRENT",
                observed_at=avail, available_at=avail,
                prev_action_id=prev_id, action_hash="a" * 64,
                detail={}))
        db.commit()
        status = xs.status_at_cutoff(db, SID,
                                     OBSERVED + timedelta(hours=2))
        assert status["items"][0]["governance_actions"] == []


def test_b05r1_conflicts_coverage_audit_vs_current(
        db_session_factory):
    with db_session_factory() as db:
        c1 = _conflict_evidence(db)
        _bar(db, source="src_b", close="1516.44",
             fetched=datetime(2026, 12, 20, 9, tzinfo=UTC))
        xs.compare_stock_daily(
            db, SID, TD, "src_a", "src_b",
            datetime(2026, 12, 21, tzinfo=UTC),
            observed_at=datetime(2026, 12, 21, 1, tzinfo=UTC),
            supersedes_evidence_id=c1["evidence_id"])
        query = datetime(2026, 12, 21, 2, tzinfo=UTC)
        conflicts = xs.list_conflicts(db, query, SID)
        assert conflicts["count"] == 0
        assert conflicts["superseded_count"] == 1
        cov = xs.coverage_report(db, query)
        assert cov["by_result"] == {"SUPERSEDED": 1,
                                    "VERIFIED_CURRENT": 1}
        assert cov["audit_by_stored_result"] == {
            "CONFLICTED": 1, "VERIFIED_CURRENT": 1}
        assert cov["verified_current"] == 1
        assert cov["conflicted"] == 0
        assert cov["cross_source_verified_gate"] == "BLOCKED"
        assert cov["formal_research_gate"] == "BLOCKED"


# --- 5. independence / caliber ---------------------------------------------------

def test_b05r1_cross_domain_lineage_never_grants_independence(
        db_session_factory):
    with _fresh_db() as db:
        _evidenced_pair(db)  # STOCK_DAILY only
        out = xs.independence_assessment(db, "src_a", "src_b",
                                         "ADJUST_FACTOR", CUTOFF)
        assert out["status"] == "UNKNOWN"
        assert out["independent_source_count"] is None
    with _fresh_db() as db:
        # Same upstream in another domain: pseudo-independence.
        _lineage(db, "daily_x", "sina", domain="STOCK_DAILY")
        _lineage(db, "factor_x", "sina", domain="ADJUST_FACTOR")
        out = xs.independence_assessment(db, "daily_x", "factor_x",
                                         "ADJUST_FACTOR", CUTOFF)
        assert out["status"] == "SAME_UPSTREAM"


def test_b05r1_lineage_conflict_and_backdating_fail_closed(
        db_session_factory):
    with db_session_factory() as db:
        _lineage(db, "src_a", "upstream_a", evidenced=True)
        with pytest.raises(ValueError):
            _lineage(db, "src_a", "upstream_z", evidenced=True,
                     observed=SEED_AT)  # backdated/equal
        _lineage(db, "src_b", "upstream_b", evidenced=True)
        # Forged same-instant conflicting lineage for src_a.
        from app.models import Quant2SourceLineageVersion
        db.add(Quant2SourceLineageVersion(
            provider_id="src_a", upstream_source_id="upstream_evil",
            source_family="evil", data_domain="STOCK_DAILY",
            interface="src_a_iface", source_role="AGGREGATOR",
            authorization_status="UNVERIFIED",
            independence_status="INDEPENDENT_EVIDENCED",
            independence_evidence_ref="evidence://evil",
            observed_at=SEED_AT, available_at=SEED_AT,
            available_at_basis="FIRST_OBSERVED", basis_level="B",
            version="vX", raw_payload_hash="d" * 64, detail={}))
        db.commit()
        out = xs.independence_assessment(db, "src_a", "src_b",
                                         "STOCK_DAILY", CUTOFF)
        assert out["status"] == "UNKNOWN"
        assert out["detail"]["lineage_conflict"] is True


def test_b05r1_forward_adjusted_pair_not_comparable(
        db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", adjustment="FORWARD")
        _bar(db, source="src_b", adjustment="FORWARD")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert cmp["comparability_status"] == "NOT_COMPARABLE"
        assert "SEMANTIC_MISMATCH" in cmp["difference_classes"]
        assert cmp["field_differences"] == {}
        assert cmp["result_status"] == "UNRESOLVED"


def test_b05r1_corp_currency_status_composition_rights(
        db_session_factory):
    cutoff = datetime(2026, 12, 21, tzinfo=UTC)

    def run(left_ev, right_ev):
        with _fresh_db() as db:
            _lineage(db, "corp_a", "up_a", domain="CORPORATE_ACTION",
                     evidenced=True)
            _lineage(db, "corp_b", "up_b", domain="CORPORATE_ACTION",
                     evidenced=True)
            ex = date(2026, 6, 26)
            ca.ingest_corporate_actions(db, SID, [left_ev],
                                        source="corp_a",
                                        fetched_at=FETCH_LATE)
            ca.ingest_corporate_actions(db, SID, [right_ev],
                                        source="corp_b",
                                        fetched_at=FETCH_LATE)
            return xs.compare_corporate_actions(
                db, SID, ex, "corp_a", "corp_b", cutoff,
                observed_at=cutoff + timedelta(hours=1))

    ex = date(2026, 6, 26)
    # Currency mismatch.
    left = _event("100", ex, record=date(2026, 6, 25))
    right = _event("100", ex, record=date(2026, 6, 25))
    right["cash_currency"] = "HKD"
    cmp = run(left, right)
    assert cmp["comparability_status"] == "NOT_COMPARABLE"
    assert cmp["result_status"] == "UNRESOLVED"
    # Cancelled vs implemented.
    right = _event("100", ex, record=date(2026, 6, 25))
    right["event_status"] = "CANCELLED"
    cmp = run(_event("100", ex, record=date(2026, 6, 25)), right)
    assert cmp["comparability_status"] == "NOT_COMPARABLE"
    assert "SEMANTIC_MISMATCH" in cmp["difference_classes"]
    # Same share total, different composition (bonus vs capitaliz.).
    left = _event("0", ex, record=date(2026, 6, 25))
    left["bonus_ratio"] = Decimal("10")
    right = _event("0", ex, record=date(2026, 6, 25))
    right["capitalization_ratio"] = Decimal("10")
    cmp = run(left, right)
    assert "SEMANTIC_MISMATCH" in cmp["difference_classes"]
    assert cmp["result_status"] != "VERIFIED_CURRENT"
    # Rights difference behind matching cash.
    left = _event("100", ex, record=date(2026, 6, 25))
    left["rights_ratio"] = Decimal("3")
    left["rights_price"] = Decimal("10")
    right = _event("100", ex, record=date(2026, 6, 25))
    cmp = run(left, right)
    assert "NUMERIC_CONFLICT" in cmp["difference_classes"]
    assert cmp["result_status"] == "CONFLICTED"


def test_b05r1_corp_version_conflict_same_instant(db_session_factory):
    with db_session_factory() as db:
        xs.seed_source_lineage(db, observed_at=SEED_AT)
        ex = date(2026, 6, 26)
        ca.ingest_corporate_actions(
            db, SID, [_event("100", ex, record=date(2026, 6, 25))],
            source="akshare_cninfo_dividend", fetched_at=FETCH_LATE)
        ca.ingest_corporate_actions(
            db, SID, [_event("100", ex, record=date(2026, 6, 25))],
            source="akshare_sina_dividend", fetched_at=FETCH_LATE)
        from app.models import Quant2CorporateActionVersion
        row = db.scalars(select(Quant2CorporateActionVersion).where(
            Quant2CorporateActionVersion.source
            == "akshare_sina_dividend")).one()
        clone = Quant2CorporateActionVersion(
            security_id=row.security_id, market=row.market,
            code=row.code, event_type=row.event_type,
            event_subtype=row.event_subtype,
            event_status=row.event_status,
            announcement_date=row.announcement_date,
            record_date=row.record_date, ex_date=row.ex_date,
            implementation_date=row.implementation_date,
            payment_date=row.payment_date,
            cash_amount=Decimal("999"), cash_unit=row.cash_unit,
            cash_currency=row.cash_currency,
            bonus_ratio=row.bonus_ratio,
            capitalization_ratio=row.capitalization_ratio,
            split_ratio=row.split_ratio, ratio_unit=row.ratio_unit,
            source=row.source, source_record_id=row.source_record_id,
            observed_at=row.observed_at, available_at=row.available_at,
            available_at_basis=row.available_at_basis,
            basis_level=row.basis_level,
            evidence_class=row.evidence_class,
            quality_status=row.quality_status, version="vX",
            raw_payload_hash="c" * 64, detail={})
        db.add(clone)
        db.commit()
        cutoff = datetime(2026, 12, 21, tzinfo=UTC)
        cmp = xs.compare_corporate_actions(
            db, SID, ex, "akshare_cninfo_dividend",
            "akshare_sina_dividend", cutoff,
            observed_at=cutoff + timedelta(hours=1))
        assert "VERSION_CONFLICT" in cmp["difference_classes"]
        assert cmp["result_status"] == "CONFLICTED"


def test_b05r1_evidence_binds_lineage_versions(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a")
        _bar(db, source="src_b")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert cmp["result_status"] == "VERIFIED_CURRENT"
        status = xs.status_at_cutoff(db, SID,
                                     OBSERVED + timedelta(hours=1))
        detail = status["items"][0]["independence_detail"]
        for side in ("left_lineage", "right_lineage"):
            assert detail[side]["id"]
            assert detail[side]["version"] == "v1"
            assert detail[side]["data_domain"] == "STOCK_DAILY"
            assert detail[side]["raw_payload_hash"]
            assert detail[side]["independence_evidence_ref"]


# --- 6. acceptance infrastructure ------------------------------------------------

def test_b05r1_script_nodes_contract_and_manifest_refs():
    script = Path(__file__).resolve().parents[2] / "docs" / "quant" / \
        "d02" / "D02-B05-Docker-PG-Acceptance.ps1"
    s = script.read_text(encoding="ascii")
    nodes = re.findall(r'"(tests/test_quant2_d02b05[^"]+::[^"]+)"', s)
    assert len(nodes) == len(set(nodes))
    here = Path(__file__).parent
    actual = []
    for fname in ("test_quant2_d02b05_cross_source.py",
                  "test_quant2_d02b05_contracts.py",
                  "test_quant2_d02b05_r1.py",
                  "test_quant2_d02b05_r2.py",
                  "test_quant2_d02b05_r3.py"):
        text = (here / fname).read_text()
        for fn in re.findall(r"^def (test_b05\w+)\(", text, re.M):
            actual.append(f"tests/{fname}::{fn}")
    assert sorted(nodes) == sorted(actual)
    # 45 original B05 nodes retained, R1 nodes added on top.
    assert len(actual) > 45
    m = re.search(r"exactly (\d+) required", s)
    assert m and int(m.group(1)) == len(nodes)
    contract = re.findall(
        r'"((?:TABLE|PK|INDEX|CHECK|FKCOUNT|UNIQUECOUNT)\|[^"]+)"', s)
    assert len(contract) == 60
    # No manifest reference to a nonexistent test file.
    assert "test_quant2_d02b05_r3_frozen_integrity.py" not in s
    assert "test_quant2_d02b05_r1.py" in s
    assert "test_quant2_d02b05_r3.py" in s
