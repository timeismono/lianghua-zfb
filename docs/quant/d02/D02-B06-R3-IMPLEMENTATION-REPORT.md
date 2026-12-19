# D02-B06-R3 Implementation Report

Baseline: `dcf4a5d81c5dd34ddc2aaa870d4c57550b4d5bf9`
Branch: `feature/d02-b06-data-quality-governance`
Alembic head: `0025_quant2_d02b06_quality` (unchanged, single head)
Independent verdict addressed: D02-B06-R2 = PARTIAL. No business
function expansion, no migration change, frozen A02 spec untouched,
sealed B05 verification semantics reused, not modified.

## P0-1 B05 evidence aggregation consistency

`evaluate_records` no longer applies generic latest-version
selection to `cross_source_evidence`. It follows the sealed B05
partition semantics via `validate_evidence_at_cutoff` (binding of
every record/version/hash/basis/PIT, lineage, B04 proof, manifest +
evidence hash, supersedes and governance timing):

- Binding-invalid or PIT-invisible evidence is excluded **before**
  aggregation (`invalid_evidence_excluded`), so it cannot cover
  valid evidence, create/erase a conflict, or supersede anything.
- Only B05's own effective `SUPERSEDED` verdict retires a row
  (`evidence_superseded_versions`).
- `VERIFIED_CURRENT` and `VERIFIED_HISTORICAL_PIT` for the same
  business identity are independent scopes: both stay selected and
  are counted separately; neither overwrites the other.
- B06 counts agree with B05 `status_at_cutoff` effective results
  (asserted in combination tests with B05-generated evidence).

## P0-2 PIT / census separation

Version selection now runs on the PIT-visible pool
(`available_at < cutoff`, strict) in census mode exactly as in pit
mode. Future and NULL-`available_at` rows count only as raw storage
(`raw_rows`, `stored_logical`, `future_versions`,
`null_available_versions`); they cannot cover the historical valid
version or change historical coverage, missing, or timeliness.
Census and PIT therefore agree on the historical qualified set at
the same cutoff/rule/data. Storage, PIT-visible and PIT-qualified
counts remain separate summary fields.

## P0-3 Research-section audit closure

`audit_section_by_ids` declarations (complete claimed ID list,
duplicates, unknown IDs) enter `evaluate_records` and its
`input_hash` directly — nothing is patched on afterwards.

- `BACKFILL_UNVERIFIED` claimed into a historical section is
  ineligible, never qualified.
- `VERIFIED_CURRENT` evidence cannot satisfy a historical section;
  only `VERIFIED_HISTORICAL_PIT` can.
- Duplicate claimed record IDs are rejected; unknown IDs are
  classified with an explicit rejection reason and change the hash.
- Every rejected record carries `rejection_reasons` in
  classifications; `qualified`, `leakage`, `issue_counts` and
  `batch_failed` share one computation.
- A failed batch counts **zero** qualified and exposes
  `research_input_eligible=false` / `research_input_record_ids=[]`:
  it can never enter research computation. Per-record would-be
  qualification remains visible as `individually_qualified`.

## P0-4 Real anomaly-explanation evidence

Boolean flags and free-text references in `detail` no longer clear
any anomaly. An explanation must be a structured object bound to
subject, business date and PIT cutoff with basis A/B,
`VERIFIED` status, source, source record id and raw payload hash.
The DB adapter attaches it only after finding the real matching
row: a fund dividend (fund + ex-date, cash/split, PIT-visible) or a
verified corporate action (security + ex-date, PIT-visible).
Wrong identity, wrong date, future, invalid or quarantined
evidence does not explain; fund growth beyond the frozen 20% line
without such evidence stays `PENDING_ADJUDICATION`.

Missing-reason evidence likewise must be structured and
identity-bound; DB entry points (`run_quality`, hence the API)
verify the referenced trading-calendar / disclosure / collection
row really exists and matches source, hash and PIT time. Fictitious
citations are replaced by an `invalid_claim` marker: they still
enter the input hash but explain nothing.

## P0-5 Determinism and audit integrity

- Same-instant rows with identical payload hash but conflicting
  quality metadata are a conflict; no representative is picked by
  input order.
- Selection, issue ordering and classifications are
  content-derived and order-independent; identical normalized
  input/rule/cutoff yields identical hash, status, summary and
  issues (order-swap regression).
- The input hash covers the complete section declaration
  (duplicates and unknown IDs included) and every record field
  that can change the conclusion.
- Classifications key qualification by record identity, not dict
  equality, so exact duplicates cannot both appear qualified.

## Corrected assertions (nodes retained)

- `test_b06_anomaly_jump_and_scale_unexplained_vs_corp_explained`:
  boolean explanation retained as negative; bound verified
  evidence is the positive.
- Missing-reason positives in B06/R1 tests now use structured
  identity-bound evidence; bare refs are the R3 negative.
- `test_b06r1_conflicted_evidence_not_valid`: binding-invalid
  evidence is now partition-excluded before selection
  (`invalid_evidence_excluded`, `selected_versions == 0`) instead
  of selected-then-invalid.

## Gates retained

CROSS_SOURCE_VERIFIED_GATE=BLOCKED, FORMAL_RESEARCH_GATE=BLOCKED,
formal research / live / automated trading not opened, coverage
shortfalls still reported truthfully, Docker PostgreSQL acceptance
mechanism retained (76 required nodes) and NOT_RUN in the
development environment pending independent review.
