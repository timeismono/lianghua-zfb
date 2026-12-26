"""D02-B-C02-R2a counterexamples: original-evidence store, lineage
migration audit, dual-source not-executed semantics, P1 fixes.
Formal research stays BLOCKED; nothing self-verifies."""
import hashlib
from datetime import date, datetime, timedelta, timezone

import pytest

from app.quant2.services import calendar_governance_service as gov
from tests.test_quant2_d01_calendar import day, ingest
from tests.test_quant2_d02bc02_calendar import CUT, T0, policy, seed_fund

UTC = timezone.utc


SUBMITTER = gov.AuthenticatedPrincipal(
    principal_id="collector-1", authenticated=True,
    auth_method="session", roles=frozenset({"evidence_submitter"}))
REVIEWER = gov.AuthenticatedPrincipal(
    principal_id="owner", authenticated=True,
    auth_method="owner_console",
    roles=frozenset({gov.REVIEWER_ROLE}))


def _pinned_server_time(at):
    # Test-only isolation: production review()/put() take no
    # clock parameter (R2a-R1-P2 P1-02); tests pin the module
    # server clock and always restore it.
    import contextlib

    @contextlib.contextmanager
    def _ctx():
        original = gov._server_now_utc
        gov._server_now_utc = lambda: at
        try:
            yield
        finally:
            gov._server_now_utc = original
    return _ctx()


def _review(store, sha, decision="VERIFIED",
            at=datetime(2026, 12, 21, tzinfo=UTC), ctx=None):
    with _pinned_server_time(at):
        return store.review(sha, decision=decision,
                            reviewer_context=ctx or REVIEWER)


def _put(store, data=b"notice-bytes", **kw):
    base = dict(evidence_type="ORIGINAL_DOCUMENT", market="BSE",
                institution="北京证券交易所",
                source_url="https://www.bse.cn/notice/2026.html",
                notice_no="北证公告〔2025〕58号",
                coverage_start=date(2026, 1, 1),
                coverage_end=date(2026, 12, 31),
                published_at=datetime(2025, 12, 22, tzinfo=UTC),
                claimed_first_observed_at=datetime(
                    2026, 12, 20, tzinfo=UTC),
                license_scope="official public notice, personal research",
                submitter_context=SUBMITTER)
    server_at = kw.pop("_server_at", None)
    base.update(kw)
    # Simulate ingestion at the claimed observation instant by
    # pinning the trusted server clock (test isolation only);
    # the claim itself is stored separately by put().
    claimed = base.get("claimed_first_observed_at") or \
        base.get("first_observed_at")
    with _pinned_server_time(server_at or claimed):
        return store.put(data, **base)


def test_c02r2a_original_store_dedupe_tamper_missing_unreviewed(tmp_path):
    store = gov.OriginalEvidenceStore(tmp_path / "ctx")
    rec, created = _put(store)
    assert created and rec.sha256 == hashlib.sha256(b"notice-bytes").hexdigest()
    again, created2 = _put(store)
    assert not created2 and again.sha256 == rec.sha256  # dedupe
    # Unreviewed: intact but never admissible, no available_at.
    v = store.verify(rec.sha256)
    assert v["status"] == "INTACT" and v["admissible"] is False
    assert v["available_at"] is None
    assert store.verify("f" * 64)["status"] == "MISSING_RECORD"
    # Tamper on disk is rejected.
    path = store._path(rec.sha256)
    path.chmod(0o644)
    path.write_bytes(b"evil")
    assert store.verify(rec.sha256)["status"] == "TAMPERED"
    path.unlink()
    assert store.verify(rec.sha256)["status"] == "MISSING_ORIGINAL"
    with pytest.raises(ValueError):
        _put(store, b"")  # missing bytes
    with pytest.raises(ValueError):
        _put(store, b"x", evidence_type="FAKE")


def test_c02r2a_evidence_types_never_upgrade(tmp_path):
    store = gov.OriginalEvidenceStore(tmp_path / "ctx")
    for etype, kw in (("STRUCTURED_TRANSCRIPTION", {}),
                      ("THIRD_PARTY_REFERENCE", {}),
                      ("DYNAMIC_PAGE_SNAPSHOT", {"published_at": None})):
        rec, _ = _put(store, f"bytes-{etype}".encode(),
                      evidence_type=etype, **kw)
        v = store.verify(rec.sha256)
        assert v["admissible"] is False, etype
    # Dynamic snapshot may not claim a publication time.
    with pytest.raises(ValueError):
        _put(store, b"dyn", evidence_type="DYNAMIC_PAGE_SNAPSHOT")
    # Revision chain is traceable, never overwritten.
    a, _ = _put(store, b"v1")
    b, _ = _put(store, b"v2", revision_of=a.sha256)
    assert store.version_chain(b.sha256) == [b.sha256, a.sha256]
    # Venue design: pending approvals explicit, no self-VERIFIED.
    for venue in ("BSE", "NASDAQ", "NYSE"):
        d = gov.VENUE_ADMISSION_DESIGN[venue]
        assert "registry_upgrade" in d["pending_approvals"]
        assert "VERIFIED" not in d["registry_status"] or \
            d["registry_status"].startswith("UNVERIFIED")


def test_c02r2a_lineage_migration_audit_and_independence():
    audit = gov.calendar_lineage_migration_audit()
    assert audit["migration_required"] is True
    assert audit["trading_calendar_in_data_domains"] is False
    assert audit["status"].startswith("BLOCKED")
    # evidenced=True / authorization never manufacture independence.
    out = gov.assess_calendar_independence(
        left_provider="sse_official_notice",
        right_provider="akshare_sina_calendar",
        left_upstream="sse", right_upstream="sina",
        authorization_left="AUTHORIZED",
        authorization_right="AUTHORIZED", evidenced=True)
    assert out["independent"] is False
    assert out["independence_status"] == "UNKNOWN"
    assert out["caller_evidenced_ignored"] is True
    alias = gov.assess_calendar_independence(
        left_provider="sina", right_provider="sina",
        left_upstream="sina", right_upstream="sina")
    assert "same_provider_alias" in alias["reasons"]
    assert "same_upstream" in alias["reasons"]


def test_c02r2a_dual_source_not_executed_semantics(db_session_factory):
    with db_session_factory() as db:
        ingest(db, days=[day(date(2026, 1, 5), True)], raw="sina")
        out = gov.dual_source_reconciliation(
            db, market="SSE", year=2026,
            official_source="sse_official_notice",
            second_source="akshare_sina_calendar",
            official_upstream="sse", second_upstream="sina",
            as_of_cutoff=CUT)
        # agree/conflict 0 here means NOT EXECUTED, never agreement.
        assert out["reconciliation_executed"] is False
        assert out["reconciliation_status"].startswith("NOT_EXECUTED")
        assert out["independent_second_source"] is False
        assert out["second_confirmed"] == 0
        assert out["second_observed_dates"] == 1
        assert out["natural_days"] == 365
        assert out["adjudication_required"] is False


def test_c02r2a_fund_code_strict_and_identity(db_session_factory):
    for bad in (" 110011", "110011 ", "11001", "1100111", "11001a",
                "１１００１１"):
        probs = gov.policy_problems(policy(fund_code=bad),
                                    on=date(2026, 1, 5),
                                    as_of_cutoff=CUT)
        assert "policy_fund_code_invalid" in probs, bad
    with db_session_factory() as db:
        # No evidenced fund identity: decision UNKNOWN even with
        # an otherwise qualified policy.
        out = gov.fund_open_decision(db, policy=policy(),
                                     day=date(2026, 1, 5),
                                     as_of_cutoff=CUT,
                                     fund_code="110011")
        assert out["status"] == "UNKNOWN"
        assert out["reason"] == "fund_identity_not_evidenced"
        assert gov.fund_identity_status(
            db, fund_code="110011", on=date(2026, 1, 5),
            as_of_cutoff=CUT)["status"] == \
            "UNKNOWN_NOT_EVIDENCED"
        seed_fund(db)
        assert gov.fund_identity_status(
            db, fund_code="110011", on=date(2026, 1, 5),
            as_of_cutoff=CUT)["status"] == \
            "EVIDENCED"
        assert gov.fund_identity_status(
            db, fund_code="110011", on=date(2020, 1, 1),
            as_of_cutoff=CUT)["status"] == \
            "EXISTS_NO_PROFILE_VERSION_ON_DATE"


def test_c02r2a_coverage_span_and_unknown_cap(db_session_factory):
    with db_session_factory() as db:
        out = gov.coverage_denominator(
            db, market="SSE", start=date(2010, 1, 1),
            end=date(2026, 1, 1), as_of_cutoff=CUT)
        assert out["denominator_status"] == "UNKNOWN"
        assert out["reason"] == "date_range_too_large"
        assert out["expected_open_days"] is None
        assert out["formal_research_gate"] == "BLOCKED"
        # Unknown-days response is capped with explicit count.
        out = gov.coverage_denominator(
            db, market="SSE", start=date(2020, 1, 1),
            end=date(2026, 12, 31), as_of_cutoff=CUT)
        assert out["unknown_days_count"] > gov.UNKNOWN_DAYS_RESPONSE_CAP
        assert len(out["unknown_days"]) == gov.UNKNOWN_DAYS_RESPONSE_CAP
        assert out["unknown_days_truncated"] is True


def test_c02r2a_coverage_span_http_422(client, monkeypatch):
    from app.config import settings
    from tests.conftest import login
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_quality_enabled", True)
    login(client)
    r = client.get("/api/v1/quant2/quality-governance/coverage",
                   params={"calendar_market": "SSE",
                           "calendar_start": "2010-01-01",
                           "calendar_end": "2026-01-01"})
    assert r.status_code == 422


def test_c02r2a_policy_same_instant_conflict_order_independent():
    a = policy(disclosure_cycle="T+1")
    b = policy(disclosure_cycle="T+2")  # same instant+version, diff
    for order in ([a, b], [b, a]):
        assert gov.select_fund_policy(
            order, fund_code="110011", on=date(2026, 1, 5),
            as_of_cutoff=CUT) is None
    # Same instant, higher version wins deterministically.
    v2 = policy(version=2, disclosure_cycle="T+2")
    for order in ([a, v2], [v2, a]):
        sel = gov.select_fund_policy(
            order, fund_code="110011", on=date(2026, 1, 5),
            as_of_cutoff=CUT)
        assert sel.version == 2
    # Identical duplicates are not a conflict.
    assert gov.select_fund_policy(
        [a, policy(disclosure_cycle="T+1")], fund_code="110011",
        on=date(2026, 1, 5), as_of_cutoff=CUT) is not None


def test_c02r2a_script_nodes_contract():
    from tests.test_quant2_d02bc02_r1_calendar import _script_text
    s = _script_text()
    assert "test_quant2_d02bc02_r2a_calendar.py" in s
    assert "exactly 390 required" in s
