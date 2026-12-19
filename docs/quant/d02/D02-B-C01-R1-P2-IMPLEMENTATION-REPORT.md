# D02-B-C01-R1-P2 Implementation Report

Task 1 - frontend async gate safety
(`frontend/src/modules/quant/gate.ts`, `QuantLab.vue`):

- New `ForecastGateSession` is the single owner of gate +
  forecasts + job for the selected fund/model. `begin()` -
  called synchronously at request start, fund switch and model
  switch (Vue watchers now `flush:'sync'`, before any re-render
  or await) - resets the gate to unknown (BLOCKED), clears held
  forecasts/job, aborts the previous request via AbortController,
  and issues a monotonically increasing version token bound to
  fund+model. The abort signal is passed to the API fetch.
- `applyResponse`/`applyError` reject stale tokens (older
  version, different fund/model, aborted): a late response can
  never overwrite current fund/model/gate state. Refresh
  (`loadQuant`) invalidates the session at request start and is
  itself version-guarded; jobs/validation archive reads no
  longer capture or overwrite the formal gate. NAV/quote reads
  got the same stale-response version guard per fund.
- Consumption rule tightened: formal data is consumed only when
  the CURRENT response has `gate_status=ALLOWED` AND
  `formal_research_eligible=true` (quant enabled).
  UNKNOWN/PENDING/ALLOWED_NON_FORMAL/missing/contradictory pairs
  are BLOCKED, and a blocked current response discards any
  forecast payload it carries. Historical real NAV lives outside
  the session and is never cleared by gate transitions.

Task 2 - PostgreSQL failure-path safety
(`backend/tests/test_quant2_d02bc01_research_gate.py`):

- `_isolated_pg_schema` context manager (the exact helper
  `test_c01_pg_gate_real` now uses; the test itself contains no
  direct DDL): identity is verified on the SAME connection that
  then runs CREATE SCHEMA - no DDL before verification passes.
  The schema counts as created only after CREATE SCHEMA commits;
  cleanup is allowed only then and only for this run's unique
  schema. Cleanup re-verifies identity (database/user/
  session_user/TCP/system_identifier) on its own connection
  before DROP; failed re-verification issues no DROP. The engine
  is disposed on every path (identity/create/body/cleanup
  failure and success); the embedded server is cleaned up in an
  outer finally.
- `_external_pg_credentials`: any external PG URL (C01 or legacy
  B06 variable) requires the complete per-run isolated-instance
  credentials `D02BC01_PG_EXPECTED_HOST/DB/USER/SYSTEM_ID`
  regardless of the Docker-acceptance flag; name-pattern-only
  identity is refused before any connection. Embedded pgserver
  (development only, self-created instance) is unchanged.

Acceptance script: stage R1-P2, required nodes 127 -> 134
(92 B06 + 20 C01 + 9 R1 + 6 R1-P1 retained + 7 R1-P2 added),
R1-P2 test file added to the manifest required list. No A02
frozen file, migration history (head 0025), or accepted business
behaviour changed; formal research/prediction/scoring/A03/live
trading remain BLOCKED; no C02, no main merge, no self-seal.
