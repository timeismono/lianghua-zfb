# D02-B06-R3-P1 Test Report

- B06 required nodes: 86 (76 retained + 10 R3-P1), all in the
  Docker acceptance script RequiredNodes / manifest / preflight
  lists; script count assertion updated to exactly 86.
- B06 specialty suite (all five B06 test files): 86 passed.
- Backend full suite, single complete run: **652 passed,
  0 failed, 0 errors, 1 warning** (starlette/anyio BlockingPortal
  deprecation) in 948.53s. The 642 R3 nodes are retained, +10
  R3-P1. JUnit XML in the evidence pack.
- Environment failure logs retained in the evidence pack: run 1
  exhausted the 512M /tmp tmpfs on embedded-pgserver scratch;
  run 2 was interrupted by a runtime restart (and used a TMPDIR
  whose runtime-dir parent check fails). The acceptance run used
  TMPDIR on the home filesystem plus XDG_RUNTIME_DIR=/tmp/xdg-r3p1
  (0700); no product assertion failed in any run.
- New counterexamples: historical section + undeclared CURRENT,
  FAIL-section gate consistency, missing kind/exact identity,
  calendar superseded/invalid evidence, collection-failed exact
  run, NOT_LISTED disclosed-only + unsupported reasons, dividend
  effective-version/numeric, corporate-action implemented/numeric,
  pure explanation semantics, script nodes.
- Frozen A02 spec: 6/6 raw Git blob SHA256.
- Schema contract: 29 entries, unchanged (no migration change,
  head `0025_quant2_d02b06_quality`).
- Docker PostgreSQL / PowerShell: NOT_RUN in the development
  environment. Owner Windows acceptance only after final
  independent review passes; embedded PostgreSQL/SQLite results
  are not Docker evidence.
