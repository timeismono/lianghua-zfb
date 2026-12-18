"""D02-B05 multi-source cross-validation & conflict governance."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from app.quant2.services import corporate_action_service as ca
from app.quant2.services import cross_source_service as xs
from app.quant2.services import stock_adjustment_service as st

UTC = timezone.utc
SID = "CN_SH:600519"
TD = date(2026, 12, 18)
SEED_AT = datetime(2026, 12, 1, tzinfo=UTC)
FETCH = datetime(2026, 12, 18, 9, tzinfo=UTC)       # 17:00 Shanghai
FETCH_LATE = datetime(2026, 12, 20, 9, tzinfo=UTC)  # backfill B-level
CUTOFF = datetime(2026, 12, 19, tzinfo=UTC)
OBSERVED = datetime(2026, 12, 19, 1, tzinfo=UTC)


def _bar(db, sid=SID, source="akshare_sina", close="1516.44",
         fetched=FETCH, td=TD, volume="3347004", volume_unit="SHARES",
         amount="5044425977", amount_unit="CNY", adjustment="NONE"):
    c = Decimal(close)
    return st.ingest_stock_daily(
        db, sid, [{"trade_date": td, "open": c, "high": c, "low": c,
                   "close": c,
                   "volume": Decimal(volume) if volume else None,
                   "amount": Decimal(amount) if amount else None}],
        source=source, fetched_at=fetched, adjustment=adjustment,
        volume_unit=volume_unit, amount_unit=amount_unit)


def _lineage(db, provider, upstream, domain="STOCK_DAILY",
             evidenced=False, observed=SEED_AT):
    return xs.register_source_lineage(db, dict(
        provider_id=provider, upstream_source_id=upstream,
        source_family=upstream, data_domain=domain,
        interface=f"{provider}_iface", source_role="AGGREGATOR",
        authorization_status="UNVERIFIED",
        supported_markets=["CN_SH", "CN_SZ"],
        supported_security_types=["STOCK"], supported_fields=["close"],
        time_precision="DATE", semantic_basis="UNADJUSTED",
        units={"price": "CNY"},
        independence_status="INDEPENDENT_EVIDENCED" if evidenced
        else "UNKNOWN",
        independence_evidence_ref=f"evidence://{provider}"
        if evidenced else None), observed_at=observed)


def _evidenced_pair(db):
    _lineage(db, "src_a", "upstream_a", evidenced=True)
    _lineage(db, "src_b", "upstream_b", evidenced=True)


def _event(cash, ex, subtype=None, record=None, ann=None,
           precision_places=None):
    detail = {}
    if precision_places is not None:
        detail["reported_precision"] = {"cash_amount": {
            "unit": "CNY_PER_10_SHARES",
            "decimal_places": precision_places,
            "evidence_ref": "probe://2026-12-18-raw-reported-text"}}
    return {"detail": detail,
            "announcement_date": ann, "record_date": record or ex,
            "ex_date": ex, "implementation_date": ex,
            "payment_date": ex, "cash_amount": Decimal(cash),
            "bonus_ratio": Decimal(0), "capitalization_ratio": Decimal(0),
            "split_ratio": Decimal(0), "rights_ratio": None,
            "rights_price": None, "cash_unit": "CNY_PER_10_SHARES",
            "ratio_unit": "PER_10_SHARES", "event_subtype": subtype,
            "event_status": "IMPLEMENTED"}


# --- independence -------------------------------------------------------------

def test_b05_pseudo_independence_same_upstream(db_session_factory):
    with db_session_factory() as db:
        xs.seed_source_lineage(db, observed_at=SEED_AT)
        _lineage(db, "sina_direct", "sina")
        out = xs.independence_assessment(
            db, "akshare_sina", "sina_direct", "STOCK_DAILY", CUTOFF)
        assert out["status"] == "SAME_UPSTREAM"
        assert out["source_count"] == 2
        assert out["independent_source_count"] == 1
        same = xs.independence_assessment(
            db, "akshare_sina", "akshare_sina", "STOCK_DAILY", CUTOFF)
        assert same["status"] == "SAME_UPSTREAM"
        # exact agreement of same-upstream sources never verifies
        _bar(db, source="akshare_sina")
        _bar(db, source="sina_direct")
        cmp = xs.compare_stock_daily(
            db, SID, TD, "akshare_sina", "sina_direct", CUTOFF,
            observed_at=OBSERVED)
        assert cmp["result_status"] == "PENDING_VERIFICATION"
        assert "EXACT_MATCH" in cmp["difference_classes"]


def test_b05_independence_unknown_default(db_session_factory):
    with db_session_factory() as db:
        xs.seed_source_lineage(db, observed_at=SEED_AT)
        out = xs.independence_assessment(
            db, "akshare_sina", "akshare_tx", "STOCK_DAILY", CUTOFF)
        assert out["status"] == "UNKNOWN"
        assert out["independent_source_count"] is None
        _bar(db, source="akshare_sina")
        _bar(db, source="akshare_tx", volume_unit="SHARES")
        cmp = xs.compare_stock_daily(
            db, SID, TD, "akshare_sina", "akshare_tx", CUTOFF,
            observed_at=OBSERVED)
        assert cmp["result_status"] == "PENDING_VERIFICATION"
        assert "SOURCE_INDEPENDENCE_UNKNOWN" in \
            cmp["difference_classes"]
        assert cmp["formal_research_eligible"] is False


def test_b05_independence_evidenced_distinct_upstreams(
        db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        out = xs.independence_assessment(db, "src_a", "src_b",
                                         "STOCK_DAILY", CUTOFF)
        assert out["status"] == "INDEPENDENT_EVIDENCED"
        assert out["independent_source_count"] == 2
        with pytest.raises(ValueError):
            xs.register_source_lineage(db, dict(
                provider_id="src_c", upstream_source_id="up_c",
                data_domain="STOCK_DAILY", interface="x",
                independence_status="INDEPENDENT_EVIDENCED"),
                observed_at=SEED_AT)


def test_b05_lineage_future_not_visible_at_cutoff(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)  # seeded 2026-12-01
        early = datetime(2026, 11, 30, tzinfo=UTC)
        out = xs.independence_assessment(db, "src_a", "src_b",
                                         "STOCK_DAILY", early)
        assert out["status"] == "UNKNOWN"
        assert xs.list_source_lineage(db, early)["items"] == []


def test_b05_lineage_aba_versions_retained(db_session_factory):
    with db_session_factory() as db:
        _lineage(db, "src_a", "upstream_a")
        _lineage(db, "src_a", "upstream_b",
                 observed=SEED_AT + timedelta(days=1))
        _lineage(db, "src_a", "upstream_a",
                 observed=SEED_AT + timedelta(days=2))
        from app.models import Quant2SourceLineageVersion
        rows = db.query(Quant2SourceLineageVersion).filter_by(
            provider_id="src_a").all()
        assert len(rows) == 3
        assert [r.version for r in rows] == ["v1", "v2", "v3"]


# --- comparability / units / numeric -------------------------------------------

def test_b05_cross_market_same_code_distinct(db_session_factory):
    with db_session_factory() as db:
        xs.seed_source_lineage(db, observed_at=SEED_AT)
        _bar(db, sid="CN_SZ:000001", source="akshare_sina",
             close="11.70")
        _bar(db, sid="CN_SH:000001", source="akshare_sina",
             close="99.00")
        cmp = xs.compare_stock_daily(
            db, "CN_SZ:000001", TD, "akshare_sina", "akshare_tx",
            CUTOFF, observed_at=OBSERVED)
        # SH bar with same code never substitutes for SZ right side
        assert "MISSING_DATA" in cmp["difference_classes"]
        assert cmp["normalized"]["left"]["close"] == "11.7"
        assert cmp["normalized"]["right"] == {}


def test_b05_adjustment_basis_isolation(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", adjustment="NONE")
        _bar(db, source="src_b", adjustment="FORWARD")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert cmp["comparability_status"] == "NOT_COMPARABLE"
        assert "SEMANTIC_MISMATCH" in cmp["difference_classes"]
        assert cmp["result_status"] == "UNRESOLVED"
        assert cmp["field_differences"] == {}  # no numeric verdict


def test_b05_unit_conversion_lots_and_ten_thousand(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", volume="100", volume_unit="LOTS",
             amount="100", amount_unit="CNY_TEN_THOUSAND")
        _bar(db, source="src_b", volume="10000", volume_unit="SHARES",
             amount="1000000", amount_unit="CNY")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert cmp["result_status"] == "VERIFIED_CURRENT"
        assert cmp["normalized"]["left"]["volume"] == "10000"
        assert cmp["normalized"]["left"]["amount"] == "1000000"
        assert xs.normalize_amount(Decimal(5), "CNY_THOUSAND") == 5000
        assert xs.normalize_volume(Decimal(5), "UNKNOWN") is None


def test_b05_unit_unknown_blocks_numeric(db_session_factory):
    with db_session_factory() as db:
        xs.seed_source_lineage(db, observed_at=SEED_AT)
        _bar(db, source="akshare_sina")
        _bar(db, source="akshare_tx", volume_unit="UNKNOWN",
             amount_unit="UNKNOWN")
        cmp = xs.compare_stock_daily(
            db, SID, TD, "akshare_sina", "akshare_tx", CUTOFF,
            observed_at=OBSERVED)
        assert "UNIT_MISMATCH" in cmp["difference_classes"]
        assert cmp["result_status"] == "UNRESOLVED"


def test_b05_rounding_dividend_600519(db_session_factory):
    """Real probe values: cninfo 280.2423 vs sina 280.242 per 10."""
    with db_session_factory() as db:
        xs.seed_source_lineage(db, observed_at=SEED_AT)
        ex = date(2026, 6, 26)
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
            "akshare_sina_dividend", datetime(2026, 12, 21, tzinfo=UTC),
            observed_at=datetime(2026, 12, 21, 1, tzinfo=UTC))
        assert "ROUNDING_DIFFERENCE" in cmp["difference_classes"]
        assert "NUMERIC_CONFLICT" not in cmp["difference_classes"]
        assert cmp["field_differences"]["cash_per_share"]["verdict"] \
            == "ROUNDING"
        # independence unproven: still not verified
        assert cmp["result_status"] == "PENDING_VERIFICATION"


def test_b05_numeric_conflict_over_tolerance(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", close="1516.44")
        _bar(db, source="src_b", close="1517.44")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert cmp["result_status"] == "CONFLICTED"
        assert "NUMERIC_CONFLICT" in cmp["difference_classes"]
        conflicts = xs.list_conflicts(
            db, OBSERVED + timedelta(hours=1), SID)
        assert conflicts["count"] == 1
        # no default primary / majority / latest selection recorded
        assert conflicts["conflicts"][0][
            "selected_candidate_source"] is None


def test_b05_source_lag_corporate_action(db_session_factory):
    """Real probe: cninfo 600519 latest ex 2026-06-26, sina has
    2026-12-18 ex 10派256.0 (supplier lag, not a numeric conflict)."""
    with db_session_factory() as db:
        xs.seed_source_lineage(db, observed_at=SEED_AT)
        ca.ingest_corporate_actions(
            db, SID, [_event("280.2423", date(2026, 6, 26),
                             "年度分红|2025年报")],
            source="akshare_cninfo_dividend", fetched_at=FETCH_LATE)
        ca.ingest_corporate_actions(
            db, SID, [_event("256.0", date(2026, 12, 18))],
            source="akshare_sina_dividend", fetched_at=FETCH_LATE)
        cmp = xs.compare_corporate_actions(
            db, SID, date(2026, 12, 18), "akshare_cninfo_dividend",
            "akshare_sina_dividend",
            datetime(2026, 12, 21, tzinfo=UTC),
            observed_at=datetime(2026, 12, 21, 1, tzinfo=UTC))
        assert "MISSING_DATA" in cmp["difference_classes"]
        assert "SOURCE_LAG" in cmp["difference_classes"]
        assert cmp["result_status"] == "UNRESOLVED"


def test_b05_missing_data_not_zero_filled(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", volume=None, amount=None)
        _bar(db, source="src_b")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert "MISSING_DATA" in cmp["difference_classes"]
        assert cmp["normalized"]["left"]["volume"] is None
        assert cmp["result_status"] == "UNRESOLVED"


def test_b05_granularity_300750_annual_special(db_session_factory):
    """Real probe: cninfo 2026-04-22 annual 21.78 + special 47.79;
    sina single row 21.78 only."""
    with db_session_factory() as db:
        xs.seed_source_lineage(db, observed_at=SEED_AT)
        sid, ex = "CN_SZ:300750", date(2026, 4, 22)
        ca.ingest_corporate_actions(
            db, sid, [_event("21.78", ex, "年度分红|2025年报",
                             record=date(2026, 4, 21)),
                      _event("47.79", ex, "特别分红|2025年报",
                             record=date(2026, 4, 21))],
            source="akshare_cninfo_dividend", fetched_at=FETCH_LATE)
        ca.ingest_corporate_actions(
            db, sid, [_event("21.78", ex, None,
                             record=date(2026, 4, 21))],
            source="akshare_sina_dividend", fetched_at=FETCH_LATE)
        cmp = xs.compare_corporate_actions(
            db, sid, ex, "akshare_cninfo_dividend",
            "akshare_sina_dividend", datetime(2026, 12, 21, tzinfo=UTC),
            observed_at=datetime(2026, 12, 21, 1, tzinfo=UTC))
        assert "EVENT_GRANULARITY_MISMATCH" in \
            cmp["difference_classes"]
        assert "NUMERIC_CONFLICT" in cmp["difference_classes"]
        assert cmp["normalized"]["left"]["cash_per_share"] == "6.957"
        assert cmp["result_status"] == "CONFLICTED"


def test_b05_temporal_mismatch_record_date(db_session_factory):
    with db_session_factory() as db:
        xs.seed_source_lineage(db, observed_at=SEED_AT)
        ex = date(2026, 6, 26)
        ca.ingest_corporate_actions(
            db, SID, [_event("100", ex, record=date(2026, 6, 25))],
            source="akshare_cninfo_dividend", fetched_at=FETCH_LATE)
        ca.ingest_corporate_actions(
            db, SID, [_event("100", ex, record=date(2026, 6, 24))],
            source="akshare_sina_dividend", fetched_at=FETCH_LATE)
        cmp = xs.compare_corporate_actions(
            db, SID, ex, "akshare_cninfo_dividend",
            "akshare_sina_dividend", datetime(2026, 12, 21, tzinfo=UTC),
            observed_at=datetime(2026, 12, 21, 1, tzinfo=UTC))
        assert "TEMPORAL_MISMATCH" in cmp["difference_classes"]
        assert cmp["result_status"] == "UNRESOLVED"


# --- factors --------------------------------------------------------------------

def _factor(db, sid, source, eff, value, base=None, fetched=FETCH_LATE):
    return st.ingest_adjust_factors(
        db, sid, [{"effective_date": eff, "factor": Decimal(value),
                   "base_date": base}],
        source=source, fetched_at=fetched,
        factor_convention="CUMULATIVE", verification_status="UNVERIFIED")


def test_b05_factor_different_base_ratio_only(db_session_factory):
    with db_session_factory() as db:
        _lineage(db, "fac_a", "up_a", domain="ADJUST_FACTOR",
                 evidenced=True)
        _lineage(db, "fac_b", "up_b", domain="ADJUST_FACTOR",
                 evidenced=True)
        prev, eff = date(2026, 1, 1), date(2026, 6, 26)
        _factor(db, SID, "fac_a", prev, "2.0", base=date(2020, 1, 1))
        _factor(db, SID, "fac_a", eff, "2.2", base=date(2020, 1, 1))
        _factor(db, SID, "fac_b", prev, "5.0", base=date(2015, 1, 1))
        _factor(db, SID, "fac_b", eff, "5.5", base=date(2015, 1, 1))
        cutoff = datetime(2026, 12, 21, tzinfo=UTC)
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "fac_a", "fac_b", cutoff,
            prev_effective_date=prev,
            observed_at=cutoff + timedelta(hours=1))
        assert cmp["comparability_status"] == "COMPARABLE"
        assert cmp["normalized"]["left"]["step_ratio"] == "1.1"
        assert cmp["result_status"] == "VERIFIED_CURRENT"
        assert cmp["formal_research_eligible"] is False


def test_b05_factor_unknown_base_no_prev_unresolved(db_session_factory):
    with db_session_factory() as db:
        xs.seed_source_lineage(db, observed_at=SEED_AT)
        eff = date(2026, 6, 26)
        _factor(db, SID, "akshare_sina_factor", eff, "8.8825126710")
        _factor(db, SID, "fac_b", eff, "8.8825126710")
        cutoff = datetime(2026, 12, 21, tzinfo=UTC)
        cmp = xs.compare_adjust_factors(
            db, SID, eff, "akshare_sina_factor", "fac_b", cutoff,
            observed_at=cutoff + timedelta(hours=1))
        assert cmp["comparability_status"] == "NOT_COMPARABLE"
        assert cmp["result_status"] == "UNRESOLVED"


def test_b05_factor_300750_b04_fail_retained(db_session_factory):
    """B04 regression sample: 300750 2026-08-10 rel diff 2.34e-5
    stays FAIL; B05 does not widen tolerance or bypass B04."""
    with db_session_factory() as db:
        sid, ex = "CN_SZ:300750", date(2026, 8, 10)
        ca.ingest_corporate_actions(
            db, sid, [_event("14.11", ex, "中期分红|2026半年报",
                             record=date(2026, 8, 7),
                             ann=date(2026, 8, 4))],
            source="akshare_cninfo_dividend", fetched_at=FETCH_LATE)
        st.ingest_adjust_factors(
            db, sid,
            [{"effective_date": date(2026, 4, 22),
              "factor": Decimal("1.9497770648934000")},
             {"effective_date": ex,
              "factor": Decimal("1.9568463393274000")}],
            source="akshare_sina_factor", fetched_at=FETCH_LATE,
            factor_convention="CUMULATIVE",
            verification_status="UNVERIFIED")
        cutoff = datetime(2026, 12, 21, tzinfo=UTC)
        out = ca.verify_factor_step(
            db, sid, ex, cutoff, prev_close=Decimal("388.07"),
            prev_close_date=date(2026, 8, 7))
        assert out["dimensions"]["numeric"] == "FAIL"
        assert out["formal_research_eligible"] is False
        status = xs.factor_b04_status(
            db, sid, ex, cutoff + timedelta(days=1))
        assert status["dimensions"]["numeric"] == "FAIL"
        assert status["formal_research_eligible"] is False
        assert xs.TOLERANCE_PROFILES["factor-ratio-v2"]["ratio_rel"] \
            == "0.000001"


# --- PIT / versions / governance -------------------------------------------------

def test_b05_future_source_record_blocked(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a")
        _bar(db, source="src_b", fetched=FETCH_LATE)  # avail 12-20
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert "MISSING_DATA" in cmp["difference_classes"]
        later = xs.compare_stock_daily(
            db, SID, TD, "src_a", "src_b",
            datetime(2026, 12, 21, tzinfo=UTC),
            observed_at=datetime(2026, 12, 21, 1, tzinfo=UTC))
        assert later["result_status"] == "VERIFIED_CURRENT"


def test_b05_future_evidence_and_governance_blocked(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", close="1516.44")
        _bar(db, source="src_b", close="1517.44")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        xs.record_governance_action(
            db, cmp["evidence_id"], "ACKNOWLEDGED", actor="owner",
            basis="seen", scope="CURRENT",
            observed_at=OBSERVED + timedelta(hours=2))
        early = xs.status_at_cutoff(db, SID, OBSERVED)
        assert early["evidence_visible"] == 0  # evidence avail == query
        mid = xs.status_at_cutoff(db, SID,
                                  OBSERVED + timedelta(hours=1))
        assert mid["evidence_visible"] == 1
        assert mid["items"][0]["governance_actions"] == []
        late = xs.status_at_cutoff(db, SID,
                                   OBSERVED + timedelta(hours=3))
        assert len(late["items"][0]["governance_actions"]) == 1


def test_b05_aba_revision_reproduced(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", close="1516.44", fetched=FETCH)
        _bar(db, source="src_b", close="1516.44", fetched=FETCH)
        c1 = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                    CUTOFF, observed_at=OBSERVED)
        assert c1["result_status"] == "VERIFIED_CURRENT"
        # revision B then back to A, each own available_at
        _bar(db, source="src_b", close="1500.00",
             fetched=datetime(2026, 12, 20, 9, tzinfo=UTC))
        c2 = xs.compare_stock_daily(
            db, SID, TD, "src_a", "src_b",
            datetime(2026, 12, 21, tzinfo=UTC),
            observed_at=datetime(2026, 12, 21, 1, tzinfo=UTC))
        assert c2["result_status"] == "CONFLICTED"
        _bar(db, source="src_b", close="1516.44",
             fetched=datetime(2026, 12, 22, 9, tzinfo=UTC))
        c3 = xs.compare_stock_daily(
            db, SID, TD, "src_a", "src_b",
            datetime(2026, 12, 23, tzinfo=UTC),
            observed_at=datetime(2026, 12, 23, 1, tzinfo=UTC))
        assert c3["result_status"] == "VERIFIED_CURRENT"
        # old cutoff judgement unchanged by later revisions
        status = xs.status_at_cutoff(db, SID,
                                     OBSERVED + timedelta(hours=1))
        assert status["by_result"] == {"VERIFIED_CURRENT": 1}


def test_b05_conflict_selection_does_not_release(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", close="1516.44")
        _bar(db, source="src_b", close="1517.44")
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        with pytest.raises(ValueError):
            xs.record_governance_action(
                db, cmp["evidence_id"], "SELECTED_CANDIDATE",
                actor="owner", basis="", scope="CURRENT")
        xs.record_governance_action(
            db, cmp["evidence_id"], "SELECTED_CANDIDATE", actor="owner",
            basis="src_a matches exchange tick evidence (sample)",
            scope="CURRENT_DISPLAY_ONLY",
            selected_candidate_source="src_a",
            observed_at=OBSERVED + timedelta(hours=1))
        status = xs.status_at_cutoff(db, SID,
                                     OBSERVED + timedelta(hours=2))
        item = status["items"][0]
        assert item["result_status"] == "CONFLICTED"
        assert item["formal_research_eligible"] is False
        assert item["governance_actions"][0]["action"] == \
            "SELECTED_CANDIDATE"
        # originals retained
        from app.models import Quant2StockDailyVersion
        assert db.query(Quant2StockDailyVersion).count() == 2


def test_b05_historical_cutoff_strict_boundary(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a")
        _bar(db, source="src_b")
        # bars available_at = market close 2026-12-18 08:00 UTC (A)
        boundary = datetime(2026, 12, 18, 8, tzinfo=UTC)
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     boundary, observed_at=OBSERVED)
        assert "MISSING_DATA" in cmp["difference_classes"]
        after = xs.compare_stock_daily(
            db, SID, TD, "src_a", "src_b",
            boundary + timedelta(seconds=1), observed_at=OBSERVED)
        assert after["result_status"] == "VERIFIED_CURRENT"


def test_b05_current_agreement_not_historical_upgrade(
        db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", fetched=FETCH_LATE)  # backfill B
        _bar(db, source="src_b", fetched=FETCH_LATE)
        cutoff = datetime(2026, 12, 21, tzinfo=UTC)
        cur = xs.compare_stock_daily(
            db, SID, TD, "src_a", "src_b", cutoff, scope="CURRENT",
            observed_at=cutoff + timedelta(hours=1))
        assert cur["result_status"] == "VERIFIED_CURRENT"
        hist = xs.compare_stock_daily(
            db, SID, TD, "src_a", "src_b", cutoff,
            scope="HISTORICAL_PIT",
            observed_at=cutoff + timedelta(hours=2))
        assert hist["result_status"] == "PENDING_VERIFICATION"
        assert hist["formal_research_eligible"] is False


def test_b05_verified_historical_pit_still_not_formal(
        db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", fetched=FETCH)  # timely A
        _bar(db, source="src_b", fetched=FETCH)
        cmp = xs.compare_stock_daily(
            db, SID, TD, "src_a", "src_b", CUTOFF,
            scope="HISTORICAL_PIT", observed_at=OBSERVED)
        assert cmp["result_status"] == "VERIFIED_HISTORICAL_PIT"
        assert cmp["formal_research_eligible"] is False


def test_b05_superseded_derivation_append_only(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a", close="1516.44")
        _bar(db, source="src_b", close="1517.44")
        c1 = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                    CUTOFF, observed_at=OBSERVED)
        _bar(db, source="src_b", close="1516.44",
             fetched=datetime(2026, 12, 20, 9, tzinfo=UTC))
        c2 = xs.compare_stock_daily(
            db, SID, TD, "src_a", "src_b",
            datetime(2026, 12, 21, tzinfo=UTC),
            observed_at=datetime(2026, 12, 21, 1, tzinfo=UTC),
            supersedes_evidence_id=c1["evidence_id"])
        assert c2["result_status"] == "VERIFIED_CURRENT"
        early = xs.status_at_cutoff(db, SID,
                                    OBSERVED + timedelta(hours=1))
        assert early["items"][0]["result_status"] == "CONFLICTED"
        late = xs.status_at_cutoff(
            db, SID, datetime(2026, 12, 21, 2, tzinfo=UTC))
        by_id = {i["id"]: i for i in late["items"]}
        assert by_id[c1["evidence_id"]]["result_status"] == "SUPERSEDED"
        assert by_id[c1["evidence_id"]]["stored_result_status"] == \
            "CONFLICTED"  # original row never rewritten


def test_b05_version_conflict_same_instant(db_session_factory):
    with db_session_factory() as db:
        _evidenced_pair(db)
        _bar(db, source="src_a")
        _bar(db, source="src_b", close="1516.44", fetched=FETCH)
        # second differing payload with identical fetched/available
        from app.models import Quant2StockDailyVersion
        row = db.query(Quant2StockDailyVersion).filter_by(
            source="src_b").one()
        clone = Quant2StockDailyVersion(
            security_id=row.security_id, market=row.market,
            code=row.code, trade_date=row.trade_date, open=row.open,
            high=row.high, low=row.low, close=Decimal("1400"),
            volume=row.volume, volume_unit=row.volume_unit,
            amount=row.amount, amount_unit=row.amount_unit,
            currency=row.currency, adjustment=row.adjustment,
            source=row.source, source_record_id=row.source_record_id,
            version="vX", raw_payload_hash="f" * 64,
            fetched_at=row.fetched_at, available_at=row.available_at,
            available_at_basis=row.available_at_basis,
            basis_level=row.basis_level,
            evidence_class=row.evidence_class,
            quality_status=row.quality_status, detail={})
        db.add(clone)
        db.commit()
        cmp = xs.compare_stock_daily(db, SID, TD, "src_a", "src_b",
                                     CUTOFF, observed_at=OBSERVED)
        assert "VERSION_CONFLICT" in cmp["difference_classes"]
        assert cmp["result_status"] == "CONFLICTED"


# --- API / switches / sample task -------------------------------------------------

def test_b05_api_default_off_login_csrf_operator(client, monkeypatch):
    r = client.get("/api/v1/quant2/cross-source/sources")
    assert r.status_code == 404  # both switches default off
    from app.config import settings
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_cross_source_enabled", True)
    r = client.get("/api/v1/quant2/cross-source/sources")
    assert r.status_code == 401  # login required
    from tests.conftest import login
    login(client)
    r = client.get("/api/v1/quant2/cross-source/sources")
    assert r.status_code == 200
    r = client.post("/api/v1/quant2/cross-source/sources/seed")
    assert r.status_code == 403  # CSRF missing
    csrf = client.cookies.get("pfm_csrf")
    r = client.post("/api/v1/quant2/cross-source/sources/seed",
                    headers={"X-CSRF-Token": csrf})
    assert r.status_code == 403  # operator allowlist empty: fail-closed
    monkeypatch.setattr(settings, "cross_source_operator_usernames",
                        "owner")
    r = client.post("/api/v1/quant2/cross-source/sources/seed",
                    headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    assert r.json()["seeded"] == len(xs.SOURCE_LINEAGE)


def test_b05_switches_default_off():
    from app.config import settings
    assert settings.quant2_enabled is False
    assert settings.quant2_cross_source_enabled is False
    assert settings.cross_source_operator_usernames == ""
    assert settings.akshare_enabled is False


def test_b05_sample_validation_allowlist_failure_recorded(
        db_session_factory):
    from app.quant2.providers.base import DailyBar

    class FakeProvider:
        def get_stock_daily_alt(self, code, start, end, source="sina",
                                adjust=""):
            if source == "tx":
                raise RuntimeError("read timeout (probe evidence)")
            return [DailyBar(code=code, trade_date=TD,
                             open=Decimal("1516.44"),
                             high=Decimal("1516.44"),
                             low=Decimal("1516.44"),
                             close=Decimal("1516.44"),
                             volume=Decimal("3347004"),
                             amount_cny=Decimal("5044425977"))]

        def get_stock_dividend_cninfo(self, code):
            return [_event("280.2423", date(2026, 6, 26),
                           "年度分红|2025年报",
                           record=date(2026, 6, 25))]

        def get_stock_dividend_sina(self, code):
            return [_event("280.242", date(2026, 6, 26), None,
                           record=date(2026, 6, 25)),
                    _event("256.0", date(2026, 12, 18))]

        def get_stock_adjust_factor_sina(self, provider_code):
            return [{"effective_date": date(2026, 12, 18),
                     "factor": Decimal("9.0354945900046000"),
                     "raw_factor_text": "9.0354945900046000"}]

    with db_session_factory() as db:
        with pytest.raises(ValueError):
            xs.run_small_sample_validation(db, FakeProvider(),
                                           "CN_SH:600000")
        out = xs.run_small_sample_validation(db, FakeProvider(), SID)
        assert out["steps"]["sina_daily"]["status"] == "SUCCESS"
        assert out["steps"]["tx_daily"]["status"] == "FETCH_FAILED"
        assert "timeout" in out["steps"]["tx_daily"]["error"]
        assert out["comparisons"]
        assert out["formal_research_eligible"] is False


# --- migration / PG / frozen / script ----------------------------------------------

def test_b05_migration_head_roundtrip_nonempty_blocked():
    backend = Path(__file__).resolve().parent.parent
    db_path = Path("/tmp/b05_mig_test.db")
    db_path.unlink(missing_ok=True)
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{db_path}")

    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "alembic", *args], cwd=backend,
            env=env, capture_output=True, text=True)
    assert run("upgrade", "head").returncode == 0
    out = run("current")
    assert "0024_quant2_d02b05_xsrc" in out.stdout
    assert run("check").returncode == 0
    assert run("heads").stdout.count("0024") == 1
    assert run("downgrade", "0023_quant2_d02b04_corp_action") \
        .returncode == 0
    assert run("upgrade", "head").returncode == 0
    from sqlalchemy import create_engine, text
    eng = create_engine(f"sqlite:///{db_path}")
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO quant2_source_lineage_versions (id,"
            "provider_id,source_family,data_domain,interface,"
            "source_role,authorization_status,supported_markets,"
            "supported_security_types,supported_fields,time_precision,"
            "update_frequency,revision_policy,semantic_basis,units,"
            "independence_status,available_at_basis,basis_level,"
            "version,raw_payload_hash,detail,created_at) VALUES "
            "('x1','p','f','STOCK_DAILY','i','AGGREGATOR',"
            "'UNVERIFIED','[]','[]','[]','DATE','UNKNOWN','UNKNOWN',"
            "'UNADJUSTED','{}','UNKNOWN','UNKNOWN','D','v1','h','{}',"
            "'2026-12-18 00:00:00')"))
    down = run("downgrade", "0023_quant2_d02b04_corp_action")
    assert down.returncode != 0
    with eng.connect() as conn:
        n = conn.execute(text(
            "SELECT count(*) FROM quant2_source_lineage_versions")
        ).scalar()
    assert n == 1
    db_path.unlink(missing_ok=True)


def test_b05_pg_constraints_real():
    """Real PostgreSQL (embedded pgserver locally, NOT Docker; isolated
    Docker PG in owner acceptance via D02B05_PG_TEST_URL)."""
    url = os.environ.get("D02B05_PG_TEST_URL")
    server = None
    if url:
        from sqlalchemy import create_engine
        eng = create_engine(url)
    else:
        if os.environ.get("D02B05_DOCKER_ACCEPTANCE") == "1":
            raise RuntimeError(
                "D02B05_PG_TEST_URL required in Docker acceptance")
        pgserver = pytest.importorskip(
            "pgserver", reason="BLOCKED: embedded PostgreSQL unavailable")
        import tempfile
        server = pgserver.get_server(tempfile.mkdtemp(prefix="b05-pg-"))
        from sqlalchemy import create_engine
        eng = create_engine(server.get_uri().replace(
            "postgresql://", "postgresql+psycopg://", 1))
    try:
        from app.database import Base
        from app.models import (Quant2CrossSourceEvidence,
                                Quant2SourceLineageVersion)
        from sqlalchemy.exc import IntegrityError
        from sqlalchemy.orm import sessionmaker
        Base.metadata.create_all(eng)
        Session = sessionmaker(bind=eng, expire_on_commit=False)
        with Session() as db:
            base = dict(
                security_id=SID, market="CN_SH", code="600519",
                data_domain="STOCK_DAILY", logical_key="k",
                comparison_scope="CURRENT", verification_cutoff=CUTOFF,
                observed_at=OBSERVED, available_at=OBSERVED,
                left_source="a", right_source="b", source_count=2,
                independence_status="UNKNOWN",
                comparability_status="COMPARABLE",
                difference_classes=["EXACT_MATCH"],
                result_status="PENDING_VERIFICATION",
                rule_version=xs.RULE_VERSION,
                tolerance_profile="stock-daily-cny-v2",
                evidence_hash="h")
            # cross-source alone never formal: DB gate blocks
            db.add(Quant2CrossSourceEvidence(
                **{**base, "formal_research_eligible": True}))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            # VERIFIED without evidenced independence: DB gate blocks
            db.add(Quant2CrossSourceEvidence(
                **{**base, "result_status": "VERIFIED_CURRENT"}))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            # selection without basis/scope: DB gate blocks
            db.add(Quant2CrossSourceEvidence(
                **{**base, "selected_candidate_source": "a"}))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            # independent count above source count: DB gate blocks
            db.add(Quant2CrossSourceEvidence(
                **{**base, "independent_source_count": 3}))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
            # lineage independence claim without evidence ref blocks
            db.add(Quant2SourceLineageVersion(
                provider_id="p", source_family="f",
                data_domain="STOCK_DAILY", interface="i",
                independence_status="INDEPENDENT_EVIDENCED",
                raw_payload_hash="h"))
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()
    finally:
        if server is not None:
            server.cleanup()


def test_b05_frozen_spec_unchanged():
    import hashlib
    env_dir = os.environ.get("D02B05_FROZEN_DIR")
    root = Path(env_dir) if env_dir else \
        Path(__file__).resolve().parents[2] / "docs" / "quant" / "s02-4"
    expected = {
        "A02-PIT-DATA-SPEC.md":
        "79a76a1cda571c252e7f7e4772f7d214c7b3469b150c88f0cf473a732f97a671",
        "A02-DATA-DICTIONARY.md":
        "a8de94a41814b451e92a7cfa32cf5f5bdd3975b3879a95c68b54aae88f4268b9",
        "A02-DATA-FOUNDATION-DESIGN.md":
        "8e6ffd7434692b734c594ff2d5ea5e46f05e7756f3c9e1dd7baa23c74f3e4edd",
        "A02-ACCEPTANCE-CRITERIA.md":
        "39004e4f3361cfcd5fdae789d129968451cf4652b3196e2247cca9d0377ae80c",
        "A02-DATA-SOURCE-MATRIX.md":
        "f02f5213d801e6cbfa36e9634679e3273d1a12ae0fc31bd0064153a2b5be3627",
        "A02-FINAL-REVIEW-R1.2.md":
        "18fc1ee81c89cb24c123977aa9ed4ce29d2616042c54ed72474364d1b43cd6a3",
    }
    for name, sha in expected.items():
        got = hashlib.sha256((root / name).read_bytes()).hexdigest()
        assert got == sha, name


def test_b05_script_nodes_and_head():
    script = Path(__file__).resolve().parents[2] / "docs" / "quant" / \
        "d02" / "D02-B05-Docker-PG-Acceptance.ps1"
    env_path = os.environ.get("D02B05_ACCEPTANCE_SCRIPT")
    if env_path:
        script = Path(env_path)
    s = script.read_text(encoding="ascii")
    assert '[string]$ExpectedHead = "0024_quant2_d02b05_xsrc"' in s
    assert "D02B05_DOCKER_POSTGRESQL_ACCEPTANCE_PASS" in s
    assert "D02B05_PG_TEST_URL" in s
    assert "docker compose up" not in s
