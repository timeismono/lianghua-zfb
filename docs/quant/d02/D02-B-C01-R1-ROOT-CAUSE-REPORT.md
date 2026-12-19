# D02-B-C01-R1 Root Cause Report

Baseline `7c5382b738c70456c389b2b3a3dc044885a409e4`, branch
`feature/d02-b-c01-research-gate-enforcement`. Independent audit:
REWORK_REQUIRED. Residual consumer chains only; no new research
function, no C02, no new data source.

## P0-1 Historical model results / frontend
`_job_out` still returned the persisted `evaluation` payload, and
QuantLab treated a legacy `succeeded` job, archived MAE/trend/
drawdown constants and demo forecast rows as current-fund/current-
model display values. Root cause: C01 gated formal entry points and
forecast rows, but not the job projection or the presentation layer.

## P0-2 Validation recomputation
`quant_validation` consumed legacy forecasts + matured NAV and
computed MAE/Pinball/CRPS/coverage, then discarded `scoring`.
Discarding the result did not stop the re-consumption.

## P0-3 Model execution last line
`quant_service._call_worker` had no gate of its own (callers were
gated), and the private worker `quant/server.py` `/infer` plus
`compose.quant.yml` had no formal-research boundary at all.

## P1-1 GET implicit write
`GET /quant2/screener/configs` called
`get_or_create_default_config`, INSERT/COMMIT on an ordinary read.

## P1-2 Archive service contract
`latest_experiment` returned the full ORM row incl. re-consumable
`result` payload to routine consumers.

## Acceptance engineering
Embedded-PG failures were environment faults (512MB /tmp tmpfs,
platformdirs rejecting runtime dirs below the group-writable home),
and `test_c01_pg_gate_real` ran `Base.metadata.drop_all` against
whatever URL it was given. The C01 script still carried B06 stage
naming/control dirs from its B06 origin.
