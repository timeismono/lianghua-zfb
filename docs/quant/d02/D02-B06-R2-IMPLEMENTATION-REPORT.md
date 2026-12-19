# D02-B06-R2 Implementation Report

## P0-1 B05 complete evidence validation (public adapter)

`cross_source_service.validate_evidence_at_cutoff` /
`partition_evidence_at_cutoff` / `corporate_action_identity` are
the explicit public adapters over the sealed B05 internals
(`_evidence_binding_problems`, `_evidence_row_visible`,
`_evidence_partition`, `evidence_out`, `status_at_cutoff`
semantics, supersedes + governance timing). No weakened copy.
B06's DB adapter attaches `b05_validation` per evidence row at the
evaluation cutoff; `evaluate_records` fails closed when it is
absent — status strings never grant validity.
`VERIFIED_CURRENT` and `VERIFIED_HISTORICAL_PIT` are counted
separately (`valid_verification_current_logical` /
`valid_verification_historical_logical`).

The R1 conflicted-evidence positive sample is retained as a
negative regression (reason recorded in the test); the correct
positive uses B05 really generated, fully validated evidence.

## P0-2 PIT validity separation

Qualified requires PIT visibility (`available_at < cutoff`) in
every mode. Census counts future/NULL as raw storage only.
Section selection legitimacy is judged against all PIT-visible
versions; future/NULL/conflict/duplicate/ineligible claims are
excluded from qualified and fail the batch.
`audit_section_by_ids` binds actual record IDs + versions.
Summary/coverage expose stored / current-observed / PIT-visible /
quality-qualified / verified-historical / formal-eligible (0)
logical counts separately.

## P0-3 Corporate-action identity

Identity = domain + security + source + event identity, reusing
B05-R3 explicit-first / plain-join-single-explicit / weak-ambiguity
blocking. Canonical logical key per resolved group.

## P0-4 Staleness

`latest_observed_date` and `latest_qualified_date` tracked
separately; only reason-free, pending-free, PIT-visible records
refresh valid timeliness.

## P0-5 Rule consistency

One `_resolve_rule_config` path for run / coverage / section
audit. Registered config is authoritative; differing caller
config is rejected; unregistered custom rules never acquire
default semantics (coverage marks the domain BLOCKED +
`rule_not_registered`, run/section raise). API: rule
register/select + section-audit behind default-off switch, login,
operator allowlist and CSRF.

## P1

Fund >20% without verified corporate action = pending
adjudication, not qualified. Unknown unit isolates the field.
Explainable missing requires verifiable PIT evidence (ref +
`available_at < cutoff`). `expected_keys` normalized,
de-duplicated, identity-validated. `input_hash` is input-order
independent; weak identity uses content hash, never a temporary
sequence. Issue/rule/adjudication history traceability retained.

Gates retained: CROSS_SOURCE_VERIFIED=BLOCKED,
FORMAL_RESEARCH=BLOCKED, DATA_COVERAGE partial/unknown as before.
No migration change (head `0025_quant2_d02b06_quality`), frozen
specs untouched, five permanent engineering gates and R1 script
path fixes retained.
