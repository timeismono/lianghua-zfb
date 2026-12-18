# D02-B04-R1 Implementation Report

Scope: schema/acceptance-contract consistency only. No business
function, ORM model, migration, PIT/factor/quality/research gate
change. No new migration; Alembic head stays
`0023_quant2_d02b04_corp_action`.

Changes:

1. `docs/quant/d02/D02-B04-Docker-PG-Acceptance.ps1`
   - Removed erroneous `ix_q2_factor_verify_identity` index
     assertion (situation B: script error, see root-cause report).
   - Added unified `$script:SchemaContract` (37 entries) verified
     against the real PostgreSQL system catalog with exact type,
     schema, table, ordered columns, uniqueness and access method.
     Replaces the previous name-only 4-index/8-check lists with
     strictly stronger checks (17 indexes, 12 checks, 2 tables,
     2 PK, FK/UNIQUE zero-counts).
   - Required nodes 28 -> 37 (adds 9 R1 contract tests); JUnit
     expected=seen mechanism unchanged.
   - Manifest must-include lists now include migration 0021 and
     the R1 contract test file (both lists).
   - Parameters, candidate lock, isolation, cleanup, credential
     and PASS-marker logic unchanged.
2. `backend/tests/test_quant2_d02b04_r1_schema_contract.py` (new,
   9 tests): parses the script contract and reconciles it with ORM
   metadata, migration 0023 (AST) and a real PostgreSQL catalog;
   negative tests reproduce the owner-failure shape.
3. Reports: root cause, schema consistency matrix, this report,
   test report, acceptance matrix.

Docker/PowerShell in dev environment: NOT_RUN (neither available);
embedded PostgreSQL evidence is labelled as such and does not
substitute for owner Docker acceptance.
