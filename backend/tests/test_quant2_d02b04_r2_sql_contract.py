"""D02-B04-R2: PowerShell acceptance SQL == verified SQL.

Owner failure Run 20261218214323-412607, acceptance.log:1272:
``ERROR: aggregate functions are not allowed in GROUP BY`` on the
first index contract query. Root cause: the PowerShell script
concatenated the whole catalog row into ONE select column and then
grouped positionally (``group by 1,2,3,5,6``); position 1 was the
concatenated expression containing ``string_agg``. The R1 Python
catalog test selected separate columns, where the same positional
GROUP BY is legal, so development verification never executed the
SQL the owner actually ran.

Permanent fix: every SQL statement the script sends to PostgreSQL
lives verbatim in its ``$script:SqlTemplates`` table. These tests
extract those exact strings from the script file and execute them
on a real PostgreSQL (embedded locally, NOT Docker; the isolated
Docker PostgreSQL in owner acceptance), comparing each output with
the value the PowerShell assertions expect. No functionally-similar
rewrite is accepted as a substitute.
"""
from __future__ import annotations

import re
import shutil

import pytest

from tests.test_quant2_d02b04_r1_schema_contract import (
    TABLES, _contract, _pg_engine, _script_text)

EXPECTED_TEMPLATES = {
    "server_version", "create_database", "table_count_in",
    "table_exists", "index_exact", "constraint_exact", "pk_columns",
    "constraint_count", "idle_in_transaction",
}

# The exact SQL the owner ran (first INDEX entry substituted),
# preserved only to prove the failure reproduces and stays rejected.
ORIGINAL_BROKEN_INDEX_SQL = (
    "select n.nspname||'|'||t.relname||'|'||i.relname||'|'||"
    "string_agg(a.attname,',' order by k.ord)||'|'||"
    "case when x.indisunique then 'unique' else 'nonunique' end||"
    "'|'||am.amname from pg_index x "
    "join pg_class i on i.oid=x.indexrelid "
    "join pg_class t on t.oid=x.indrelid "
    "join pg_namespace n on n.oid=t.relnamespace "
    "join pg_am am on am.oid=i.relam "
    "cross join lateral unnest(x.indkey) with ordinality "
    "as k(attnum,ord) "
    "join pg_attribute a on a.attrelid=t.oid and a.attnum=k.attnum "
    "where i.relname='ix_q2_corp_action_identity' "
    "group by 1,2,3,5,6")


def _templates() -> dict[str, str]:
    s = _script_text()
    block = re.search(r"\$script:SqlTemplates = @\{(.*?)\n\}", s, re.S)
    assert block, "SqlTemplates table not found in acceptance script"
    pairs = re.findall(r'"([a-z_]+)" = "([^"]*)"', block.group(1))
    assert pairs, "no SQL templates parsed"
    return dict(pairs)


def _fill(sql: str, **kw) -> str:
    for key, value in kw.items():
        sql = sql.replace(f"__{key}__", str(value))
    assert not re.search(r"__[A-Z]+__", sql), sql
    return sql


def _setup_tables(eng):
    from app.database import Base
    from app.models import (Quant2CorporateActionVersion,
                            Quant2FactorVerificationEvidence)
    Base.metadata.create_all(
        eng, tables=[Quant2CorporateActionVersion.__table__,
                     Quant2FactorVerificationEvidence.__table__])


def test_b04r2_ps_sql_templates_single_source():
    """All acceptance SQL is in the template table; no inline SQL
    at call sites, no positional GROUP BY anywhere in templates."""
    s = _script_text()
    templates = _templates()
    assert set(templates) == EXPECTED_TEMPLATES
    for name, sql in templates.items():
        assert not re.search(r"group by\s+\d", sql, re.I), (name, sql)
    assert ("group by n.nspname, t.relname, i.relname, "
            "x.indisunique, am.amname") in templates["index_exact"]
    # Every Iso-Sql call site goes through Get-Sql (directly or via
    # a $sql variable assigned from Get-Sql); no literal SQL there.
    for line in s.splitlines():
        if "Iso-Sql" in line and "function Iso-Sql" not in line:
            assert "Get-Sql" in line or "$sql" in line, line
            assert "select " not in line.lower(), line
    for line in s.splitlines():
        if re.search(r"\$sql\s*=", line):
            # Get-Sql's own template lookup, or a Get-Sql call site.
            assert ("Get-Sql" in line
                    or "$script:SqlTemplates[$Name]" in line
                    or "$sql.Replace(" in line), line
    # The only other SQL in the script is the identity helper's two
    # statements, extracted and executed in the test below.
    selects = [ln for ln in s.splitlines()
               if "select " in ln.lower()
               and not ln.lstrip().startswith("#")]
    template_lines = [ln for ln in selects if '" = "select' in ln]
    helper_lines = [ln for ln in selects if "sa.text(" in ln]
    assert len(selects) == len(template_lines) + len(helper_lines), \
        selects
    assert len(helper_lines) == 2


def test_b04r2_original_positional_groupby_reproduced():
    """The owner's exact failing SQL still fails on real PG with
    the logged error; the fixed template is not that SQL."""
    eng, server = _pg_engine()
    try:
        _setup_tables(eng)
        from sqlalchemy import text
        with eng.connect() as conn:
            with pytest.raises(Exception) as exc:
                conn.execute(text(ORIGINAL_BROKEN_INDEX_SQL)).all()
            conn.rollback()
        assert ("aggregate functions are not allowed in GROUP BY"
                in str(exc.value))
        fixed = _fill(_templates()["index_exact"],
                      OBJECT="ix_q2_corp_action_identity")
        assert fixed != ORIGINAL_BROKEN_INDEX_SQL
        assert "group by 1" not in fixed
    finally:
        eng.dispose()
        if server is not None:
            server.cleanup()
            shutil.rmtree(server.pgdata, ignore_errors=True)


def test_b04r2_all_ps_sql_executed_matches_expected():
    """Execute EVERY PowerShell template verbatim (tokens filled
    exactly as Get-Sql fills them) on real PostgreSQL and compare
    each output with the PowerShell assertion's expected value."""
    eng, server = _pg_engine()
    try:
        _setup_tables(eng)
        from sqlalchemy import text
        t = _templates()
        results = {}

        def scalar(sql):
            with eng.connect() as conn:
                row = conn.execute(text(sql)).first()
                conn.rollback()
            return "" if row is None else str(row[0])

        # server_version: PS asserts ^1[5-9]\.
        got = scalar(t["server_version"])
        results["server_version"] = got
        assert re.match(r"^1[5-9]\.", got), got

        # create_database: PS creates its two isolated databases.
        probe = "d02b04_r2_probe_db"
        with eng.connect().execution_options(
                isolation_level="AUTOCOMMIT") as conn:
            conn.execute(text(
                f"DROP DATABASE IF EXISTS {probe} WITH (FORCE)"))
            conn.execute(text(_fill(t["create_database"], DB=probe)))
            exists = conn.execute(text(
                "select count(*) from pg_database "
                f"where datname='{probe}'")).scalar()
            assert str(exists) == "1"
            conn.execute(text(
                f"DROP DATABASE {probe} WITH (FORCE)"))
        results["create_database"] = "created+verified+dropped"

        # table_count_in: PS asserts "0" at 0022/after downgrade;
        # same SQL here (tables exist) must return "2", and "0"
        # for absent tables, proving the asserted shape.
        tables_sql = ("('quant2_corporate_action_versions',"
                      "'quant2_factor_verification_evidence')")
        got = scalar(_fill(t["table_count_in"], TABLES=tables_sql))
        results["table_count_in(present)"] = got
        assert got == "2", got
        got = scalar(_fill(t["table_count_in"],
                           TABLES="('d02b04_no_such_table')"))
        results["table_count_in(absent)"] = got
        assert got == "0", got

        # Contract entries: exact PS expected strings.
        for e in _contract():
            kind = e[0]
            if kind == "TABLE":
                got = scalar(_fill(t["table_exists"],
                                   SCHEMA=e[1], TABLE=e[2]))
                assert got == "1", (e, got)
            elif kind == "INDEX":
                got = scalar(_fill(t["index_exact"], OBJECT=e[3]))
                want = "|".join(e[1:7])
                assert got == want, (e, got, want)
            elif kind in ("CHECK", "PK"):
                ctype = "c" if kind == "CHECK" else "p"
                got = scalar(_fill(t["constraint_exact"],
                                   OBJECT=e[3], CTYPE=ctype))
                assert got == "|".join(e[1:4]), (e, got)
                if kind == "PK":
                    got = scalar(_fill(t["pk_columns"], OBJECT=e[3]))
                    assert got == e[4], (e, got)
            elif kind in ("FKCOUNT", "UNIQUECOUNT"):
                ctype = "f" if kind == "FKCOUNT" else "u"
                got = scalar(_fill(t["constraint_count"],
                                   SCHEMA=e[1], TABLE=e[2],
                                   CTYPE=ctype))
                assert got == e[3], (e, got)
        results["contract_entries"] = str(len(_contract()))

        # idle_in_transaction: PS asserts "0" on its isolated
        # instance after tests; here the value must at least be a
        # well-formed count from the verbatim SQL.
        got = scalar(t["idle_in_transaction"])
        results["idle_in_transaction"] = got
        assert got.isdigit(), got

        # Identity helper SQL, extracted verbatim from the script.
        helper_sql = re.findall(r'sa\.text\("([^"]+)"\)',
                                _script_text())
        assert helper_sql == ["select current_database()",
                              "select inet_server_addr()"]
        db = scalar(helper_sql[0])
        assert db, db
        results["identity_current_database"] = db
        with eng.connect() as conn:
            addr = conn.execute(text(helper_sql[1])).scalar()
            conn.rollback()
        # PS helper requires non-null (TCP) in Docker; embedded
        # socket connections may legitimately return NULL here.
        results["identity_inet_server_addr"] = str(addr)
        print("R2_PS_SQL_RESULTS", results)
    finally:
        eng.dispose()
        if server is not None:
            server.cleanup()
            shutil.rmtree(server.pgdata, ignore_errors=True)


def test_b04r2_script_nodes_match_actual():
    s = _script_text()
    nodes = re.findall(
        r'"(tests/test_quant2_d02b04[^"]+::test_[a-z0-9_]+)"', s)
    assert len(nodes) == 48, len(nodes)
    assert len(set(nodes)) == 48
    assert "exactly 48 required D02-B04+R1+R2+R3 nodes" in s
    from pathlib import Path
    for node in nodes:
        rel, fn = node.split("::")
        src = Path(__file__).resolve().parents[1] / rel
        assert f"def {fn}(" in src.read_text(), node
