# D02-B04-R1 Schema Consistency Matrix

Every database object the acceptance script names, reconciled
against ORM (`backend/app/models.py`), migration 0023, and a real
PostgreSQL system catalog (embedded pgserver in dev, NOT Docker;
owner Docker run re-verifies via the script contract). Automated by
`backend/tests/test_quant2_d02b04_r1_schema_contract.py`.

## Tables / PK / FK / UNIQUE

| Object | Script contract | ORM | Migration 0023 | PG catalog | Verdict |
|---|---|---|---|---|---|
| quant2_corporate_action_versions | TABLE public | yes | create_table | yes | OK |
| quant2_factor_verification_evidence | TABLE public | yes | create_table | yes | OK |
| quant2_corporate_action_versions_pkey (id) | PK | PK id | PrimaryKeyConstraint | contype p | OK |
| quant2_factor_verification_evidence_pkey (id) | PK | PK id | PrimaryKeyConstraint | contype p | OK |
| FK on both tables | FKCOUNT=0 | none | none | 0 | OK |
| UNIQUE (non-PK) on both tables | UNIQUECOUNT=0 | none | none | 0 | OK |

## Indexes (all non-unique btree, ordered columns verified)

Corporate actions: `ix_q2_corp_action_identity
(source,source_record_id,version)`, `ix_q2_corp_action_pit
(security_id,ex_date,available_at)`, plus single-column
`ix_quant2_corporate_action_versions_{code,collection_run_id,
ex_date,market,raw_payload_hash,security_id,source,
source_record_id}` — 10 total, identical in script/ORM/migration/
catalog.

Factor evidence: `ix_q2_factor_verify_pit
(security_id,factor_effective_date,verification_cutoff)`, plus
single-column `ix_quant2_factor_verification_evidence_{code,
evidence_hash,factor_effective_date,factor_version_id,market,
security_id}` — 7 total, identical in script/ORM/migration/
catalog.

`ix_q2_factor_verify_identity`: **does not exist anywhere** —
removed from script (was the sole inconsistency). PK backing
indexes (`*_pkey`, indisprimary) exist in the catalog and are
covered by the PK contract entries, not double-counted as INDEX.

## CHECK constraints (contype c, exact table verified)

Corporate actions (9): ck_q2_corp_action_{avail_d,cash_nonneg,
evidence,identity,market,rights_price_pos,status,type,
verification}. Factor evidence (3):
ck_q2_factor_verify_{formal_gate,identity,market}. Identical in
script/ORM/migration/catalog. The old script checked only 8 of 12
and did not verify owning table; the contract now checks all 12
with schema+table+type.

## Script-level consistency audit

| Item | Before R1 | After R1 | Verdict |
|---|---|---|---|
| Index assertions | 4 names, name-only via pg_indexes, 1 bogus | 17 contract INDEX, exact schema/table/columns/unique/method via pg_index | fixed |
| CHECK assertions | 8 names, count-only | 12 contract CHECK, exact schema/table/type | fixed |
| Tables | count=2 at head, 0 at 0022 | + per-table contract entries | OK |
| PK/FK/UNIQUE | not checked | contract PK + FKCOUNT/UNIQUECOUNT=0 | added |
| Alembic head | 0023 locked in param + assert + runtime | unchanged, matches migration chain single head | OK |
| Downgrade target | 0022_quant2_d02b03_stock | unchanged, matches 0023 down_revision | OK |
| Required nodes | 28, count asserted | 37 (28 + 9 R1), count + existence asserted, JUnit expected=seen | OK |
| JUnit | expected/seen + totals exact, 0 fail/err/skip | unchanged mechanism | OK |
| Manifest | git ls-tree whitelist; must-list omitted 0021 | must-lists include 0021 + R1 test file; whitelist unchanged | fixed |
| Cleanup | per-resource exit + absence verify | unchanged | OK |
| Parameters | ProjectDir/PgImage/ExpectedGitSha/ExpectedHead/ExpectedScriptSha256/PreflightOnly, fail-closed lock | unchanged; missing SHA params fail before resources (owner B03 lesson retained) | OK |
| PS syntax | Parser self-check in preflight | unchanged; dev env has no PowerShell = NOT_RUN, not faked | NOT_RUN |

No other database-object name, column, head, node, manifest,
cleanup or parameter inconsistency was found.
