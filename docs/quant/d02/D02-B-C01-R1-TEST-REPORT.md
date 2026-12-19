# D02-B-C01-R1 Test Report

- Single-round full backend: **687 passed, 0 failed, 0 errors,
  0 skipped** (678 retained + 9 R1), one run, 1077.63s, JUnit in
  evidence pack. No cumulative补跑 substitution. Environment:
  TMPDIR under home (space), XDG_RUNTIME_DIR private /tmp subdir
  (platformdirs rejects group-writable-home ancestors).
- Specialized C01+R1: 29 passed (20 + 9), JUnit in evidence pack.
- Frontend runtime: `npm run test:runtime` PASS (gate module
  executed directly); `npm run build` PASS.
- Worker runtime: quant/test_runtime.py 2 passed (/infer 403).
- Docker/PowerShell: NOT_RUN in this environment (owner PC).
  Required Docker nodes: exactly 121 (92 B06 + 20 C01 + 9 R1),
  all R1 backend counterexamples included, no skip/xfail.
- Acceptance script LF SHA256: `f36ec32872bf04d5e8bcedab0c012caf61e42ba26a21db07c7016f8f7ce16de0`
- Frozen spec 6/6, Alembic head 0025 single, no new migration.
