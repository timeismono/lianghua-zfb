"""D02-B-C02-R1 counterexamples: real evidence, dual-source lineage,
fund-policy qualification, B06 denominator wiring, Docker naming."""
import hashlib
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.quant2.services import calendar_governance_service as gov
from app.quant2.services import quality_governance_service as qsvc
from tests.test_quant2_d01_calendar import day, ingest
from tests.test_quant2_d02bc01_research_gate import _assert_isolated_pg_url
from tests.test_quant2_d02bc02_calendar import (
    CUT, T0, _lineage, _qualified, _qualified_sse, evidence, policy, seed_fund)

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[2]


def _script_text():
    env = os.environ.get("D02BC02_ACCEPTANCE_SCRIPT")
    if os.environ.get("D02BC02_DOCKER_ACCEPTANCE") == "1":
        assert env and Path(env).is_file(), "docker script mount missing"
        return Path(env).read_text(encoding="utf-8")
    return (ROOT / "docs/quant/d02" /
            "D02-B-C02-Docker-PG-Acceptance.ps1").read_text(
                encoding="utf-8")


def test_c02r1_docker_naming_matches_c01_guard():
    s = _script_text()
    # Build the URL exactly as the script does from its own templates.
    assert '$TestDb = "d02bc02_accept_" + $Rand' in s
    assert '$PgTestDb = $TestDb + "_tests"' in s
    assert '$PgContainer = "d02bc02-pg-" + $RunId' in s
    url = ("postgresql+psycopg://accept_admin:secret@"
           "d02bc02-pg-20261220120000-123456:5432/"
           "d02bc02_accept_123456_tests")
    assert _assert_isolated_pg_url(
        url, expected_host="d02bc02-pg-20261220120000-123456",
        expected_db="d02bc02_accept_123456_tests",
        expected_user="accept_admin") == url
    # Whitelist is strict: other stages/shapes/users/ports refused.
    for bad in (
            url.replace("d02bc02-pg", "d02bc03-pg"),
            url.replace("d02bc02_accept", "d02bc03_accept"),
            url.replace("accept_admin", "postgres"),
            url.replace(":5432/", ":5433/"),
            url.replace("d02bc02_accept_123456_tests", "postgres"),
            url + "?sslmode=disable"):
        with pytest.raises(AssertionError):
            _assert_isolated_pg_url(bad)
    with pytest.raises(AssertionError):  # identity mismatch refused
        _assert_isolated_pg_url(
            url, expected_db="d02bc02_accept_999999_tests")


def test_c02r1_hash_string_only_never_verified():
    ev = evidence(evidence_type="ORIGINAL_DOCUMENT")
    v = gov.evidence_verdict(ev)  # hash string only, no bytes
    assert v["metadata_ok"] is True
    assert v["authenticity"] == "UNVERIFIED_HASH_STRING_ONLY"
    assert v["verified"] is False and v["formal_admission"] is False
    v2 = gov.evidence_verdict(ev, original_bytes=b"orig")
    assert v2["authenticity"] == "ORIGINAL_BYTES_MATCH"
    # R1-P1 semantic correction: self-supplied domain/bytes/hash
    # never verify without D01 registered-source + reviewed
    # announcement binding.
    assert v2["verified"] is False
    assert v2["formal_admission"] is False
    assert "registered_source_announcement_binding_missing" in \
        v2["binding_problems"]
    v3 = gov.evidence_verdict(ev, original_bytes=b"tampered")
    assert v3["verified"] is False
    # Transcription of an official page is not the original.
    ev_t = evidence()  # STRUCTURED_TRANSCRIPTION default
    v4 = gov.evidence_verdict(ev_t, transcription_bytes=b"orig")
    assert v4["authenticity"] == "TRANSCRIPTION_HASH_MATCH"
    assert v4["verified"] is False
    # Dynamic page: first observation is not publication.
    v5 = gov.evidence_verdict(evidence(
        dynamic_page=True, published_at=None, published_evidence=None,
        fetched_at=datetime(2026, 12, 20, 5, 28, tzinfo=UTC)))
    assert v5["published_at"] is None
    assert v5["first_observed_at"].startswith("2026-12-20T05:28")


def test_c02r1_caller_upstream_strings_no_independence(
        db_session_factory):
    with db_session_factory() as db:
        _qualified_sse(db, [day(date(2026, 1, 5), True)])
        ingest(db, days=[day(date(2026, 1, 5), True)], raw="sina")
        rec = gov.dual_source_reconciliation(
            db, market="SSE", year=2026,
            official_source="sse_official_notice",
            second_source="akshare_sina_calendar",
            official_upstream="sse_official", second_upstream="sina",
            as_of_cutoff=CUT)
        # Different caller strings, but no lineage evidence at cutoff.
        assert rec["independent_second_source"] is False
        assert rec["second_confirmed"] == 0 and rec["agree"] == 0
        assert rec["official_confirmed"] == 1
        assert rec["caller_upstream_ignored"] is True


def test_c02r1_unreviewed_official_and_alias_not_confirmed(
        db_session_factory):
    with db_session_factory() as db:
        _lineage(db, "sse_official_notice", "sse_official")
        _lineage(db, "sse_official_alias", "sse_official")
        db.commit()
        # Official-named but unreviewed (no announcement): not confirmed.
        ingest(db, source="sse_official_notice", tier="OFFICIAL",
               basis="sse_notice", days=[day(date(2026, 1, 5), True)],
               raw="unreviewed")
        ingest(db, source="sse_official_alias", tier="OFFICIAL",
               basis="sse_notice", days=[day(date(2026, 1, 5), True)],
               raw="alias")
        rec = gov.dual_source_reconciliation(
            db, market="SSE", year=2026,
            official_source="sse_official_notice",
            second_source="sse_official_alias",
            as_of_cutoff=CUT)
        assert rec["official_confirmed"] == 0
        assert rec["confirmed"] == 0 and rec["agree"] == 0
        assert rec["unknown"] == 1 and rec["missing"] == 364
        assert rec["unqualified_official_dates"] == 1
        # Same upstream via alias: pseudo-independence rejected.
        assert rec["independent_second_source"] is False


def test_c02r1_same_instant_conflicting_versions_not_picked(
        db_session_factory):
    with db_session_factory() as db:
        _qualified_sse(db, [day(date(2026, 1, 5), True)], raw="v-a")
        # Same source, same available_at instant, opposite payload.
        ingest(db, source="sse_official_notice", tier="OFFICIAL",
               basis="sse_notice", days=[day(date(2026, 1, 5), False)],
               fetched=T0, version="v2", raw="v-b")
        rec = gov.dual_source_reconciliation(
            db, market="SSE", year=2026,
            official_source="sse_official_notice",
            second_source="akshare_sina_calendar", as_of_cutoff=CUT)
        assert rec["version_conflict_dates"] == ["2026-01-05"]
        assert rec["official_confirmed"] == 0
        assert rec["unknown"] == 1


def test_c02r1_fund_policy_disqualifiers_enforced(db_session_factory):
    cases = [
        (policy(effective_from=date(2026, 2, 1)),
         "policy_not_yet_effective"),
        (policy(effective_to=date(2026, 1, 4)), "policy_expired"),
        (policy(available_at=datetime(2026, 6, 2, tzinfo=UTC)),
         "policy_not_visible_at_cutoff"),
        (policy(available_at=None), "policy_available_at_unknown"),
        (policy(contract_clause_ref=None),
         "policy_formal_evidence_missing"),
        (policy(exchanges_required=()), "policy_required_markets_empty"),
        (policy(source="akshare_sina_calendar"),
         "policy_source_not_evidenced"),
        (policy(source=""), "policy_source_not_evidenced"),
    ]
    with db_session_factory() as db:
        seed_fund(db)
        _qualified(db, "SSE", [day(date(2026, 1, 5), True)], raw="sse-q")
        _qualified(db, "HKEX", [day(date(2026, 1, 5), True)], raw="hk-q")
        for pol, problem in cases:
            out = gov.fund_open_decision(
                db, policy=pol, day=date(2026, 1, 5), as_of_cutoff=CUT,
                fund_code="110011")
            assert out["status"] == "UNKNOWN" and out["is_open"] is None
            assert problem in out["policy_problems"]
            assert gov.select_fund_policy(
                [pol], fund_code="110011", on=date(2026, 1, 5),
                as_of_cutoff=CUT) is None
        ok = gov.fund_open_decision(db, policy=policy(),
                                    day=date(2026, 1, 5),
                                    as_of_cutoff=CUT,
                                    fund_code="110011")
        assert ok["is_open"] is True


def test_c02r1_b06_coverage_denominator_wiring(db_session_factory):
    with db_session_factory() as db:
        _qualified_sse(db, [day(date(2026, 1, 5), True),
                            day(date(2026, 1, 6), False)], raw="den")
        rep = qsvc.coverage_report(
            db, CUT, calendar_market="SSE",
            calendar_start=date(2026, 1, 5),
            calendar_end=date(2026, 1, 6))
        den = rep["authoritative_calendar_denominator"]
        assert den["denominator_status"] == "PROVEN"
        assert den["expected_open_days"] == 1
        assert den["expected_keys"] == ["2026-01-05"]
        assert "authority_admission" in den["scope"]["evidence_source"]
        assert den["partial_denominator_only"] is True
        # Local denominator never widens to global/research pass.
        assert den["global_quality_pass"] is False
        assert rep["authoritative_calendar"] == "UNKNOWN"
        assert rep["formal_research_gate"] == "BLOCKED"
        assert all(d["formal_research_eligible"] is False
                   for d in rep["domains"].values())
        # Incomplete scope stays UNKNOWN, no extrapolation.
        rep2 = qsvc.coverage_report(
            db, CUT, calendar_market="SSE",
            calendar_start=date(2026, 1, 5),
            calendar_end=date(2026, 1, 31))
        den2 = rep2["authoritative_calendar_denominator"]
        assert den2["denominator_status"] == "UNKNOWN"
        assert den2["expected_open_days"] is None
        # No scope specified: UNKNOWN, not sample-count inference.
        rep3 = qsvc.coverage_report(db, CUT)
        assert rep3["authoritative_calendar_denominator"][
            "denominator_status"] == "UNKNOWN"


def test_c02r1_b06_coverage_route_integration(client, monkeypatch,
                                              db_session_factory):
    from app.config import settings
    from tests.conftest import login
    with db_session_factory() as db:
        _qualified_sse(db, [day(date(2026, 1, 5), True),
                            day(date(2026, 1, 6), False)], raw="route")
    monkeypatch.setattr(settings, "quant2_enabled", True)
    monkeypatch.setattr(settings, "quant2_quality_enabled", True)
    login(client)
    r = client.get(
        "/api/v1/quant2/quality-governance/coverage",
        params={"cutoff": CUT.isoformat(), "calendar_market": "SSE",
                "calendar_start": "2026-01-05",
                "calendar_end": "2026-01-06"})
    assert r.status_code == 200
    den = r.json()["authoritative_calendar_denominator"]
    assert den["denominator_status"] == "PROVEN"
    assert den["expected_open_days"] == 1
    assert r.json()["formal_research_gate"] == "BLOCKED"


def _evidence_dir():
    """R1-P1: Docker mode reads ONLY the controlled read-only
    evidence mount via explicit env; missing env/mount fails
    closed and never falls back to the host project tree."""
    env = os.environ.get("D02BC02_EVIDENCE_DIR")
    if os.environ.get("D02BC02_DOCKER_ACCEPTANCE") == "1":
        assert env and Path(env).is_dir(), \
            "docker C02 evidence mount missing (fail closed)"
        return Path(env)
    if env:
        assert Path(env).is_dir(), "D02BC02_EVIDENCE_DIR not a directory"
        return Path(env)
    return ROOT / "docs/quant/d02"


def test_c02r1_real_evidence_index_hashes():
    base = _evidence_dir()
    idx = base / "D02-B-C02-R1-EVIDENCE-INDEX.md"
    assert idx.is_file(), "evidence index missing from context"
    text = idx.read_text(encoding="utf-8")
    for name in ("bse-2026-notice-200027428.txt",
                 "nasdaq-2026-holiday-schedule.txt",
                 "nyse-hours-calendars-observed.txt"):
        data = (base / "evidence" / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() in text, name
    assert "北证公告〔2025〕58号" in text
    assert "BLOCKED" in text  # NYSE table incomplete / formal gates


def test_c02r1_script_nodes_contract():
    s = _script_text()
    nodes = re.findall(r'"(tests/[^"]+::\w+)"', s)
    assert len(nodes) == len(set(nodes))
    mine = [n for n in nodes if "d02bc02_r1_calendar" in n]
    actual = {f"tests/test_quant2_d02bc02_r1_calendar.py::{n}"
              for n in re.findall(r"^def (test_\w+)",
                                  Path(__file__).read_text(), re.M)}
    assert set(mine) == actual
    assert f"exactly {len(nodes)} required D02-B-C02 nodes" in s
