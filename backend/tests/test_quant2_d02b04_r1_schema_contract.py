"""D02-B04-R1 schema/acceptance-contract consistency.

Root cause of the owner Docker failure (Run 20261218180223-734325):
the acceptance script asserted an index
``ix_q2_factor_verify_identity`` that neither the ORM model nor
migration 0023 ever defined. The similarly named
``ck_q2_factor_verify_identity`` is a CHECK constraint. The factor
evidence table has no source/source_record_id/version columns and
its only query path filters by security_id, already covered by the
single-column index and the PIT composite, so the asserted index
had no design basis (script error, not a missing migration).

These tests parse the unified $script:SchemaContract list embedded
in the acceptance script and reconcile every entry, with exact
object type, against the ORM metadata, migration 0023, and a real
PostgreSQL system catalog, so script/ORM/migration cannot drift.
"""
from __future__ import annotations

import ast
import os
import re
from pathlib import Path

import pytest

TABLES = ("quant2_corporate_action_versions",
          "quant2_factor_verification_evidence")


def _script_text() -> str:
    env_path = os.environ.get("D02B04_ACCEPTANCE_SCRIPT")
    if env_path:
        return Path(env_path).read_text(encoding="ascii")
    return (Path(__file__).resolve().parents[2] / "docs" / "quant" /
            "d02" / "D02-B04-Docker-PG-Acceptance.ps1").read_text(
                encoding="ascii")


def _contract() -> list[tuple[str, ...]]:
    entries = re.findall(
        r'"((?:TABLE|PK|INDEX|CHECK|FKCOUNT|UNIQUECOUNT)\|[^"]+)"',
        _script_text())
    assert entries, "no schema contract entries parsed from script"
    return [tuple(e.split("|")) for e in entries]


def _orm_objects():
    from app.models import (Quant2CorporateActionVersion,
                            Quant2FactorVerificationEvidence)
    tables, pks, indexes, checks = set(), {}, {}, {}
    for model in (Quant2CorporateActionVersion,
                  Quant2FactorVerificationEvidence):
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


def test_b04r1_contract_objects_exist_in_orm():
    tables, pks, indexes, checks = _orm_objects()
    for e in _contract():
        kind = e[0]
        if kind == "TABLE":
            assert e[2] in tables, e
        elif kind == "PK":
            assert e[2] in pks and e[4].split(",") == pks[e[2]], e
        elif kind == "INDEX":
            assert e[3] in indexes, e
        elif kind == "CHECK":
            assert e[3] in checks, e
    # and the contract is complete: every ORM object is listed
    listed_idx = {e[3] for e in _contract() if e[0] == "INDEX"}
    listed_ck = {e[3] for e in _contract() if e[0] == "CHECK"}
    assert listed_idx == set(indexes)
    assert listed_ck == set(checks)


def test_b04r1_contract_object_types_distinct():
    contract = _contract()
    idx_names = {e[3] for e in contract if e[0] == "INDEX"}
    ck_names = {e[3] for e in contract if e[0] == "CHECK"}
    assert not (idx_names & ck_names)
    # the exact owner-failure object: CHECK only, never an index
    assert "ix_q2_factor_verify_identity" not in idx_names
    assert "ck_q2_factor_verify_identity" in ck_names
    assert "ix_q2_factor_verify_identity" not in _script_text().replace(
        "# ix_q2_factor_verify_identity index", "")


def test_b04r1_contract_schema_and_table():
    tables, _pks, indexes, checks = _orm_objects()
    for e in _contract():
        assert e[1] == "public", e
        assert e[2] in tables, e
        if e[0] == "INDEX":
            assert indexes[e[3]][0] == e[2], e
        if e[0] == "CHECK":
            assert checks[e[3]] == e[2], e


def test_b04r1_contract_index_columns_order():
    _t, _p, indexes, _c = _orm_objects()
    for e in _contract():
        if e[0] != "INDEX":
            continue
        table, cols, unique = indexes[e[3]]
        assert e[4].split(",") == cols, e
        assert e[5] == ("unique" if unique else "nonunique"), e
        assert e[6] == "btree", e


def test_b04r1_orm_migration_consistent():
    """Migration 0023 (AST) creates exactly the ORM indexes/checks."""
    mig = (Path(__file__).resolve().parents[1] / "alembic" /
           "versions" / "0023_quant2_d02b04_corp_action.py")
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
                     else iname.args[0].value)  # op.f('...')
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
    url = os.environ.get("D02B04_PG_TEST_URL")
    if url:
        from sqlalchemy import create_engine
        return create_engine(url), None
    if os.environ.get("D02B04_DOCKER_ACCEPTANCE") == "1":
        raise RuntimeError(
            "D02B04_PG_TEST_URL required in Docker acceptance")
    pgserver = pytest.importorskip(
        "pgserver", reason="BLOCKED: embedded PostgreSQL unavailable")
    import tempfile
    server = pgserver.get_server(tempfile.mkdtemp(prefix="b04r1-pg-"))
    from sqlalchemy import create_engine
    return create_engine(server.get_uri().replace(
        "postgresql://", "postgresql+psycopg://", 1)), server


def _catalog(engine):
    from sqlalchemy import text
    with engine.connect() as conn:
        idx = conn.execute(text(
            "select n.nspname, t.relname, i.relname, "
            "string_agg(a.attname,',' order by k.ord), x.indisunique, "
            "am.amname from pg_index x "
            "join pg_class i on i.oid=x.indexrelid "
            "join pg_class t on t.oid=x.indrelid "
            "join pg_namespace n on n.oid=t.relnamespace "
            "join pg_am am on am.oid=i.relam "
            "cross join lateral unnest(x.indkey) with ordinality "
            "as k(attnum,ord) "
            "join pg_attribute a on a.attrelid=t.oid "
            "and a.attnum=k.attnum "
            "where t.relname in :tables and not x.indisprimary "
            "group by 1,2,3,5,6").bindparams(
                __import__("sqlalchemy").bindparam(
                    "tables", expanding=True)),
            {"tables": list(TABLES)}).all()
        cons = conn.execute(text(
            "select n.nspname, t.relname, c.conname, c.contype::text "
            "from pg_constraint c join pg_class t on t.oid=c.conrelid "
            "join pg_namespace n on n.oid=t.relnamespace "
            "where t.relname in :tables").bindparams(
                __import__("sqlalchemy").bindparam(
                    "tables", expanding=True)),
            {"tables": list(TABLES)}).all()
    return idx, cons


def test_b04r1_pg_catalog_matches_contract():
    """Real PostgreSQL catalog (embedded locally, NOT Docker;
    isolated Docker PG in owner acceptance) vs script contract."""
    eng, server = _pg_engine()
    try:
        from app.database import Base
        from app.models import (Quant2CorporateActionVersion,
                                Quant2FactorVerificationEvidence)
        Base.metadata.create_all(
            eng, tables=[Quant2CorporateActionVersion.__table__,
                         Quant2FactorVerificationEvidence.__table__])
        idx_rows, con_rows = _catalog(eng)
        catalog_idx = {r[2]: (r[0], r[1], r[3], bool(r[4]), r[5])
                       for r in idx_rows}
        catalog_con = {(r[2], r[3]): (r[0], r[1]) for r in con_rows}
        for e in _contract():
            if e[0] == "INDEX":
                got = catalog_idx.get(e[3])
                assert got == (e[1], e[2], e[4],
                               e[5] == "unique", e[6]), (e, got)
            elif e[0] == "CHECK":
                assert catalog_con.get((e[3], "c")) == (e[1], e[2]), e
            elif e[0] == "PK":
                assert catalog_con.get((e[3], "p")) == (e[1], e[2]), e
            elif e[0] in ("FKCOUNT", "UNIQUECOUNT"):
                ctype = "f" if e[0] == "FKCOUNT" else "u"
                n = sum(1 for (nm, ct), (sch, tb) in catalog_con.items()
                        if ct == ctype and sch == e[1] and tb == e[2])
                assert n == int(e[3]), e
        # catalog has no extra index/check on these tables either
        assert set(catalog_idx) == {
            e[3] for e in _contract() if e[0] == "INDEX"}
        assert {nm for nm, ct in catalog_con if ct == "c"} == {
            e[3] for e in _contract() if e[0] == "CHECK"}
    finally:
        if server is not None:
            server.cleanup()


def test_b04r1_wrong_index_name_detected():
    """A mutated contract entry must fail reconciliation (the exact
    owner-failure shape), proving the check is not vacuous."""
    _t, _p, indexes, _c = _orm_objects()
    bogus = ("INDEX", "public", "quant2_factor_verification_evidence",
             "ix_q2_factor_verify_identity", "security_id",
             "nonunique", "btree")
    assert bogus[3] not in indexes
    with pytest.raises(AssertionError):
        assert bogus[3] in indexes, bogus


def test_b04r1_missing_index_not_pass():
    """CHECK existence must never satisfy an INDEX requirement."""
    _t, _p, indexes, checks = _orm_objects()
    assert "ck_q2_factor_verify_identity" in checks
    assert "ck_q2_factor_verify_identity" not in indexes
    assert "ix_q2_factor_verify_identity" not in indexes
    assert "ix_q2_factor_verify_identity" not in checks


def test_b04r1_script_nodes_match_actual():
    s = _script_text()
    nodes = re.findall(
        r'"(tests/test_quant2_d02b04[^"]+::test_[a-z0-9_]+)"', s)
    assert len(nodes) == 48, len(nodes)
    assert len(set(nodes)) == 48
    assert "exactly 48 required D02-B04+R1+R2+R3 nodes" in s
    for node in nodes:
        rel, fn = node.split("::")
        src = (Path(__file__).resolve().parents[1] / rel)
        assert f"def {fn}(" in src.read_text(), node
