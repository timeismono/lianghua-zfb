"""D02-B06-R3-P1 final-acceptance counterexamples: section final
gate consistency (undeclared whole-table problems never block a
legal historical section; FAIL is never research input) and
evidence semantics (reason-specific PIT-verified evidence, exact
identity, effective-version selection, implemented status and
numeric correspondence). Docker acceptance runs these nodes with
D02B06_PG_TEST_URL set against the isolated PostgreSQL (see the
D02-B06 acceptance script)."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from app.models import (Quant2CorporateActionVersion, Quant2Fund,
                        Quant2FundDividend,
                        Quant2FundDividendCollectionRun,
                        Quant2FundNavVersion, Quant2FundProfileVersion,
                        Quant2SyncRun, Quant2TradingCalendar)
from app.quant2.services import cross_source_service as xs
from app.quant2.services import quality_governance_service as svc
from tests.test_quant2_d02b05_cross_source import SID, TD
from tests.test_quant2_d02b06_r1_quality import _script_text
from tests.test_quant2_d02b06_r2_quality import (
    AVAIL, CUTOFF, NOW, _b05_evidence, rec, seed_stock)

UTC = timezone.utc


# 1: historical evidence claimed + undeclared CURRENT evidence in
# the same table: the legal historical section passes and stays
# research-eligible; unclaimed problems are reported separately.
def test_b06r3p1_historical_section_unclaimed_current_ok(
        db_session_factory):
    with db_session_factory() as db:
        hist = _b05_evidence(db, "HISTORICAL_PIT")
        cur = xs.compare_stock_daily(
            db, SID, TD, "src_a", "src_b",
            datetime(2026, 12, 19, tzinfo=UTC), scope="CURRENT",
            observed_at=datetime(2026, 12, 19, 1, tzinfo=UTC))
        assert hist["result_status"] == "VERIFIED_HISTORICAL_PIT"
        assert cur["result_status"] == "VERIFIED_CURRENT"
        audit = svc.audit_section_by_ids(
            db, "cross_source_evidence", [hist["evidence_id"]],
            CUTOFF)
        s = audit["summary"]
        assert audit["status"] == "PASS", audit["issues"]
        assert s["batch_failed"] is False
        assert s["research_input_eligible"] is True
        assert s["research_input_record_ids"] == [hist["evidence_id"]]
        assert s["qualified_logical"] == 1
        assert not any(i["scope"] == "section"
                       and i["status"] == "INVALID"
                       for i in audit["issues"])


# 2: final gate consistency -- a FAIL section (here via declared
# missing-ratio breach beside a clean claimed record) is never
# research input: eligible false, record ids empty, qualified 0.
def test_b06r3p1_fail_section_never_research_input():
    claimed = rec(record_id="clean-1", in_research_section=True)
    r = svc.evaluate_records(
        "stock_daily", [claimed], CUTOFF,
        expected_keys=[claimed["logical_key"],
                       "CN_SZ:000001:2026-12-18:NONE"],
        config={"missing_ratio_limit": "0.2"}, mode="section")
    s = r["summary"]
    assert r["status"] == "FAIL" and s["missing_ratio_exceeded"]
    assert s["research_input_eligible"] is False
    assert s["research_input_record_ids"] == []
    assert s["qualified_logical"] == 0
    cls = [c for c in r["classifications"]
           if c["record_id"] == "clean-1"][0]
    assert cls["individually_qualified"] is True
    assert cls["qualified"] is False


def _calendar_row(db, rid="cal-1", is_open=False, avail=AVAIL,
                  version="v1", hash_="e" * 64, quality="PASS",
                  verification="VERIFIED",
                  trade_date=date(2026, 12, 18)):
    db.add(Quant2TradingCalendar(
        id=rid, market="SSE", trade_date=trade_date,
        is_open=is_open, session_type="CLOSED" if not is_open
        else "FULL", day_type="HOLIDAY" if not is_open else "TRADING",
        source="sse", source_record_id="cal-1", version=version,
        fetched_at=AVAIL, available_at=avail, basis_level="B",
        calendar_basis="official_announcement",
        quality_status=quality, verification_status=verification,
        raw_payload_hash=hash_))
    db.commit()


def _cal_claim(**kw):
    ev = {"kind": "TRADING_CALENDAR", "entity_key": "SSE:2026-12-18",
          "subject": "SSE", "business_date": "2026-12-18",
          "reason": "NON_TRADING_DAY", "record_id": "cal-1",
          "source": "sse", "source_record_id": "cal-1",
          "version": "v1", "quality_status": "PASS",
          "selection_basis": "calendar pit_query",
          "raw_payload_hash": "e" * 64, "basis_level": "B",
          "verification_status": "VERIFIED",
          "available_at": AVAIL.isoformat()}
    ev.update(kw)
    return {"SSE:2026-12-18": ev}


def _missing_run(db, reason, evidence, domain="stock_daily",
                 key="SSE:2026-12-18"):
    return svc.run_quality(
        db, domain, CUTOFF, "op", NOW, expected_keys=[key],
        expected_reasons={key: reason},
        expected_reason_evidence=evidence)


# 3: wrong evidence kind for the reason, substring identity and
# unrelated evidence never explain a missing record.
def test_b06r3p1_missing_kind_and_exact_identity(db_session_factory):
    with db_session_factory() as db:
        seed_stock(db)
        _calendar_row(db)
        ok = _missing_run(db, "NON_TRADING_DAY", _cal_claim())
        assert ok["summary"]["missing_explainable"] == 1
        # calendar evidence cannot explain SUSPENDED
        wrong_kind = _missing_run(
            db, "SUSPENDED",
            {"SSE:2026-12-18": dict(
                _cal_claim()["SSE:2026-12-18"], reason="SUSPENDED")})
        assert wrong_kind["summary"]["missing_explainable"] == 0
        assert wrong_kind["summary"]["missing_unknown"] == 1
        # substring subject identity is not exact identity
        substr = _missing_run(db, "NON_TRADING_DAY",
                              _cal_claim(subject="SS"))
        assert substr["summary"]["missing_explainable"] == 0
        # claimed hash/version must match the selected row
        forged = _missing_run(db, "NON_TRADING_DAY",
                              _cal_claim(raw_payload_hash="f" * 64))
        assert forged["summary"]["missing_explainable"] == 0


# 4: a superseded calendar version (closed, later revised open
# before cutoff) proves nothing; UNKNOWN/QUARANTINED/REJECTED and
# future calendar evidence likewise.
def test_b06r3p1_calendar_superseded_and_invalid(db_session_factory):
    with db_session_factory() as db:
        seed_stock(db)
        _calendar_row(db)
        _calendar_row(db, rid="cal-2", is_open=True,
                      avail=AVAIL + timedelta(hours=1), version="v2",
                      hash_="a" * 64)
        r = _missing_run(db, "NON_TRADING_DAY", _cal_claim())
        assert r["summary"]["missing_explainable"] == 0
        assert r["summary"]["missing_unknown"] == 1
    for i, (quality, verification, avail) in enumerate((
            ("UNKNOWN", "VERIFIED", AVAIL),
            ("QUARANTINED", "VERIFIED", AVAIL),
            ("PASS", "REJECTED", AVAIL),
            ("PASS", "VERIFIED", CUTOFF + timedelta(days=1)))):
        with db_session_factory() as db:
            day = date(2026, 12, 10) + timedelta(days=i)
            key = f"SSE:{day.isoformat()}"
            _calendar_row(db, rid=f"cal-bad-{i}", quality=quality,
                          verification=verification, avail=avail,
                          trade_date=day, hash_=str(i) * 64)
            claim = {key: dict(
                _cal_claim()["SSE:2026-12-18"], entity_key=key,
                business_date=day.isoformat(),
                record_id=f"cal-bad-{i}",
                raw_payload_hash=str(i) * 64,
                quality_status=quality,
                verification_status=verification,
                available_at=avail.isoformat())}
            r = _missing_run(db, "NON_TRADING_DAY", claim, key=key)
            assert r["summary"]["missing_explainable"] == 0, (
                quality, verification, avail)


# 5: COLLECTION_FAILED needs a real failed run for the exact
# domain/subject/date range; dividend runs, succeeded runs and
# out-of-range runs prove nothing.
def test_b06r3p1_collection_failed_exact_run(db_session_factory):
    key = "159516:2026-12-18"

    def claim(rid, source="akshare"):
        return {key: {
            "kind": "COLLECTION", "entity_key": key,
            "subject": "159516", "business_date": "2026-12-18",
            "reason": "COLLECTION_FAILED", "record_id": rid,
            "source": source, "source_record_id": rid,
            "version": "sync_market", "quality_status": "PASS",
            "selection_basis": "sync run", "basis_level": "B",
            "verification_status": "VERIFIED",
            "raw_payload_hash": "e" * 64,
            "available_at": AVAIL.isoformat()}}

    with db_session_factory() as db:
        db.add(Quant2SyncRun(
            id="run-failed", job_type="sync_market",
            provider="akshare", status="failed",
            params={"etf_codes": ["159516"], "index_codes": [],
                    "start": "2026-12-01", "end": "2026-12-18"},
            error="ProviderUnavailable: upstream down",
            started_at=AVAIL, finished_at=AVAIL))
        db.commit()
        ok = _missing_run(db, "COLLECTION_FAILED",
                          claim("run-failed"), domain="etf_daily",
                          key=key)
        assert ok["summary"]["missing_explainable"] == 1
        # same run cannot explain a different domain
        wrong_domain = _missing_run(
            db, "COLLECTION_FAILED", claim("run-failed"),
            domain="stock_daily", key=key)
        assert wrong_domain["summary"]["missing_explainable"] == 0
    with db_session_factory() as db:
        db.add(Quant2Fund(code="110011", name="t", source="test"))
        db.add(Quant2FundDividendCollectionRun(
            id="div-run", fund_code="110011", source="efunds",
            coverage_from=date(2026, 12, 1),
            coverage_to=date(2026, 12, 18), status="FETCH_FAILED",
            raw_result_hash="e" * 64, started_at=AVAIL,
            completed_at=AVAIL, detail={}))
        db.add(Quant2SyncRun(
            id="run-ok", job_type="sync_market", provider="akshare",
            status="succeeded",
            params={"etf_codes": ["159516"],
                    "start": "2026-12-01", "end": "2026-12-18"},
            started_at=AVAIL, finished_at=AVAIL))
        db.commit()
        for rid, source in (("div-run", "efunds"),
                            ("run-ok", "akshare")):
            r = _missing_run(db, "COLLECTION_FAILED",
                             claim(rid, source), domain="etf_daily",
                             key=key)
            assert r["summary"]["missing_explainable"] == 0, rid


# 6: NOT_LISTED automatic verification is closed (R3-P2: profile
# valid_from is an SCD effective date, never a listing date; no
# independent inception/listing PIT evidence exists). SUSPENDED /
# NOT_DISCLOSED likewise stay UNKNOWN with a structured claim.
def test_b06r3p1_not_listed_and_unsupported_reasons(
        db_session_factory):
    key = "110011:2026-12-18"

    def claim(kind, reason, rid="prof-1"):
        return {key: {
            "kind": kind, "entity_key": key, "subject": "110011",
            "business_date": "2026-12-18", "reason": reason,
            "record_id": rid, "source": "efunds",
            "source_record_id": "prof-110011", "version": "v1",
            "quality_status": "PASS", "selection_basis": "profile",
            "basis_level": "B", "verification_status": "VERIFIED",
            "raw_payload_hash": "e" * 64,
            "available_at": AVAIL.isoformat()}}

    for basis, explainable, code in (("DISCLOSED", 0, "110011"),
                                     ("OBSERVED", 0, "110012")):
        with db_session_factory() as db:
            db.add(Quant2Fund(code=code, name="t", source="test"))
            db.add(Quant2FundProfileVersion(
                id=f"prof-{code}", fund_code=code,
                valid_from=date(2027, 1, 1), valid_from_basis=basis,
                name="t", source="efunds",
                source_record_id="prof-110011", version="v1",
                raw_payload_hash="e" * 64, fetched_at=AVAIL,
                available_at=AVAIL, basis_level="B",
                quality_status="PASS"))
            db.commit()
            k2 = f"{code}:2026-12-18"
            c2 = claim("LISTING", "NOT_LISTED", rid=f"prof-{code}")
            ev2 = dict(c2[key], entity_key=k2, subject=code)
            r = _missing_run(db, "NOT_LISTED", {k2: ev2},
                             domain="fund_nav", key=k2)
            assert r["summary"]["missing_explainable"] == explainable, \
                basis
    with db_session_factory() as db:
        seed_stock(db)
        for reason, kind in (("SUSPENDED", "SUSPENSION"),
                             ("NOT_DISCLOSED", "DISCLOSURE")):
            r = _missing_run(db, reason, claim(kind, reason),
                             domain="fund_nav", key=key)
            assert r["summary"]["missing_explainable"] == 0, reason
            assert r["summary"]["missing_unknown"] == 1, reason


def _fund_nav(db, growth="-25", unit="1.5"):
    db.add(Quant2Fund(code="110011", name="t", source="test"))
    # R3-P2 independent PIT prior NAV 2.0, same source
    db.add(Quant2FundNavVersion(
        fund_code="110011", nav_date=date(2026, 12, 17),
        unit_nav=Decimal("2.0"), daily_growth_pct=Decimal("0"),
        source="efunds", source_record_id="n0", version="v1",
        raw_payload_hash="c" * 64, fetched_at=AVAIL,
        available_at=AVAIL, basis_level="B", quality_status="PASS"))
    db.add(Quant2FundNavVersion(
        fund_code="110011", nav_date=date(2026, 12, 18),
        unit_nav=Decimal(unit), daily_growth_pct=Decimal(growth),
        source="efunds", source_record_id="n1", version="v1",
        raw_payload_hash="a" * 64, fetched_at=AVAIL,
        available_at=AVAIL, basis_level="B", quality_status="PASS"))
    db.commit()


def _dividend(db, cash, version="v1", avail=AVAIL, source="efunds",
              srid="d1", hash_="e" * 64):
    db.add(Quant2FundDividend(
        fund_code="110011", ex_date=date(2026, 12, 18),
        cash_per_share=Decimal(cash), source=source,
        source_record_id=srid, version=version,
        raw_payload_hash=hash_, fetched_at=AVAIL, available_at=avail,
        basis_level="B", quality_status="PASS"))
    db.commit()


def _fund_cov(db):
    return svc.coverage_report(db, CUTOFF)["domains"]["fund_nav"]


# 7: dividends_pit effective version only -- a superseded generous
# dividend and a token dividend cannot explain -25%; the effective
# numerically corresponding version can. Anomaly isolation is
# INVALID (A02 F.1), never a WARNING pass.
def test_b06r3p1_dividend_effective_version_and_numeric(
        db_session_factory):
    with db_session_factory() as db:
        _fund_nav(db)
        _dividend(db, "0.5", version="v1")
        assert _fund_cov(db)["valid_at_cutoff"] == 2  # prior+explained
        # later visible revision replaces it with a token amount:
        # the old version must not keep explaining the anomaly
        _dividend(db, "0.01", version="v2",
                  avail=AVAIL + timedelta(hours=1), hash_="b" * 64)
        cov = _fund_cov(db)
        assert cov["valid_at_cutoff"] == 1  # prior only
        assert cov["pending_adjudication_logical"] == 1
        run = svc.run_quality(db, "fund_nav", CUTOFF, "op", NOW)
        assert any(i["category"] == "anomaly"
                   and i["status"] == "INVALID"
                   for i in run["issues"])


def _corp(db, status="IMPLEMENTED", cash="40", version="v1",
          avail=AVAIL, hash_="e" * 64, security_id="CN_SH:600519",
          market="CN_SH", code="600519", srid="act-1"):
    db.add(Quant2CorporateActionVersion(
        security_id=security_id, market=market, code=code,
        event_type="CASH_DIVIDEND", event_status=status,
        ex_date=date(2026, 12, 18), cash_amount=Decimal(cash),
        cash_unit="CNY_PER_SHARE", bonus_ratio=Decimal(0),
        capitalization_ratio=Decimal(0), split_ratio=Decimal(0),
        ratio_unit="PER_SHARE", source="sina",
        source_record_id=srid, observed_at=avail,
        available_at=avail, basis_level="B",
        verification_status="VERIFIED", quality_status="PASS",
        version=version, raw_payload_hash=hash_))
    db.commit()


def _stock_cov(db):
    return svc.coverage_report(db, CUTOFF)["domains"]["stock_daily"]


# 8: CANCELLED / unimplemented corporate actions and token amounts
# never explain a -40% move; the IMPLEMENTED numerically
# corresponding effective version does.
def test_b06r3p1_corp_implemented_and_numeric(db_session_factory):
    kw = dict(close=Decimal("60"), open=Decimal("60"),
              high=Decimal("65"), low=Decimal("55"),
              change_pct=Decimal("-40"))
    with db_session_factory() as db:
        # R3-P2 independent PIT prior close 100, same source
        seed_stock(db, trade_date=date(2026, 12, 17),
                   close=Decimal("100"), open=Decimal("100"),
                   high=Decimal("101"), low=Decimal("99"),
                   source_record_id="r0", raw_payload_hash="9" * 64,
                   quality_status="PASS")
        seed_stock(db, **kw)
        _corp(db, status="CANCELLED")
        cov = _stock_cov(db)
        assert cov["valid_at_cutoff"] == 1  # prior only
        assert cov["pending_adjudication_logical"] == 1
        _corp(db, status="IMPLEMENTED", version="v2",
              avail=AVAIL + timedelta(hours=1), hash_="b" * 64)
        cov = _stock_cov(db)
        assert cov["valid_at_cutoff"] == 2  # prior + explained
        assert cov["pending_adjudication_logical"] == 0
    with db_session_factory() as db:
        seed_stock(db, security_id="CN_SZ:000001", market="CN_SZ",
                   code="000001", trade_date=date(2026, 12, 17),
                   close=Decimal("100"), open=Decimal("100"),
                   high=Decimal("101"), low=Decimal("99"),
                   source_record_id="r-token0",
                   raw_payload_hash="8" * 64,
                   quality_status="PASS")
        seed_stock(db, security_id="CN_SZ:000001", market="CN_SZ",
                   code="000001", source_record_id="r-token",
                   raw_payload_hash="c" * 64, **kw)
        _corp(db, status="IMPLEMENTED", cash="1",
              security_id="CN_SZ:000001", market="CN_SZ",
              code="000001", srid="act-token", hash_="d" * 64)
        cov = _stock_cov(db)
        # cumulative DB: explained 600519 pair + 000001 prior
        # valid; token-explained 000001 pending
        assert cov["valid_at_cutoff"] == 3
        assert cov["pending_adjudication_logical"] == 1


# 9: pure-dict explanation claims are held to the same semantics:
# CANCELLED status, numeric mismatch and missing version/selection
# basis never explain.
def test_b06r3p1_pure_explanation_semantics():
    base = {"kind": "CORPORATE_ACTION", "subject": "CN_SH:600519",
            "business_date": date(2026, 12, 18),
            "record_id": "act-1", "source": "sina",
            "source_record_id": "act-1", "version": "v1",
            "raw_payload_hash": "e" * 64, "available_at": AVAIL,
            "basis_level": "B", "verification_status": "VERIFIED",
            "quality_status": "PASS", "event_status": "IMPLEMENTED",
            "actual_change_pct": Decimal("-40"),
            "theoretical_change_pct": Decimal("-40"),
            "cash_per_share": Decimal("40"), "share_ratio": Decimal(0),
            "rights_ratio": None, "rights_price": None,
            "current_price": Decimal("60"),
            "prior_price": Decimal("100"),
            "prior_business_date": date(2026, 12, 17),
            "prior_record_id": "r0", "prior_source": "sina",
            "prior_source_record_id": "r0", "prior_version": "v1",
            "prior_raw_payload_hash": "9" * 64,
            "prior_available_at": AVAIL, "prior_basis_level": "B",
            "prior_quality_status": "PASS",
            "price_basis": "close NONE vs prior PIT close; percent",
            "selection_basis": "events_pit effective version"}
    row = rec(change_pct=Decimal("-40"), close=Decimal("60"),
              open=Decimal("60"), high=Decimal("65"),
              low=Decimal("55"))
    for mutate in (
            {"event_status": "CANCELLED"},
            {"theoretical_change_pct": Decimal("-1")},
            {"version": None}, {"selection_basis": None},
            {"quality_status": "UNKNOWN"},
            {"available_at": CUTOFF}):
        r = svc.check_records(
            "stock_daily",
            [dict(row, anomaly_explanation=dict(base, **mutate))],
            CUTOFF)
        assert r["summary"]["valid_at_cutoff"] == 0, mutate
        assert r["summary"]["pending_adjudication_logical"] == 1
    ok = svc.check_records(
        "stock_daily", [dict(row, anomaly_explanation=base)], CUTOFF)
    assert ok["summary"]["valid_at_cutoff"] == 1


# 10: script nodes include R3-P1 and the count is exact.
def test_b06r3p1_script_nodes_include_r3p1_and_count():
    script = _script_text()
    nodes = re.findall(r'"(tests/[^"]+::\w+)"', script)
    assert len(nodes) == len(set(nodes))
    mine = [n for n in nodes if "d02b06_r3p1_quality" in n]
    actual = {f"tests/test_quant2_d02b06_r3p1_quality.py::{n}"
              for n in re.findall(r"^def (test_\w+)",
                                  Path(__file__).read_text(), re.M)}
    assert set(mine) == actual
    assert (f"exactly {len(nodes)} required D02-B06 nodes" in script
            or f"exactly {len(nodes)} required D02-B-C01 nodes" in script)  # R1 stage rename, count exact
    assert "backend/tests/test_quant2_d02b06_r3p1_quality.py" in script
