# D02-B06-R3-P1 Acceptance Matrix

Baseline `753b351530f216ff4fd56b60779fa44925141b7a`; branch
`feature/d02-b06-data-quality-governance`; Alembic head
`0025_quant2_d02b06_quality` (unchanged).

| Requirement | Evidence | Result |
|---|---|---|
| Undeclared CURRENT does not block legal historical section | test_b06r3p1_historical_section_unclaimed_current_ok (B05 real HISTORICAL_PIT + CURRENT, claim historical only: PASS / eligible / exact ids) | PASS (dev) |
| FAIL section never research input | test_b06r3p1_fail_section_never_research_input (eligible=false, ids=[], qualified=0, individually_qualified retained) | PASS (dev) |
| Missing kind/reason binding + exact identity | test_b06r3p1_missing_kind_and_exact_identity (calendar≠SUSPENDED, substring subject, forged hash) | PASS (dev) |
| Calendar effective version; UNKNOWN/QUARANTINED/REJECTED/future rejected | test_b06r3p1_calendar_superseded_and_invalid | PASS (dev) |
| COLLECTION_FAILED exact domain/subject/date failed run | test_b06r3p1_collection_failed_exact_run (dividend run / succeeded run / wrong domain rejected) | PASS (dev) |
| NOT_LISTED disclosed-only; SUSPENDED/NOT_DISCLOSED unsupported→UNKNOWN | test_b06r3p1_not_listed_and_unsupported_reasons | PASS (dev) |
| Dividend effective version + numeric correspondence; F.1 INVALID isolation | test_b06r3p1_dividend_effective_version_and_numeric | PASS (dev) |
| Corporate action IMPLEMENTED-only + numeric correspondence | test_b06r3p1_corp_implemented_and_numeric (CANCELLED, token amount) | PASS (dev) |
| Pure explanation semantics | test_b06r3p1_pure_explanation_semantics | PASS (dev) |
| Script nodes exact | test_b06r3p1_script_nodes_include_r3p1_and_count; RequiredNodes=86 | PASS (dev) |
| Retained nodes | 642 prior backend + 10 R3-P1; 76 prior B06 + 10 = 86 required | see test report |
| Frozen A02 spec | raw Git blob SHA256 6/6 | PASS |
| Schema contract | 29 entries unchanged | PASS |
| CROSS_SOURCE_VERIFIED_GATE | unchanged | BLOCKED |
| FORMAL_RESEARCH_GATE | unchanged | BLOCKED |
| Docker PostgreSQL (owner Windows) | after final independent review | NOT_RUN |

No main merge, no B07, no frozen-spec change, no migration change.
