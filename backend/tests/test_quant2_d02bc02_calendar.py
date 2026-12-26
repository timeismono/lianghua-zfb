"""D02-B-C02 authoritative calendar governance counterexamples."""
import hashlib
from datetime import date, datetime, timedelta, timezone

import pytest

from app.quant2.services import calendar_service as cal
from app.quant2.services import calendar_governance_service as gov
from tests.test_quant2_d01_calendar import day, ingest

UTC = timezone.utc
T0 = datetime(2025, 12, 20, 2, 0, tzinfo=UTC)
CUT = datetime(2026, 6, 1, tzinfo=UTC)


def evidence(**kw):
    base = dict(market="BSE", institution="北京证券交易所",
                source_url="https://www.bse.cn/notice/2026.html",
                notice_no=None, coverage_start=date(2026, 1, 1),
                coverage_end=date(2026, 12, 31),
                published_at=datetime(2025, 12, 22, tzinfo=UTC),
                published_evidence="notice dateline",
                fetched_at=datetime(2026, 12, 19, tzinfo=UTC),
                original_sha256=hashlib.sha256(b"orig").hexdigest(),
                timezone_name="Asia/Shanghai",
                license_note="official public notice, personal research",
                upstream="bse_official")
    base.update(kw)
    return gov.SourceEvidence(**base)


def test_c02_evidence_binding_and_tamper_rejected():
    assert gov.validate_source_evidence(evidence(),
                                        original_bytes=b"orig") == []
    assert "original_sha256_mismatch_tampered" in \
        gov.validate_source_evidence(evidence(), original_bytes=b"evil")
    assert "url_not_exact_official_domain" in gov.validate_source_evidence(
        evidence(source_url="https://bse.cn.evil.example/x"))
    assert "published_at_without_evidence" in gov.validate_source_evidence(
        evidence(published_evidence=None))
    # US venues distinct, exact domains only.
    assert gov.validate_source_evidence(evidence(
        market="NYSE", institution="NYSE",
        source_url="https://www.nyse.com/markets/hours-calendars",
        timezone_name="America/New_York")) == []
    assert gov.US_VENUES["NYSE"]["status"] == "BLOCKED"
    assert gov.US_VENUES["NASDAQ"]["status"] == "BLOCKED"


def test_c02_collection_budget_one_per_year():
    budget = gov.CollectionBudget()
    budget.claim(evidence())
    with pytest.raises(ValueError):
        budget.claim(evidence())
    budget.claim(evidence(revision_of="n1", budget_reason="correction"))


def test_c02_no_weekday_inference_weekend_makeup_unknown(db_session_factory):
    with db_session_factory() as db:
        # 2026-02-14 Saturday (makeup workday in CN) has no evidence row.
        days = cal.pit_query(db, market="SSE", start=date(2026, 2, 14),
                             end=date(2026, 2, 15), as_of_cutoff=CUT)
        assert [gov.classify_day(d) for d in days] == ["UNKNOWN", "UNKNOWN"]
        ingest(db, days=[day(date(2026, 2, 14), False)], raw="closed-sat")
        d = cal.pit_query(db, market="SSE", start=date(2026, 2, 14),
                          end=date(2026, 2, 14), as_of_cutoff=CUT)[0]
        assert gov.classify_day(d) == "HOLIDAY_CLOSED"


def test_c02_half_day_and_temporary_closure(db_session_factory):
    with db_session_factory() as db:
        ingest(db, market="HKEX", source="hkex_official_notice",
               tier="OFFICIAL", basis="hkex_notice",
               days=[cal.CalendarDayInput(
                   trade_date=date(2026, 2, 16), is_open=True,
                   session_type="HALF_DAY", day_type="TRADING"),
                     cal.CalendarDayInput(
                   trade_date=date(2026, 9, 1), is_open=False,
                   session_type="CLOSED", day_type="TEMPORARY_CLOSURE")],
               raw="hk")
        half, temp = cal.pit_query(db, market="HKEX", start=date(2026, 2, 16),
                                   end=date(2026, 2, 16), as_of_cutoff=CUT)[0], \
            cal.pit_query(db, market="HKEX", start=date(2026, 9, 1),
                          end=date(2026, 9, 1), as_of_cutoff=CUT)[0]
        assert gov.classify_day(half) == "HALF_DAY"
        assert gov.classify_day(temp) == "TEMPORARY_CLOSURE"


def test_c02_leap_cross_year_and_dst_boundaries():
    assert gov.venue_local_cutoff("NYSE", date(2026, 3, 6)).utcoffset() \
        == timedelta(hours=-5)   # EST before spring-forward
    assert gov.venue_local_cutoff("NYSE", date(2026, 3, 9)).utcoffset() \
        == timedelta(hours=-4)   # EDT after
    assert gov.venue_local_cutoff("NYSE", date(2026, 11, 2)).utcoffset() \
        == timedelta(hours=-5)   # back to EST
    assert (date(2024, 12, 31) - date(2024, 1, 1)).days + 1 == 366


def test_c02_available_equal_cutoff_excluded_and_backfill_not_a(db_session_factory):
    with db_session_factory() as db:
        ingest(db, days=[day(date(2020, 1, 2), True)], fetched=T0,
               raw="backfill")
        at = cal.pit_query(db, market="SSE", start=date(2020, 1, 2),
                           end=date(2020, 1, 2), as_of_cutoff=T0)[0]
        assert at.status == "MISSING"  # equality is leakage
        after = cal.pit_query(db, market="SSE", start=date(2020, 1, 2),
                              end=date(2020, 1, 2),
                              as_of_cutoff=T0 + timedelta(seconds=1))[0]
        assert after.status == "OK" and after.basis_level == "B"
        assert after.formal_use_allowed is False  # B never upgraded to A


def _lineage(db, provider, upstream, evidenced=True):
    return gov.register_calendar_lineage(
        db, provider_id=provider, upstream_source_id=upstream,
        evidenced=evidenced, evidence_ref=f"evidence://{provider}",
        observed_at=T0)


def _qualified_sse(db, days, raw="off"):
    ann = cal.submit_announcement(
        db, market="SSE", announcement_id=f"SSE-{raw}",
        source_url="https://www.sse.com.cn/notice", document_content=raw,
        submitted_by="claude-dev-agent", observed_at=T0)
    cal.review_announcement(db, announcement_pk=ann.id,
                            decision="VERIFIED", reviewer="owner",
                            reviewer_authorized=True, reviewed_at=T0)
    r = cal.ingest_snapshot(
        db, market="SSE", source="sse_official_notice",
        source_tier="OFFICIAL", calendar_basis="sse_notice", days=days,
        fetched_at=T0, raw_payload=raw, version="v1",
        quality_status="PASS",
        source_url="https://www.sse.com.cn/notice",
        notice_no=ann.announcement_id, verified_announcement_pk=ann.id)
    db.commit()
    return r


_OFFICIAL_URL = {"SSE": "https://www.sse.com.cn/notice",
                 "HKEX": "https://www.hkex.com.hk/notice",
                 "SZSE": "https://www.szse.cn/notice"}
_OFFICIAL_SOURCE = {"SSE": "sse_official_notice",
                    "HKEX": "hkex_official_notice",
                    "SZSE": "szse_official_notice"}


def _qualified(db, market, days, raw="off"):
    ann = cal.submit_announcement(
        db, market=market, announcement_id=f"{market}-{raw}",
        source_url=_OFFICIAL_URL[market], document_content=raw,
        submitted_by="claude-dev-agent", observed_at=T0)
    cal.review_announcement(db, announcement_pk=ann.id,
                            decision="VERIFIED", reviewer="owner",
                            reviewer_authorized=True, reviewed_at=T0)
    r = cal.ingest_snapshot(
        db, market=market, source=_OFFICIAL_SOURCE[market],
        source_tier="OFFICIAL", calendar_basis=f"{market.lower()}_notice",
        days=days, fetched_at=T0, raw_payload=raw, version="v1",
        quality_status="PASS", source_url=_OFFICIAL_URL[market],
        notice_no=ann.announcement_id, verified_announcement_pk=ann.id)
    db.commit()
    return r


def test_c02_dual_source_conflict_and_pseudo_independence(db_session_factory):
    with db_session_factory() as db:
        _lineage(db, "sse_official_notice", "sse_official")
        _lineage(db, "akshare_sina_calendar", "sina")
        db.commit()
        _qualified_sse(db, [day(date(2026, 1, 2), False),
                            day(date(2026, 1, 5), True)])
        ingest(db, days=[day(date(2026, 1, 2), True),
                          day(date(2026, 1, 5), True)], raw="sina")
        rec = gov.dual_source_reconciliation(
            db, market="SSE", year=2026,
            official_source="sse_official_notice",
            second_source="akshare_sina_calendar",
            official_upstream="sse_official", second_upstream="sina",
            as_of_cutoff=CUT)
        # R1-P1 semantic correction: no TRADING_CALENDAR lineage
        # domain exists, so evidenced=True registration is BLOCKED
        # and independence can never be honoured from UNKNOWN rows.
        # Second source therefore confirms nothing; conflicts with
        # an unproven source are not adjudicated as dual-source.
        assert rec["natural_days"] == 365 and rec["agree"] == 0
        assert rec["conflict"] == 0
        assert rec["adjudication_required"] is False
        assert rec["official_confirmed"] == 2 and rec["unknown"] == 0
        assert rec["missing"] == 363
        assert rec["independent_second_source"] is False
        assert rec["independence_status"] == "UNKNOWN"
        pseudo = gov.dual_source_reconciliation(
            db, market="SSE", year=2026,
            official_source="sse_official_notice",
            second_source="akshare_sina_calendar",
            official_upstream="same", second_upstream="same",
            as_of_cutoff=CUT)
        assert pseudo["independent_second_source"] is False
        assert pseudo["caller_upstream_ignored"] is True


def test_c02_r1_r6_ruled_a_safe_defaults_kept():
    # Owner ruled R1-R4 all A on 2026-12-25; R5/R6 executed
    # 2026-12-24. Ruling never upgrades evidence: safe-default
    # statuses and formal_use_allowed=False are unchanged.
    for rule, default in [("R1", "BLOCKED"), ("R2", "BLOCKED"),
                          ("R3", "CONDITIONAL"), ("R4", "BLOCKED"),
                          ("R5", "EXECUTED"), ("R6", "EXECUTED")]:
        d = gov.rule_decision(rule)
        assert d["status"] == default and d["formal_use_allowed"] is False
        assert d["owner_ruling"] == "A" and d["ruled_by"] == "owner"
    assert gov.rule_decision("R1")["ruled_at"] == "2026-12-25"


def policy(**kw):
    base = dict(fund_code="110011", version=1, category="QDII",
                exchanges_required=("SSE", "HKEX"),
                effective_from=date(2026, 1, 1), effective_to=None,
                published_at=T0, available_at=T0,
                contract_clause_ref="contract p.12",
                disclosure_cycle=None, source="fund_contract")
    base.update(kw)
    return gov.FundCalendarPolicy(**base)


def seed_fund(db, code="110011"):
    """R2a stricter identity gate fixture: evidenced fund+profile."""
    from app.models import Quant2Fund, Quant2FundProfileVersion
    if db.get(Quant2Fund, code) is None:
        db.add(Quant2Fund(code=code, name="seed", source="test",
                          fetched_at=T0))
        db.flush()
        # R2a-R1: identity evidence must be PIT-qualified
        # (A/B, quality-valid, available_at < cutoff); a D-level
        # NULL-available profile no longer evidences anything.
        db.add(Quant2FundProfileVersion(
            fund_code=code, valid_from=date(2025, 1, 1), name="seed",
            source="test", source_record_id=code,
            raw_payload_hash="0" * 64, fetched_at=T0,
            available_at=T0,
            available_at_basis="BACKFILL_FIRST_OBSERVED",
            basis_level="B", quality_status="PASS"))
        db.commit()


def test_c02_fund_policy_pit_version_and_category_not_cycle(db_session_factory):
    v2 = policy(version=2, available_at=datetime(2026, 3, 1, tzinfo=UTC),
                disclosure_cycle="T+2_evidenced")
    assert gov.select_fund_policy([policy(), v2], fund_code="110011",
                                  on=date(2026, 1, 5),
                                  as_of_cutoff=CUT).version == 2
    assert gov.select_fund_policy(
        [policy()], fund_code="110011", on=date(2026, 1, 5),
        as_of_cutoff=T0) is None  # equality excluded
    assert gov.select_fund_policy(
        [policy(contract_clause_ref=None)], fund_code="110011",
        on=date(2026, 1, 5), as_of_cutoff=CUT) is None
    with db_session_factory() as db:
        ingest(db, days=[day(date(2026, 1, 5), True)], raw="sse-open")
        # HKEX unknown -> fund decision UNKNOWN, category gives no cycle.
        out = gov.fund_open_decision(db, policy=policy(),
                                     day=date(2026, 1, 5), as_of_cutoff=CUT,
                                     fund_code="110011")
        assert out["status"] == "UNKNOWN" and out["disclosure_cycle"] is None
        out2 = gov.fund_open_decision(db, policy=None, day=date(2026, 1, 5),
                                      as_of_cutoff=CUT,
                                      fund_code="110011")
        assert out2["status"] == "UNKNOWN"


def test_c02_fund_pause_and_open_vs_underlying(db_session_factory):
    with db_session_factory() as db:
        seed_fund(db)
        _qualified(db, "SSE", [day(date(2026, 1, 5), True)], raw="sse-q")
        _qualified(db, "HKEX", [day(date(2026, 1, 5), True)], raw="hk-q")
        paused = policy(pause_events=((date(2026, 1, 5), date(2026, 1, 6), T0),))
        out = gov.fund_open_decision(db, policy=paused,
                                     day=date(2026, 1, 5), as_of_cutoff=CUT,
                                     fund_code="110011")
        assert out["status"] == "PAUSED" and out["is_open"] is False
        out2 = gov.fund_open_decision(db, policy=policy(),
                                      day=date(2026, 1, 5), as_of_cutoff=CUT,
                                      fund_code="110011")
        assert out2["is_open"] is True


def test_c02_denominator_unknown_blocks(db_session_factory):
    with db_session_factory() as db:
        ingest(db, days=[day(date(2026, 1, 5), True)], raw="sina-only")
        out = gov.coverage_denominator(db, market="SSE",
                                       start=date(2026, 1, 5),
                                       end=date(2026, 1, 6), as_of_cutoff=CUT)
        assert out["denominator_status"] == "UNKNOWN"
        assert out["expected_open_days"] is None
        us = gov.coverage_denominator(db, market="NYSE",
                                      start=date(2026, 1, 5),
                                      end=date(2026, 1, 6), as_of_cutoff=CUT)
        assert us["denominator_status"] == "UNKNOWN"


def test_c02_script_nodes_contract():
    import os
    from pathlib import Path
    env = os.environ.get("D02BC02_ACCEPTANCE_SCRIPT")
    if os.environ.get("D02BC02_DOCKER_ACCEPTANCE") == "1":
        assert env and Path(env).is_file(), "docker script mount missing"
        text = Path(env).read_text(encoding="utf-8")
    else:
        p = Path(__file__).resolve().parents[2] / \
            "docs/quant/d02/D02-B-C02-Docker-PG-Acceptance.ps1"
        text = p.read_text(encoding="utf-8")
    assert "D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS" in text
    assert "test_quant2_d02bc02_calendar.py" in text


def test_c02_frozen_spec_unchanged():
    import hashlib as h
    import os
    from pathlib import Path
    env = os.environ.get("D02BC02_FROZEN_DIR") or \
        os.environ.get("D02BC01_FROZEN_DIR")
    if os.environ.get("D02BC02_DOCKER_ACCEPTANCE") == "1":
        assert env and Path(env).is_dir()
        root = Path(env)
    else:
        root = Path(__file__).resolve().parents[2] / "docs/quant/s02-4"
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
        data = (root / name).read_bytes().replace(b"\r\n", b"\n")
        assert h.sha256(data).hexdigest() == sha
