# D02-B-C01-R1-P1 Test Report

- Single-round full backend: **693 passed, 0 failed, 0 errors,
  0 skipped** (687 retained + 6 R1-P1), one run, 955.95s, JUnit
  in evidence pack. Environment: TMPDIR under home (space),
  XDG_RUNTIME_DIR private /tmp subdir (platformdirs rejects
  group-writable-home ancestors). An earlier round without
  XDG_RUNTIME_DIR failed 16 + errored 12 embedded-PG nodes with
  PermissionError; that log/JUnit is retained in the evidence
  pack as environment failure, never cumulative-substituted.
- Specialized C01+R1+R1-P1: **35 passed** (20 + 9 + 6), JUnit in
  evidence pack.
- Frontend runtime: `npm run test:runtime` PASS (BLOCKED +
  non-empty historical forecast: nums/series empty, scale =
  history only, stale ALLOWED not retained); `npm run build`
  PASS (vue-tsc + vite).
- Manifest whitelist/required consistency, Docker mount/env/
  read-path consistency: PASS (regression nodes above; local
  manifest simulation 191 files, required 43 unique, missing 0,
  evidence context 20 files).
- Frozen spec 6/6 raw SHA256. Alembic head
  `0025_quant2_d02b06_quality` single, no new migration.
- Docker/PowerShell: NOT_RUN in this environment (no Docker,
  no pwsh/powershell). PS5.1 static check only (ASCII, LF,
  balance delta vs baseline, no backtick-trailing-space);
  script Parser check runs on owner PC. Required Docker nodes:
  exactly 127 (92 B06 + 20 C01 + 9 R1 + 6 R1-P1), no skip/xfail.
- Acceptance script LF SHA256:
  `92d7856c2d4e98dd5b23920e513adaa295acdd3c819b1a0ff75a2829a6c67702`
