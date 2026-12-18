# D02-B04-R1 Root Cause Report

Date: 2026-12-18. Candidate under failure:
`ea642a7cef35a0379e225ce14f3b1e820016e4e6`,
branch `feature/d02-b04-corporate-action-foundation`.
Owner run: `20261218180223-734325`.

## Original failure evidence (owner terminal, as reported)

```text
D02B04_DOCKER_POSTGRESQL_ACCEPTANCE_FAIL
failure=ASSERT FAILED: ix_q2_factor_verify_identity is an index
ACCEPTANCE EXIT CODE: 1
```

The owner stopped acceptance. This is not attributed to the owner
Docker environment: the defect reproduces statically from the
candidate tree alone (below).

## Finding: situation B — acceptance-script error, no missing index

The script asserted four indexes; migration
`0023_quant2_d02b04_corp_action.py` creates three of them. The
fourth, `ix_q2_factor_verify_identity`, exists in neither the ORM
model (`Quant2FactorVerificationEvidence.__table_args__` in
`backend/app/models.py`) nor migration 0023, and no design document
requires it. `ck_q2_factor_verify_identity` is a CHECK constraint
(`security_id = market || ':' || code`) in both ORM and migration.

Why the asserted index has no business/query basis:

1. The corporate-action table has an identity index
   `ix_q2_corp_action_identity (source, source_record_id, version)`
   because event versions are deduplicated/replayed by source
   identity. The factor-evidence table has **no**
   `source`/`source_record_id`/`version` columns at all, so an
   analogous identity index cannot even be defined over the same
   key.
2. The only factor-evidence query path
   (`corporate_action_service.verification_evidence`) filters by
   `security_id` and orders by `created_at, id`; coverage counts
   scan the table. `security_id` is already covered by
   `ix_quant2_factor_verification_evidence_security_id` and by the
   leading column of `ix_q2_factor_verify_pit
   (security_id, factor_effective_date, verification_cutoff)`.
   No query filters by `evidence_hash` or `factor_version_id`
   either, and both already have single-column indexes.
3. Creating the index anyway would be a redundant index with no
   design basis, explicitly prohibited by the R1 brief.

Root cause: when the B04 acceptance script was assembled (reusing
the proven D01.2/D02-A/B01/B02/B03 mechanisms), its hand-written
object list was extended by symmetry with the corporate-action
table ("pit + identity" for both tables) without reconciling the
list against the ORM model or migration. The script's CHECK list
already contained `ck_q2_factor_verify_identity`, so the same
identity concept was double-counted, once with the wrong type.

## Why 28 specialist tests, 454 backend tests and alembic check passed

- `alembic check` compares ORM metadata against the migrated
  database. ORM and migration agree exactly (verified again in R1
  by AST reconciliation), so it correctly reported no drift. It
  has no knowledge of the PowerShell script's object list.
- The 28 specialist tests exercised service behaviour, PIT rules,
  migration roundtrip/non-empty downgrade, real PG constraints
  (CHECK enforcement) and a script-static test
  (`test_b04_script_nodes_and_head`) that only checked the head
  string, PASS marker, env var name and node count. No test parsed
  the script's database-object assertions, so the one place the
  wrong name lived was never executed outside the owner Docker run.
- The 454 backend tests likewise never execute the PowerShell
  script (no PowerShell in the dev environment; the script is
  NOT_RUN here by design). The schema-object assertions only run
  inside the owner Docker acceptance, which is exactly where the
  failure surfaced.

In short: three artifacts (ORM, migration, database) were
consistent; the fourth (script object list) was maintained by hand
with no automated reconciliation. R1 removes that class of drift
instead of only deleting the wrong name.

## Fix (situation B, with strengthened contract)

- Removed the erroneous `ix_q2_factor_verify_identity` index
  assertion. No assertion was weakened: the replacement contract
  verifies strictly more objects with exact types (see matrix).
- The script now embeds one unified `$script:SchemaContract` list
  (37 entries: 2 TABLE, 2 PK, 17 INDEX with ordered columns /
  uniqueness / btree, 12 CHECK, 2 FKCOUNT=0, 2 UNIQUECOUNT=0) and
  verifies each against the real PostgreSQL system catalog
  (`pg_index`/`pg_constraint`/`information_schema`) with exact
  schema, table, name, type and column order. A CHECK can never
  satisfy an INDEX entry.
- `ck_q2_factor_verify_identity` remains verified, as CHECK.
- New tests (`test_quant2_d02b04_r1_schema_contract.py`, 9 nodes)
  parse the script contract and reconcile it with ORM metadata,
  migration 0023 (AST) and a real PostgreSQL catalog, including
  negative tests reproducing the exact owner-failure shape.
- Also fixed during the expanded audit: the manifest must-include
  lists omitted migration 0021 and (now) the R1 test file; both
  lists now include them. No other object/name/head/node/manifest/
  cleanup/parameter inconsistency was found (see matrix).

No business code, ORM model, or migration was changed. No new
migration. Alembic head remains `0023_quant2_d02b04_corp_action`.
