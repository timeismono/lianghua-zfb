# D02-B-C01-R1-P1 Implementation Report

- P0-01: `Test-CandidatePath` whitelist now admits BOTH
  `D02-B06-Docker-PG-Acceptance.ps1` and
  `D02-B-C01-Docker-PG-Acceptance.ps1`; required-files list kept
  (and extended with the R1-P1 test file), never shrunk.
  Regression parses whitelist patterns/exact entries + required
  list from the script and asserts full coverage + anti-shrink
  anchors.
- P0-02: acceptance script sets
  `D02BC01_FRONTEND_QUANT_DIR=/accept-frontend-quant`,
  `D02BC01_FRONTEND_TESTS_DIR=/accept-frontend-tests`,
  `D02BC01_WORKER_SERVER=/accept-worker/server.py`,
  `D02BC01_COMPOSE_QUANT=/accept-compose.yml`. New
  `New-EvidenceContext` copies frontend/worker/compose/both
  scripts ONLY from manifest entries into a controlled dir
  outside the work tree, LF-normalized, per-file hash asserted
  vs manifest, exact file-set asserted, mounted read-only,
  removed in finally with absence verified (also in preflight).
  Tests resolve sources via `_accept_path`: Docker mode missing
  var or missing mount fails immediately, host-default fallback
  forbidden. Mount/env/read-path consistency regression included.
- P0-03: `gate.ts` adds pure `captureGate` (current response
  only; missing/error => null, stale ALLOWED never retained),
  `gatedForecastNums` (empty unless explicitly allowed),
  `chartScaleValues`, `forecastChartSeries` (median/low/high/
  band all empty while blocked). QuantLab `forecastNums`,
  chart scale, median/bounds/band, axis labels, note and hover
  derive only from the gated series; historical NAV retained.
  Runtime test simulates BLOCKED with a non-empty historical
  forecast response and asserts every forecast chart path empty
  and scale = history only.
- P1-01: `_assert_isolated_pg_url` verifies host
  (`d02bc01-pg-<stamp>-<rand>`), database, user
  (`accept_admin`), port 5432, no query override, and optional
  expected host/db/user. Script reads `system_identifier` from
  its own isolated container (`instance_identity` SQL template),
  passes `D02BC01_PG_EXPECTED_HOST/DB/USER/SYSTEM_ID`, and
  `identity.py` verifies current_database/current_user/
  session_user/TCP address/system_identifier for migration,
  B06 and C01 URLs. PG gate test verifies actual connection
  identity before any DDL. No whole-database destructive op in
  script/test chain (asserted); cleanup is unique-schema drop +
  own labelled container/volume/network removal only.
- P1-02: new counterexample seeds a succeeded job (horizon 3,
  cutoff 2024-01-06) with later disclosed real NAV actuals,
  explicitly asserts forecasts/target dates/matured disclosed
  actuals preconditions, then asserts real execution counts of
  scoring (`_pinball`), NAV consumption (`_nav_points`) and
  prediction calculation (`_call_worker`, `run_once`) are all 0
  across validation + forecasts endpoints while BLOCKED.

No A02 frozen spec, B01-B06 behaviour, migration history or
existing test weakened; formal research/prediction/scoring/
investment advice remain BLOCKED; no C02, no main merge, no
business-DB upgrade, no collection/training.
