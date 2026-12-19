# D02-B06-R2 Root Cause Report

Baseline: `a365218c1fa301d64758a620a3a5d8d809efeab8` (617 backend,
51 B06 nodes, schema contract 29, frozen 6/6, head
`0025_quant2_d02b06_quality`). Independent re-review:
REWORK_REQUIRED. R1 fixes retained; no large refactor.

## Root causes

- P0-1: B06 granted cross-source evidence validity from
  `result_status` / `independence_status` / `comparability_status`
  strings plus two bound `available_at` checks. The sealed B05
  complete binding validation (every bound record ID/version/raw
  hash/basis/quality, lineage, B04 proof, manifest, evidence hash,
  supersedes and governance timing) was never invoked. The R1
  "positive" sample had `verification_cutoff == observed_at` and no
  complete binding, yet counted as valid.
- P0-2: census scope included future/NULL rows in selection and
  `qualified`, so raw storage could count as `valid_at_cutoff`.
  Section selection only considered claimed rows, so a superseded
  version claimed alone looked legitimately selected. Six coverage
  notions were conflated.
- P0-3: corporate-action logical identity was the bare
  `logical_event_id`, merging different securities/sources; plain
  versions never joined an explicit identity, and weak-key
  ambiguity was not detected in B06.
- P0-4: subject staleness used the latest selected row regardless
  of validity, so a recent INVALID row refreshed valid timeliness.
- P0-5: `coverage_report` always used caller/default config and
  ignored registered rules, so run and coverage could disagree
  under a registered non-default rule; no section-audit or rule
  registration/selection API call chain existed.
- P1: fund >20% growth stayed fully qualified; unknown units were
  warnings only; explainable missing needed no evidence;
  `expected_keys` duplicates changed the denominator; `input_hash`
  depended on input order via temporary `row{i}` identities.
