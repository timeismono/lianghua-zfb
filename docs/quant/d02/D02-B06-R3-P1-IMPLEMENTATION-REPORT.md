# D02-B06-R3-P1 Implementation Report

Baseline: `753b351530f216ff4fd56b60779fa44925141b7a` on
`feature/d02-b06-data-quality-governance`, Alembic head
`0025_quant2_d02b06_quality` (unchanged, no migration). P0-1/P0-2/
P0-5 from R3 were accepted and not refactored; only the two
remaining blockers were fixed. Frozen A02 spec 6/6 unchanged.
CROSS_SOURCE_VERIFIED_GATE=BLOCKED, FORMAL_RESEARCH_GATE=BLOCKED.

## 1. Section final-gate consistency

Every issue now carries a `scope`: `section` (claimed record /
declared expectation), `unclaimed` (whole-table problem outside
the declared section) or `domain` (census/pit modes). In section
mode the audit status is judged only by section-scope issues:

- An undeclared CURRENT evidence row beside a legal historical
  section no longer fails or blocks it (its CURRENT-vs-historical
  reason is only raised for claimed records; aggregate warnings
  are scope=unclaimed). The combination test claims the
  HISTORICAL_PIT evidence with a CURRENT row present and asserts
  status PASS, batch_failed=false, research_input_eligible=true
  and the exact research_input_record_ids.
- Final gate: status FAIL in section mode always clears the
  qualified set, forces research_input_eligible=false and
  research_input_record_ids=[] (per-record would-be qualification
  remains visible as individually_qualified). Covered by a clean
  claimed record beside a declared missing-ratio breach.
- An empty declared section is BLOCKED, never eligible.
- summary.issue_counts counts relevant (non-unclaimed) issues;
  section_issue_counts / unclaimed_issue_counts expose the split.

## 2. Evidence semantics and effective-version verification

Existence of a matching row no longer explains anything.

### Missing reasons (reason-specific, exact identity)

`_missing_evidence_valid` enforces one evidence kind per reason
(NON_TRADING_DAY→TRADING_CALENDAR, SUSPENDED→SUSPENSION,
COLLECTION_FAILED→COLLECTION, NOT_DISCLOSED→DISCLOSURE,
NOT_LISTED→LISTING), exact subject + business-date segments of
the expected key (substring matching removed), basis A/B,
VERIFIED, quality PASS/WARNING (UNKNOWN/QUARANTINED/REJECTED
rejected), strict available_at < cutoff, version/selection basis.

DB entry points replace claims with canonical evidence built from
the actual PIT-selected row, or an invalid_claim marker that
still enters the input hash:

- NON_TRADING_DAY: D01 `calendar_service.pit_query` selected
  effective version must be closed and be exactly the claimed
  row (id/source/source_record_id/version/hash/available_at).
  A superseded closed version revised open before cutoff proves
  nothing. Formal calendar authority remains UNKNOWN
  (formal_use_allowed recorded, never upgraded).
- COLLECTION_FAILED: a real `quant2_sync_runs` failed run for the
  exact domain (job type + params field), exact subject element
  and explicit date range covering the business date, finished
  strictly before cutoff. Dividend collection runs, succeeded
  runs and out-of-range runs prove nothing.
- NOT_LISTED: `profile_as_of` None plus a DISCLOSED
  effective-from profile version after the business date, known
  before cutoff. OBSERVED first-seen proves nothing.
- SUSPENDED / NOT_DISCLOSED: no verifiable security-level
  suspension or disclosure-schedule source exists in this system;
  claims stay UNKNOWN, never guessed.

### Anomaly explanation (effective version + numeric correspondence)

- Fund >20%: D02-A `dividends_pit` effective version only
  (cross-source conflict isolates; a superseded generous dividend
  cannot keep explaining after a token revision). Theoretical
  move from cash-per-share and share-conversion factor must
  correspond to the observed daily_growth_pct within 10pp.
- Stock/ETF abnormal change: B04 `events_pit` effective versions
  only, IMPLEMENTED + VERIFIED only (CANCELLED/PLANNED/ANNOUNCED
  never explain), theoretical ex-rights move via
  `theoretical_ref_price` must correspond within 10pp; token
  amounts do not explain.
- Valid explanations carry record id(s), source, source record
  id, version, payload hash (aggregate hash for multi-event),
  available_at, basis, quality, event status, actual/theoretical
  change and selection basis, and enter the input hash.
- Unexplained anomalies follow A02 F.1: INVALID isolation issue
  plus pending adjudication (excluded from qualified), never a
  WARNING pass. This now also covers unexplained abnormal
  change_pct and scale jumps, which previously only warned.

### Existing-test corrections (nodes retained, semantics strengthened)

- Pure missing-evidence fixtures now use exact subject+date keys.
- Base corporate-action explanation fixture carries IMPLEMENTED
  status, version, selection basis and matching theoretical move.
- R3 fund-dividend fixture is numerically corresponding
  (prev NAV 2.0, cash 0.5, observed -25%) with quality PASS rows
  (dividends_pit only selects quality-valid versions).
- R3 calendar fixture row is quality PASS / VERIFIED so it is the
  pit_query-selected effective version it claims to be.

## Gates

- Schema contract: 29 entries, unchanged.
- Frozen spec: 6/6 raw Git blob SHA256.
- Docker PostgreSQL / PowerShell: NOT_RUN in the development
  environment; owner Windows acceptance after final independent
  review. Embedded/SQLite results are not Docker evidence.
