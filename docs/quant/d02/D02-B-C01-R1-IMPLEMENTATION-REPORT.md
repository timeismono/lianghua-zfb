# D02-B-C01-R1 Implementation Report

- `_job_out`: `evaluation=None`, `result=None`, archive metadata +
  gate only (list/detail/forecasts). Raw NAV browse unchanged.
- Frontend: new pure `gate.ts` consumed by QuantLab (server gate
  captured from jobs/validation/forecasts; unknown/disabled fails
  closed). While BLOCKED: forecast rows/curves/band empty with
  explicit blocked empty state, formal metrics null (no archived
  MAE/trend/drawdown, no demo rows/funds/curves auto-filling real
  pages), legacy runs labelled `归档 · LEGACY_UNVERIFIED`, seven
  views (Overview/Forecast/Models/Validation/History/Fund/Risk)
  show BLOCKED/LEGACY instead of current evaluation. Raw NAV and
  fund profile browse remain. Runtime test:
  `frontend/tests/quant-gate.runtime.test.mjs`
  (`npm run test:runtime`), not build-only.
- `quant_validation`: archive metadata only; forecasts/NAV are not
  read and no scoring helper is invoked (counterexample counts
  actual `_pinball`/`_nav_points` executions = 0 with matured
  actuals present).
- `_call_worker`: formal gate before payload construction, URL
  resolution, network or model execution (direct-call
  counterexample: HTTP calls = 0). Worker `infer()`/`/infer`
  refuse unless `QUANT_FORMAL_RESEARCH_ENABLED=true`;
  `compose.quant.yml` pins it `false`, so the deployed boundary
  cannot bypass C01. Pure-math assets retained, no training.
- `GET /quant2/screener/configs`: strictly read-only; empty state
  returns the read-only default definition (`id=None`,
  `persisted=false`); initialisation only via operator POST.
  Counterexample asserts config row count unchanged for an ordinary
  user with an empty operator allowlist.
- `latest_experiment`: gated archive metadata projection
  (`result=None`); persisted row preserved untouched.
- Acceptance: PG node uses a unique controlled schema with
  URL allowlist validation (unknown database addresses refused, no
  bulk drop); embedded runtime dir is a private /tmp subdir, data
  under home for space. Script stage naming/control dir renamed to
  C01 (`lianghua-d02bc01`, `d02bc01_accept_*`), B06 compatibility
  env + 92 regression nodes retained, C01 20 + R1 9 counted
  separately, total exactly 121. Frontend/worker sources mounted
  read-only for the static gate nodes. Five permanent mechanisms
  and frozen 6/6 retained; Docker/PowerShell NOT_RUN here.

Gates unchanged: FORMAL_RESEARCH / CROSS_SOURCE_VERIFIED / A03_ML /
LIVE_TRADING = BLOCKED.
