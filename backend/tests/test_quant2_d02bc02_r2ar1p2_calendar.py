"""D02-B-C02-R2a-R1-P2 counterexamples (six P1 remediation).

P1-01 source classification; P1-02 trusted server time;
P1-03 principal runtime types/normalisation; P1-04 replay
semantic validation; P1-05 Windows-writable fsync boundary;
P1-06 PS self-test contract. Formal research BLOCKED, store
layer never admits, Docker/business-DB NOT_RUN."""
import hashlib
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.quant2.services import calendar_governance_service as gov
from tests.test_quant2_d02bc02_r2a_calendar import (
    REVIEWER, SUBMITTER, _pinned_server_time, _put, _review)

UTC = timezone.utc
T_PUT = datetime(2026, 12, 20, tzinfo=UTC)
T_REVIEW = datetime(2026, 12, 21, tzinfo=UTC)


def _principal(pid, role_tuple=(gov.REVIEWER_ROLE,), **kw):
    base = dict(principal_id=pid, authenticated=True,
                auth_method="session",
                roles=frozenset(role_tuple))
    base.update(kw)  # kw roles pass through unconverted
    return gov.AuthenticatedPrincipal(**base)


def test_c02r2ar1p2_source_class_four_types(tmp_path):
    store = gov.OriginalEvidenceStore(tmp_path / "ctx")
    # Official original + official dynamic snapshot: bound.
    orig, _ = _put(store, b"orig")
    v = store.verify(orig.sha256)
    assert v["source_class"] == "OFFICIAL_ORIGINAL"
    assert v["trust_level"] == "OFFICIAL"
    assert v["qualification"]["OFFICIAL_SOURCE_BOUND"] is True
    dyn, _ = _put(store, b"dyn", evidence_type="DYNAMIC_PAGE_SNAPSHOT",
                  published_at=None)
    v = store.verify(dyn.sha256)
    assert v["source_class"] == "OFFICIAL_DYNAMIC_SNAPSHOT"
    assert v["qualification"]["OFFICIAL_SOURCE_BOUND"] is True
    # Official types on a non-official domain: refused at put.
    for etype, kw in (("ORIGINAL_DOCUMENT", {}),
                      ("DYNAMIC_PAGE_SNAPSHOT",
                       {"published_at": None})):
        with pytest.raises(ValueError):
            _put(store, b"evil-" + etype.encode(),
                 evidence_type=etype,
                 source_url="https://evil.example.com/fake.pdf",
                 **kw)
    # Wrong institution binding refused for official types.
    with pytest.raises(ValueError):
        _put(store, b"evil-inst", institution="上海证券交易所")
    # Transcription / third-party from non-official hosts may be
    # stored, explicitly non-official; internal VERIFIED review
    # never grants official qualification or admission.
    for etype, trust in (
            ("STRUCTURED_TRANSCRIPTION",
             "NON_OFFICIAL_TRANSCRIPTION"),
            ("THIRD_PARTY_REFERENCE", "THIRD_PARTY")):
        rec, _ = _put(
            store, b"bytes-" + etype.encode(), evidence_type=etype,
            source_url="https://evil.example.com/fake.pdf")
        _review(store, rec.sha256)
        v = store.verify(rec.sha256)
        assert v["source_class"] == etype
        assert v["trust_level"] == trust
        assert v["qualification"]["METADATA_VALID"] is True
        assert v["qualification"]["OFFICIAL_SOURCE_BOUND"] is False
        assert v["qualification"]["REVIEW_RECORDED"] is True
        assert v["qualification"]["AUTHORITY_ADMITTED"] is False
        assert v["qualification"][
            "FORMAL_RESEARCH_ELIGIBLE"] is False
        assert v["admissible"] is False
    # Non-https / credentialed URLs refused for every class.
    with pytest.raises(ValueError):
        _put(store, b"http", evidence_type="THIRD_PARTY_REFERENCE",
             source_url="http://example.com/x.pdf")


def test_c02r2ar1p2_trusted_time_no_caller_backfill(tmp_path):
    store = gov.OriginalEvidenceStore(tmp_path / "ctx")
    # Caller claims a 2020 observation; trusted server time is
    # 2026-12-20, so availability can never be backdated.
    rec, _ = _put(
        store, b"hist", _server_at=T_PUT,
        claimed_first_observed_at=datetime(2020, 1, 1, tzinfo=UTC),
        published_at=datetime(2019, 12, 1, tzinfo=UTC))
    assert rec.first_observed_at == T_PUT
    assert rec.claimed_first_observed_at == datetime(
        2020, 1, 1, tzinfo=UTC)
    assert rec.time_proof_status == "SERVER_OBSERVED"
    _review(store, rec.sha256)
    assert rec.available_at is None  # pre-review snapshot object
    got = store.get(rec.sha256)
    assert got.available_at == T_REVIEW
    # Strict cutoff: equal is not visible, later cutoff is.
    assert got.available_before(T_REVIEW) is False
    assert got.available_before(
        T_REVIEW + timedelta(seconds=1)) is True
    # No caller clock / caller review time on the formal entry.
    other, _ = _put(store, b"other")
    with pytest.raises(ValueError):
        store.review(other.sha256, decision="VERIFIED",
                     reviewer_context=REVIEWER,
                     clock=lambda: datetime(2020, 1, 2, tzinfo=UTC))
    with pytest.raises(ValueError):
        store.review(other.sha256, decision="VERIFIED",
                     reviewer_context=REVIEWER,
                     reviewed_at=datetime(2020, 1, 2, tzinfo=UTC))
    # Future claim, naive claim, future publication, claim
    # before publication: all refused.
    with pytest.raises(ValueError):
        _put(store, b"future-claim", _server_at=T_PUT,
             claimed_first_observed_at=datetime(
                 2027, 1, 1, tzinfo=UTC))
    with pytest.raises(ValueError):
        _put(store, b"naive-claim",
             claimed_first_observed_at=datetime(2026, 12, 20))
    with pytest.raises(ValueError):
        _put(store, b"future-pub", _server_at=T_PUT,
             published_at=datetime(2027, 1, 1, tzinfo=UTC))
    with pytest.raises(ValueError):
        _put(store, b"claim-before-pub",
             claimed_first_observed_at=datetime(
                 2025, 1, 1, tzinfo=UTC))
    # Review pinned before trusted first observation refused.
    with pytest.raises(ValueError):
        _review(store, other.sha256,
                at=datetime(2026, 1, 1, tzinfo=UTC))
    # Restart preserves trusted/claimed split and availability.
    again = gov.OriginalEvidenceStore(tmp_path / "ctx")
    got2 = again.get(rec.sha256)
    assert got2 == got and got2.available_at == T_REVIEW
    v = again.verify(rec.sha256)
    assert v["first_observed_at"] == T_PUT.isoformat()
    assert v["claimed_first_observed_at"].startswith("2020-01-01")
    assert v["time_proof_status"] == "SERVER_OBSERVED"


def test_c02r2ar1p2_principal_runtime_types_normalization(tmp_path):
    # Runtime type enforcement at construction.
    for kw in (dict(principal_id=123),
               dict(principal_id="   "),
               dict(principal_id="two words"),
               dict(authenticated="yes"),
               dict(authenticated=1),
               dict(roles="xxevidence_reviewerxx"),
               dict(roles=["evidence_reviewer"]),
               dict(roles=frozenset({123})),
               dict(auth_method="")):
        with pytest.raises(ValueError):
            _principal("owner", **kw)
    # Normalisation: stable id stripped + case-folded.
    p = _principal("  Owner-1 ")
    assert p.principal_id == "owner-1"
    store = gov.OriginalEvidenceStore(tmp_path / "ctx")
    rec, _ = _put(store)
    assert rec.submitted_by == "collector-1"
    # Trailing-space / case variants of the submitter cannot
    # self-review; a genuinely different reviewer can.
    for variant in ("collector-1 ", "COLLECTOR-1",
                    " Collector-1"):
        with pytest.raises(ValueError):
            _review(store, rec.sha256,
                    ctx=_principal(variant))
    updated, created = _review(store, rec.sha256)
    assert created and updated.reviewed_by == "owner"
    # Untrusted auth method / missing role still refused.
    rec2, _ = _put(store, b"second")
    with pytest.raises(ValueError):
        _review(store, rec2.sha256,
                ctx=_principal("owner", auth_method="password"))
    with pytest.raises(ValueError):
        _review(store, rec2.sha256,
                ctx=_principal("owner", role_tuple=()))
    with pytest.raises(ValueError):
        _review(store, rec2.sha256,
                ctx=_principal("owner", authenticated=False))


def _write_index(root, events):
    root.mkdir(parents=True, exist_ok=True)
    prev, lines = "", []
    for ev in events:
        payload = dict(ev)
        payload["prev"] = prev
        canonical = json.dumps(payload, sort_keys=True,
                               ensure_ascii=False,
                               separators=(",", ":"))
        payload["record_hash"] = hashlib.sha256(
            canonical.encode("utf-8")).hexdigest()
        prev = payload["record_hash"]
        lines.append(json.dumps(payload, sort_keys=True,
                                ensure_ascii=False,
                                separators=(",", ":")))
    (root / gov.OriginalEvidenceStore.INDEX_NAME).write_text(
        "\n".join(lines) + "\n", encoding="utf-8")


def _put_event(sha, **over):
    ev = {"event": "PUT", "sha256": sha,
          "evidence_type": "ORIGINAL_DOCUMENT", "market": "BSE",
          "institution": "北京证券交易所",
          "source_url": "https://www.bse.cn/notice/2026.html",
          "notice_no": "x", "coverage_start": "2026-01-01",
          "coverage_end": "2026-12-31",
          "published_at": "2025-12-22T00:00:00+00:00",
          "first_observed_at": "2026-12-20T00:00:00+00:00",
          "claimed_first_observed_at":
              "2026-12-20T00:00:00+00:00",
          "time_proof_status": "SERVER_OBSERVED",
          "revision_of": None,
          "parser_version": gov.PARSER_VERSION,
          "license_scope": "test", "submitted_by": "collector-1"}
    ev.update(over)
    return ev


def _review_event(sha, **over):
    ev = {"event": "REVIEW", "sha256": sha,
          "decision": "VERIFIED", "reviewed_by": "owner",
          "reviewed_at": "2026-12-21T00:00:00+00:00",
          "auth_method": "owner_console"}
    ev.update(over)
    return ev


def test_c02r2ar1p2_replay_semantic_validation_quarantine(tmp_path):
    sha = hashlib.sha256(b"crafted").hexdigest()
    bad_cases = [
        # Official type on arbitrary domain.
        [_put_event(sha,
                    source_url="https://evil.example.com/x.pdf")],
        # Evidence type outside the whitelist.
        [_put_event(sha, evidence_type="FAKE_TYPE")],
        # Institution/market mismatch.
        [_put_event(sha, institution="上海证券交易所")],
        # Self-review (exact and normalised variant).
        [_put_event(sha),
         _review_event(sha, reviewed_by="collector-1")],
        [_put_event(sha),
         _review_event(sha, reviewed_by="COLLECTOR-1")],
        # Decision outside the whitelist.
        [_put_event(sha), _review_event(sha, decision="PENDING")],
        # Review before trusted first observation / backfill.
        [_put_event(sha), _review_event(
            sha, reviewed_at="2020-01-02T00:00:00+00:00")],
        # Naive review time.
        [_put_event(sha), _review_event(
            sha, reviewed_at="2026-12-21T00:00:00")],
        # Revision predecessor missing.
        [_put_event(sha, revision_of="f" * 64)],
        # Claimed observation after trusted observation.
        [_put_event(sha, claimed_first_observed_at=
                    "2027-01-01T00:00:00+00:00")],
        # Unnormalised submitter identity.
        [_put_event(sha, submitted_by="Collector-1 ")],
        # Conflicting second decision (illegal transition).
        [_put_event(sha), _review_event(sha),
         _review_event(sha, decision="REJECTED",
                       reviewed_by="other-owner")],
        # Review without submitter (separation unprovable).
        [_put_event(sha, submitted_by=None), _review_event(sha)],
    ]
    for i, events in enumerate(bad_cases):
        root = tmp_path / f"bad{i}"
        _write_index(root, events)
        with pytest.raises(ValueError):
            gov.OriginalEvidenceStore(root)
    # Duplicate identical PUT + duplicate identical REVIEW
    # replay idempotently; semantics survive restart unchanged.
    root = tmp_path / "good"
    _write_index(root, [_put_event(sha), _review_event(sha),
                        _put_event(sha), _review_event(sha)])
    store = gov.OriginalEvidenceStore(root)
    rec = store.get(sha)
    assert rec.review_status == "VERIFIED"
    assert rec.available_at == T_REVIEW
    assert gov.OriginalEvidenceStore(root).get(sha) == rec


def test_c02r2ar1p2_replay_legacy_unproven_and_restart(tmp_path):
    sha = hashlib.sha256(b"legacy").hexdigest()
    legacy_put = _put_event(sha)
    del legacy_put["claimed_first_observed_at"]
    del legacy_put["time_proof_status"]
    root = tmp_path / "legacy"
    _write_index(root, [legacy_put, _review_event(sha)])
    store = gov.OriginalEvidenceStore(root)
    rec = store.get(sha)
    # Legacy record loads quarantined from PIT availability:
    # never silently upgraded to trusted time proof.
    assert rec.time_proof_status == "LEGACY_UNPROVEN"
    assert rec.available_at is None
    assert rec.available_before(
        datetime(2030, 1, 1, tzinfo=UTC)) is False
    v = store.verify(sha)
    assert v["time_proof_status"] == "LEGACY_UNPROVEN"
    assert v["available_at"] is None
    assert v["admissible"] is False
    # Restart semantics identical.
    assert gov.OriginalEvidenceStore(root).get(sha) == rec
    # Online store: verify() identical before/after restart.
    root2 = tmp_path / "online"
    online = gov.OriginalEvidenceStore(root2)
    rec2, _ = _put(online, b"online")
    _review(online, rec2.sha256)
    before = online.verify(rec2.sha256)
    after = gov.OriginalEvidenceStore(root2).verify(rec2.sha256)
    assert before == after


def test_c02r2ar1p2_windows_persistence_writable_fsync(tmp_path):
    # Behaviour: put flushes on a writable handle, replaces
    # atomically, leaves no tmp orphan, survives restart.
    root = tmp_path / "ctx"
    store = gov.OriginalEvidenceStore(root)
    rec, _ = _put(store, b"durable")
    assert not list(root.rglob("*.tmp"))
    assert gov.OriginalEvidenceStore(root).get(
        rec.sha256) == rec
    # Static contract: no read-only-handle fsync anywhere in
    # the store path; tmp opened "wb"; directory durability
    # boundary explicit and never claimed verified on Windows.
    src = Path(gov.__file__).read_text(encoding="utf-8")
    assert 'open(tmp, "rb")' not in src
    assert 'open(tmp, "wb")' in src
    assert "WINDOWS_DIRECTORY_FSYNC_UNAVAILABLE_UNVERIFIED" in src
    assert store.directory_durability in (
        "DIRECTORY_FSYNCED",
        "WINDOWS_DIRECTORY_FSYNC_UNAVAILABLE_UNVERIFIED")
    if os.name == "nt":
        assert store.directory_durability.startswith("WINDOWS_")
    v = store.verify(rec.sha256)
    assert v["directory_durability"] == store.directory_durability


def _repo_file(rel):
    env_dir = os.environ.get("D02BC02_EVIDENCE_DIR")
    if env_dir and (Path(env_dir) / Path(rel).name).exists():
        return Path(env_dir) / Path(rel).name
    for base in Path(__file__).resolve().parents:
        cand = base / rel
        if cand.exists():
            return cand
    raise AssertionError("repo file not found: " + rel)


def test_c02r2ar1p2_ps_selftest_thirteen_scenarios_contract():
    main = _repo_file(
        "docs/quant/d02/"
        "D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1"
    ).read_text(encoding="utf-8")
    selftest = _repo_file(
        "docs/quant/d02/"
        "D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1"
    ).read_text(encoding="utf-8")
    scenarios = (
        "unique_correct", "unique_wrong", "multiple_postgres",
        "business_container_stopped", "working_dir_mismatch",
        "labels_missing", "chinese_path", "space_path",
        "chinese_space_path", "db_identity_mismatch",
        "alembic_version_mismatch", "required_table_missing",
        "sql_query_failed", "multiple_exact_labels",
        "required_column_missing", "container_env_mismatch",
        "container_env_missing", "sql_stderr_on_success",
        "sql_timeout", "docker_ps_failed",
        "inspect_json_invalid", "shim_missing_fail_closed",
        "shim_invalid_fail_closed",
        "shim_wrong_resolution_fail_closed",
        "shim_type_mismatch_fail_closed",
        "chinese_space_user_profile_path",
        "alembic_0010_complete",
        "alembic_0010_missing_holdings_column",
        "alembic_0011_complete",
        "alembic_0011_missing_impacts_table",
        "alembic_0011_missing_column",
        "alembic_expected_narrowing_mismatch",
        "alembic_expected_unknown_rejected",
        "log_unique_rapid_concurrent")
    for name in scenarios:
        assert f'"{name}"' in selftest, name
    # Summary counts come from actual execution, never a
    # hard-coded scenario total.
    assert "scenarios=9" not in selftest
    assert "scenarios=13" not in selftest
    assert "$script:ScenarioCount" in selftest
    # Shim records and the harness verifies the final exec
    # target container; per-scenario fields are all emitted.
    assert "exec_target" in selftest
    assert "selected_container=" in selftest
    for field in ("scenario=", "expected_status=",
                  "actual_status=", "expected_exit_code=",
                  "actual_exit_code=", "result="):
        assert field in selftest, field
    # PS5.1-compatible no-BOM UTF-8 for simulated JSON.
    assert "UTF8Encoding($false)" in selftest
    assert "-Encoding UTF8" not in selftest
    # Automatic-variable collision scan is a separate static
    # check, not a padded dynamic scenario.
    assert "automatic_variable_static_check" in selftest
    assert "$matches" not in main.lower()
    # Main script keeps identity lock + explicit statuses.
    for token in ("VERIFIED_READONLY", "IDENTITY_MISMATCH",
                  "VERSION_MISMATCH", "SCHEMA_MISMATCH",
                  "QUERY_FAILED", "BEGIN TRANSACTION READ ONLY",
                  "ROLLBACK", "statement_timeout"):
        assert token in main, token
    assert "docker compose up" not in main.lower()
    # W1 quoting contract: no container shell, no native
    # pipeline, no pipe-separator argument, no password env;
    # SQL is UTF-8 stdin, argv is whitelist-safe, container
    # env user/db come from printenv and are never printed.
    assert "sh -c" not in main
    assert '-F "|"' not in main
    assert "POSTGRES_PASSWORD" not in main
    assert "| & docker" not in main
    for token in ("ProcessStartInfo", "RedirectStandardInput",
                  "StandardInput.BaseStream.Write",
                  "UTF8Encoding($false)", "Test-SafeDockerArg",
                  "unsafe_docker_argument_rejected",
                  "printenv", "docker_stderr[", "docker_timeout",
                  "container_env_missing_or_unsafe",
                  "unexpected_exception"):
        assert token in main, token
    # W1 shim guard + exact argv/stdin verification in harness.
    for token in ("Assert-ShimHit", "SHIM_PROBE_OK",
                  "LIANGHUA_DOCKER_SHIM_W1", "exec_args_all",
                  "exec_env_args_all", "stdin_all",
                  "status_line_count", "child_stderr_not_empty"):
        assert token in selftest, token
    assert "2>" + "&1" not in selftest
    # RETURN_FOR_FIX 1: literal needles are single-quoted so
    # $false never expands to False; the double-quoted forms
    # are gone, and the harness executes the checks with the
    # expanded forms as negative controls. No Contains/-match
    # argument in the selftest is a double-quoted string
    # containing a dollar sign (same scan the harness runs).
    assert "Contains('UTF8Encoding($false)')" in selftest
    assert "Contains('UseShellExecute = $false')" in selftest
    assert 'Contains("UTF8Encoding($false)")' not in selftest
    assert 'Contains("UseShellExecute = $false")' not in selftest
    for token in ("literal_needle_utf8_no_expansion",
                  "literal_needle_useshell_no_expansion",
                  "UTF8Encoding(False)",
                  "UseShellExecute = False",
                  "selftest_no_dq_dollar_contains",
                  "selftest_no_dq_dollar_match"):
        assert token in selftest, token
    assert "UTF8Encoding(False)" not in main
    assert "UseShellExecute = False" not in main
    import re as _re
    assert not _re.search(r'\.Contains\("[^"]*\$', selftest)
    assert not _re.search(r'-match\s+"[^"]*\$', selftest)
    # RETURN_FOR_FIX 2: guard resolves, compares type and full
    # path, and only then invokes the verified full path in
    # the same child; no bare docker probe remains. The
    # alternative command only records its call count, which
    # must stay zero on mismatch (not an empty exec record).
    assert "& docker __shim_probe__" not in selftest
    assert "& $expectedPath" in selftest
    assert selftest.index("Get-Command docker -All") < \
        selftest.index("shim_type_mismatch") < \
        selftest.index("& $expectedPath")
    assert selftest.index("shim_resolution_mismatch") < \
        selftest.index("& $expectedPath")
    for token in ("SHIM_EXPECTED_DOCKER_PATH",
                  "shim_type_mismatch",
                  "wrong_docker_calls.txt",
                  "type_docker_calls.txt",
                  "invalid_docker_calls.txt",
                  "probe_calls_all.txt",
                  "alternative_call_count=",
                  "alternative_docker_call_count="):
        assert token in selftest, token
    # Owner-PC 6de923e probe parse failure: the guard probe
    # was an array of code fragments joined with "; ", but
    # the PowerShell comma operator binds tighter than '+',
    # so every fragment became its own element and the join
    # inserted ';' mid-expression (GetExtension(; ...)).
    # The probe is now ONE here-string literal transported
    # by EncodedCommand (Base64 UTF-16LE); no fragment array,
    # no semicolon join and no plain command argument remain.
    assert "$probeParts" not in selftest
    assert '-join "; "' not in selftest
    assert '"-Command"' not in selftest
    assert "GetExtension(;" not in selftest
    assert '"-EncodedCommand", $probeEncoded' in selftest
    assert "[System.Text.Encoding]::Unicode.GetBytes" \
        "($probeScript)" in selftest
    # Guard scenarios must fail for the designed probe exit
    # code, not merely mention the fragment in a parse error.
    assert '"exit=4"' in selftest
    assert '"exit=5"' in selftest
    assert "guard_exit_fragment_missing" in selftest
    assert "GetExtension($expectedPath)" in selftest
    assert "GetExtension($resolved)" in selftest
    for token in ("probe_encoded_command_transport",
                  "probe_getextension_contiguous",
                  "probe_encoded_roundtrip_executed",
                  "probe_here_string_single_literal",
                  "probe_command_quote_space_variants",
                  "probe_join_quote_space_variants",
                  "probe_here_string_deleted_negative",
                  "probe_here_string_double_quoted_negative",
                  "probe_output_encoding_utf8_first",
                  "probe_utf8_chinese_space_path_roundtrip",
                  "entry_scenario_static_lock_34_52",
                  "main_alembic_allowed_set_contract",
                  "Test-ForbiddenProbeTransport",
                  "Test-ProbeHereStringLiteral"):
        assert token in selftest, token
    # Static count lock: 17 automatic-variable iterations
    # plus 35 named checks = 52 (37 source occurrences,
    # entry checks duplicated in the missing-entry branch;
    # +1 alembic allow-set contract check).
    import re as _re2
    _named = _re2.findall(r'Add-StaticCheck "([^"]+)"',
                          selftest)
    assert len(_named) == 37 and len(set(_named)) == 35
    assert 17 + len(set(_named)) == 52
    # Extract the here-string probe and execute the transport
    # contract in Python: UTF-16LE Base64 round-trips exactly,
    # the encoded form is one argv-safe token, and inside the
    # probe resolve -> type/path compare -> invoke order holds
    # with no semicolon-corrupted call.
    import base64 as _b64
    _start = selftest.index("$probeScript = @'\n") + \
        len("$probeScript = @'\n")
    _end = selftest.index("\n'@", _start)
    _probe = selftest[_start:_end]
    _encoded = _b64.b64encode(
        _probe.encode("utf-16-le")).decode("ascii")
    assert _b64.b64decode(_encoded).decode("utf-16-le") == _probe
    assert not any(c in _encoded for c in ' \t"\';')
    assert "GetExtension(;" not in _probe
    assert _probe.index("Get-Command docker -All") < \
        _probe.index("shim_type_mismatch") < \
        _probe.index("& $expectedPath")
    assert _probe.index("shim_resolution_mismatch") < \
        _probe.index("& $expectedPath")
    # Probe encoding pair: UTF-8 console output encoding is
    # the probe's first statement, verified as code page
    # 65001 before any output or resolution, failure exits
    # 7 with an explicit marker and invokes nothing; the
    # parent decodes captured bytes as UTF-8 exactly, so a
    # Chinese-plus-space shim path compares correctly.
    assert _probe.startswith("try {")
    _enc = "[Console]::OutputEncoding = " \
        "[System.Text.Encoding]::UTF8"
    assert _probe.index(_enc) < \
        _probe.index("Get-Command docker -All")
    assert _probe.index(_enc) < _probe.index("Write-Output")
    assert "CodePage -ne 65001" in _probe
    assert "shim_probe_output_encoding_utf8_failed" in _probe
    assert _probe.index("exit 7") < \
        _probe.index("Get-Command docker -All")
    assert "shim_probe_output_encoding_utf8_failed exit=7" \
        in selftest
    assert "$utf8.GetString($Handle.OutStream.ToArray())" \
        in selftest
    # UTF-8 byte roundtrip of a Chinese-plus-space path
    # (encoding evidence only, never a subprocess run).
    _path_sample = "C:\\Users\\\u66f9\u5929\u8d6b" \
        " profile\\shim\\docker.cmd"
    assert _path_sample.encode("utf-8").decode(
        "utf-8") == _path_sample
    assert len(_path_sample.encode("utf-8")) > \
        len(_path_sample)
    # Here-string check cannot self-match: the contiguous
    # needles occur exactly once (the real probe), the
    # helper builds them by concatenation, and deleting
    # the real probe or making it double-quoted fails the
    # executed equivalent check.
    _assign = "$probeScript = @'"
    _invoke = "& $expectedPath '__shim_probe__'"
    assert selftest.count(_assign) == 1
    assert selftest.count(_invoke) == 1
    assert "Contains('$probeScript = @''')" not in selftest
    assert ("Contains('& $expectedPath "
            "''__shim_probe__''')") not in selftest
    def _here_ok(text):
        return _assign in text and _invoke in text
    assert _here_ok(selftest)
    assert not _here_ok(selftest.replace(_assign, ""))
    assert not _here_ok(
        selftest.replace(_assign, '$probeScript = @"'))
    # Forbidden-transport variants: single/double quotes
    # and zero/one/two-space forms of a plain command
    # argument and of a semicolon-separator join are all
    # caught by the executed equivalent detector, while
    # the shipped selftest stays clean. Static scan of
    # the enumerated forms only, not dynamic proof.
    _sq, _dq = "'", '"'
    _variants = [
        _sq + "-Command" + _sq, _dq + "-Command" + _dq,
        _sq + " -Command " + _sq,
        _dq + "  -Command  " + _dq, " -Command ",
        "\t-Command\t",
        "-join " + _sq + ";" + _sq,
        "-join " + _dq + "; " + _dq,
        "-join " + _sq + " ; " + _sq,
        "-join  " + _dq + "  ;  " + _dq,
        "-join" + _sq + "; " + _sq,
        "-join " + _dq + " ;" + _dq,
        "-join   " + _sq + "  ;" + _sq,
        "-join " + _dq + ";  " + _dq]
    _pat_q = r'(?i)[\'"]\s*-Command\s*[\'"]'
    _pat_b = (r"(?i)(?<![A-Za-z0-9_-])-Command"
              r"(?![A-Za-z0-9_-])")
    _pat_j = r'(?i)-join\s*[\'"]\s*;\s*[\'"]'
    def _forbidden(text):
        return bool(_re2.search(_pat_q, text) or
                    _re2.search(_pat_b, text) or
                    _re2.search(_pat_j, text))
    assert all(_forbidden(v) for v in _variants)
    assert not _forbidden(selftest)
    # RETURN_FOR_FIX 3: business DB log name carries a GUID;
    # the second-resolution-only name is gone, appends never
    # clear an earlier log, and the harness verifies rapid
    # sequential plus concurrent runs.
    assert "[System.Guid]::NewGuid()" in main
    assert '("business-db-readonly-" + $Stamp + ".log")' \
        not in main
    assert "AppendAllText" in main
    for token in ("log_unique_rapid_concurrent",
                  "log_paths_not_unique",
                  "earlier_log_changed",
                  "main_log_name_guid_unique"):
        assert token in selftest, token
    # W1 one-click entry: gated PASS only after candidate,
    # three script hashes, selftest and preflight log gates.
    entry = _repo_file(
        "docs/quant/d02/D02-B-C02-W1-Acceptance-Entry.ps1"
    ).read_text(encoding="utf-8")
    for token in ("Invoke-W1AcceptanceEntry", "W1_ENTRY_PASS",
                  "W1_ENTRY_FAIL", "SELFTEST_RESULT=PASS",
                  "D02BC02_DOCKER_POSTGRESQL_PREFLIGHT_PASS",
                  "ExpectedDockerScriptSha256",
                  "ExpectedReadOnlyScriptSha256",
                  "ExpectedSelfTestScriptSha256",
                  "no tracked working-tree modifications",
                  "preflight log PASS marker exactly once"):
        assert token in entry, token
    assert entry.count("Finish-Entry $true") == 1
    assert entry.index("preflight log manifest SHA256") < \
        entry.index("Finish-Entry $true")
    # Entry locks the denominator: exactly 34 scenarios,
    # 34 passed, 52 static checks, and the scenario name
    # set in child output exactly equals the locked set,
    # so a deleted/renamed scenario or static check can
    # never pass by shrinking the total.
    for token in ("selftest scenarios exactly 34",
                  "selftest passed exactly 34",
                  "selftest static_checks exactly 52",
                  "selftest scenario lines exactly 34",
                  "selftest scenario names unique 34",
                  "selftest scenario name set exactly "
                  "locked 34",
                  "selftest scenario result PASS lines "
                  "exactly 34",
                  "selftest_scenario_names_locked=34"):
        assert token in entry, token
    for name in scenarios:
        assert f'"{name}"' in entry, name
    assert entry.index("selftest scenarios exactly 34") < \
        entry.index('$preflight = Invoke-EntryChild')
    # Owner-PC aea1a494 shim_bad_exec_argv: cmd.exe batch
    # parameter delimiters are space, tab, comma, semicolon
    # AND equals, so the unquoted psql ON_ERROR_STOP=1
    # argument reaches the docker.cmd shim as two positional
    # parameters (12 total, not 11). The old shim checked
    # %~6 against the joined form, which can never match:
    # %~6 is ON_ERROR_STOP and %~7 is 1, so the first psql
    # exec was rejected (exit 8) before stdin was read,
    # while ps/inspect/printenv (no equals) passed. The
    # shim now checks both split tokens at their real
    # positions and shifts four times; %* still records the
    # original argv line. A rejection reports only a fixed
    # reason token, never an argument value.
    assert 'ON_ERROR_STOP=1`" goto' not in selftest
    _shim_seq = (
        '"set `"SHIM_BAD_REASON=psql_token`""',
        '"if not `"%~4`"==`"psql`" goto dbadargv"',
        '"if not `"%~5`"==`"-v`" goto dbadargv"',
        '"if not `"%~6`"==`"ON_ERROR_STOP`" goto dbadargv"',
        '"if not `"%~7`"==`"1`" goto dbadargv"',
        '"if not `"%~8`"==`"-At`" goto dbadargv"',
        '"if not `"%~9`"==`"-U`" goto dbadargv"',
        '"shift"',
        '"set `"SHIM_EXEC_USER=%~9`""',
        '"if `"%~9`"==`"`" goto dbadargv"',
        '"shift"',
        '"if not `"%~9`"==`"-d`" goto dbadargv"',
        '"shift"',
        '"set `"SHIM_EXEC_DB=%~9`""',
        '"if `"%~9`"==`"`" goto dbadargv"',
        '"shift"',
        '"if not `"%~9`"==`"`" goto dbadargv"',
        '"echo %SHIM_EXEC_USER%^|%SHIM_EXEC_DB%>>',
    )
    _pos = selftest.index('":dexecpsql"')
    for _line in _shim_seq:
        _pos = selftest.index(_line, _pos) + len(_line)
    assert selftest.count('"shift",') == 4
    for _reason in ("exec_shape", "psql_token", "psql_v_flag",
                    "psql_on_error_stop_name",
                    "psql_on_error_stop_value", "psql_at_flag",
                    "psql_u_flag", "psql_user_missing",
                    "psql_d_flag", "psql_db_missing",
                    "psql_extra_arg"):
        assert "SHIM_BAD_REASON=" + _reason in selftest, _reason
    assert "echo shim_bad_exec_argv " \
        "reason=%SHIM_BAD_REASON% 1>&2" in selftest
    # Same delimiter class in the main whitelist: comma is
    # no longer admitted (semicolon/space/tab never were);
    # equals remains only for the fixed ON_ERROR_STOP=1.
    assert r"'^[A-Za-z0-9_][A-Za-z0-9_.\-:/=+@]*$'" in main
    assert "=+@,]" not in main
    # Executed equivalent-logic simulation of cmd batch
    # parameter splitting + SHIFT (development evidence
    # only, never a Windows/PS5.1 run): the old joined-form
    # check rejects the exact owner argv tail at %~6 before
    # stdin, the split-token check accepts it and extracts
    # the synthetic user/db, and every token stays enforced
    # under mutation.
    def _batch_params(tail):
        params, cur, inq = [], "", False
        for ch in tail:
            if ch == '"':
                inq = not inq
                cur += ch
            elif not inq and ch in " \t,;=":
                if cur:
                    params.append(cur)
                    cur = ""
            else:
                cur += ch
        if cur:
            params.append(cur)
        return params

    def _shim_psql(tail, joined):
        params = _batch_params(tail)
        shifts = [0]

        def p(n):
            i = shifts[0] + n - 1
            if not 0 <= i < len(params):
                return ""
            v = params[i]
            if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
                return v[1:-1]
            return v

        if joined:
            checks = [(4, "psql"), (5, "-v"),
                      (6, "ON_ERROR_STOP=1"), (7, "-At"),
                      (8, "-U")]
            for pos, want in checks:
                if p(pos) != want:
                    return ("BAD", pos)
            user = p(9)
            shifts[0] += 2
            if p(8) != "-d":
                return ("BAD", 8)
            db = p(9)
            shifts[0] += 1
            if p(9) != "":
                return ("BAD", 9)
            return ("OK", (user, db))
        checks = [(4, "psql"), (5, "-v"),
                  (6, "ON_ERROR_STOP"), (7, "1"),
                  (8, "-At"), (9, "-U")]
        for pos, want in checks:
            if p(pos) != want:
                return ("BAD", pos)
        shifts[0] += 1
        user = p(9)
        if user == "":
            return ("BAD", "user")
        shifts[0] += 1
        if p(9) != "-d":
            return ("BAD", "d")
        shifts[0] += 1
        db = p(9)
        if db == "":
            return ("BAD", "db")
        shifts[0] += 1
        if p(9) != "":
            return ("BAD", "extra")
        return ("OK", (user, db))

    _tail = ("exec -i lianghua-s023-db-1 psql -v "
             "ON_ERROR_STOP=1 -At -U synth_user "
             "-d synth_db")
    assert _batch_params(_tail) == [
        "exec", "-i", "lianghua-s023-db-1", "psql", "-v",
        "ON_ERROR_STOP", "1", "-At", "-U", "synth_user",
        "-d", "synth_db"]
    assert _shim_psql(_tail, joined=True) == ("BAD", 6)
    assert _shim_psql(_tail, joined=False) == (
        "OK", ("synth_user", "synth_db"))
    for _mut in (
            _tail.replace("ON_ERROR_STOP=1",
                          "ON_ERROR_STOP=0"),
            _tail.replace(" -At", ""),
            _tail + " extra",
            _tail.replace(" -d synth_db", ""),
            _tail.replace(" -U ", " -X "),
            _tail.replace("ON_ERROR_STOP=1",
                          '"ON_ERROR_STOP=1"')):
        assert _shim_psql(_mut, joined=False)[0] == "BAD", _mut

    # Owner-PC aebc7b3 SQL misclassification: scenarios=27
    # passed=17 failed=10 static_checks=51. The shim
    # classified stdin by first match on current_database,
    # but the count SQL contains pg_database_size(
    # current_database()), so the third psql call returned
    # identity.txt instead of count.txt: actual_alembic
    # stayed empty and every count-reaching scenario ended
    # VERSION_MISMATCH (unique etc. expected VERIFIED;
    # 9999_unknown_revision never printed; required column
    # hit VERSION before SCHEMA; sql_stderr third output
    # was IDENTITY|...; log scenario status wrong). The
    # only count-reaching pass was required_table_missing,
    # whose SCHEMA check precedes the version check --
    # 11 reaching minus that one equals the 10 failures.
    # Fix: disjoint unique markers from the SQL output
    # literals, exactly one must match, zero/multiple
    # fail closed, class/return recorded per psql call
    # before stderr/hang/fail branches. Real docker and
    # the main SQL texts are unchanged (comment only).
    assert 'findstr /C:\\"current_database\\"' not in selftest
    assert "goto dident" not in selftest
    assert "goto ddisc" not in selftest
    _class_seq = (
        '"set `"SHIM_SQL_CLASS=unknown`""',
        '"set `"SHIM_SQL_RETURN=none`""',
        "\"findstr /C:`\"'DB_SIZE|'`\" "
        "`\"%SHIM_DIR%\\stdin.txt`\" >nul\"",
        '"if errorlevel 1 goto dsqlidentcheck"',
        '"set `"SHIM_SQL_CLASS=count`""',
        '"set `"SHIM_SQL_RETURN=count.txt`""',
        '":dsqlidentcheck"',
        "\"findstr /C:`\"'IDENTITY|'`\" "
        "`\"%SHIM_DIR%\\stdin.txt`\" >nul\"",
        '"if errorlevel 1 goto dsqldisccheck"',
        '"if not `"%SHIM_SQL_CLASS%`"==`"unknown`" '
        'goto dsqlambiguous"',
        '"set `"SHIM_SQL_CLASS=identity`""',
        '"set `"SHIM_SQL_RETURN=identity.txt`""',
        '":dsqldisccheck"',
        "\"findstr /C:`\"information_schema.tables`\" "
        "`\"%SHIM_DIR%\\stdin.txt`\" >nul\"",
        '"if errorlevel 1 goto dsqlclassdone"',
        '"if not `"%SHIM_SQL_CLASS%`"==`"unknown`" '
        'goto dsqlambiguous"',
        '"set `"SHIM_SQL_CLASS=discover`""',
        '"set `"SHIM_SQL_RETURN=discover.txt`""',
        '":dsqlclassdone"',
        '"if `"%SHIM_SQL_CLASS%`"==`"unknown`" '
        'goto dsqlunknown"',
        '"echo sql_class=%SHIM_SQL_CLASS% '
        'return_file=%SHIM_SQL_RETURN%>>'
        '`"%SHIM_DIR%\\sql_class_all.txt`""',
        '"if `"%SHIM_STDERR_SQL%`"==`"1`" '
        'echo shim_sql_stderr_marker 1>&2"',
        '"if `"%SHIM_HANG_SQL%`"==`"1`" goto dhang"',
        '"if `"%SHIM_FAIL_SQL%`"==`"1`" goto dfailsql"',
        '"type `"%SHIM_DIR%\\%SHIM_SQL_RETURN%`""',
        '":dsqlunknown"',
        '"echo shim_sql_class_unknown 1>&2"',
        '":dsqlambiguous"',
        '"echo shim_sql_class_ambiguous 1>&2"',
    )
    _pos = selftest.index('":dexecpsql"')
    for _line in _class_seq:
        _pos = selftest.index(_line, _pos) + len(_line)
    # Harness verifies class sequence, each complete SQL
    # block (read-only/timeout/rollback, exactly one
    # marker, kind order), the count-contains-current
    # counterexample, exactly one IDENTITY row, and
    # DB_SIZE/ALEMBIC/COUNT rows on the third call.
    for _token in ("sql_class_all.txt", "sql_class_count=",
                   "sql_class_mismatch index=",
                   "stdin_sql_block_split=",
                   "sql_block_incomplete index=",
                   "sql_block_marker_hits index=",
                   "sql_block_kind_mismatch index=",
                   "count_sql_current_database_"
                   "counterexample_missing",
                   "identity_row_count=",
                   "count_row_db_size_not_one",
                   "count_row_alembic_not_one",
                   "count_row_count_missing",
                   "sql_class=identity "
                   "return_file=identity.txt",
                   "sql_class=discover "
                   "return_file=discover.txt",
                   "sql_class=count "
                   "return_file=count.txt"):
        assert _token in selftest, _token
    for _token in ("SELECT 'IDENTITY|'",
                   "information_schema.tables",
                   "SELECT 'DB_SIZE|'",
                   "pg_database_size(current_database())"):
        assert _token in main, _token
    # Executed equivalent-logic simulation (synthetic, no
    # credentials, never a Windows run): reconstruct the
    # three complete SQL texts, prove the old first-match
    # returns identity.txt for count, the unique-marker
    # classification returns identity/discover/count with
    # exactly one marker and read-only contract per SQL,
    # unknown/ambiguous fail closed, and the status order
    # gives VERIFIED / VERSION-with-9999 / SCHEMA-column /
    # stderr-success-VERIFIED / fail / timeout distinctly.
    _identity_sql = (
        "BEGIN TRANSACTION READ ONLY;\n"
        "SET LOCAL statement_timeout = '30s';\n"
        "SELECT 'IDENTITY|' || current_database() || '|' "
        "|| current_user;\nROLLBACK;\n")
    _discover_sql = (
        "BEGIN TRANSACTION READ ONLY;\n"
        "SET LOCAL statement_timeout = '30s';\n"
        "SELECT 'TABLE|' || table_name FROM "
        "information_schema.tables\n"
        "SELECT 'COLUMN|' || table_name || '|' || "
        "column_name FROM information_schema.columns\n"
        "ROLLBACK;\n")
    _count_sql = (
        "BEGIN TRANSACTION READ ONLY;\n"
        "SET LOCAL statement_timeout = '60s';\n"
        "SELECT 'DB_SIZE|' || pg_size_pretty("
        "pg_database_size(current_database()));\n"
        "SELECT 'ALEMBIC|' || COALESCE(string_agg("
        "version_num, ','), 'EMPTY') "
        "FROM alembic_version;\n"
        "SELECT 'COUNT|quant2_funds|' || count(*) "
        "FROM quant2_funds;\nROLLBACK;\n")
    _markers = (("count", "'DB_SIZE|'", "count.txt"),
                ("identity", "'IDENTITY|'", "identity.txt"),
                ("discover", "information_schema.tables",
                 "discover.txt"))

    def _classify(sql):
        _hits = [(c, r) for c, m, r in _markers if m in sql]
        if len(_hits) != 1:
            return ("unknown" if not _hits else "ambiguous",
                    "none", 8)
        return (_hits[0][0], _hits[0][1], 0)

    def _old_classify(sql):
        if "current_database" in sql:
            return "identity.txt"
        if "information_schema" in sql:
            return "discover.txt"
        return "count.txt"

    for _sql, _want in ((_identity_sql, "identity"),
                        (_discover_sql, "discover"),
                        (_count_sql, "count")):
        assert _classify(_sql)[0] == _want
        assert _classify(_sql)[2] == 0
        assert sum(m in _sql for _, m, _ in _markers) == 1
        for _needle in ("BEGIN TRANSACTION READ ONLY;",
                        "statement_timeout", "ROLLBACK;"):
            assert _needle in _sql
    assert _old_classify(_count_sql) == "identity.txt"
    assert "current_database()" in _count_sql
    assert _classify(_count_sql) == ("count", "count.txt", 0)
    assert _classify("SELECT 1;") == ("unknown", "none", 8)
    assert _classify(_identity_sql + _count_sql) == (
        "ambiguous", "none", 8)
    assert _classify(_discover_sql + _count_sql) == (
        "ambiguous", "none", 8)

    _allowed = {"0009_quant2_s023", "0010_quant2_s023d",
                "0011_quant2_s023e"}

    def _status(identity_ok=True, missing_req=(),
                alembic="0009_quant2_s023", missing_col=(),
                sql_fail=False, timeout=False,
                expected_alembic=""):
        if sql_fail or timeout:
            return "QUERY_FAILED"
        if not identity_ok:
            return "IDENTITY_MISMATCH"
        if missing_req:
            return "SCHEMA_MISMATCH"
        if alembic not in _allowed:
            return "VERSION_MISMATCH"
        if expected_alembic and alembic != expected_alembic:
            return "VERSION_MISMATCH"
        if missing_col:
            return "SCHEMA_MISMATCH"
        return "VERIFIED_READONLY"

    assert _status() == "VERIFIED_READONLY"
    assert _status(alembic="0010_quant2_s023d") == \
        "VERIFIED_READONLY"
    assert _status(alembic="0011_quant2_s023e",
                   expected_alembic="0011_quant2_s023e") == \
        "VERIFIED_READONLY"
    assert _status(alembic="0009_quant2_s023",
                   expected_alembic="0011_quant2_s023e") == \
        "VERSION_MISMATCH"
    assert _status(alembic="0011_quant2_s023e",
                   missing_col=("quant2_news_fund_impacts",)) == \
        "SCHEMA_MISMATCH"
    assert _status(
        alembic="0011_quant2_s023e",
        missing_col=("quant2_news_items.ingestion_mode",)) == \
        "SCHEMA_MISMATCH"
    assert _status(alembic="9999_unknown_revision") == \
        "VERSION_MISMATCH"
    assert _status(missing_col=("quant2_funds.code",)) == \
        "SCHEMA_MISMATCH"
    assert _status(missing_req=("quant2_fund_nav",)) == \
        "SCHEMA_MISMATCH"
    assert _status(sql_fail=True) == "QUERY_FAILED"
    assert _status(timeout=True) == "QUERY_FAILED"
    assert _status(identity_ok=False) == "IDENTITY_MISMATCH"
    # Alembic allow-set contract in main: three allowed
    # versions with cumulative 0010/0011 schema (migration
    # source: holdings 4 cols; news fetch/items/events cols;
    # impacts table), expanded discovery, narrowing-only
    # -ExpectedAlembic, no stale 0009 single default.
    for _token in ("0009_quant2_s023", "0010_quant2_s023d",
                   "0011_quant2_s023e",
                   "quant2_news_fund_impacts",
                   "raw_security_code", "security_id",
                   "available_at_basis", "ingestion_mode",
                   "retry_count", "failure_reason",
                   "direction", "intensity",
                   "allowed_alembic_set=",
                   "expected_alembic_not_in_allowed_set",
                   "missing_version_contract_tables=",
                   "missing_version_contract_columns=",
                   "'quant2_news_fund_impacts'",
                   "'quant2_news_fetch_runs'",
                   "'quant2_news_events'"):
        assert _token in main, _token
    assert 'ExpectedAlembic = "0009_quant2_s023"' not in main
    assert 'ExpectedAlembic = ""' in main
    # Owner-PC 4e61e348: scenarios=27 passed=25 failed=2
    # static_checks=51. sql_query_failed and sql_timeout
    # each had only identity_row_count=0 expected=1, with
    # expected/actual QUERY_FAILED and exit 2/2 (failure
    # log: shim_sql_failure_stderr, psql exit 1,
    # reason=identity_query_failed). Root cause: the
    # harness inferred returned rows from psql call count
    # (psql>=1 => one IDENTITY row; psql>=3 => count
    # rows), but a submitted identity SQL that fails or
    # times out returns no row -- the main script logs
    # the failure/timeout and finishes QUERY_FAILED
    # before any identity read-back. Fix: every
    # Run-Scenario declares SqlOutcome explicitly and
    # Get-SqlOutcomeReasons asserts returned rows per
    # outcome; submitted-SQL assertions (stdin blocks,
    # class sequence, read-only/timeout/ROLLBACK) still
    # apply to failed/timed-out calls. No scenario,
    # static check, node or business expectation changes.
    assert "expectedIdentityRows" not in selftest
    assert "if ($identityRowCount" not in selftest
    for _token in ("Get-SqlOutcomeReasons",
                   "unknown_sql_outcome",
                   "identity_row_present_on_sql_failure",
                   "identity_row_present_on_sql_timeout",
                   "verified_present_on_failure",
                   "sql_failure_stderr_marker_missing",
                   "sql_failure_docker_exit_missing",
                   "sql_failure_reason_missing",
                   "sql_timeout_marker_missing",
                   "sql_timeout_reason_missing",
                   "sql_timeout_elapsed_out_of_bounds",
                   "docker_exit step=psql exit_code=1",
                   "docker_timeout step=psql timeout_sec=5",
                   "reason=identity_query_failed",
                   "discover_row_missing",
                   "stdout_identity_row_not_exactly_one",
                   "sql_outcome=", "elapsed_sec="):
        assert _token in selftest, _token
    # Submitted-SQL completeness stays call-count based
    # (stdin record, not returned rows).
    for _token in ("stdin_identity_sql_incomplete",
                   "stdin_discover_sql_incomplete",
                   "stdin_count_sql_incomplete",
                   "sql_class_mismatch index="):
        assert _token in selftest, _token
    _outcome_map = dict(_re2.findall(
        r'Run-Scenario "([^"]+)".*?-SqlOutcome "([^"]+)"',
        selftest, _re2.DOTALL))
    assert _outcome_map == {
        "unique_correct": "all_sql_returned",
        "unique_wrong": "no_sql",
        "multiple_postgres": "all_sql_returned",
        "business_container_stopped": "no_sql",
        "working_dir_mismatch": "no_sql",
        "labels_missing": "no_sql",
        "chinese_path": "all_sql_returned",
        "space_path": "all_sql_returned",
        "chinese_space_path": "all_sql_returned",
        "db_identity_mismatch": "identity_returned",
        "alembic_version_mismatch": "all_sql_returned",
        "required_table_missing": "all_sql_returned",
        "sql_query_failed": "identity_sql_failed",
        "multiple_exact_labels": "no_sql",
        "required_column_missing": "all_sql_returned",
        "container_env_mismatch": "identity_returned",
        "container_env_missing": "no_sql",
        "sql_stderr_on_success": "all_sql_returned",
        "sql_timeout": "identity_sql_timeout",
        "docker_ps_failed": "no_sql",
        "inspect_json_invalid": "no_sql",
        "chinese_space_user_profile_path":
            "all_sql_returned",
        "alembic_0010_complete": "all_sql_returned",
        "alembic_0010_missing_holdings_column":
            "all_sql_returned",
        "alembic_0011_complete": "all_sql_returned",
        "alembic_0011_missing_impacts_table":
            "all_sql_returned",
        "alembic_0011_missing_column": "all_sql_returned",
        "alembic_expected_narrowing_mismatch":
            "all_sql_returned",
        "alembic_expected_unknown_rejected": "no_sql",
    }
    assert selftest.count('-SqlOutcome "') == 29
    # Exact returned identity rows for mismatch stops;
    # no_sql/failure/timeout declare the empty row.
    assert '-ExpectedIdentityRow ' \
        '"IDENTITY|some_other_db|pfm"' in selftest
    assert '-ExpectedIdentityRow ' \
        '"IDENTITY|other_db|other_user"' in selftest
    _scenario_section = selftest[
        selftest.index('[void](Run-Scenario "unique_correct"'):
        selftest.index("# 34 log uniqueness")]
    assert _scenario_section.count(
        '-ExpectedIdentityRow ""') == 11
    # Executed equivalent-logic simulation of the outcome
    # contract (development evidence only, never a
    # Windows/PS5.1 run): old call-count inference fails
    # the two owner scenarios, the outcome contract
    # passes them with their distinct markers, and every
    # wrong-output negative is rejected.
    def _outcome_reasons(outcome, stdout, status, exit_code,
                         psql, identity_row, elapsed):
        reasons = []
        ident = stdout.count("IDENTITY|")
        downstream = sum(stdout.count(m) for m in
                         ("TABLE|", "DB_SIZE|", "ALEMBIC|",
                          "COUNT|"))
        verified = stdout.count("VERIFIED_READONLY")
        if status == "VERIFIED_READONLY":
            if verified != 1:
                reasons.append("verified")
        elif verified != 0:
            reasons.append("verified_on_failure")
        if outcome == "no_sql":
            if psql != 0 or identity_row or ident or downstream:
                reasons.append("no_sql_rows")
        elif outcome == "identity_returned":
            if psql != 1 or ident != 1 or \
                    identity_row not in stdout or downstream:
                reasons.append("identity_returned_rows")
            if status == "VERIFIED_READONLY":
                reasons.append("identity_only_verified")
        elif outcome == "all_sql_returned":
            if psql != 3 or ident != 1 or \
                    identity_row not in stdout:
                reasons.append("identity_rows")
            if stdout.count("TABLE|") < 1:
                reasons.append("discover")
            if stdout.count("DB_SIZE|") != 1:
                reasons.append("db_size")
            if stdout.count("ALEMBIC|") != 1:
                reasons.append("alembic")
            if stdout.count("COUNT|") < 1:
                reasons.append("count")
        elif outcome == "identity_sql_failed":
            if psql != 1 or identity_row or ident or downstream:
                reasons.append("failed_rows")
            if status != "QUERY_FAILED" or exit_code == 0:
                reasons.append("failed_status_exit")
            for marker in ("shim_sql_failure_stderr",
                           "docker_exit step=psql exit_code=1",
                           "reason=identity_query_failed"):
                if marker not in stdout:
                    reasons.append("failed_marker")
            if "docker_timeout" in stdout:
                reasons.append("failed_timeout_marker")
        elif outcome == "identity_sql_timeout":
            if psql != 1 or identity_row or ident or downstream:
                reasons.append("timeout_rows")
            if status != "QUERY_FAILED" or exit_code == 0:
                reasons.append("timeout_status_exit")
            for marker in (
                    "docker_timeout step=psql timeout_sec=5",
                    "reason=identity_query_failed"):
                if marker not in stdout:
                    reasons.append("timeout_marker")
            if "shim_sql_failure_stderr" in stdout:
                reasons.append("timeout_failure_marker")
            if elapsed < 4 or elapsed >= 25:
                reasons.append("timeout_elapsed")
        else:
            reasons.append("unknown_outcome")
        return reasons

    _all_ok = ("IDENTITY|private_fund_manager|pfm\n"
               "TABLE|quant2_funds\nDB_SIZE|10 MB\n"
               "ALEMBIC|0009_quant2_s023\n"
               "COUNT|quant2_funds|1\n"
               "BUSINESS_DB_AUDIT_STATUS="
               "VERIFIED_READONLY\n")
    _ident_only = ("IDENTITY|some_other_db|pfm\n"
                   "BUSINESS_DB_AUDIT_STATUS="
                   "IDENTITY_MISMATCH\n")
    _no_sql = ("BUSINESS_DB_AUDIT_STATUS="
               "IDENTITY_MISMATCH\n")
    _failed = ("docker_stderr[psql]: "
               "shim_sql_failure_stderr\n"
               "docker_exit step=psql exit_code=1\n"
               "BUSINESS_DB_AUDIT_STATUS=QUERY_FAILED\n"
               "reason=identity_query_failed\n")
    _timeout = ("docker_timeout step=psql timeout_sec=5\n"
                "BUSINESS_DB_AUDIT_STATUS=QUERY_FAILED\n"
                "reason=identity_query_failed\n")
    _correct_row = "IDENTITY|private_fund_manager|pfm"
    # Old inference reproduced: psql>=1 demanded a row
    # the failed/timed-out call never returned.
    for _out in (_failed, _timeout):
        assert _out.count("IDENTITY|") == 0
        assert (1 if 1 >= 1 else 0) != _out.count("IDENTITY|")
    _positives = [
        ("all_sql_returned", _all_ok, "VERIFIED_READONLY",
         0, 3, _correct_row, 1),
        ("identity_returned", _ident_only,
         "IDENTITY_MISMATCH", 2, 1,
         "IDENTITY|some_other_db|pfm", 1),
        ("no_sql", _no_sql, "IDENTITY_MISMATCH", 2, 0, "", 1),
        ("identity_sql_failed", _failed, "QUERY_FAILED",
         2, 1, "", 1),
        ("identity_sql_timeout", _timeout, "QUERY_FAILED",
         2, 1, "", 6),
        # Version/schema stops still returned all rows.
        ("all_sql_returned",
         _all_ok.replace("VERIFIED_READONLY",
                         "VERSION_MISMATCH"),
         "VERSION_MISMATCH", 2, 3, _correct_row, 1),
    ]
    for _case in _positives:
        assert _outcome_reasons(*_case) == [], _case
    _negatives = [
        # Success with zero / wrong identity, no count.
        ("all_sql_returned",
         _all_ok.replace(_correct_row + "\n", ""),
         "VERIFIED_READONLY", 0, 3, _correct_row, 1),
        ("all_sql_returned",
         _all_ok.replace("private_fund_manager|pfm",
                         "other_db|pfm"),
         "VERIFIED_READONLY", 0, 3, _correct_row, 1),
        ("all_sql_returned",
         _all_ok.replace("DB_SIZE|10 MB\n", ""),
         "VERIFIED_READONLY", 0, 3, _correct_row, 1),
        ("identity_returned", _no_sql, "IDENTITY_MISMATCH",
         2, 1, "IDENTITY|some_other_db|pfm", 1),
        # Failure/timeout carrying rows or VERIFIED.
        ("identity_sql_failed", _failed + _correct_row,
         "QUERY_FAILED", 2, 1, "", 1),
        ("identity_sql_failed", _failed + "VERIFIED_READONLY",
         "QUERY_FAILED", 2, 1, "", 1),
        ("identity_sql_timeout", _timeout + _correct_row,
         "QUERY_FAILED", 2, 1, "", 6),
        ("identity_sql_timeout",
         _timeout + "VERIFIED_READONLY",
         "QUERY_FAILED", 2, 1, "", 6),
        # Missing markers, zero exit, cross markers.
        ("identity_sql_failed",
         _failed.replace("shim_sql_failure_stderr", "x"),
         "QUERY_FAILED", 2, 1, "", 1),
        ("identity_sql_failed", _failed, "QUERY_FAILED",
         0, 1, "", 1),
        ("identity_sql_failed", _failed + "docker_timeout",
         "QUERY_FAILED", 2, 1, "", 1),
        ("identity_sql_timeout",
         _timeout.replace("docker_timeout", "docker_slow"),
         "QUERY_FAILED", 2, 1, "", 6),
        ("identity_sql_timeout",
         _timeout + "shim_sql_failure_stderr",
         "QUERY_FAILED", 2, 1, "", 6),
        # Timeout unbounded (full hang) or absent wait.
        ("identity_sql_timeout", _timeout, "QUERY_FAILED",
         2, 1, "", 31),
        ("identity_sql_timeout", _timeout, "QUERY_FAILED",
         2, 1, "", 1),
        # No-SQL carrying a row; undeclared outcome.
        ("no_sql", _no_sql + _correct_row,
         "IDENTITY_MISMATCH", 2, 0, "", 1),
        ("", _all_ok, "VERIFIED_READONLY", 0, 3,
         _correct_row, 1),
    ]
    for _case in _negatives:
        assert _outcome_reasons(*_case) != [], _case

    # Owner-PC 8d24f7e: scenarios=34 passed=31 failed=3
    # static_checks=52, entry exit 1 (log on owner PC, not
    # available here; failure summary as reported). The
    # three failures were exactly the missing-table/column
    # scenarios: expected and actual SCHEMA_MISMATCH exit
    # 2, but discover_row_missing / expected_substring_
    # missing for quant2_fund_holdings.market,
    # missing_version_contract_tables= and
    # quant2_news_items.ingestion_mode. Root cause is
    # harness row construction, not the main script:
    # Get-DiscoverRows0010/0011 return with the comma
    # operator (return ,$rows), so assignment/argument
    # passing keep the row array (the complete scenarios
    # passed), but piping the call directly into
    # Where-Object delivers the whole array as ONE
    # pipeline object and the filter never sees rows.
    # Single-equality filters passed the unfiltered array
    # through as one nested element (discover.txt one
    # space-joined garbled line); the impacts filter
    # (equality plus StartsWith) rejected the array
    # outright (discover.txt empty, no TABLE| row). The
    # main script's earlier missing_required_tables check
    # then finished SCHEMA_MISMATCH exit 2 before the
    # version contract, masking the designated defect.
    # Fix: assign first, then filter the variable, and
    # assert the full specific reason with the alembic
    # version. Generic all_sql_returned discover/count
    # protection, 34 scenarios and 52 static checks are
    # unchanged (construction regression folded into the
    # existing alembic static check, executed synthetic).
    assert "@(Get-DiscoverRows0010 |" not in selftest
    assert "@(Get-DiscoverRows0011 |" not in selftest
    for _token in ("$rows0010All = Get-DiscoverRows0010",
                   "$rows0011All = Get-DiscoverRows0011",
                   "$rows0011AllCol = Get-DiscoverRows0011",
                   "@($rows0010All |",
                   "@($rows0011All |",
                   "@($rows0011AllCol |",
                   "Get-SyntheticDiscoverRows",
                   "constructionOk",
                   "missing_version_contract_columns="
                   "quant2_fund_holdings.market "
                   "alembic=0010_quant2_s023d",
                   "missing_version_contract_tables="
                   "quant2_news_fund_impacts "
                   "alembic=0011_quant2_s023e",
                   "missing_version_contract_columns="
                   "quant2_news_items.ingestion_mode "
                   "alembic=0011_quant2_s023e"):
        assert _token in selftest, _token
    # Main script reports the specific missing table/
    # column and checks required tables before the
    # version contract (the masking order), unchanged.
    assert main.index("missing_required_tables=") < \
        main.index("missing_version_contract_tables=") < \
        main.index("missing_version_contract_columns=")
    # Executed equivalent-logic simulation of the PS
    # pipeline semantics + main status order (development
    # evidence only, never a Windows/PS5.1 run). Old
    # direct-pipe construction: filter receives the whole
    # array once; equality-only passes it nested (one
    # garbled space-joined discover line), equality-plus-
    # StartsWith drops it (empty discover). Both reach
    # missing_required_tables SCHEMA_MISMATCH before the
    # contract reason. New assign-then-filter removes
    # exactly the designated rows and reaches the full
    # specific contract reason for each scenario.
    _rows0010 = [
        "TABLE|alembic_version",
        "TABLE|quant2_fund_holdings", "TABLE|quant2_fund_nav",
        "TABLE|quant2_funds",
        "TABLE|quant2_news_entity_links",
        "TABLE|quant2_news_items",
        "COLUMN|quant2_funds|code", "COLUMN|quant2_funds|name",
        "COLUMN|quant2_fund_holdings|raw_security_code",
        "COLUMN|quant2_fund_holdings|market",
        "COLUMN|quant2_fund_holdings|exchange",
        "COLUMN|quant2_fund_holdings|security_id"]
    _rows0011 = _rows0010 + [
        "TABLE|quant2_news_events",
        "TABLE|quant2_news_fetch_runs",
        "TABLE|quant2_news_fund_impacts",
        "COLUMN|quant2_news_items|available_at_basis",
        "COLUMN|quant2_news_items|ingestion_mode",
        "COLUMN|quant2_news_fetch_runs|retry_count",
        "COLUMN|quant2_news_fetch_runs|failure_reason",
        "COLUMN|quant2_news_events|direction",
        "COLUMN|quant2_news_events|intensity"] + [
        "COLUMN|quant2_news_fund_impacts|" + _c for _c in (
            "id", "news_id", "fund_code", "security_id",
            "industry", "direction", "impact_score",
            "confidence", "signal_eligible", "components",
            "signal_created_at", "available_at",
            "available_at_basis", "execution_date",
            "confirm_date", "calendar_basis", "model_name",
            "model_version", "created_at")]
    _contracts = {
        "0010_quant2_s023d": ([], [
            ("quant2_fund_holdings", _c) for _c in (
                "raw_security_code", "market", "exchange",
                "security_id")]),
        "0011_quant2_s023e": (
            ["quant2_news_fund_impacts"],
            [("quant2_fund_holdings", _c) for _c in (
                "raw_security_code", "market", "exchange",
                "security_id")]
            + [("quant2_news_items", _c) for _c in (
                "available_at_basis", "ingestion_mode")]
            + [("quant2_news_fetch_runs", _c) for _c in (
                "retry_count", "failure_reason")]
            + [("quant2_news_events", _c) for _c in (
                "direction", "intensity")]
            + [("quant2_news_fund_impacts", _c) for _c in (
                "id", "news_id", "fund_code", "security_id",
                "industry", "direction", "impact_score",
                "confidence", "signal_eligible", "components",
                "signal_created_at", "available_at",
                "available_at_basis", "execution_date",
                "confirm_date", "calendar_basis", "model_name",
                "model_version", "created_at")]),
    }

    def _main_reason(discover_lines, alembic):
        tables, columns = set(), {}
        for _line in discover_lines:
            _f = _line.split("|")
            if _f[0] == "TABLE" and len(_f) > 1:
                tables.add(_f[1])
            if _f[0] == "COLUMN" and len(_f) > 2:
                columns.setdefault(_f[1], set()).add(_f[2])
        _missing_req = [x for x in (
            "alembic_version", "quant2_funds",
            "quant2_fund_nav") if x not in tables]
        if _missing_req:
            return ("SCHEMA_MISMATCH",
                    "missing_required_tables="
                    + ",".join(_missing_req))
        _ct, _cc = _contracts[alembic]
        _missing_t = [x for x in _ct if x not in tables]
        if _missing_t:
            return ("SCHEMA_MISMATCH",
                    "missing_version_contract_tables="
                    + ",".join(_missing_t)
                    + " alembic=" + alembic)
        _missing_c = sorted(
            tbl + "." + col for tbl, col in _cc
            if col not in columns.get(tbl, set()))
        if _missing_c:
            return ("SCHEMA_MISMATCH",
                    "missing_version_contract_columns="
                    + ",".join(_missing_c)
                    + " alembic=" + alembic)
        return ("VERIFIED_READONLY", "")

    def _old_direct_pipe(rows, drop_exact, drop_prefix=""):
        # Where-Object receives the whole array once:
        # array -ne scalar filters elements (truthy when
        # any remain); -not array.StartsWith(...) is
        # False for a multi-element array.
        _kept_by_ne = [r for r in rows if r != drop_exact]
        if drop_prefix:
            return []
        if _kept_by_ne:
            return [" ".join(rows)]
        return []

    _cases = [
        (_rows0010, "0010_quant2_s023d",
         "COLUMN|quant2_fund_holdings|market", "",
         "missing_version_contract_columns="
         "quant2_fund_holdings.market "
         "alembic=0010_quant2_s023d"),
        (_rows0011, "0011_quant2_s023e",
         "TABLE|quant2_news_fund_impacts",
         "COLUMN|quant2_news_fund_impacts|",
         "missing_version_contract_tables="
         "quant2_news_fund_impacts "
         "alembic=0011_quant2_s023e"),
        (_rows0011, "0011_quant2_s023e",
         "COLUMN|quant2_news_items|ingestion_mode", "",
         "missing_version_contract_columns="
         "quant2_news_items.ingestion_mode "
         "alembic=0011_quant2_s023e"),
    ]
    for _rows, _ver, _drop, _prefix, _want in _cases:
        # Old construction masks the designated defect
        # behind the earlier required-table check, with
        # the same SCHEMA_MISMATCH status (exit 2).
        _old_lines = _old_direct_pipe(_rows, _drop, _prefix)
        _old_status, _old_reason = _main_reason(
            _old_lines, _ver)
        assert _old_status == "SCHEMA_MISMATCH"
        assert _old_reason.startswith(
            "missing_required_tables="), _old_reason
        assert _want not in _old_reason
        if _prefix:
            assert _old_lines == []
            assert sum(
                line.count("TABLE|")
                for line in _old_lines) == 0
        # New assign-then-filter removes exactly the
        # designated rows, keeps discover TABLE| rows,
        # and reaches the full specific reason.
        _new_lines = [
            r for r in _rows
            if r != _drop
            and not (_prefix and r.startswith(_prefix))]
        assert len(_new_lines) < len(_rows)
        assert _drop not in _new_lines
        assert sum(
            line.count("TABLE|") for line in _new_lines) >= 1
        _new_status, _new_reason = _main_reason(
            _new_lines, _ver)
        assert _new_status == "SCHEMA_MISMATCH"
        assert _new_reason == _want, _new_reason
    # Complete rows still verify under the same model
    # (positive scenarios unchanged).
    assert _main_reason(
        _rows0010, "0010_quant2_s023d")[0] == \
        "VERIFIED_READONLY"
    assert _main_reason(
        _rows0011, "0011_quant2_s023e")[0] == \
        "VERIFIED_READONLY"


def test_c02r2ar1p2_script_nodes_and_evidence_contract():
    from tests.test_quant2_d02bc02_r1_calendar import _script_text
    s = _script_text()
    assert "test_quant2_d02bc02_r2ar1p2_calendar.py" in s
    assert "exactly 323 required" in s
    # W1: Docker Quote-Arg fails closed on embedded quotes /
    # newlines and doubles trailing backslashes when quoting.
    assert "argument contains a newline" in s
    assert "closing quote cannot be escaped" in s
    # Encoding pair: Docker acceptance child sets UTF-8
    # console output before any output, matching the W1
    # entry parent UTF-8 decode of its Chinese-plus-space
    # log path.
    assert "[Console]::OutputEncoding = " \
        "[System.Text.Encoding]::UTF8" in s
    # All seven controlled evidence files in whitelist + must +
    # context (three occurrences each).
    for rel in (
            "docs/quant/d02/D02-B-C02-R1-EVIDENCE-INDEX.md",
            "docs/quant/d02/evidence/bse-2026-notice-200027428.txt",
            "docs/quant/d02/evidence/"
            "nasdaq-2026-holiday-schedule.txt",
            "docs/quant/d02/evidence/"
            "nyse-hours-calendars-observed.txt",
            "docs/quant/d02/"
            "D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1",
            "docs/quant/d02/D02-B-C02-R2A-R1-P1-"
            "Business-DB-Verify-SelfTest.ps1",
            "docs/quant/d02/D02-B-C02-W1-Acceptance-Entry.ps1"):
        assert s.count(rel) >= 3, rel
