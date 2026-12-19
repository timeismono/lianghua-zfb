"""D02-B05 permanent engineering gates (B04 three-failure lessons).

SCHEMA_CONTRACT_GATE: script object list == ORM == migration 0024 ==
real PostgreSQL catalog (type/schema/table/index columns).
SQL_EXECUTION_CONSISTENCY_GATE: every SQL statement in the acceptance
script lives in $script:SqlTemplates and is executed verbatim here.
FROZEN_BINARY_INTEGRITY_GATE: frozen files extracted as binary Git
blobs from the locked commit into a controlled dir, raw SHA256 6/6,
read-only mount only; working tree never mounted.
WINDOWS_PREFLIGHT_GATE / EVIDENCE_AND_CLEANUP_GATE: script structure
(preflight before Docker resources, JUnit expected/seen, manifest,
cleanup verification) asserted statically; real Docker/PowerShell
execution stays NOT_RUN in development.
"""
from __future__ import annotations

import ast
import os
import re
from pathlib import Path

import pytest

TABLES = ("quant2_source_lineage_versions",
          "quant2_cross_source_evidence",
          "quant2_conflict_governance_versions")


def _docker_acceptance() -> bool:
    return os.environ.get("D02B05_DOCKER_ACCEPTANCE") == "1"


def _script_text() -> str:
    """Single path-resolution mechanism for every B05 script-reading
    test (R3-P1). Docker acceptance: D02B05_ACCEPTANCE_SCRIPT (the
    read-only mounted script) is mandatory -- missing or unreadable
    is a hard FAIL, never a fallback to a repo path that does not
    exist inside the container and never a skip. Ordinary dev runs
    may fall back to the in-repo script path."""
    env_path = os.environ.get("D02B05_ACCEPTANCE_SCRIPT")
    if env_path:
        path = Path(env_path)
        if not path.is_file():
            raise AssertionError(
                "D02B05_ACCEPTANCE_SCRIPT is set but not a readable "
                f"file: {env_path}")
        return path.read_text(encoding="ascii")
    if _docker_acceptance():
        raise AssertionError(
            "D02B05_ACCEPTANCE_SCRIPT required in Docker acceptance; "
            "repo-path fallback is forbidden")
    return (Path(__file__).resolve().parents[2] / "docs" / "quant" /
            "d02" / "D02-B05-Docker-PG-Acceptance.ps1").read_text(
                encoding="ascii")


def _frozen_dir() -> Path:
    """Same rule for the frozen-spec directory: Docker acceptance
    must use the mounted D02B05_FROZEN_DIR, no repo fallback."""
    env_dir = os.environ.get("D02B05_FROZEN_DIR")
    if env_dir:
        path = Path(env_dir)
        if not path.is_dir():
            raise AssertionError(
                "D02B05_FROZEN_DIR is set but not a readable "
                f"directory: {env_dir}")
        return path
    if _docker_acceptance():
        raise AssertionError(
            "D02B05_FROZEN_DIR required in Docker acceptance; "
            "repo-path fallback is forbidden")
    return (Path(__file__).resolve().parents[2] / "docs" / "quant" /
            "s02-4")


def _contract():
    entries = re.findall(
        r'"((?:TABLE|PK|INDEX|CHECK|FKCOUNT|UNIQUECOUNT)\|[^"]+)"',
        _script_text())
    assert entries, "no schema contract entries parsed from script"
    return [tuple(e.split("|")) for e in entries]


def _orm_objects():
    from app.models import (Quant2ConflictGovernanceVersion,
                            Quant2CrossSourceEvidence,
                            Quant2SourceLineageVersion)
    tables, pks, indexes, checks = set(), {}, {}, {}
    for model in (Quant2SourceLineageVersion, Quant2CrossSourceEvidence,
                  Quant2ConflictGovernanceVersion):
        t = model.__table__
        tables.add(t.name)
        pks[t.name] = [c.name for c in t.primary_key.columns]
        for idx in t.indexes:
            indexes[idx.name] = (t.name,
                                 [c.name for c in idx.columns],
                                 bool(idx.unique))
        for con in t.constraints:
            if type(con).__name__ == "CheckConstraint":
                checks[con.name] = t.name
        assert not list(t.foreign_keys), t.name
    return tables, pks, indexes, checks


def test_b05c_contract_objects_exist_in_orm():
    tables, pks, indexes, checks = _orm_objects()
    for e in _contract():
        if e[0] == "TABLE":
            assert e[2] in tables, e
        elif e[0] == "PK":
            assert e[2] in pks and e[4].split(",") == pks[e[2]], e
        elif e[0] == "INDEX":
            assert e[3] in indexes, e
        elif e[0] == "CHECK":
            assert e[3] in checks, e
    listed_idx = {e[3] for e in _contract() if e[0] == "INDEX"}
    listed_ck = {e[3] for e in _contract() if e[0] == "CHECK"}
    assert listed_idx == set(indexes)
    assert listed_ck == set(checks)
    assert {e[2] for e in _contract() if e[0] == "TABLE"} == tables


def test_b05c_contract_object_types_distinct():
    contract = _contract()
    idx = {e[3] for e in contract if e[0] == "INDEX"}
    ck = {e[3] for e in contract if e[0] == "CHECK"}
    assert not (idx & ck)  # a CHECK can never masquerade as an INDEX


def test_b05c_contract_schema_table_index_columns():
    tables, _p, indexes, checks = _orm_objects()
    for e in _contract():
        assert e[1] == "public", e
        assert e[2] in tables, e
        if e[0] == "INDEX":
            table, cols, unique = indexes[e[3]]
            assert table == e[2], e
            assert e[4].split(",") == cols, e
            assert e[5] == ("unique" if unique else "nonunique"), e
            assert e[6] == "btree", e
        if e[0] == "CHECK":
            assert checks[e[3]] == e[2], e
        if e[0] in ("FKCOUNT", "UNIQUECOUNT"):
            assert e[3] == "0", e


def test_b05c_orm_migration_consistent():
    mig = (Path(__file__).resolve().parent.parent / "alembic" /
           "versions" / "0024_quant2_d02b05_cross_source.py")
    tree = ast.parse(mig.read_text())
    mig_idx, mig_ck, mig_tables = {}, set(), set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        name = fn.attr if isinstance(fn, ast.Attribute) else ""
        if name == "create_index" and len(node.args) >= 3:
            iname = node.args[0]
            iname = (iname.value if isinstance(iname, ast.Constant)
                     else iname.args[0].value)
            mig_idx[iname] = (node.args[1].value,
                              [c.value for c in node.args[2].elts])
        elif name == "create_table" and node.args:
            mig_tables.add(node.args[0].value)
        elif name == "CheckConstraint":
            for kw in node.keywords:
                if kw.arg == "name":
                    mig_ck.add(kw.value.value)
    tables, _p, indexes, checks = _orm_objects()
    assert mig_tables == tables
    assert set(mig_idx) == set(indexes)
    for iname, (table, cols) in mig_idx.items():
        assert indexes[iname][0] == table
        assert indexes[iname][1] == cols
    assert mig_ck == set(checks)


def _pg_engine():
    url = os.environ.get("D02B05_PG_TEST_URL")
    if url:
        from sqlalchemy import create_engine
        return create_engine(url), None
    if os.environ.get("D02B05_DOCKER_ACCEPTANCE") == "1":
        raise RuntimeError(
            "D02B05_PG_TEST_URL required in Docker acceptance")
    pgserver = pytest.importorskip(
        "pgserver", reason="BLOCKED: embedded PostgreSQL unavailable")
    import tempfile
    server = pgserver.get_server(tempfile.mkdtemp(prefix="b05c-pg-"))
    from sqlalchemy import create_engine
    return create_engine(server.get_uri().replace(
        "postgresql://", "postgresql+psycopg://", 1)), server


def _sql_templates():
    s = _script_text()
    m = re.search(r"\$script:SqlTemplates = @\{(.*?)\n\}", s, re.S)
    assert m, "SqlTemplates table not found"
    pairs = re.findall(r'"([a-z_]+)"\s*=\s*"([^"]+)"', m.group(1))
    assert pairs
    return dict(pairs), s[m.end():]


def test_b05c_pg_catalog_matches_contract():
    eng, server = _pg_engine()
    try:
        from app.database import Base
        from sqlalchemy import text
        Base.metadata.create_all(eng)
        templates, _ = _sql_templates()
        with eng.connect() as conn:
            for e in _contract():
                if e[0] == "TABLE":
                    sql = templates["table_exists"].replace(
                        "__SCHEMA__", e[1]).replace("__TABLE__", e[2])
                    assert conn.execute(text(sql)).scalar() == 1, e
                elif e[0] == "INDEX":
                    sql = templates["index_exact"].replace(
                        "__OBJECT__", e[3])
                    got = conn.execute(text(sql)).scalar()
                    want = "|".join([e[1], e[2], e[3], e[4], e[5],
                                     e[6]])
                    assert got == want, (e, got)
                elif e[0] == "CHECK":
                    sql = templates["constraint_exact"].replace(
                        "__OBJECT__", e[3]).replace("__CTYPE__", "c")
                    got = conn.execute(text(sql)).scalar()
                    assert got == "|".join([e[1], e[2], e[3]]), e
                elif e[0] == "PK":
                    sql = templates["pk_columns"].replace(
                        "__OBJECT__", e[3])
                    assert conn.execute(text(sql)).scalar() == e[4], e
                elif e[0] in ("FKCOUNT", "UNIQUECOUNT"):
                    ctype = "f" if e[0] == "FKCOUNT" else "u"
                    sql = templates["constraint_count"].replace(
                        "__SCHEMA__", e[1]).replace(
                        "__TABLE__", e[2]).replace("__CTYPE__", ctype)
                    assert conn.execute(text(sql)).scalar() == 0, e
    finally:
        if server is not None:
            server.cleanup()


def test_b05c_wrong_object_name_detected():
    """Negative: a fabricated index name (B04 R1 failure shape) is
    detected against ORM and catalog, never passes."""
    _t, _p, indexes, _c = _orm_objects()
    assert "ix_q2_xsrc_identity" not in indexes
    eng, server = _pg_engine()
    try:
        from app.database import Base
        from sqlalchemy import text
        Base.metadata.create_all(eng)
        templates, _ = _sql_templates()
        sql = templates["index_exact"].replace(
            "__OBJECT__", "ix_q2_xsrc_identity")
        with eng.connect() as conn:
            assert conn.execute(text(sql)).scalar() is None
    finally:
        if server is not None:
            server.cleanup()


def test_b05c_sql_templates_single_source():
    templates, rest = _sql_templates()
    assert "group by 1" not in " ".join(templates.values()).lower()
    # no inline SQL outside the template table (B04 R2 lesson)
    for kw in ("select count(*) from", "show server_version",
               "CREATE DATABASE"):
        assert kw not in rest, kw
    s = _script_text()
    assert "Get-Sql" in s
    assert "unsubstituted SQL template token" in s


def test_b05c_all_ps_sql_executed_verbatim():
    """Every template, filled the way Get-Sql fills it, executes on a
    real PostgreSQL and returns the asserted shape."""
    eng, server = _pg_engine()
    try:
        from app.database import Base
        from sqlalchemy import text
        Base.metadata.create_all(eng)
        templates, _ = _sql_templates()
        fills = {
            "server_version": {},
            "table_count_in": {"TABLES": "('" + "','".join(TABLES)
                               + "')"},
            "table_exists": {"SCHEMA": "public", "TABLE": TABLES[0]},
            "index_exact": {"OBJECT": "ix_q2_xsrc_pit"},
            "constraint_exact": {"OBJECT": "ck_q2_xsrc_identity",
                                 "CTYPE": "c"},
            "pk_columns": {"OBJECT":
                           "quant2_cross_source_evidence_pkey"},
            "constraint_count": {"SCHEMA": "public",
                                 "TABLE": TABLES[1], "CTYPE": "f"},
            "idle_in_transaction": {},
        }
        with eng.connect() as conn:
            for name, sql in templates.items():
                if name == "create_database":
                    continue  # executed verbatim below (autocommit)
                for k, v in fills[name].items():
                    sql = sql.replace(f"__{k}__", v)
                assert "__" not in sql, name
                got = conn.execute(text(sql)).scalar()
                assert got is not None, name
            assert conn.execute(text(
                templates["table_count_in"].replace(
                    "__TABLES__", fills["table_count_in"]["TABLES"]))
            ).scalar() == 3
        # CREATE DATABASE template executed verbatim on the real
        # PostgreSQL (autocommit), then dropped; no template is
        # exempt from real execution.
        import uuid
        dbname = "b05c_tpl_" + uuid.uuid4().hex[:12]
        create_sql = templates["create_database"].replace(
            "__DB__", dbname)
        assert "__" not in create_sql
        with eng.connect() as conn:
            conn.execution_options(isolation_level="AUTOCOMMIT")
            conn.execute(text(create_sql))
            try:
                n = conn.execute(text(
                    "SELECT count(*) FROM pg_database "
                    "WHERE datname = :n"), {"n": dbname}).scalar()
                assert n == 1
            finally:
                conn.execute(text(f'DROP DATABASE "{dbname}"'))
    finally:
        if server is not None:
            server.cleanup()


def test_b05c_frozen_binary_integrity_mechanism():
    s = _script_text()
    # binary blob extraction, no text redirection
    assert "cat-file blob" in s
    assert "BaseStream.CopyTo" in s
    assert ":/accept-frozen:ro" in s
    assert "frozen-ctx" in s
    # working tree frozen dir is never mounted
    assert "s02-4:/accept-frozen" not in s
    assert "s02-4\" + \":/accept-frozen" not in s
    # six frozen entries with raw hashes
    entries = re.findall(
        r'"(A02-[^|"]+)\|docs/quant/s02-4/[^|"]+\|([0-9a-f]{64})"', s)
    assert len(entries) == 6
    # preflight extracts/verifies before Docker resources: frozen
    # context creation precedes the PreflightOnly branch
    assert s.index("New-FrozenContext") < s.index("if ($PreflightOnly)")


def test_b05c_preflight_and_cleanup_gates():
    s = _script_text()
    assert "PreflightOnly" in s
    assert "D02B05_DOCKER_POSTGRESQL_PREFLIGHT_PASS" in s
    assert "required_nodes.txt" in s
    assert "check_junit.py" in s
    assert "manifest" in s.lower()
    # cleanup verification blocks PASS: final marker after cleanup
    assert s.index("Cleanup") < s.index(
        "D02B05_DOCKER_POSTGRESQL_ACCEPTANCE_PASS")
    assert "idle_in_transaction" in s


def test_b05c_script_nodes_match_actual():
    # R3-P1 regression, inside this existing node: Docker mode with
    # the script env missing/unreadable must FAIL, never fall back.
    saved = {k: os.environ.get(k) for k in
             ("D02B05_DOCKER_ACCEPTANCE", "D02B05_ACCEPTANCE_SCRIPT",
              "D02B05_FROZEN_DIR")}
    try:
        os.environ["D02B05_DOCKER_ACCEPTANCE"] = "1"
        os.environ.pop("D02B05_ACCEPTANCE_SCRIPT", None)
        os.environ.pop("D02B05_FROZEN_DIR", None)
        with pytest.raises(AssertionError):
            _script_text()
        with pytest.raises(AssertionError):
            _frozen_dir()
        os.environ["D02B05_ACCEPTANCE_SCRIPT"] = "/nonexistent/x.ps1"
        with pytest.raises(AssertionError):
            _script_text()
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    s = _script_text()
    nodes = re.findall(r'"(tests/test_quant2_d02b05[^"]+::[^"]+)"', s)
    assert nodes, "no required nodes in script"
    assert len(nodes) == len(set(nodes))
    here = Path(__file__).parent
    actual = []
    for fname in ("test_quant2_d02b05_cross_source.py",
                  "test_quant2_d02b05_contracts.py",
                  "test_quant2_d02b05_r1.py",
                  "test_quant2_d02b05_r2.py",
                  "test_quant2_d02b05_r3.py"):
        text = (here / fname).read_text()
        for fn in re.findall(r"^def (test_b05\w+)\(", text, re.M):
            actual.append(f"tests/{fname}::{fn}")
    assert sorted(nodes) == sorted(actual), (
        set(nodes) ^ set(actual))
    m = re.search(r"exactly (\d+) required", s)
    assert m and int(m.group(1)) == len(nodes)
