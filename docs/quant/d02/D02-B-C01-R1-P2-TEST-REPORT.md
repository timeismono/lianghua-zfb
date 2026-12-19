# D02-B-C01-R1-P2 Test Report

- Single-round full backend: **700 passed, 0 failed, 0 errors,
  0 skipped** (693 retained + 7 R1-P2), one run, 1063.18s, JUnit
  in evidence pack. No cumulative re-runs substituted.
  Environment: TMPDIR under home, XDG_RUNTIME_DIR private /tmp
  subdir (0700). One earlier specialized round failed 1 embedded-
  PG node with platformdirs PermissionError after the runtime
  dir mode drifted to 0770; that log/JUnit is retained in the
  evidence pack as environment failure.
- Specialized C01+R1+R1-P1+R1-P2: **42 passed** (20+9+6+7),
  JUnit in evidence pack. Includes the real embedded-PG
  `test_c01_pg_gate_real` through the new safe schema lifecycle.
- Frontend runtime (real execution, not build-only):
  `npm run test:runtime` PASS. Async race executed with deferred
  responses through the production `ForecastGateSession`: A sent
  first, switch to B (old forecast immediately invisible, A
  aborted), B returns BLOCKED, A returns late ALLOWED + non-empty
  forecast - final state B/BLOCKED, curve/band/scale/rows/
  evaluation empty, historical NAV retained. Gate matrix:
  UNKNOWN/PENDING/ALLOWED_NON_FORMAL/missing/contradictory all
  BLOCKED; only ALLOWED+eligible=true allows. Model switch,
  current-response bad gate payload discard, current error and
  stale error covered. `npm run build` PASS (vue-tsc + vite).
- PG counting simulations (exact helper the real test uses):
  database/user/session_user/system_identifier/non-TCP identity
  mismatch => CREATE=0, DROP=0, no cleanup connection, disposed;
  CREATE statement/commit failure => DROP=0, disposed;
  legitimate instance => CREATE=1, identity re-verified before
  DROP=1 of only this run's schema, disposed; body failure still
  cleans only that schema; identity changed before cleanup =>
  DROP=0; DROP failure still disposes. External PG without any
  one of expected host/db/user/system_identifier (or empty) is
  refused; name-pattern-only URL refused.
- Frozen spec 6/6 raw SHA256. Alembic head
  `0025_quant2_d02b06_quality` single, no new migration.
- Docker/PowerShell: NOT_RUN in this environment (no Docker, no
  pwsh/powershell). PS5.1 static check only (ASCII, LF, bracket
  balance delta identical to baseline, no backtick-trailing-
  space); script Parser check runs on owner PC. Required Docker
  nodes: exactly 134 (92 B06 + 20 C01 + 9 R1 + 6 R1-P1 + 7
  R1-P2), no skip/xfail.
- Acceptance script LF SHA256:
  `0ca682a354a47d7d8b67a015c547f9ba232f2434875c04dbb20cfe34815722a8`
