# D02-B04-R2 Test Report

Environment: embedded PostgreSQL 16.2 via pgserver for real-PG
tests (NOT Docker), Python 3.12.3, SQLAlchemy 2.0.50.
Docker / PowerShell: NOT_RUN in this environment.

## Reproduction of owner failure (pre-fix)

Verbatim PowerShell SQL extracted from the R1 script, executed on
real PostgreSQL 16.2:

```
REPRODUCED_ERROR=(psycopg.errors.GroupingError) aggregate functions are not allowed in GROUP BY
```

Matches owner `acceptance.log:1272` exactly. Log:
`repro_original.log` in evidence pack. Intermediate failures
during R2 development (test assertion scope, /tmp filled by
embedded-PG leftovers) are retained in the working logs; the
specialist suite was re-run as a whole after cleanup.

## Specialist (B04 + R1 + R2)

```
41 passed, 1 warning in 22.89s
R2_PS_SQL_RESULTS {'server_version': '16.2',
 'create_database': 'created+verified+dropped',
 'table_count_in(present)': '2', 'table_count_in(absent)': '0',
 'contract_entries': '37', 'idle_in_transaction': '0',
 'identity_current_database': 'postgres',
 'identity_inet_server_addr': 'None'}
```

Every PowerShell SQL template (9) plus the identity helper's 2
statements was extracted from the script file and executed
verbatim; all 37 schema-contract entries (2 TABLE, 2 PK + PK
columns, 17 INDEX, 12 CHECK, 2 FKCOUNT, 2 UNIQUECOUNT) matched
the exact strings the PowerShell assertions expect.

## Backend full regression

```
467 passed, 1 warning in 295.14s   EXIT=0
```

463 baseline retained + 4 new R2 nodes; nothing deleted, skipped,
or weakened (R1 node-count assertion updated 37 -> 41 to match the
expanded required list).

## Migration / frozen spec

- Alembic heads: single head `0023_quant2_d02b04_corp_action`.
- SQLite roundtrip upgrade head -> check (no new operations) ->
  downgrade 0022 -> upgrade head -> current = 0023. Non-empty
  downgrade protection covered by specialist suite.
- A02 frozen six files: SHA256 6/6 identical to freeze record.
- Script: pure ASCII, LF SHA256
  `8f6542be256aca26362587fd31fbf9a6b3f28f8ca957fabbcf47c1f6320e0ce2`.
- `git diff --check` clean. Business/ORM/migration diff: none.
