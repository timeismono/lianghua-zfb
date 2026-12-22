"""D02-B-C02-R2a-R1-P1 counterexamples (REJECT remediation).

P0-01 index crash recovery; P0-02/P0-03/P1-04 business-DB
script identity contract; P1-01 trusted review + five states;
P1-03 cross-process single-writer. Formal research BLOCKED,
store layer never admits."""
import hashlib
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.quant2.services import calendar_governance_service as gov
from tests.test_quant2_d02bc02_r2a_calendar import (
    REVIEWER, SUBMITTER, _put, _review)

UTC = timezone.utc


def _index(root):
    return root / gov.OriginalEvidenceStore.INDEX_NAME


def test_c02r2ar1p1_index_missing_newline_kept_append_restarts(
        tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    a, _ = _put(store, b"v1")
    b, _ = _put(store, b"v2", revision_of=a.sha256)
    _review(store, b.sha256)
    raw = _index(root).read_bytes()
    assert raw.endswith(b"\n")
    # Crash after JSON bytes, before the newline: complete valid
    # final line must NOT be lost and must not glue to appends.
    _index(root).write_bytes(raw[:-1])
    store2 = gov.OriginalEvidenceStore(root)
    assert store2.recovery_report[
        "boundary_repaired_missing_newline"] == 1
    assert store2.get(b.sha256).review_status == "VERIFIED"
    assert store2.version_chain(b.sha256) == [b.sha256, a.sha256]
    assert _index(root).read_bytes().endswith(b"\n")
    c, _ = _put(store2, b"v3", revision_of=b.sha256)
    for _ in range(3):  # repeated restarts stay consistent
        again = gov.OriginalEvidenceStore(root)
        assert again.get(c.sha256) == c
        assert again.get(b.sha256).reviewed_by == "owner"
        assert again.recovery_report["events_replayed"] == 4


def test_c02r2ar1p1_index_incomplete_tail_and_empty(tmp_path):
    # Empty index file: loads as empty store.
    root = tmp_path / "empty"
    root.mkdir()
    (root / gov.OriginalEvidenceStore.INDEX_NAME).write_bytes(b"")
    assert gov.OriginalEvidenceStore(root).recovery_report[
        "events_replayed"] == 0
    # Incomplete final JSON: truncated, prior events survive,
    # appends continue and survive restart.
    root2 = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root2)
    rec, _ = _put(store)
    with open(_index(root2), "ab") as fh:
        fh.write(b'{"event":"PUT","sha256":"abc')
    store2 = gov.OriginalEvidenceStore(root2)
    assert store2.recovery_report["torn_tail_lines_ignored"] == 1
    assert store2.get(rec.sha256) == rec
    extra, _ = _put(store2, b"after", revision_of=rec.sha256)
    assert gov.OriginalEvidenceStore(root2).get(
        extra.sha256) == extra


def test_c02r2ar1p1_index_nonfinal_and_terminated_corrupt_refused(
        tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    a, _ = _put(store, b"one")
    _put(store, b"two", revision_of=a.sha256)
    lines = _index(root).read_text(encoding="utf-8").splitlines()
    lines[0] = lines[0].replace("BSE", "SSE")
    _index(root).write_text("\n".join(lines) + "\n",
                            encoding="utf-8")
    with pytest.raises(ValueError):
        gov.OriginalEvidenceStore(root)
    # Newline-terminated corrupt FINAL line is tamper, not torn.
    root2 = tmp_path / "ctx2"
    s2 = gov.OriginalEvidenceStore(root2)
    _put(s2, b"one")
    with open(_index(root2), "ab") as fh:
        fh.write(b'{"event":"PUT","sha256":"abc"}\n')
    with pytest.raises(ValueError):
        gov.OriginalEvidenceStore(root2)


def test_c02r2ar1p1_review_trusted_context_separation(tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    rec, _ = _put(store)
    at = datetime(2026, 12, 21, tzinfo=UTC)
    # Arbitrary strings / caller time never review.
    with pytest.raises(ValueError):
        store.review(rec.sha256, decision="VERIFIED",
                     reviewed_by="anyone-at-all", reviewed_at=at)
    with pytest.raises(ValueError):
        store.review(rec.sha256, decision="VERIFIED",
                     reviewer_context="owner", clock=lambda: at)
    unauth = gov.AuthenticatedPrincipal(
        "owner", False, "session", frozenset({gov.REVIEWER_ROLE}))
    with pytest.raises(ValueError):
        _review(store, rec.sha256, ctx=unauth)
    norole = gov.AuthenticatedPrincipal(
        "owner", True, "session", frozenset())
    with pytest.raises(ValueError):
        _review(store, rec.sha256, ctx=norole)
    # Reviewer == submitter: separation enforced.
    same = gov.AuthenticatedPrincipal(
        SUBMITTER.principal_id, True, "session",
        frozenset({gov.REVIEWER_ROLE}))
    with pytest.raises(ValueError):
        _review(store, rec.sha256, ctx=same)
    # Source/market/institution binding at put.
    with pytest.raises(ValueError):
        _put(store, b"evil",
             source_url="https://evil.example.com/fake.pdf")
    with pytest.raises(ValueError):
        _put(store, b"evil2", institution="上海证券交易所")
    # Legacy record without authenticated submitter: separation
    # unprovable, review refused.
    legacy, _ = store.put(
        b"legacy", evidence_type="ORIGINAL_DOCUMENT", market="BSE",
        institution="北京证券交易所",
        source_url="https://www.bse.cn/notice/2026.html",
        notice_no="x", coverage_start=rec.coverage_start,
        coverage_end=rec.coverage_end, published_at=None,
        first_observed_at=rec.first_observed_at)
    with pytest.raises(ValueError):
        _review(store, legacy.sha256)
    # Proper review records server-clock time, survives restart.
    updated, created = _review(store, rec.sha256, at=at)
    assert created and updated.reviewed_at == at
    assert gov.OriginalEvidenceStore(root).get(
        rec.sha256).reviewed_by == REVIEWER.principal_id


def test_c02r2ar1p1_verify_five_states_never_admissible(tmp_path):
    store = gov.OriginalEvidenceStore(tmp_path / "ctx")
    rec, _ = _put(store)
    _review(store, rec.sha256)
    v = store.verify(rec.sha256)
    assert v["admissible"] is False
    assert v["integrity_level"] == "PARTIAL"
    assert v["qualification"] == {
        "BYTES_INTACT": True, "METADATA_VALID": True,
        "OFFICIAL_SOURCE_BOUND": True,
        "REVIEW_RECORDED": True, "AUTHORITY_ADMITTED": False,
        "FORMAL_RESEARCH_ELIGIBLE": False}
    missing = store.verify("f" * 64)
    assert missing["admissible"] is False
    assert not any(missing["qualification"].values())


def test_c02r2ar1p1_two_instances_interleaved_serialized(tmp_path):
    root = tmp_path / "ctx"
    a_store = gov.OriginalEvidenceStore(root)
    b_store = gov.OriginalEvidenceStore(root)
    r1, _ = _put(a_store, b"one")
    r2, _ = _put(b_store, b"two", revision_of=r1.sha256)
    # Stale A writes again: refresh-under-lock serialises it
    # instead of forking the hash chain.
    r3, _ = _put(a_store, b"three", revision_of=r2.sha256)
    # Idempotent repeat from the stale instance dedupes.
    again, created = _put(b_store, b"three", revision_of=r2.sha256)
    assert created is False and again.sha256 == r3.sha256
    fresh = gov.OriginalEvidenceStore(root)
    assert fresh.version_chain(r3.sha256) == [
        r3.sha256, r2.sha256, r1.sha256]
    assert fresh.recovery_report["events_replayed"] == 3


def test_c02r2ar1p1_second_writer_rejected_while_lock_held(
        tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    _put(store, b"one")
    other = gov.OriginalEvidenceStore(
        root, writer_lock_timeout=0.3)
    with store._writer_lock():
        with pytest.raises(ValueError):
            _put(other, b"two")
    # After release the same write succeeds (serialised).
    rec, created = _put(other, b"two")
    assert created and gov.OriginalEvidenceStore(root).get(
        rec.sha256) == rec


def _child_put_code(root, payload):
    return (
        "from datetime import date, datetime, timezone\n"
        "from app.quant2.services import "
        "calendar_governance_service as gov\n"
        f"store = gov.OriginalEvidenceStore({str(root)!r})\n"
        "sub = gov.AuthenticatedPrincipal('collector-1', True,"
        " 'session', frozenset({'evidence_submitter'}))\n"
        f"store.put({payload!r},"
        " evidence_type='ORIGINAL_DOCUMENT', market='BSE',"
        " institution='\\u5317\\u4eac\\u8bc1\\u5238\\u4ea4"
        "\\u6613\\u6240',"
        " source_url='https://www.bse.cn/notice/2026.html',"
        " notice_no='x', coverage_start=date(2026,1,1),"
        " coverage_end=date(2026,12,31), published_at=None,"
        " first_observed_at=datetime(2026,12,20,"
        " tzinfo=timezone.utc), submitter_context=sub)\n")


def test_c02r2ar1p1_multiprocess_concurrent_writers(tmp_path):
    root = tmp_path / "ctx"
    gov.OriginalEvidenceStore(root)
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(backend)}
    procs = [subprocess.Popen(
        [sys.executable, "-c",
         _child_put_code(root, f"payload-{i}".encode())],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        for i in range(4)]
    for proc in procs:
        _, err = proc.communicate(timeout=60)
        assert proc.returncode == 0, err.decode()[-2000:]
    fresh = gov.OriginalEvidenceStore(root)
    assert fresh.recovery_report["events_replayed"] == 4
    for i in range(4):
        sha = hashlib.sha256(f"payload-{i}".encode()).hexdigest()
        assert fresh.get(sha) is not None


def test_c02r2ar1p1_writer_crash_lock_released_restart(tmp_path):
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    _put(store, b"one")
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, "PYTHONPATH": str(backend)}
    impatient = gov.OriginalEvidenceStore(
        root, writer_lock_timeout=0.3)
    holder = subprocess.Popen(
        [sys.executable, "-c",
         "import time\n"
         "from app.quant2.services import "
         "calendar_governance_service as gov\n"
         f"s = gov.OriginalEvidenceStore({str(root)!r})\n"
         "ctx = s._writer_lock(); ctx.__enter__()\n"
         "print('locked', flush=True)\n"
         "time.sleep(60)\n"],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        assert holder.stdout.readline().strip() == b"locked"
        with pytest.raises(ValueError):
            _put(impatient, b"two")
    finally:
        holder.kill()
        holder.wait(timeout=30)
    # OS released the dead writer's lock; restart + write works.
    rec, created = _put(
        gov.OriginalEvidenceStore(root), b"two")
    assert created
    assert gov.OriginalEvidenceStore(root).get(rec.sha256) == rec


def _repo_file(rel):
    for base in Path(__file__).resolve().parents:
        cand = base / rel
        if cand.exists():
            return cand
    raise AssertionError("repo file not found: " + rel)


def test_c02r2ar1p1_business_db_script_identity_contract():
    # In Docker the scripts arrive via the controlled evidence
    # mount env; on the host they are read from the repo. Either
    # way missing scripts fail, never skip.
    env_dir = os.environ.get("D02BC02_EVIDENCE_DIR")
    names = ("D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1",
             "D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1")
    texts = []
    for name in names:
        if env_dir and (Path(env_dir) / name).exists():
            texts.append((Path(env_dir) / name).read_text(
                encoding="utf-8"))
        else:
            texts.append(_repo_file(
                "docs/quant/d02/" + name).read_text(
                    encoding="utf-8"))
    main, selftest = texts
    low = main.lower()
    assert "$matches" not in low          # automatic variable
    assert "$postgrescandidates" in low
    assert "docker inspect" in low        # structured JSON labels
    assert "convertfrom-json" in low
    for token in ("lianghua-s023", "private_fund_manager",
                  "0009_quant2_s023", "VERIFIED_READONLY",
                  "NOT_ACCESSIBLE", "IDENTITY_MISMATCH",
                  "VERSION_MISMATCH", "SCHEMA_MISMATCH",
                  "QUERY_FAILED", "PARTIAL",
                  "BEGIN TRANSACTION READ ONLY", "ROLLBACK",
                  "statement_timeout"):
        assert token in main, token
    # No single-container fallback, no unconditional success.
    assert "chosen.count -eq 0 -and" not in low
    assert "BUSINESS_DB_READONLY_VERIFY_DONE" not in main
    assert "docker compose up" not in low
    assert "alembic upgrade" not in low
    for scenario in ("unique_correct", "unique_wrong",
                     "multiple_postgres",
                     "business_container_stopped",
                     "working_dir_mismatch", "labels_missing",
                     "chinese_path", "space_path",
                     "chinese_space_path",
                     "db_identity_mismatch",
                     "alembic_version_mismatch",
                     "required_table_missing",
                     "sql_query_failed",
                     "automatic_variable_static_check"):
        assert scenario in selftest, scenario
    # P2: counts from actual execution, exec target verified,
    # no-BOM simulated JSON.
    assert "scenarios=9" not in selftest
    assert "exec_target" in selftest
    assert "selected_container=" in selftest
    assert "UTF8Encoding($false)" in selftest
