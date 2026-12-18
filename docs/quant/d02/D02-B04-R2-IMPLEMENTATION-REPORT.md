# D02-B04-R2 Implementation Report — Verbatim Acceptance SQL

## Owner failure (confirmed from original log, not speculation)

- Run ID: `20261218214323-412607`
- `acceptance.log:1272`: `ERROR: aggregate functions are not allowed in GROUP BY`
- Line 1273 pointed at the `string_agg` expression.
- Migration roundtrip, Alembic check, both tables, both PKs and PK
  columns passed; the first INDEX contract query failed; isolated
  cleanup passed. Candidate was `e98739d` (R1).

## Root cause

The PowerShell index query concatenated the whole catalog row into
ONE select column
(`nspname||'|'||relname||...||string_agg(...)||...`) and then used
positional `group by 1,2,3,5,6`. Positional GROUP BY references
select-list expressions, so position 1 was the concatenated
expression containing `string_agg` — an aggregate in GROUP BY,
which PostgreSQL rejects.

The R1 Python catalog test selected separate columns
(`nspname, relname, relname, string_agg(...), indisunique, amname`),
where `group by 1,2,3,5,6` is legal. Development therefore verified
a functionally similar but textually different SQL statement and
never executed the SQL the owner actually ran. That divergence —
not the owner Docker environment — caused the failure.

## Reproduction (before any fix)

The exact PowerShell SQL string was extracted from the R1 script by
evaluating its string concatenation with the first INDEX entry
(`ix_q2_corp_action_identity`) and executed verbatim on a real
PostgreSQL 16.2 (embedded pgserver, NOT Docker) with the two B04
tables created:

```
PS_SQL_VERBATIM: select n.nspname||'|'||...||string_agg(a.attname,',' order by k.ord)||... where i.relname='ix_q2_corp_action_identity' group by 1,2,3,5,6
server_version=16.2
REPRODUCED_ERROR=(psycopg.errors.GroupingError) aggregate functions are not allowed in GROUP BY
```

Identical error to the owner log. Full log in the evidence pack
(`repro_original.log`).

## Fix

1. `index_exact` groups by explicit column names:
   `group by n.nspname, t.relname, i.relname, x.indisunique, am.amname`.
2. ALL SQL the script sends to PostgreSQL now lives verbatim in one
   `$script:SqlTemplates` table (9 templates: server_version,
   create_database, table_count_in, table_exists, index_exact,
   constraint_exact, pk_columns, constraint_count,
   idle_in_transaction). Call sites only substitute `__TOKEN__`
   placeholders via `Get-Sql`, which throws on unknown template or
   unsubstituted token. No inline SQL remains at call sites.
3. Permanent regression
   (`backend/tests/test_quant2_d02b04_r2_sql_contract.py`, 4 nodes,
   required-node list 37 -> 41):
   - templates are the single source; no positional GROUP BY; no
     inline SQL outside templates + the identity helper;
   - the owner's original broken SQL still reproduces the exact
     error on real PostgreSQL;
   - EVERY template is extracted from the script file, filled
     exactly as `Get-Sql` fills it, executed on real PostgreSQL,
     and each output compared with the PowerShell assertion's
     expected value (all 37 schema-contract entries included);
     the identity helper's two statements are likewise extracted
     verbatim and executed;
   - required-node list matches actual test functions.

## Audit of other acceptance logic for similar divergence

- Every `select` in the script is now either a template (7) or the
  identity helper (2); both classes are executed verbatim in tests.
- `pk_columns` also uses `string_agg` but has no GROUP BY (single
  aggregate row) — executed verbatim, output compared.
- `constraint_exact` / `constraint_count` use `contype::text`
  (the D01.2 contype lesson) — executed verbatim.
- No other positional GROUP BY / ORDER BY, HAVING, UNION, or
  aggregate-in-expression constructs exist in the script.
- Docker inspect `--format` templates and manifest/JUnit/cleanup
  logic are not SQL; they were exercised on the owner PC in the
  failing run up to the index query (preflight, build, manifest,
  identity, migration roundtrip, table/PK contract entries) and
  cleanup verified. They remain NOT_RUN in this environment.
- State-dependent expectations are explicit: `table_count_in`
  asserts "0" in the script at 0022/after downgrade; the test
  executes the same SQL with tables present ("2") and absent
  ("0"). `idle_in_transaction` asserts "0" on the isolated
  instance; the test verifies a well-formed count from the
  verbatim SQL (observed "0"). Identity `inet_server_addr()` must
  be non-null over TCP in Docker; embedded socket returns NULL
  locally, recorded as such.

## Scope / gates preserved

Business code, ORM, migrations: zero changes. Alembic head stays
`0023_quant2_d02b04_corp_action`. No PIT, factor-verification,
data-quality, or formal-research gate was relaxed. DATA_COVERAGE
PARTIAL, CROSS_SOURCE BLOCKED, AUTHORITATIVE_CALENDAR UNKNOWN,
FACTOR_HISTORICAL_PIT / FORMAL_RESEARCH BLOCKED remain.
Docker/PowerShell in this environment: NOT_RUN (no Docker, no
PowerShell); embedded PostgreSQL is not Docker acceptance.
