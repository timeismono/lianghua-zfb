# C33 acceptance + switches-off deployment (2026-12-28)

Owner approval 2026-12-28: NAV refill (enqueue) order change —
money-market (fund_type contains 货币) and back-end-load (name
contains 后端) funds to the refill tail, ordinary funds code order,
P1 holdings first unchanged; not excluded; exhausted/pause-latch/
daily-200/switches unchanged. Deploy before tonight 21:10 batch;
batch itself NOT manually run (cron automatic).

## Candidate

- `6548f44298f50825aa0e6c48e3c241a6d78ab970` on
  feature/d02-b-c02-authoritative-calendar (parent 622cd4d C32;
  C32 Docker 445 archived in parallel as 174d2ff, also covered by
  this 452-node full run). Pushed; main a0da1a2 untouched.
- Local (VM venv, sqlite): C33 7 + C25 7 = 14 passed; node-count
  contract nodes 5 passed; nav_batch 4 passed.

## Acceptance (PC, independent clone)

Clone `C:\Users\Public\lianghua-c33-20261228`, HEAD 6548f44,
clean; business Compose dir never checked out.

- W1 entry PASS exit 0 (09:02-09:06 HKT), selftest 34/34 +
  static 52/52, preflight manifest
  `9e619c8ff5cddf519a14e82fd3c22b13b49dc876ae6a982164110b041de81d82`.
- Docker full PASS exit 0 (09:06-09:16 HKT), pytest 452 passed
  (417.83s), JUnit tests=452 failures=0 errors=0 skipped=0,
  expected 452 seen 452 problems [], junit SHA256
  `34c08d11e232d823cf6ed822470fef141a69f7aa8cd81209e640a99e1f87594a`,
  manifest SHA256 same as preflight, run dir
  `20261228090603-438105`,
  `D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`, cleanup verified.

## Deployment (09:17-09:19 HKT, switches off)

Tonight's batch code path verified first: `run-navsync.ps1` runs
the mounted `C:\Users\Public\pfm-nav-sync-20261225\
nav_batch_controlled.py` (ro /navsync) in a one-off api container
from the three-file compose (incl. deploy override); enqueue
ordering lives in that runner.

- Override repointed c25 clone -> c33 clone (dated backup
  `compose.deploy.yml.bak-20261228-c33` kept); filtered compose
  config: 23 switches false, 4 allowlists empty.
- api rebuilt `sha256:5a84e3831367b6fc94b4ace73e43322c423860a0b4757ad5db2b51878565a38a`
  (was `fda449ed...` C25); api/frontend recreated; db container
  id unchanged `cb447144...1853`, restart 0, healthy; health
  200, quant2 status 404; running api env 23 switches false,
  4 allowlists empty.
- Runner synced after image: mounted runner old SHA256
  `ec28936b...` (C25) backed up as
  `nav_batch_controlled.py.bak-20261228-c33`, new SHA256
  `6bf8e68c75e8a0469cc8f1ec6aeb4d834a74910155807c050963f3d0cbeae4cc`
  (LF, identical to candidate blob and image
  `/app/scripts/nav_batch_controlled.py`).
- Read-only verify: `run-navsync.ps1 -Mode status` exit 0
  (one-off env QUANT2/AKSHARE true only, other 21 false);
  queue 39, done 376, failed record 124, paused false,
  day 2026-12-27 day_count 200; counts funds 30915,
  nav 376 funds/1,095,875 rows, holdings 268 — unchanged.
- Tonight 21:10 estimate (read-only, same skip/order logic as
  cmd_enqueue): candidates 30,415 of which deferred 1,049,
  P1 candidates 0; refill-500 head 000720..001518 with
  deferred 0; tonight 200 = old queue 39 + new segment 161
  (000720..001021, deferred 0). Deferred funds remain queued
  later, not excluded. No main merge, no business-data change,
  formal stays false, gates unchanged, available_at untouched.
