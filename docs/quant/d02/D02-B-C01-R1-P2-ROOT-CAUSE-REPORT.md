# D02-B-C01-R1-P2 Root Cause Report

Baseline `7fe6009c2e53c3297be7ab837661fdbf46b68670`; R1-P1 body
retained, no C01 rebuild, no scope expansion. Two final
gate-boundary defects remained:

- Frontend async gate: `loadForecasts` did not reset the gate or
  clear held forecasts at request start / fund switch / model
  switch, so a previous fund/model's ALLOWED gate + forecast stayed
  visible under the new selection until the response landed. There
  was no request version or AbortController, so a slow earlier
  response could overwrite the current fund/model/gate state
  (A returns ALLOWED after B returned BLOCKED). Jobs/validation
  archive reads also captured the gate and could overwrite it.
  `isFormalBlocked` only blocked on `gate_status=BLOCKED` or
  `formal_research_eligible!=true`, so UNKNOWN/PENDING/missing
  status with `eligible=true` was treated as allowed.
- PostgreSQL failure paths (`test_c01_pg_gate_real`): the
  `finally` block unconditionally issued `DROP SCHEMA IF EXISTS`
  on a fresh, unverified pooled connection - including when the
  initial identity verification had FAILED (cleanup DDL on an
  unverified database) and when CREATE SCHEMA had never succeeded.
  CREATE also ran on a different connection than the verified one.
  An external PG URL without the per-run expected
  host/db/user/system_identifier credentials passed on the
  isolated name pattern alone (identity compared only against the
  URL itself), whenever the Docker-acceptance flag was unset.
  Engine disposal/server cleanup were not guaranteed if the DROP
  itself raised.

Gates unchanged: FORMAL_RESEARCH / CROSS_SOURCE_VERIFIED /
A03_ML / LIVE_TRADING = BLOCKED. DOCKER_ACCEPTANCE=NOT_RUN and
PS5.1 Parser=NOT_RUN in the development environment (no Docker /
PowerShell); owner-PC acceptance still required.
