"""D01.2-R4.1.2-P1 acceptance-script tests.

PowerShell 5.1 and Docker are NOT_RUN in this environment; nothing
here substitutes for the owner-PC run. What IS executed for real:
the embedded Python helpers (extracted from the script and run),
the required-node list against the actual test files, and a
stream-separation mirror of Invoke-Native semantics. Static checks
pin the safety contract so a script regression fails CI.
"""
import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "docs/quant/d01-2/D01.2-R4.1.2-P1-Docker-PG-Acceptance.ps1"
TEXT = SCRIPT.read_text(encoding="ascii")  # pure ASCII or this raises


def _helper(name):
    m = re.search(r"\$" + name + r" = @'\n(.*?)\n'@", TEXT, re.S)
    assert m, name
    return m.group(1)


def test_no_backslash_quote_or_inline_python_or_stream_merge():
    assert '\\"' not in TEXT
    assert "python -c" not in TEXT
    assert "2>&1" not in TEXT
    assert "<redacted>" not in TEXT and "TODO" not in TEXT
    # helpers are separate files mounted read-only
    assert ":/accept:ro" in TEXT
    for name in ("identityPy", "verifyManifestPy", "checkJunitPy",
                 "constraintReconcilePy"):
        compile(_helper(name), name, "exec")


def test_log_and_return_value_separation_contract():
    assert "Write-Host" in TEXT  # host stream, never the pipeline
    assert "Tee-Object" not in TEXT
    assert "RedirectStandardOutput" in TEXT
    assert "RedirectStandardError" in TEXT
    assert "AllowExit -notcontains $code" in TEXT
    # identity/head parsing reads StdOut only, exact-trimmed
    assert "$r.StdOut.Trim() -eq $TestDb" in TEXT
    assert "$heads.StdOut" in TEXT


def test_stream_separation_mirror_normal_stderr_not_failure():
    """Mirror of Invoke-Native: stderr text + exit 0 is success and
    stdout stays a single exact value (scenario 5 and 8 logic)."""
    proc = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.stderr.write('progress log\\n'); "
         "print('r412p1_accept_123456')"],
        capture_output=True, text=True)
    assert proc.returncode == 0
    assert proc.stdout.strip() == "r412p1_accept_123456"
    assert "progress" in proc.stderr
    bad = subprocess.run(
        [sys.executable, "-c",
         "import sys; print('x'); sys.exit(7)"],
        capture_output=True, text=True)
    assert bad.returncode == 7  # nonzero exit is the failure signal


def test_required_nodes_exist_in_real_test_files():
    nodes = re.findall(r'"(tests/test_quant2_d012_r4[^"]+::[^"]+)"',
                       TEXT)
    assert len(nodes) == 11
    for node in nodes:
        rel, fn = node.split("::")
        src = (ROOT / "backend" / rel).read_text()
        assert ("def " + fn + "(") in src, node
    assert "--junitxml=/accept-out/junit.xml" in TEXT
    assert "check_junit.py" in TEXT


def _run_junit_helper(tmp_path, cases):
    helper = tmp_path / "check_junit.py"
    helper.write_text(_helper("checkJunitPy"))
    nodes = tmp_path / "nodes.txt"
    nodes.write_text(
        "tests/test_quant2_d012_r411.py::test_a\n"
        "tests/test_quant2_d012_r4.py::test_b\n")
    body = "".join(cases)
    junit = tmp_path / "junit.xml"
    junit.write_text("<testsuites><testsuite>" + body +
                     "</testsuite></testsuites>")
    return subprocess.run(
        [sys.executable, str(helper), str(junit), str(nodes)],
        capture_output=True, text=True)


def test_junit_helper_pass_skip_and_missing(tmp_path):
    ok = _run_junit_helper(tmp_path, [
        '<testcase classname="tests.test_quant2_d012_r411" '
        'name="test_a"/>',
        '<testcase classname="tests.test_quant2_d012_r4" '
        'name="test_b"/>'])
    assert ok.returncode == 0, ok.stdout + ok.stderr
    skipped = _run_junit_helper(tmp_path, [
        '<testcase classname="tests.test_quant2_d012_r411" '
        'name="test_a"><skipped/></testcase>',
        '<testcase classname="tests.test_quant2_d012_r4" '
        'name="test_b"/>'])
    assert skipped.returncode == 1  # skipped PG test fails acceptance
    missing = _run_junit_helper(tmp_path, [
        '<testcase classname="tests.test_quant2_d012_r411" '
        'name="test_a"/>'])
    assert missing.returncode == 1


def test_identity_helper_rejects_unreachable_and_wrong_db(tmp_path):
    helper = tmp_path / "identity.py"
    helper.write_text(_helper("identityPy"))
    env = dict(os.environ)
    env["DATABASE_URL"] = ("postgresql+psycopg://u:p@127.0.0.1:1/"
                           "r412p1_accept_123456")
    proc = subprocess.run(
        [sys.executable, str(helper), "DATABASE_URL",
         "r412p1_accept_123456"],
        capture_output=True, text=True, env=env, timeout=60)
    assert proc.returncode != 0
    assert proc.stdout.strip() == ""  # no fake identity printed


def test_verify_manifest_helper_real_tree(tmp_path):
    helper = tmp_path / "verify_manifest.py"
    helper.write_text(_helper("verifyManifestPy"))
    # mode=tests against a manifest whose entries cannot exist under
    # /app here must fail (missing), proving it checks real files.
    manifest = tmp_path / "manifest.txt"
    digest = hashlib.sha256(b"x").hexdigest()
    manifest.write_text(
        digest + "  backend/tests/test_quant2_d012_r411.py\n")
    proc = subprocess.run(
        [sys.executable, str(helper), str(manifest), "tests"],
        capture_output=True, text=True)
    assert proc.returncode == 1
    assert "MISSING" in proc.stdout or "bad" in proc.stdout


def test_isolated_instance_and_no_business_credential():
    assert "network\", \"create\"" in TEXT
    assert '"run", "-d", "--name", $PgContainer' in TEXT
    assert "accept_admin" in TEXT
    # candidate env file carries only the isolated URL
    cand = TEXT[TEXT.index("candidate-cred.env"):]
    cand = cand[:cand.index("helperMount")]
    assert "BusinessDb" not in cand
    assert "envMap" not in cand
    assert "business db is not on the acceptance network" in TEXT
    assert "isolated postgres is only on the acceptance network" in TEXT
    # never stops/removes business services
    assert "compose\", \"down" not in TEXT
    assert '"stop"' not in TEXT


def test_same_snapshot_backup_no_count_interval():
    assert "pg_export_snapshot" in TEXT
    assert "--snapshot=" in TEXT
    assert "REPEATABLE READ READ ONLY" in TEXT
    assert "NORMAL-WRITE-WINDOW" not in TEXT
    assert "countsBefore" not in TEXT and "countsAfter" not in TEXT
    assert "same-snapshot count+digest exact" in TEXT
    assert "same-snapshot schema digest exact" in TEXT
    assert "same-snapshot constraint definitions exact" in TEXT
    # controlled dir outside git; minimal contexts; ACL before write
    assert "LOCALAPPDATA" in TEXT
    assert "build context contains no .env" in TEXT
    cred = TEXT[TEXT.index("function New-CredentialFile"):]
    assert cred.index("icacls") < cred.index("Set-Content")


def test_manifest_completeness_and_pass_gate():
    for must in ("backend/alembic/env.py",
                 "backend/tests/conftest.py",
                 "backend/pyproject.toml",
                 "backend/requirements-dev.txt",
                 "backend/Dockerfile",
                 "acceptance/D01.2-R4.1.2-P1-Docker-PG-Acceptance.ps1"):
        assert must in TEXT, must
    assert TEXT.index("DOCKER_POSTGRESQL_ACCEPTANCE_PASS") > \
        TEXT.index("finally {")
    assert "$script:MainOk -and $script:CleanupOk" in TEXT
    assert "cleanupErrors" in TEXT
    assert "DOCKER_POSTGRESQL_PREFLIGHT_PASS" in TEXT
    assert "PreflightOnly" in TEXT
    # syntax precheck via the real PowerShell parser
    assert "Language.Parser]::ParseFile" in TEXT
    assert "0 syntax errors" in TEXT


def test_snap_scalar_single_row_not_first_character():
    # No call site may index a possibly-unrolled Snap-Query result.
    assert "[0].Trim()" not in TEXT
    assert "function Snap-Scalar($Sql, $Name)" in TEXT
    assert "$rows = @(Snap-Query $Sql)" in TEXT
    assert "$rows.Count -eq 1" in TEXT
    assert "([string]$rows[0]).Trim()" in TEXT
    # snapshot id, table digest, schema, alembic version
    # (constraint records are multi-row, reconciled separately)
    assert TEXT.count("Snap-Scalar ") >= 4
    for label in ('"snapshot id"', '"table digest "',
                  '"schema digest"', '"alembic version"'):
        assert label in TEXT, label

    # Mirror of the PowerShell semantics: a single row unrolls to a
    # bare string; @() collection keeps the whole value, while a
    # naive [0] on the string would yield one character.
    def snap_scalar(rows):
        collected = [rows] if isinstance(rows, str) else list(rows)
        assert len(collected) == 1
        return str(collected[0]).strip()

    snap_id = "00000003-0000001A-1"
    assert snap_id[0] == "0"  # the old bug: first character only
    assert snap_scalar(snap_id) == snap_id
    assert snap_scalar(["  abc123  "]) == "abc123"
    for bad in ([], ["a", "b"]):
        try:
            snap_scalar(bad)
        except AssertionError:
            pass
        else:
            raise AssertionError("multi/empty rows must fail")


def test_isolated_volume_cleanup_no_prune_business_kept():
    assert '@("rm", "-f", "-v", $PgContainer)' in TEXT
    assert "prune" not in TEXT
    assert "verify isolated volume gone" in TEXT
    assert "isolated volume remains" in TEXT
    assert "verify business volume kept" in TEXT
    assert "business volume missing" in TEXT
    assert "isolated volume is not a business volume" in TEXT
    # volumes are captured per container, never enumerated globally
    assert '"volume", "ls"' not in TEXT
    assert '"volume", "rm"' not in TEXT


def test_business_tmp_backup_cleanup_recorded_paths_only():
    assert '$script:BizTmpFiles = @("/tmp/" + $backupName)' in TEXT
    assert "remove business tmp backup" in TEXT
    assert "verify business tmp backup gone" in TEXT
    assert "refusing unrecorded tmp path" in TEXT
    # no wildcard or recursive deletion inside the business container
    assert "/tmp/*" not in TEXT
    assert '"rm", "-rf"' not in TEXT
    # controlled-dir formal backup is retained and verified, not deleted
    assert "$script:RetainedBackup = $backupFile" in TEXT
    assert "retained controlled backup kept" in TEXT
    assert "retained controlled backup missing" in TEXT


# ---- structured constraint reconciliation (PG 16.16 finding) ----
# Business 111 / restore 111 constraints, 104 identical, 7 CHECK
# definitions serialized differently but semantically equivalent:
#   ANY ((ARRAY['active'::character varying, ...])::text[])
#   ANY (ARRAY[('active'::character varying)::text, ...])

def _constraint_record(table, name, definition, contype="c",
                       validated="true", deferrable="false",
                       deferred="false", kind="table"):
    fields = ["public", kind, "public", table, name, contype,
              validated, deferrable, deferred,
              definition.encode("utf-8").hex()]
    return chr(31).join(fields)


def _form_a(field, values):
    elems = ", ".join("'%s'::character varying" % v
                      for v in values)
    return ("CHECK ((%s = ANY ((ARRAY[%s])::text[])))"
            % (field, elems))


def _form_b(field, values):
    elems = ", ".join("('%s'::character varying)::text" % v
                      for v in values)
    return ("CHECK ((%s = ANY (ARRAY[%s])))" % (field, elems))


def _run_reconcile(tmp_path, business, restored):
    helper = tmp_path / "constraint_reconcile.py"
    helper.write_text(_helper("constraintReconcilePy"))
    biz = tmp_path / "constraints-business.txt"
    res = tmp_path / "constraints-restore.txt"
    biz.write_text("\n".join(business) + "\n", encoding="utf-8")
    res.write_text("\n".join(restored) + "\n", encoding="utf-8")
    return subprocess.run(
        [sys.executable, str(helper), str(biz), str(res)],
        capture_output=True, text=True)


_SEVEN = [
    ("users", "ck_users_status", "status",
     ["active", "inactive"]),
    ("quant2_funds", "ck_funds_type", "fund_type",
     ["stock", "bond", "mixed", "index", "qdii", "etf"]),
    ("quant2_news_items", "ck_news_state", "state",
     ["pending", "linked", "ignored"]),
    ("quant2_calendar_snapshots", "ck_snap_authority",
     "authority_level",
     ["OFFICIAL_VERIFIED", "THIRD_PARTY_VERIFIED",
      "THIRD_PARTY_UNVERIFIED", "UNKNOWN"]),
    ("quant2_calendar_announcements", "ck_ann_review",
     "review_status", ["PENDING", "VERIFIED", "REJECTED"]),
    ("quant2_trading_calendar", "ck_cal_quality",
     "quality_status", ["PASS", "WARNING", "FAIL"]),
    ("quant2_fund_holdings", "ck_hold_source", "source",
     ["manual", "imported"]),
]


def test_constraint_seven_equivalent_check_forms_pass(tmp_path):
    business = [_constraint_record(t, n, _form_a(f, vals))
                for t, n, f, vals in _SEVEN]
    # an identical non-CHECK constraint rides along unchanged
    business.append(_constraint_record(
        "users", "users_pkey", "PRIMARY KEY (id)", contype="p"))
    restored = [_constraint_record(t, n, _form_b(f, vals))
                for t, n, f, vals in _SEVEN]
    restored.append(_constraint_record(
        "users", "users_pkey", "PRIMARY KEY (id)", contype="p"))
    proc = _run_reconcile(tmp_path, business, restored)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "constraint_count_business=8" in proc.stdout
    assert "constraint_count_restore=8" in proc.stdout
    assert "constraint_equivalent_count=7" in proc.stdout
    assert proc.stdout.count("EQUIVALENT ") == 7
    assert "constraint_mismatch_count=0" in proc.stdout
    assert "CONSTRAINT_RECONCILE_PASS" in proc.stdout
    # raw digests differ (serialization), normalized digests equal
    digests = dict(
        line.split("=", 1) for line in proc.stdout.splitlines()
        if "_digest_" in line)
    assert (digests["constraint_raw_digest_business"]
            != digests["constraint_raw_digest_restore"])
    assert (digests["constraint_normalized_digest_business"]
            == digests["constraint_normalized_digest_restore"])


def test_constraint_missing_or_extra_fails(tmp_path):
    business = [_constraint_record(t, n, _form_a(f, vals))
                for t, n, f, vals in _SEVEN]
    restored = [_constraint_record(t, n, _form_b(f, vals))
                for t, n, f, vals in _SEVEN[:-1]]
    proc = _run_reconcile(tmp_path, business, restored)
    assert proc.returncode == 1
    assert "MISSING_IN_RESTORE" in proc.stdout
    assert "ck_hold_source" in proc.stdout
    proc = _run_reconcile(tmp_path, restored, business)
    assert proc.returncode == 1
    assert "MISSING_IN_BUSINESS" in proc.stdout


def test_constraint_changed_value_field_type_operator_fails(
        tmp_path):
    base_biz = [_constraint_record(
        "users", "ck_users_status",
        _form_a("status", ["active", "inactive"]))]
    variants = [
        # allowed string value changed
        _form_b("status", ["active", "disabled"]),
        # value dropped from the literal list
        _form_b("status", ["active"]),
        # field name changed
        _form_b("state", ["active", "inactive"]),
        # operator changed
        _form_b("status", ["active", "inactive"]).replace(
            "= ANY", "<> ANY"),
        # length-limited varchar: not the finite equivalence
        ("CHECK ((status = ANY ((ARRAY["
         "'active'::character varying(10), "
         "'inactive'::character varying(10)])::text[])))"),
        # different target conversion type
        ("CHECK ((status = ANY ((ARRAY["
         "'active'::character varying, "
         "'inactive'::character varying])::character varying[])))"),
    ]
    for definition in variants:
        proc = _run_reconcile(tmp_path, base_biz, [
            _constraint_record("users", "ck_users_status",
                               definition)])
        assert proc.returncode == 1, definition
        assert "MISMATCH" in proc.stdout
    # constraint type changed
    proc = _run_reconcile(tmp_path, base_biz, [
        _constraint_record(
            "users", "ck_users_status",
            _form_b("status", ["active", "inactive"]),
            contype="u")])
    assert proc.returncode == 1
    assert "contype" in proc.stdout


def test_constraint_validated_and_deferred_changes_fail(tmp_path):
    base = _constraint_record(
        "users", "ck_users_status",
        _form_a("status", ["active", "inactive"]))
    for kwargs in ({"validated": "false"},
                   {"deferrable": "true"},
                   {"deferred": "true"}):
        proc = _run_reconcile(tmp_path, [base], [
            _constraint_record(
                "users", "ck_users_status",
                _form_b("status", ["active", "inactive"]),
                **kwargs)])
        assert proc.returncode == 1, kwargs
        assert "MISMATCH" in proc.stdout


def test_constraint_same_name_different_tables_not_merged(
        tmp_path):
    business = [
        _constraint_record("table_a", "ck_status",
                           _form_a("status", ["on", "off"])),
        _constraint_record("table_b", "ck_status",
                           _form_a("status", ["yes", "no"])),
    ]
    same = [
        _constraint_record("table_a", "ck_status",
                           _form_b("status", ["on", "off"])),
        _constraint_record("table_b", "ck_status",
                           _form_b("status", ["yes", "no"])),
    ]
    proc = _run_reconcile(tmp_path, business, same)
    assert proc.returncode == 0, proc.stdout
    assert "constraint_count_business=2" in proc.stdout
    # definitions swapped between the same-named constraints
    swapped = [
        _constraint_record("table_a", "ck_status",
                           _form_b("status", ["yes", "no"])),
        _constraint_record("table_b", "ck_status",
                           _form_b("status", ["on", "off"])),
    ]
    proc = _run_reconcile(tmp_path, business, swapped)
    assert proc.returncode == 1
    assert proc.stdout.count("MISMATCH") >= 2


def test_constraint_unknown_expression_strict(tmp_path):
    business = [_constraint_record(
        "t", "ck_pos", "CHECK ((amount > 0))")]
    proc = _run_reconcile(tmp_path, business, [
        _constraint_record("t", "ck_pos",
                           "CHECK ((amount >= 0))")])
    assert proc.returncode == 1
    # the ANY equivalence is not granted to non-CHECK constraints
    biz = [_constraint_record(
        "t", "uq_status", _form_a("status", ["a", "b"]),
        contype="u")]
    proc = _run_reconcile(tmp_path, biz, [
        _constraint_record("t", "uq_status",
                           _form_b("status", ["a", "b"]),
                           contype="u")])
    assert proc.returncode == 1


def test_constraint_reconcile_script_contract():
    # structured fields, not a definition-text-only digest
    for fragment in ("c.convalidated", "c.condeferrable",
                     "c.condeferred", "c.contype", "c.conname",
                     "rc.relname", "rt.typname",
                     "pg_get_constraintdef(c.oid)"):
        assert fragment in TEXT, fragment
    assert "md5(string_agg(conname" not in TEXT
    # same snapshot transaction + identical fixed search_path
    assert "SET LOCAL search_path = public, " in TEXT
    assert "PGOPTIONS=-c search_path=public,pg_catalog" in TEXT
    assert TEXT.index("SET LOCAL search_path") > \
        TEXT.index("REPEATABLE READ READ ONLY")
    assert "constraints-business.txt" in TEXT
    assert "constraints-restore.txt" in TEXT
    assert "/accept/constraint_reconcile.py" in TEXT
    assert '"constraint_reconcile.py"' in TEXT  # manifest helpers


def _constraint_sql():
    m = re.search(r"\$constraintSql = (.*?)\n  function Table-Digest",
                  TEXT, re.S)
    assert m, "constraintSql assignment not found"
    return "".join(re.findall(r'"([^"]*)"', m.group(1)))


def test_contype_cast_present_and_bare_form_absent():
    # Owner-PC Docker PG 16.16 finding (Run 20261218091836-778849):
    # text || pg_constraint.contype ("char") is ambiguous; the cast
    # is required. Pin it so the fix cannot silently regress.
    assert "c.contype::text || chr(31)" in TEXT
    assert "c.contype || chr(31)" not in TEXT
    assert "c.contype::text" in _constraint_sql()


def test_constraint_sql_executes_on_real_postgresql(tmp_path):
    """Execute the script's original structured constraint query on
    a real PostgreSQL (embedded pgserver; NOT Docker, and not a
    substitute for the owner-PC Docker acceptance already passed).
    The pre-fix bare-contype form must fail with the ambiguous
    operator error, proving the cast is load-bearing."""
    import pytest
    pgserver = pytest.importorskip(
        "pgserver", reason="BLOCKED: embedded PostgreSQL "
                           "unavailable; SQLite must not "
                           "substitute for catalog SQL")
    psycopg = pytest.importorskip("psycopg")
    server = pgserver.get_server(str(tmp_path / "contype-pg"))
    try:
        with psycopg.connect(server.get_uri(),
                             autocommit=True) as conn:
            conn.execute(
                "create table t (id int primary key, "
                "status varchar check (status in "
                "('active','inactive')), "
                "constraint uq_t unique (status))")
            conn.execute(
                "create domain d_pos int check (value > 0)")
            sql = _constraint_sql()
            rows = [r[0].split(chr(31))
                    for r in conn.execute(sql).fetchall()]
            assert len(rows) == 4
            assert all(len(r) == 10 for r in rows)
            by_name = {r[4]: r for r in rows}
            assert by_name["t_pkey"][5] == "p"
            assert by_name["uq_t"][5] == "u"
            assert by_name["t_status_check"][5] == "c"
            assert by_name["d_pos_check"][1] == "domain"
            assert by_name["d_pos_check"][5] == "c"
            for r in rows:  # validated/deferrable/deferred + hex def
                assert r[6] in ("true", "false")
                assert r[7] in ("true", "false")
                assert r[8] in ("true", "false")
                bytes.fromhex(r[9])
            old_sql = sql.replace("c.contype::text", "c.contype")
            assert old_sql != sql
            with pytest.raises(Exception) as excinfo:
                conn.execute(old_sql).fetchall()
            assert "not unique" in str(excinfo.value)
    finally:
        server.cleanup()
