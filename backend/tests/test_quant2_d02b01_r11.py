"""D02-B01-R1.1 boundary tests: cross-source authenticity, historical
PIT coverage at historical cutoffs, Git-locked candidate manifest and
tests-context isolation in the Docker acceptance script.

Script tests are static/structural in this environment (no PowerShell
or Docker: NOT_RUN there, never faked). On the owner PC the same nodes
run inside the isolated Docker acceptance, reading the script from the
hash-verified read-only mount (D02B01_ACCEPTANCE_SCRIPT) and the real
isolated PostgreSQL via D02B01_PG_TEST_URL contract in the B01 file.
"""
from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select

from app.models import Quant2IndexDailyVersion
from app.quant2.services import index_foundation_service as svc

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path(os.environ.get(
    "D02B01_ACCEPTANCE_SCRIPT",
    ROOT / "docs/quant/d02/D02-B01-R1.2-Docker-PG-Acceptance.ps1"))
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


def _full_bar(d, close="4000"):
    return _bar(d, close, amount=Decimal("123456789"),
                change_pct=Decimal("0.25"))


def test_r11_same_upstream_never_dual_source(db_session_factory):
    # provider labels differ, upstream is the same (sina): one source
    assert svc.upstream_of("akshare_sina") == svc.upstream_of("sina")
    assert svc.upstream_of("unknown_vendor") is None
    ev = svc.cross_source_evidence(
        [_full_bar(date(2026, 12, 17))], [_full_bar(date(2026, 12, 17))],
        primary_source="akshare_sina", secondary_source="sina")
    assert ev["independence_status"] == "SAME_UPSTREAM"
    assert ev["agreed_dates"] == 0 and ev["full_agreed_dates"] == 0
    ev2 = svc.cross_source_evidence(
        [_full_bar(date(2026, 12, 17))], [_full_bar(date(2026, 12, 17))],
        primary_source="akshare_sina", secondary_source="mystery_feed")
    assert ev2["independence_status"] == "INDEPENDENCE_UNVERIFIED"
    assert ev2["agreed_dates"] == 0
    with db_session_factory() as db:
        svc.seed_profiles(db, observed_at=T0)
        d = date(2026, 12, 17)
        svc.ingest_index_daily(db, CSI300, [_full_bar(d)],
                               source="akshare_sina", fetched_at=T0,
                               volume_unit="SHARES", amount_unit="CNY")
        svc.ingest_index_daily(db, CSI300, [_full_bar(d)],
                               source="sina", fetched_at=T0,
                               volume_unit="SHARES", amount_unit="CNY")
        pit = svc.index_pit(db, CSI300, T0 + timedelta(days=1))
        assert len(pit["items"]) == 1
        item = pit["items"][0]
        assert item["cross_source_status"] == \
            "SINGLE_UPSTREAM_MULTIPLE_PROVIDERS"
        assert item["cross_source_agreed"] is False
        assert item["cross_source_partial_agreed"] is False
        rep = svc.coverage_report(db, cutoff=T0 + timedelta(days=1))
        item_c = next(i for i in rep["indices"] if i["index_id"] == CSI300)
        assert item_c["cross_source_verified_dates"] == 0
        assert item_c["cross_validation"] == "INSUFFICIENT_SINGLE_SOURCE"


def test_r11_partial_fields_not_complete_agreement(db_session_factory):
    d = date(2026, 12, 17)
    # OHLC agree; amount/change_pct missing, volume unit unverified:
    # partial-field agreement only, never complete-bar agreement.
    ev = svc.cross_source_evidence(
        [_bar(d)], [_bar(d)], primary_source="akshare_sina",
        secondary_source="akshare_em")
    assert ev["independence_status"] == "INDEPENDENT_UPSTREAMS"
    assert ev["full_agreed_dates"] == 0
    assert ev["partial_agreed_dates"] == 1
    assert ev["agreement_status"] == "PARTIAL_FIELDS_AGREED"
    # full fields + identical known units: full agreement
    a = {**_full_bar(d), "volume_unit": "SHARES", "amount_unit": "CNY"}
    ev_full = svc.cross_source_evidence(
        [a], [dict(a)], primary_source="akshare_sina",
        secondary_source="akshare_em")
    assert ev_full["full_agreed_dates"] == 1
    assert ev_full["agreement_status"] == "FULL_FIELDS_AGREED"
    with db_session_factory() as db:
        svc.seed_profiles(db, observed_at=T0)
        svc.ingest_index_daily(db, CSI300, [_bar(d)],
                               source="akshare_sina", fetched_at=T0)
        svc.ingest_index_daily(db, CSI300, [_bar(d)],
                               source="akshare_em", fetched_at=T0)
        pit = svc.index_pit(db, CSI300, T0 + timedelta(days=1))
        item = pit["items"][0]
        assert item["cross_source_status"] == "PARTIAL_FIELDS_AGREED"
        assert item["cross_source_agreed"] is False
        assert item["cross_source_partial_agreed"] is True
        assert "amount" in item["incomparable_fields"]
        rep = svc.coverage_report(db, cutoff=T0 + timedelta(days=1))
        item_c = next(i for i in rep["indices"] if i["index_id"] == CSI300)
        bases = item_c["coverage_bases"]
        assert bases["CROSS_SOURCE_VERIFIED_COVERAGE"]["dates"] == 0
        assert bases["CROSS_SOURCE_VERIFIED_COVERAGE"][
            "partial_field_dates"] == 1
        assert item_c["cross_validation"] == "PARTIAL_DUAL_SOURCE"


def test_r11_identity_basis_and_duplicate_conflicts(db_session_factory):
    d = date(2026, 12, 17)
    # duplicate same-date conflicting rows on one side: isolated
    ev = svc.cross_source_evidence(
        [_full_bar(d, "4000"), _full_bar(d, "4100")], [_full_bar(d)],
        primary_source="akshare_sina", secondary_source="akshare_em")
    assert ev["duplicate_conflicts"] and ev["agreed_dates"] == 0
    assert ev["common_dates"] == 0
    # identity / return-basis mismatch: never compared as agreement
    ev2 = svc.cross_source_evidence(
        [{**_full_bar(d), "index_id": CSI300, "return_basis": "PRICE"}],
        [{**_full_bar(d), "index_id": CSI300,
          "return_basis": "TOTAL_RETURN"}],
        primary_source="akshare_sina", secondary_source="akshare_em",
        index_id=CSI300, return_basis="PRICE")
    assert ev2["identity_conflicts"] and ev2["agreed_dates"] == 0
    ev3 = svc.cross_source_evidence(
        [{**_full_bar(d), "index_id": "SSE:000001"}],
        [_full_bar(d)],
        primary_source="akshare_sina", secondary_source="akshare_em",
        index_id=CSI300)
    assert ev3["identity_conflicts"] and ev3["agreed_dates"] == 0
    # PIT: mixed return-basis winners isolate as conflict
    with db_session_factory() as db:
        svc.seed_profiles(db, observed_at=T0)
        svc.ingest_index_daily(db, CSI300, [_bar(d)],
                               source="akshare_sina", fetched_at=T0)
        row = db.scalar(select(Quant2IndexDailyVersion))
        clone = Quant2IndexDailyVersion(
            index_id=CSI300, trade_date=d, open=row.open, high=row.high,
            low=row.low, close=row.close, volume=row.volume,
            volume_unit=row.volume_unit, amount=row.amount,
            amount_unit=row.amount_unit, change_pct=row.change_pct,
            currency="CNY", return_basis="TOTAL_RETURN",
            source="akshare_em",
            source_record_id=svc.daily_record_id(CSI300, d, "TOTAL_RETURN"),
            version="v1", raw_payload_hash="f" * 64, fetched_at=T0,
            available_at=T0, available_at_basis="FIRST_OBSERVED",
            basis_level="B", evidence_class="BACKFILL_UNVERIFIED",
            quality_status="WARNING", detail={})
        db.add(clone)
        db.commit()
        pit = svc.index_pit(db, CSI300, T0 + timedelta(days=1))
        assert pit["items"] == [] and len(pit["conflicts"]) == 1
        assert "return-basis" in pit["conflicts"][0]["detail"]


def test_r11_historical_pit_survives_later_revision(db_session_factory):
    with db_session_factory() as db:
        svc.seed_profiles(db, observed_at=T0)
        d = date(2026, 12, 17)
        # timely original A (MARKET_CLOSE 16:00 Shanghai = 08:00 UTC)
        svc.ingest_index_daily(db, CSI300, [_bar(d, "4000")],
                               source="akshare_sina", fetched_at=T0)
        # later revision, own available_at, never inherits 16:00
        svc.ingest_index_daily(db, CSI300, [_bar(d, "4010")],
                               source="akshare_sina",
                               fetched_at=T0 + timedelta(days=3))
        rows = db.scalars(select(Quant2IndexDailyVersion)
                          .order_by(Quant2IndexDailyVersion.version)).all()
        assert [r.evidence_class for r in rows] == ["ORIGINAL_RULE", "REVISION"]
        # historical slice just after market close: original reproduced,
        # revision invisible before its own available_at
        hist = svc.index_pit(db, CSI300, datetime(2026, 12, 17, 8, 0, 1,
                                                  tzinfo=UTC))
        assert len(hist["items"]) == 1
        assert hist["items"][0]["row"].close == Decimal("4000")
        assert hist["items"][0]["row"].evidence_class == "ORIGINAL_RULE"
        # current slice sees the revision
        now = svc.index_pit(db, CSI300, T0 + timedelta(days=4))
        assert now["items"][0]["row"].close == Decimal("4010")
        # coverage: historical PIT still counts the date (not erased by
        # the later revision); B backfill never counts
        svc.ingest_index_daily(db, CSI300, [_bar(date(2020, 6, 1))],
                               source="akshare_sina", fetched_at=T0)
        rep = svc.coverage_report(db, cutoff=T0 + timedelta(days=4))
        item = next(i for i in rep["indices"] if i["index_id"] == CSI300)
        assert item["historical_pit_dates"] == 1
        assert item["coverage_bases"]["HISTORICAL_PIT_COVERAGE"]["dates"] == 1
        assert item["coverage_bases"]["CURRENT_VISIBLE_COVERAGE"]["dates"] == 2


def test_r11_coverage_denominators_separate(db_session_factory):
    with db_session_factory() as db:
        svc.seed_profiles(db, observed_at=T0)
        svc.ingest_index_daily(
            db, CSI300,
            [_bar(date(2020, 6, 1)), _bar(date(2026, 12, 17))],
            source="akshare_sina", fetched_at=T0)
        rep = svc.coverage_report(db, cutoff=T0 + timedelta(days=1))
        item = next(i for i in rep["indices"] if i["index_id"] == CSI300)
        hist = item["coverage_bases"]["HISTORICAL_PIT_COVERAGE"]
        # collected-share denominator is distinct from calendar one
        assert hist["dates"] == 1
        assert hist["collected_denominator"] == 2
        assert hist["collected_ratio"] == 0.5
        # no authoritative calendar evidence: ratio UNKNOWN (None),
        # never presented as complete calendar coverage
        assert hist["authoritative_expected_trading_days"] == 0
        assert hist["authoritative_ratio"] is None
        assert hist["calendar_status"] == "PARTIAL_UNKNOWN"
        assert rep["gate"] == "PARTIAL"


def test_r11_script_git_ls_tree_whitelist():
    s = _script()
    assert s.isascii()
    # manifest whitelist from locked commit tracked set
    assert '"ls-tree", "-r", "--name-only", $ExpectedGitSha' in s
    assert "function Test-CandidatePath" in s
    # no recursive local scan as trusted manifest source
    assert 'Get-ChildItem (Join-Path $ProjectDir $root) -Recurse' not in s
    assert '$roots = @("backend/app", "backend/alembic", "backend/tests")' not in s
    # untracked Python injection fails preflight
    assert "untracked Python file under candidate" in s
    assert "--untracked-files=all" in s
    # CRLF/LF: LF-normalized hashing and copying everywhere
    assert "function Copy-LfNormalized" in s
    assert "Copy-LfNormalized $src $dst" in s
    assert "$h = Get-LfSha256 $p" in s
    # exact set reconciliation incl. EXTRA detection stays
    assert 'bad.append(path + " EXTRA")' in s
    assert "build context file set exactly equals manifest whitelist" in s


def test_r11_script_tests_context_isolation():
    s = _script()
    # project tests dir is never mounted
    assert '(Join-Path $ProjectDir "backend/tests") + ":/app/tests:ro"' not in s
    assert '$testsMount = $testsCtx + ":/app/tests:ro"' in s
    assert "tests context file set exactly equals tracked manifest tests" in s
    assert "tests context hash matches manifest" in s
    # local owner files: neither copied nor deleted by the script
    for token in ("compose.s023.local.yml", ".bak", ".dump"):
        assert token in s  # documented/excluded, see leak guard
    assert '".bak", ".dump", ".db", ".sqlite", ".sqlite3", ".zip"' in s
    # cleanup only this run's controlled resources, verified absent
    assert "$script:TestsCtx" in s
    assert "foreach ($d in @($script:BuildCtx, $script:TestCtx, $script:TestsCtx))" in s
    assert "docker\" @(\"system\", \"prune\"" not in s
    assert "volume\", \"prune\"" not in s
    # business database never connected; PASS only after cleanup
    assert "if ($script:MainOk -and $script:CleanupOk)" in s
    assert s.count("D02B01_R12_DOCKER_POSTGRESQL_ACCEPTANCE_PASS") == 1
    assert s.count("D02B01_R12_DOCKER_POSTGRESQL_PREFLIGHT_PASS") == 1


def test_r11_script_nodes_markers_and_mount():
    s = _script()
    nodes = re.findall(r'"tests/test_quant2_d02b01_\w+\.py::', s)
    assert len(nodes) == 31
    assert "(31 required; JUnit expected must equal seen)" in s
    assert "exactly 31 required nodes (17 retained + 3 R1 + 8 R1.1 + 3 R1.2)" in s
    # 17 original nodes retained verbatim
    for name in ("test_b01_seed_identity_and_alias_mapping",
                 "test_b01_pg_constraints_real",
                 "test_b01_0019_downgrade_blocked_nonempty"):
        assert name in s
    # script-static tests read the hash-verified read-only mount
    assert "D02B01_ACCEPTANCE_SCRIPT=/accept-script/" in s
    assert ":/accept-script/D02-B01-R1.2-Docker-PG-Acceptance.ps1:ro" in s
    assert "D02B01_PG_TEST_URL" in s
    # candidate lock exact: git SHA + head + LF script SHA256
    assert "git HEAD equals ExpectedGitSha" in s
    assert "script LF SHA256 equals ExpectedScriptSha256" in s
    assert '[string]$ExpectedHead = "0019_quant2_d02b01_index"' in s
    # PS5.1 compatibility guards
    for token in ("??", "?.", "&&", "||", "-AsHashtable"):
        assert token not in s
    assert not [ln for ln in s.splitlines() if ln.rstrip().endswith("\\")]
