# D02-B06-R3 Acceptance Matrix

Baseline `dcf4a5d81c5dd34ddc2aaa870d4c57550b4d5bf9`, head
`0025_quant2_d02b06_quality`. R2 nodes retained: 631 backend /
65 B06 required; R3 adds 11 B06 nodes (76 required).

| Item | Requirement | Implementation | Regression |
|---|---|---|---|
| P0-1 | Invalid evidence excluded before aggregation; no effect on valid/conflict/supersedes | B05 partition semantics in `evaluate_records`; `invalid_evidence_excluded` | `test_b06r3_valid_historical_plus_later_invalid_evidence` (B05-generated + forged superseding row; agrees with `status_at_cutoff`) |
| P0-1 | CURRENT vs HISTORICAL_PIT separate, no mutual overwrite | Scope-independent selection; separate logical counts | `test_b06r3_same_identity_current_and_historical_coexist` |
| P0-2 | Storage / PIT-visible / PIT-qualified separate; PIT filter before selection; future/NULL never cover history | Census selection on PIT-visible pool | `test_b06r3_census_pit_agree_future_revision_ignored` |
| P0-3 | Backfill not historical-qualified | Section ineligibility reason | `test_b06r3_backfill_section_rejected` |
| P0-3 | CURRENT cannot satisfy historical section | Section effective-status gate | `test_b06r3_current_evidence_section_rejected_historical_ok` |
| P0-3 | Duplicate IDs rejected; unknown IDs hashed; rejection reasons; unified qualified/leakage/issue/batch; failed batch not research input | `audit_claims` in evaluation + hash; `research_input_eligible` | `test_b06r3_duplicate_unknown_ids_rejected_and_hashed` |
| P0-4 | No boolean/free-text anomaly clearing; real identity/date/PIT evidence; else PENDING | `_explanation_valid` + DB row lookup (dividend / corporate action) | `test_b06r3_fund_anomaly_boolean_vs_real_dividend` |
| P0-4 | Missing reasons need verifiable calendar/suspension/disclosure/collection evidence | Structured evidence + DB existence verification in `run_quality` | `test_b06r3_missing_reason_fictitious_vs_real_calendar` |
| P0-5 | Determinism; metadata conflict; hash covers full declaration | Metadata fingerprint conflict; content-derived ordering; claims in hash | `test_b06r3_metadata_conflict_order_independent` |
| Combo | API / service / coverage / persisted audit consistency | Same evaluation path | `test_b06r3_api_service_coverage_persisted_consistent` |
| Contract | Script nodes/manifests include R3 | 76 required nodes, file lists updated | `test_b06r3_script_nodes_include_r3_and_count` |

Gates: SCHEMA_CONTRACT (29, unchanged), SQL_EXECUTION_CONSISTENCY,
FROZEN_BINARY_INTEGRITY (6/6), WINDOWS_PREFLIGHT,
EVIDENCE_AND_CLEANUP retained. Docker PostgreSQL: NOT_RUN in the
development environment; owner Windows acceptance only after
independent review passes. CROSS_SOURCE_VERIFIED=BLOCKED,
FORMAL_RESEARCH=BLOCKED.
