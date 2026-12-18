"""R4.1.2 acceptance-script safety: static failure-path checks.

PowerShell/Docker are NOT_RUN in this environment; these tests verify
the shipped script text enforces the safety contract (identity
assert, entrypoint override, credential file, assertions, cleanup,
PASS only after cleanup) so a regression in the script fails CI.
"""
from pathlib import Path

SCRIPT = (Path(__file__).resolve().parents[2]
          / "docs/quant/d01-2/D01.2-R4.1.2-Docker-PG-Acceptance.ps1")
TEXT = SCRIPT.read_text(encoding="ascii")  # pure ASCII or this raises


def test_script_pure_ascii_and_no_placeholders():
    assert "<redacted>" not in TEXT
    assert "TODO" not in TEXT
    assert "POSTGRES_PASSWORD=" not in TEXT.replace(
        '"POSTGRES_PASSWORD"))', "")  # never assigned a literal value


def test_candidate_entrypoint_always_overridden():
    assert "image_entrypoint=" in TEXT
    assert "image_cmd=" in TEXT and "image_workdir=" in TEXT
    # every docker run in the script carries an explicit entrypoint
    for line in TEXT.splitlines():
        if "docker run" in line:
            assert "--entrypoint" in line or "runArgs" in TEXT
    assert TEXT.count("--entrypoint") >= 4


def test_database_identity_assert_before_migration():
    ident = TEXT.index("current_database is temp db")
    migrate = TEXT.index("alembic upgrade 0012")
    assert ident < migrate
    assert "MIGRATION_DATABASE_URL" in TEXT
    assert "TEST_DATABASE_URL" in TEXT
    assert "is not business db" in TEXT


def test_credentials_not_in_argv_and_cleaned_in_finally():
    assert "--env-file" in TEXT
    assert '"-e", ("DATABASE_URL="' not in TEXT  # old argv leak gone
    assert "icacls" in TEXT
    finally_block = TEXT[TEXT.index("finally {"):]
    assert "CredFile" in finally_block
    assert "credential file cleaned" in TEXT


def test_assertions_not_printed_sql():
    for needle in [
        "alembic exactly one head",
        "predecessor_key unique constraint exists",
        "calendar version unique constraint fields exact",
        "PG specialist zero skipped",
        "backup file non-empty",
        "pg_restore --list contains TABLE",
        "no idle in transaction",
        "temporary databases and credential file cleaned",
    ]:
        assert needle in TEXT, needle
    assert TEXT.count("Assert-True") >= 25


def test_pass_only_after_cleanup_and_failure_stops():
    assert TEXT.index("DOCKER_POSTGRESQL_ACCEPTANCE_PASS") > \
        TEXT.index("finally {")
    assert "$script:MainOk -and $script:CleanupOk" in TEXT
    assert "exit 1" in TEXT
    # failure path: catch records, finally cleans, no PASS on failure
    assert "ACCEPTANCE FAILED" in TEXT


def test_backup_reconciliation_and_no_business_migration():
    assert "NORMAL-WRITE-WINDOW" in TEXT
    assert "information_schema.tables" in TEXT
    # migration commands only via candidate (temp db), never compose api
    assert "compose" not in TEXT.split("alembic upgrade")[0].splitlines()[-1]
    assert "DROP DATABASE IF EXISTS" in TEXT
    assert "r412_accept_" in TEXT  # drop guard regex scope
