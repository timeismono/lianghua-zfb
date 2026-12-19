"""D02-B06-R3-P2 counterexamples: section PIT context (narrowing
the declaration cannot bypass scale-jump checks; context never
becomes research input), NOT_LISTED automatic verification closed
(profile valid_from is not a listing date), and anomaly explanation
only from an independent PIT prior price (never back-derived from
the percentage under verification). Docker acceptance runs
these nodes with D02B06_PG_TEST_URL set against isolated PG."""
from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from app.models import (Quant2CorporateActionVersion,
                        Quant2EtfDailyVersion, Quant2Fund,
                        Quant2FundDividend, Quant2FundNavVersion,
                        Quant2FundProfileVersion)
from app.quant2.services import quality_governance_service as svc
from tests.test_quant2_d02b06_r1_quality import _script_text
from tests.test_quant2_d02b06_r2_quality import AVAIL, CUTOFF, NOW, seed_stock


def _prior_stock(db, close="100", **kw):
    base = dict(trade_date=date(2026, 12, 17), close=Decimal(close),
                open=Decimal(close), high=Decimal(close),
                low=Decimal(close), source_record_id="r0",
                raw_payload_hash="9" * 64, quality_status="PASS")
    base.update(kw)
    return seed_stock(db, **base)


# 1: claiming only the jumped day cannot bypass the scale-jump
# check: the unclaimed PIT prior day is validation context, the
# section fails, and context never enters research input. A clean
# claimed day beside normal context passes with ids = claimed only.
def test_b06r3p2_section_context_scale_jump_not_bypassed(
        db_session_factory):
    with db_session_factory() as db:
        prior = _prior_stock(db)
        cur = seed_stock(db, close=Decimal("10"), open=Decimal("10"),
                         high=Decimal("11"), low=Decimal("9"),
                         source_record_id="r1",
                         raw_payload_hash="a" * 64)
        audit = svc.audit_section_by_ids(db, "stock_daily", [cur.id],
                                         CUTOFF)
        s = audit["summary"]
        assert audit["status"] == "FAIL", audit["issues"]
        assert s["context_versions"] >= 1
        assert s["research_input_eligible"] is False
        assert s["research_input_record_ids"] == []
        assert s["pending_adjudication_logical"] >= 1
        assert any("scale jump" in i["detail"]
                   and i["scope"] == "section"
                   for i in audit["issues"])
        cls = {c["record_id"]: c for c in audit["classifications"]}
        assert cls[prior.id]["qualified"] is False
    with db_session_factory() as db:
        # distinct subject: the fixture DB is cumulative per test
        _prior_stock(db, close="100", security_id="CN_SZ:000001",
                     market="CN_SZ", code="000001")
        cur = seed_stock(db, security_id="CN_SZ:000001",
                         market="CN_SZ", code="000001",
                         close=Decimal("101"), open=Decimal("100"),
                         high=Decimal("102"), low=Decimal("99"),
                         source_record_id="r1",
                         raw_payload_hash="a" * 64)
        audit = svc.audit_section_by_ids(db, "stock_daily", [cur.id],
                                         CUTOFF)
        s = audit["summary"]
        assert audit["status"] == "PASS", audit["issues"]
        assert s["research_input_eligible"] is True
        assert s["research_input_record_ids"] == [cur.id]


# 2: fund NAV scale jump likewise uses unclaimed PIT context.
def test_b06r3p2_section_context_fund_nav_scale(db_session_factory):
    with db_session_factory() as db:
        db.add(Quant2Fund(code="110011", name="t", source="test"))
        db.add(Quant2FundNavVersion(
            fund_code="110011", nav_date=date(2026, 12, 17),
            unit_nav=Decimal("2.0"), source="efunds",
            source_record_id="n0", version="v1",
            raw_payload_hash="c" * 64, fetched_at=AVAIL,
            available_at=AVAIL, basis_level="B",
            quality_status="PASS"))
        cur = Quant2FundNavVersion(
            fund_code="110011", nav_date=date(2026, 12, 18),
            unit_nav=Decimal("0.4"), source="efunds",
            source_record_id="n1", version="v1",
            raw_payload_hash="a" * 64, fetched_at=AVAIL,
            available_at=AVAIL, basis_level="B",
            quality_status="PASS")
        db.add(cur)
        db.commit()
        audit = svc.audit_section_by_ids(db, "fund_nav", [cur.id],
                                         CUTOFF)
        assert audit["status"] == "FAIL", audit["issues"]
        assert audit["summary"]["research_input_record_ids"] == []
        assert any("scale jump" in i["detail"]
                   for i in audit["issues"])


# 3: NOT_LISTED stays UNKNOWN even with a DISCLOSED profile
# valid_from after the date and an established_on value: neither
# is independent inception/listing PIT evidence.
def test_b06r3p2_not_listed_auto_verification_closed(
        db_session_factory):
    key = "110011:2026-12-18"
    ev = {key: {"kind": "LISTING", "entity_key": key,
                "subject": "110011", "business_date": "2026-12-18",
                "reason": "NOT_LISTED", "record_id": "prof-1",
                "source": "efunds", "source_record_id": "prof-110011",
                "version": "v1", "quality_status": "PASS",
                "selection_basis": "profile valid_from",
                "basis_level": "B", "verification_status": "VERIFIED",
                "raw_payload_hash": "e" * 64,
                "available_at": AVAIL.isoformat()}}
    with db_session_factory() as db:
        db.add(Quant2Fund(code="110011", name="t", source="test",
                          established_on=date(2027, 1, 1)))
        db.add(Quant2FundProfileVersion(
            id="prof-1", fund_code="110011",
            valid_from=date(2027, 1, 1), valid_from_basis="DISCLOSED",
            name="t", source="efunds",
            source_record_id="prof-110011", version="v1",
            raw_payload_hash="e" * 64, fetched_at=AVAIL,
            available_at=AVAIL, basis_level="B",
            quality_status="PASS"))
        db.commit()
        r = svc.run_quality(
            db, "fund_nav", CUTOFF, "op", NOW, expected_keys=[key],
            expected_reasons={key: "NOT_LISTED"},
            expected_reason_evidence=ev)
        assert r["summary"]["missing_explainable"] == 0
        assert r["summary"]["missing_unknown"] == 1
    # pure-dict entry is closed too
    r = svc.check_records(
        "fund_nav", [], CUTOFF, expected_keys=[key],
        expected_reasons={key: "NOT_LISTED"},
        expected_reason_evidence=ev)
    assert r["summary"]["missing_explainable"] == 0
    assert r["summary"]["missing_unknown"] == 1


def _corp(db, cash="40", sid="CN_SH:600519"):
    market, code = sid.split(":")
    db.add(Quant2CorporateActionVersion(
        security_id=sid, market=market, code=code,
        event_type="CASH_DIVIDEND", event_status="IMPLEMENTED",
        ex_date=date(2026, 12, 18), cash_amount=Decimal(cash),
        cash_unit="CNY_PER_SHARE", bonus_ratio=Decimal(0),
        capitalization_ratio=Decimal(0), split_ratio=Decimal(0),
        ratio_unit="PER_SHARE", source="sina",
        source_record_id="act-1", observed_at=AVAIL,
        available_at=AVAIL, basis_level="B",
        verification_status="VERIFIED", quality_status="PASS",
        version="v1", raw_payload_hash="e" * 64))
    db.commit()


def _cur_stock(db, close="60", cp="-40", sid="CN_SH:600519"):
    market, code = sid.split(":")
    return seed_stock(db, security_id=sid, market=market, code=code,
                      close=Decimal(close), open=Decimal(close),
                      high=Decimal(close), low=Decimal(close),
                      change_pct=Decimal(cp))


def _stock_cov(db):
    return svc.coverage_report(db, CUTOFF)["domains"]["stock_daily"]


# 4: no independent prior baseline -> pending, however perfectly
# the dividend/corporate action would match a back-derived prior.
# Different-source, future-available and same-instant-conflicting
# priors are likewise no baseline; an inconsistent prior (prices
# disagree with the reported percentage) cannot certify it.
def test_b06r3p2_no_independent_prior_stays_pending(
        db_session_factory):
    with db_session_factory() as db:  # stock, no prior at all
        _cur_stock(db)
        _corp(db)
        cov = _stock_cov(db)
        assert cov["valid_at_cutoff"] == 0
        assert cov["pending_adjudication_logical"] == 1
    with db_session_factory() as db:  # prior from another source
        sid = "CN_SZ:000002"
        _prior_stock(db, source="other", source_record_id="rx",
                     security_id=sid, market="CN_SZ", code="000002")
        _cur_stock(db, sid=sid)
        _corp(db, sid=sid)
        assert _stock_cov(db)["pending_adjudication_logical"] == 2
    with db_session_factory() as db:  # prior not PIT-visible
        sid = "CN_SZ:000003"
        _prior_stock(db, available_at=CUTOFF + timedelta(days=1),
                     security_id=sid, market="CN_SZ", code="000003")
        _cur_stock(db, sid=sid)
        _corp(db, sid=sid)
        assert _stock_cov(db)["pending_adjudication_logical"] == 3
    with db_session_factory() as db:  # same-instant prior conflict
        sid = "CN_SZ:000004"
        kw = dict(security_id=sid, market="CN_SZ", code="000004")
        _prior_stock(db, **kw)
        _prior_stock(db, close="50", version="v2",
                     raw_payload_hash="8" * 64, **kw)
        _cur_stock(db, sid=sid)
        _corp(db, sid=sid)
        assert _stock_cov(db)["pending_adjudication_logical"] == 4
    with db_session_factory() as db:  # prices disagree with cp
        sid = "CN_SZ:000005"
        _prior_stock(db, security_id=sid, market="CN_SZ",
                     code="000005")
        _cur_stock(db, close="90", cp="-40", sid=sid)
        _corp(db, sid=sid)
        assert _stock_cov(db)["pending_adjudication_logical"] == 5
    with db_session_factory() as db:  # fund, dividend but no prior
        db.add(Quant2Fund(code="110011", name="t", source="test"))
        db.add(Quant2FundNavVersion(
            fund_code="110011", nav_date=date(2026, 12, 18),
            unit_nav=Decimal("1.5"),
            daily_growth_pct=Decimal("-25"), source="efunds",
            source_record_id="n1", version="v1",
            raw_payload_hash="a" * 64, fetched_at=AVAIL,
            available_at=AVAIL, basis_level="B",
            quality_status="PASS"))
        db.add(Quant2FundDividend(
            fund_code="110011", ex_date=date(2026, 12, 18),
            cash_per_share=Decimal("0.5"), source="efunds",
            source_record_id="d1", version="v1",
            raw_payload_hash="e" * 64, fetched_at=AVAIL,
            available_at=AVAIL, basis_level="B",
            quality_status="PASS"))
        db.commit()
        cov = svc.coverage_report(db, CUTOFF)["domains"]["fund_nav"]
        assert cov["valid_at_cutoff"] == 0
        assert cov["pending_adjudication_logical"] == 1


# 5: ETF anomaly explained only with independent prior close.
def test_b06r3p2_etf_prior_close_baseline(db_session_factory):
    def etf(db, day, close, srid, cp=None):
        db.add(Quant2EtfDailyVersion(
            etf_security_id="CN_SH:510300", market="CN_SH",
            etf_code="510300", trade_date=day,
            open=Decimal(close), high=Decimal(close),
            low=Decimal(close), close=Decimal(close),
            change_pct=Decimal(cp) if cp else None,
            volume=Decimal("100"), volume_unit="SHARE",
            currency="CNY", adjustment="NONE", source="sina",
            source_record_id=srid, version="v1",
            raw_payload_hash="a" * 64, available_at=AVAIL,
            basis_level="B", evidence_class="ORIGINAL_RULE",
            quality_status="PASS"))
        db.commit()

    def corp(db):
        db.add(Quant2CorporateActionVersion(
            security_id="CN_SH:510300", market="CN_SH", code="510300",
            event_type="CASH_DIVIDEND", event_status="IMPLEMENTED",
            ex_date=date(2026, 12, 18), cash_amount=Decimal("40"),
            cash_unit="CNY_PER_SHARE", bonus_ratio=Decimal(0),
            capitalization_ratio=Decimal(0), split_ratio=Decimal(0),
            ratio_unit="PER_SHARE", source="sina",
            source_record_id="act-etf", observed_at=AVAIL,
            available_at=AVAIL, basis_level="B",
            verification_status="VERIFIED", quality_status="PASS",
            version="v1", raw_payload_hash="e" * 64))
        db.commit()

    with db_session_factory() as db:
        etf(db, date(2026, 12, 18), "60", "e1", cp="-40")
        corp(db)
        cov = svc.coverage_report(db, CUTOFF)["domains"]["etf_daily"]
        assert cov["pending_adjudication_logical"] == 1
        etf(db, date(2026, 12, 17), "100", "e0")
        cov = svc.coverage_report(db, CUTOFF)["domains"]["etf_daily"]
        assert cov["pending_adjudication_logical"] == 0
        assert cov["valid_at_cutoff"] == 2


# 6: script nodes include R3-P2 and the count is exact.
def test_b06r3p2_script_nodes_include_r3p2_and_count():
    script = _script_text()
    nodes = re.findall(r'"(tests/[^"]+::\w+)"', script)
    assert len(nodes) == len(set(nodes))
    mine = [n for n in nodes if "d02b06_r3p2_quality" in n]
    actual = {f"tests/test_quant2_d02b06_r3p2_quality.py::{n}"
              for n in re.findall(r"^def (test_\w+)",
                                  Path(__file__).read_text(), re.M)}
    assert set(mine) == actual
    assert (f"exactly {len(nodes)} required D02-B06 nodes" in script
            or f"exactly {len(nodes)} required D02-B-C01 nodes" in script)  # R1 stage rename, count exact
    assert "backend/tests/test_quant2_d02b06_r3p2_quality.py" in script
