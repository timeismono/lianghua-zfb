"""D02-B01-R1 regression tests: script safety, five coverage bases,
authoritative-calendar reconciliation, cross-source evidence scope.

Script tests are static/structural because this environment has no
PowerShell or Docker (NOT_RUN there, never faked); the owner PC runs
the real Parser + Docker acceptance.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from app.quant2.services import index_foundation_service as svc
from app.quant2.services.calendar_service import PitDay

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "docs/quant/d02/D02-B01-R1-Docker-PG-Acceptance.ps1"
UTC = timezone.utc
T0 = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)
CSI300 = "CSI:000300"


def _script() -> str:
    return SCRIPT.read_text(encoding="ascii")


def _bar(d, close="4000", **kw):
    c = Decimal(close)
    base = {"trade_date": d, "open": c - 10, "high": c + 10,
            "low": c - 20, "close": c, "volume": Decimal("1000000"),
            "amount": None, "change_pct": None}
    base.update(kw)
    return base


def test_r1_script_no_backslash_continuation_or_stale_node_count():
    s = _script()
    assert not [ln for ln in s.splitlines() if ln.rstrip().endswith("\\")]
    assert "27 required" not in s and "D02-B01.1" not in s
    nodes = re.findall(r'"tests/test_quant2_d02b01_index\.py::', s)
    assert len(nodes) == 17
    assert "(17 required; JUnit expected must equal seen)" in s
    # single-line partial-unique assertions (former lines 672/674 defect)
    assert "Assert-True ($idxDef -match 'UNIQUE INDEX') ($idx +" in s
    assert "Assert-True ($idxDef -match 'valid_to IS NULL') ($idx +" in s


def test_r1_script_ps51_and_failure_never_passes():
    s = _script()
    assert s.isascii()
    for token in ("??", "?.", "&&", "||", "-AsHashtable",
                  "ForEach-Object -Parallel"):
        assert token not in s
    # PASS markers only in the final decision, after cleanup verdict
    assert s.count("D02B01_R1_DOCKER_POSTGRESQL_ACCEPTANCE_PASS") == 1
    assert s.count("D02B01_R1_DOCKER_POSTGRESQL_PREFLIGHT_PASS") == 1
    assert "if ($script:MainOk -and $script:CleanupOk)" in s
    assert "if ($script:PreflightOk -and $script:CleanupOk)" in s
    # no exit inside the try block (cleanup must decide the status)
    try_block = s[s.index("\ntry {"):s.index("\ncatch {")]
    assert "exit 0" not in try_block and "exit 1" not in try_block
    # single-element array guards
    for guard in ("@($errors).Count", "@($headLines).Count",
                  "@($suites).Count", "@($cleanupErrors).Count",
                  "@($script:RequiredNodes).Count",
                  "$img = @(($imgJson | ConvertFrom-Json))[0]"):
        assert guard in s


def test_r1_script_candidate_lock_exact():
    s = _script()
    assert '[string]$ExpectedGitSha = ""' in s
    assert '[string]$ExpectedHead = "0019_quant2_d02b01_index"' in s
    assert '[string]$ExpectedScriptSha256 = ""' in s
    assert "function Assert-CandidateLock" in s
    assert "git HEAD equals ExpectedGitSha" in s
    assert "no tracked working-tree modifications" in s
    assert "script LF SHA256 equals ExpectedScriptSha256" in s
    assert "function Get-LfSha256" in s
    # lock runs before any Docker work and in both modes
    assert s.index("Assert-CandidateLock\n") < s.index('"docker version"')


def test_r1_script_whitelist_context_and_image_extra_files():
    s = _script()
    assert "build context file set exactly equals manifest whitelist" in s
    assert '".bak", ".dump", ".db", ".sqlite", ".sqlite3", ".zip"' in s
    assert "Copy-Item (Join-Path $ProjectDir \"backend/app\")" not in s
    assert "backend/alembic/script.py.mako" in s
    # image/test verification compares exact sets, reporting EXTRA files
    assert 'bad.append(path + " EXTRA")' in s
    assert 'bad.append(expected[path][0] + " MISSING")' in s
    assert "test build context contains exactly the generated Dockerfile" in s
    # business database is never connected; no global prune
    assert "docker\" @(\"system\", \"prune\"" not in s
    assert "volume\", \"prune\"" not in s


def test_r1_coverage_five_bases_b_backfill_not_historical(db_session_factory):
    with db_session_factory() as db:
        svc.seed_profiles(db, observed_at=T0)
        # one timely A bar + two historical B backfill bars
        svc.ingest_index_daily(
            db, CSI300,
            [_bar(date(2020, 6, 1)), _bar(date(2020, 6, 2)),
             _bar(date(2026, 12, 17))],
            source="akshare_sina", fetched_at=T0)
        rep = svc.coverage_report(db, cutoff=T0 + timedelta(days=1))
        item = next(i for i in rep["indices"] if i["index_id"] == CSI300)
        bases = item["coverage_bases"]
        assert set(bases) == {
            "COLLECTED_COVERAGE", "CURRENT_VISIBLE_COVERAGE",
            "HISTORICAL_PIT_COVERAGE", "AUTHORITATIVE_CALENDAR_COVERAGE",
            "CROSS_SOURCE_VERIFIED_COVERAGE"}
        assert bases["COLLECTED_COVERAGE"]["dates"] == 3
        assert bases["COLLECTED_COVERAGE"]["rows"] == 3
        assert bases["CURRENT_VISIBLE_COVERAGE"]["dates"] == 3
        # B backfill must not count as historical PIT coverage
        assert bases["HISTORICAL_PIT_COVERAGE"]["dates"] == 1
        assert item["historical_pit_dates"] == 1
        assert bases["CROSS_SOURCE_VERIFIED_COVERAGE"]["dates"] == 0
        assert item["cross_validation"] == "INSUFFICIENT_SINGLE_SOURCE"
        # no authoritative calendar rows in this DB: UNKNOWN, not filled
        cal = item["calendar_reconciliation"]
        assert cal["status"] == "PARTIAL_UNKNOWN"
        assert cal["evidenced_days"] == 0
        assert cal["unknown_days"] == cal["total_calendar_days"] > 0
        assert bases["AUTHORITATIVE_CALENDAR_COVERAGE"]["ratio"] == 0
        assert rep["gate"] == "PARTIAL"


def test_r1_calendar_reconciliation_authoritative_only(
        db_session_factory, monkeypatch):
    def fake_pit_query(db, *, market, start, end, as_of_cutoff,
                       authoritative_only=False):
        assert authoritative_only is True
        out = []
        cur = start
        while cur <= end:
            # Mon 2026-12-14 open, Tue 15 closed (holiday), Wed 16 open,
            # Thu 17 unknown (no formal evidence)
            if cur == date(2026, 12, 17):
                out.append(PitDay(trade_date=cur, is_open=None,
                                  status="MISSING"))
            else:
                out.append(PitDay(
                    trade_date=cur, is_open=cur != date(2026, 12, 15),
                    status="OK", authority_level="OFFICIAL_VERIFIED",
                    verification_status="VERIFIED", authority_admitted=True))
            cur += timedelta(days=1)
        return out

    monkeypatch.setattr(svc, "pit_query", fake_pit_query)
    with db_session_factory() as db:
        svc.seed_profiles(db, observed_at=T0)
        profile = svc.current_profile(db, CSI300)
        collected = {date(2026, 12, 14), date(2026, 12, 15),
                     date(2026, 12, 17)}
        cal = svc.calendar_reconciliation(
            db, profile, collected, date(2026, 12, 14),
            date(2026, 12, 17), T0)
        assert cal["markets"] == ["SSE", "SZSE"]
        assert cal["expected_trading_days"] == 2
        assert cal["closed_days"] == 1
        assert cal["unknown_days"] == 1
        assert cal["missing_dates"] == ["2026-12-16"]
        assert cal["collected_on_closed_count"] == 1
        assert cal["collected_on_unknown_count"] == 1
        assert cal["status"] == "PARTIAL_UNKNOWN"


def test_r1_cross_source_evidence_scope_and_units():
    primary = [_bar(date(2026, 12, 16)), _bar(date(2026, 12, 17))]
    secondary = [
        {**_bar(date(2026, 12, 16), "4000.005"),
         "volume": Decimal("10000"), "volume_unit": "LOTS",
         "amount": Decimal("5"), "amount_unit": "CNY_100M"},
        {**_bar(date(2026, 12, 17), "4050"),
         "volume_unit": "UNKNOWN"},
    ]
    for r in primary:
        r["volume_unit"] = "UNKNOWN"
    ev = svc.cross_source_evidence(
        primary, secondary, primary_source="akshare_sina",
        secondary_source="akshare_csindex")
    assert ev["common_dates"] == 2
    assert ev["agreed_dates"] == 1
    assert ev["conflict_dates"] == 1
    assert ev["conflict_rate"] == 0.5
    assert ev["fields_compared"]["close"] == 2
    # unknown/different volume units are incomparable, never agreement
    assert ev["incomparable_field_observations"] >= 1
    assert "volume" not in ev["fields_compared"]
    assert ev["basis_upgrade"] == "NONE_AUTOMATIC"
    assert ev["scope_from"] == "2026-12-16"
    assert ev["scope_to"] == "2026-12-17"
