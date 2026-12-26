"""D02-B-C02-R1-P1 blocking-fix counterexamples.

Docker evidence context, reversed/partial date ranges, evidence
binding, authority-admitted fund-open, policy field strength and
lineage-domain blocking. Formal research stays BLOCKED."""
import hashlib
import os
import re
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models import Quant2SourceLineageVersion
from app.quant2.services import calendar_governance_service as gov
from app.quant2.services import calendar_service as cal
from app.quant2.services import quality_governance_service as qsvc
from tests.test_quant2_d01_calendar import day, ingest
from tests.test_quant2_d02bc02_calendar import (
    CUT, T0, _qualified, _qualified_sse, evidence, policy, seed_fund)
from tests.test_quant2_d02bc02_r1_calendar import _evidence_dir, _script_text

UTC = timezone.utc
EVIDENCE_FILES = (
    "docs/quant/d02/D02-B-C02-R1-EVIDENCE-INDEX.md",
    "docs/quant/d02/evidence/bse-2026-notice-200027428.txt",
    "docs/quant/d02/evidence/nasdaq-2026-holiday-schedule.txt",
    "docs/quant/d02/evidence/nyse-hours-calendars-observed.txt",
    "docs/quant/d02/evidence/nyse-2026-holiday-schedule-transcription.txt",
    "docs/quant/d02/evidence/szse-2026-notice-2025-481.txt",
    "docs/quant/d02/evidence/hkex-2026-ct-075-25.txt",
    "docs/quant/d02/D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1",
    "docs/quant/d02/D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1",
    "docs/quant/d02/D02-B-C02-W1-Acceptance-Entry.ps1",
)


def test_c02r1p1_docker_evidence_context_contract():
    s = _script_text()
    # All ten files collected (7 evidence + 2 R2a-R1-P1 scripts + W1 entry), manifest-must, hash-verified, mounted.
    for rel in EVIDENCE_FILES:
        assert s.count(rel) >= 3, rel  # whitelist + must + context
    assert "New-C02EvidenceContext" in s
    assert "Export-GitBlobBinary $rel $dst" in s
    assert "c02 evidence context hash matches manifest" in s
    assert "c02 evidence context file set exactly equals the ten" in s
    assert "c02-evidence-ctx" in s
    assert ":/accept-c02-evidence:ro" in s
    assert '"D02BC02_EVIDENCE_DIR=/accept-c02-evidence"' in s
    assert "$c02EvidenceMount" in s
    # Cleanup covers the controlled context.
    assert "$script:C02EvidenceCtx" in s.split("foreach ($d in @(")[-1]


def test_c02r1p1_evidence_dir_docker_fail_closed(monkeypatch):
    monkeypatch.setenv("D02BC02_DOCKER_ACCEPTANCE", "1")
    monkeypatch.delenv("D02BC02_EVIDENCE_DIR", raising=False)
    with pytest.raises(AssertionError):
        _evidence_dir()  # never falls back to host project tree
    monkeypatch.setenv("D02BC02_EVIDENCE_DIR", "/nonexistent-c02-evidence")
    with pytest.raises(AssertionError):
        _evidence_dir()


def test_c02r1p1_reversed_range_service_and_coverage(db_session_factory):
    with db_session_factory() as db:
        _qualified_sse(db, [day(date(2026, 1, 5), True)], raw="rev")
        out = gov.coverage_denominator(
            db, market="SSE", start=date(2026, 1, 6),
            end=date(2026, 1, 5), as_of_cutoff=CUT)
        assert out["denominator_status"] == "UNKNOWN"
        assert out["expected_open_days"] is None
        assert out["reason"] == "invalid_date_range"
        assert out["global_quality_pass"] is False
        assert out["formal_research_gate"] == "BLOCKED"
        rep = qsvc.coverage_report(
            db, CUT, calendar_market="SSE",
            calendar_start=date(2026, 1, 6),
            calendar_end=date(2026, 1, 5))
        den = rep["authoritative_calendar_denominator"]
        assert den["denominator_status"] == "UNKNOWN"
        assert den["expected_open_days"] is None
        assert den["reason"] == "invalid_date_range"
        # Partial scope: UNKNOWN, never silently ignored.
        for kw in ({"calendar_market": "SSE",
                    "calendar_start": date(2026, 1, 5)},
                   {"calendar_market": "SSE",
                    "calendar_end": date(2026, 1, 5)},
                   {"calendar_start": date(2026, 1, 5),
                    "calendar_end": date(2026, 1, 6)}):
            den = qsvc.coverage_report(db, CUT, **kw)[
                "authoritative_calendar_denominator"]
            assert den["denominator_status"] == "UNKNOWN"
            assert den["expected_open_days"] is None
            assert den["reason"] == "incomplete_calendar_scope"


def test_c02r1p1_reversed_and_partial_range_http_422(
        client, monkeypatch):
    from app.config import settings
    from tests.conftest import login
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_quality_enabled", True)
    login(client)
    base = "/api/v1/quant2/quality-governance/coverage"
    r = client.get(base, params={
        "cutoff": CUT.isoformat(), "calendar_market": "SSE",
        "calendar_start": "2026-01-06", "calendar_end": "2026-01-05"})
    assert r.status_code == 422
    for params in ({"calendar_market": "SSE",
                    "calendar_start": "2026-01-05"},
                   {"calendar_market": "SSE",
                    "calendar_end": "2026-01-05"},
                   {"calendar_start": "2026-01-05",
                    "calendar_end": "2026-01-06"}):
        r = client.get(base, params={"cutoff": CUT.isoformat(), **params})
        assert r.status_code == 422, params


def _sse_evidence(**kw):
    base = dict(market="SSE", institution="上海证券交易所",
                source_url="https://www.sse.com.cn/notice",
                notice_no="SSE-orig", announcement_id="SSE-orig",
                evidence_type="ORIGINAL_DOCUMENT")
    base.update(kw)
    return evidence(**base)


def test_c02r1p1_evidence_verdict_requires_registered_binding(
        db_session_factory):
    ev = _sse_evidence()
    # Self-filled official domain + bytes + hash: never verified.
    v = gov.evidence_verdict(ev, original_bytes=b"orig")
    assert v["verified"] is False and v["formal_admission"] is False
    with db_session_factory() as db:
        ann = cal.submit_announcement(
            db, market="SSE", announcement_id="SSE-orig",
            source_url="https://www.sse.com.cn/notice",
            document_content="orig", submitted_by="claude-dev-agent",
            observed_at=T0, evidence_type="ORIGINAL_DOCUMENT",
            original_document_bytes=b"orig")
        db.commit()
        # Pending (unreviewed) announcement: not verified.
        v = gov.evidence_verdict(
            ev, original_bytes=b"orig", db=db,
            source_id="sse_official_notice", announcement_pk=ann.id)
        assert v["verified"] is False
        assert "announcement_not_reviewed_verified" in v["binding_problems"]
        cal.review_announcement(
            db, announcement_pk=ann.id, decision="VERIFIED",
            reviewer="owner", reviewer_authorized=True, reviewed_at=T0)
        db.commit()
        # Unregistered source id: not verified.
        v = gov.evidence_verdict(
            ev, original_bytes=b"orig", db=db,
            source_id="sse_official_alias", announcement_pk=ann.id)
        assert v["verified"] is False
        # Registered source + reviewed announcement + hash match.
        v = gov.evidence_verdict(
            ev, original_bytes=b"orig", db=db,
            source_id="sse_official_notice", announcement_pk=ann.id)
        assert v["verified"] is True
        assert v["bound_announcement_pk"] == ann.id
        # Tampered bytes against the same binding: not verified.
        v = gov.evidence_verdict(
            ev, original_bytes=b"evil", db=db,
            source_id="sse_official_notice", announcement_pk=ann.id)
        assert v["verified"] is False


def test_c02r1p1_fund_open_requires_authority_admitted_rows(
        db_session_factory):
    with db_session_factory() as db:
        seed_fund(db)
        # Third-party rows say both markets open: never OPEN.
        ingest(db, days=[day(date(2026, 1, 5), True)], raw="sina")
        ingest(db, market="HKEX", source="hkex_official_notice",
               tier="OFFICIAL", basis="hk",
               days=[day(date(2026, 1, 5), True)], raw="hk-unreviewed")
        out = gov.fund_open_decision(
            db, policy=policy(), day=date(2026, 1, 5), as_of_cutoff=CUT,
            fund_code="110011")
        assert out["status"] == "UNKNOWN" and out["is_open"] is None
        # Authority-admitted rows decide.
        _qualified(db, "SSE", [day(date(2026, 1, 5), True)], raw="sse-q")
        _qualified(db, "HKEX", [day(date(2026, 1, 5), True)], raw="hk-q")
        out = gov.fund_open_decision(
            db, policy=policy(), day=date(2026, 1, 5), as_of_cutoff=CUT,
            fund_code="110011")
        assert out["status"] == "OK" and out["is_open"] is True
        # Fund-code binding mismatch: UNKNOWN.
        out = gov.fund_open_decision(
            db, policy=policy(), day=date(2026, 1, 5), as_of_cutoff=CUT,
            fund_code="000001")
        assert out["status"] == "UNKNOWN"
        assert "policy_fund_code_mismatch" in out["policy_problems"]


def test_c02r1p1_policy_field_strength():
    cases = [
        (policy(fund_code=""), "policy_fund_code_invalid"),
        (policy(fund_code="11001"), "policy_fund_code_invalid"),
        (policy(contract_clause_ref="   "),
         "policy_formal_evidence_missing"),
        (policy(category="BOND"), "policy_category_invalid"),
        (policy(version=0), "policy_version_invalid"),
        (policy(version=-1), "policy_version_invalid"),
        (policy(published_at=None), "policy_published_at_unknown"),
        (policy(published_at=datetime(2025, 12, 20, 2, 0)),
         "policy_published_at_naive"),
        (policy(available_at=datetime(2025, 12, 20, 2, 0)),
         "policy_available_at_naive"),
        (policy(published_at=datetime(2026, 1, 2, tzinfo=UTC)),
         "policy_published_after_available"),
        (policy(effective_from=date(2026, 2, 1),
                effective_to=date(2026, 1, 1)),
         "policy_effective_range_invalid"),
    ]
    for pol, problem in cases:
        problems = gov.policy_problems(
            pol, on=date(2026, 1, 5), as_of_cutoff=CUT,
            fund_code="110011")
        assert problem in problems, (problem, problems)
        assert gov.select_fund_policy(
            [pol], fund_code="110011", on=date(2026, 1, 5),
            as_of_cutoff=CUT) is None
    assert gov.policy_problems(
        policy(), on=date(2026, 1, 5), as_of_cutoff=CUT,
        fund_code="110011") == []


def test_c02r1p1_lineage_blocked_no_unknown_pollution(
        db_session_factory):
    with db_session_factory() as db:
        before = db.scalar(select(func.count()).select_from(
            Quant2SourceLineageVersion))
        for evidenced in (True, False):
            out = gov.register_calendar_lineage(
                db, provider_id="sse_official_notice",
                upstream_source_id="sse_official", evidenced=evidenced,
                evidence_ref="evidence://self-claimed", observed_at=T0)
            assert out["status"] == "BLOCKED"
            assert out["written"] is False
            assert out["independence_status"] == "UNKNOWN"
        after = db.scalar(select(func.count()).select_from(
            Quant2SourceLineageVersion))
        assert after == before  # UNKNOWN domain untouched
        rec = gov.dual_source_reconciliation(
            db, market="SSE", year=2026,
            official_source="sse_official_notice",
            second_source="akshare_sina_calendar", as_of_cutoff=CUT)
        assert rec["independent_second_source"] is False
        assert rec["second_confirmed"] == 0


def test_c02r1p1_script_nodes_contract():
    s = _script_text()
    nodes = re.findall(r'"(tests/[^"]+::\w+)"', s)
    assert len(nodes) == len(set(nodes))
    mine = [n for n in nodes if "d02bc02_r1p1_calendar" in n]
    actual = {f"tests/test_quant2_d02bc02_r1p1_calendar.py::{n}"
              for n in re.findall(r"^def (test_\w+)",
                                  Path(__file__).read_text(), re.M)}
    assert set(mine) == actual
    assert f"exactly {len(nodes)} required D02-B-C02 nodes" in s
    # Coverage wiring is endpoint-local, never system-wide claim.
    assert "D02BC02_EVIDENCE_DIR=/accept-c02-evidence" in s
