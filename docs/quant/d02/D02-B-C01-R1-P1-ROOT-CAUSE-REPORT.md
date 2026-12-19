# D02-B-C01-R1-P1 Root Cause Report

Baseline `fc3ad20f856a6e78fac36e418ed7338170111ddc`; R1 five main
remediations retained, no rebuild, no new business module.

- P0-01 Manifest: `Build-Manifest` required list contained
  `docs/quant/d02/D02-B06-Docker-PG-Acceptance.ps1`, but
  `Test-CandidatePath` whitelist only admitted the C01 script, so
  the manifest could never contain a required file and preflight
  would always fail its own assertion.
- P0-02 Docker environment: frontend/worker/compose were mounted
  directly from the working tree and the corresponding
  `D02BC01_FRONTEND_QUANT_DIR` / `D02BC01_WORKER_SERVER` /
  `D02BC01_COMPOSE_QUANT` env vars were never set, so tests fell
  back to host/workspace default paths instead of the controlled
  mounts (worker/compose reads had no Docker fail-closed at all).
- P0-03 Frontend: `forecastNums` in QuantLab.vue was computed
  from raw `apiForecasts` without the formal gate, so median /
  bounds / band / chart scale could render a held historical
  forecast while BLOCKED; gate capture used
  `?? researchGate.value`, retaining a stale ALLOWED across
  responses and errors.
- P1-01 PG isolation: URL guard checked only the database name;
  host/user/port and the actual connected server instance were
  not verified against this run's isolated container.
- P1-02 Historical scoring: R1 counterexample did not explicitly
  assert matured/disclosed actuals preconditions nor count
  prediction-calculation executions.

Gates unchanged: FORMAL_RESEARCH / CROSS_SOURCE_VERIFIED /
A03_ML / LIVE_TRADING = BLOCKED. DOCKER_ACCEPTANCE=NOT_RUN in
the development environment (no Docker / PowerShell).
