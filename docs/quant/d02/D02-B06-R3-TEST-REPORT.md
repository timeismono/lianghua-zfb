# D02-B06-R3 Test Report

- B06 required nodes: 76 (65 R2 retained + 11 R3), all in the
  Docker acceptance script RequiredNodes / manifest / preflight
  lists.
- Backend full suite, single complete run: **642 passed, 0 failed,
  0 errors, 1 warning** (starlette/anyio BlockingPortal
  deprecation) in 958.12s. R2's 631 nodes retained, +11 R3.
- Combination regressions cover the ten mandated scenarios with
  B05 really generated evidence and real DB rows (see acceptance
  matrix).
- Environment failure logs retained in the evidence pack: three
  earlier full runs failed only on embedded-pgserver scratch space
  (`/tmp` tmpfs exhaustion / runtime-dir mode), never on product
  assertions; the final single run above is the acceptance run.
- Frozen A02 spec: 6/6 (script contract + frozen test in suite).
- Schema contract: 29 entries, unchanged (no migration change,
  head `0025_quant2_d02b06_quality`).
- Docker PostgreSQL / PowerShell: NOT_RUN in the development
  environment. Owner Windows acceptance only after independent
  review passes; embedded PostgreSQL is not Docker evidence.
