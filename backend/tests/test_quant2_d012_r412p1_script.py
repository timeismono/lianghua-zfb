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
    for name in ("identityPy", "verifyManifestPy", "checkJunitPy"):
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
    # snapshot id, table digest, schema, constraints, alembic version
    assert TEXT.count("Snap-Scalar ") >= 5
    for label in ('"snapshot id"', '"table digest "',
                  '"schema digest"', '"constraint digest"',
                  '"alembic version"'):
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
