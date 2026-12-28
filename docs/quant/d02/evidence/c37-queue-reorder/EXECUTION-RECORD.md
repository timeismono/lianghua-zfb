# C37 queue-head old-failure reorder + usability deploy check (2026-12-28)

Owner approval 2026-12-28 (after tonight's 21:10 NAV batch, 400/day
first day, tripped the C25 pause latch): move the queue-head old
no-NAV-page failure segment to the tail, clear paused, do not run a
NAV batch manually (tomorrow 21:10 automatic 400); confirm/execute
the product-nav usability round deployment (candidate c0df86f,
Docker 486 PASS, archive ccea861).

## Pre-check (21:39 HKT, PC over SSH)

- Repo HEAD ccea861, clean; remote branch same, main a0da1a2.
- Running api fa800f4e started 2026-12-28T12:17:36Z (20:17 HKT tier-C
  deployment of 5f9f2b6), frontend 086b1541, db cb447144 started
  2026-12-28T00:49:33Z healthy, restart 0. Deploy override still
  points at lianghua-product-nav-20261228 @ 5f9f2b6; usability clone
  lianghua-usability-20261228 @ c0df86f clean. Usability round NOT
  yet deployed, no concurrent deployment in progress.
- Running api switches: 24 total, 6 on (QUANT2, PRODUCT_NAV,
  ALLOCATION, SIMULATION, RECOMMENDATION, SIM), 18 off, 4
  allowlists empty. health/ready 200, frontend
  http://127.0.0.1:15173/ 200.
- Queue (read-only one-off, QUANT2/AKSHARE only): queue 1020,
  done 376, failed record 124, paused true, run_status paused,
  day 2026-12-28 day_count 20/400. Counts: quant2_funds 30915,
  NAV 376 funds / 1,095,875 rows, holdings 268, calendar 1460,
  lineage 23, holding_entries 0, alembic 0032_quant2_c09_cov.
- Head composition before: head20 old upstream_no_nav_page
  (attempts>=1) 16, deferred (money/back-end) 17, other-class 3,
  fresh ordinary 1; head400 old 16, deferred 17, fresh ordinary
  381; whole queue old 16, deferred 18, fresh 1000 (all ordinary,
  C33 refill order held), attempts>=1 20. Head codes 000325..
  000397 segment, then 000423/000457/000565, fresh from 000720.

## Reorder (21:42 HKT, one-off container, switches QUANT2/AKSHARE
only, other 22 off, --rm; no NAV collection)

- Script C:\Users\Public\pfm-queue-reorder-20261228\queue_reorder.py
  (identity-locked runner mirroring run-navsync.ps1). Pre-write
  params backup backup-params-20261228T134242Z.json (109,423 bytes)
  in the same directory.
- Stable partition: 16 old upstream_no_nav_page items
  (attempts>=1, failed-record class) moved to queue tail in
  original relative order; nothing deleted, failed record kept
  (124), done/day/day_count unchanged (376 / 2026-12-28 / 20).
- paused true -> false, run_status paused -> queued.
- Fresh-session re-read verify PASS: queue 1020, head20 old 0 /
  deferred 1 / fresh ordinary 17 / expected-success candidates
  19; head400 old 0 / deferred 1 (000565) / fresh ordinary 397 /
  other-class attempts>=1 3 / candidates 399; head codes
  000423, 000457, 000565, 000720, 000727...; tail ends with the
  moved segment (..000424, 000425, 000434). Counts after identical
  to before (funds 30915, NAV 376/1,095,875, holdings 268,
  calendar 1460, lineage 23, alembic 0032).
- Running api untouched by the one-off: same container fa800f4e,
  switches still 6 on / 18 off, allowlists empty, health/ready/
  frontend 200 at 21:43 HKT, db cb447144 unchanged.
- Tomorrow 21:10 automatic 400 estimate (composition, not a
  guarantee): head400 = 397 fresh ordinary + 2 other-class retry
  ordinary + 1 deferred; expected-success candidates 399/400.
  First sub-batch head20 has 19 candidates, so the C25 latch
  (>=10 no-page + zero success) should not trip unless upstream
  fails site-wide, which is exactly what the latch is for.
  No manual batch run.

## Usability deployment: NOT executed this round

Pre-check confirmed not deployed (above). The deployment step
(repoint override to usability clone, three-file compose
up -d --no-deps --build api frontend, switches unchanged) was
stopped before execution by an execution-risk security check on
the deploy-override content read from the PC; per that notice the
build was not run on the agent's own exception. Running stack
remains 5f9f2b6 tier C, 6 on / 18 off, health/frontend 200.
Deployment needs the owner's explicit go-ahead after that notice,
then: backup override, repoint api build context + frontend
volume to lianghua-usability-20261228 @ c0df86f, three-file
compose rebuild api+frontend only (db not recreated), verify
switches 6/18, allowlists empty, counts unchanged, health/ready/
frontend 200. Avoid the 21:10 batch window.

Formal research gate BLOCKED unchanged, formal_use_allowed false,
available_at untouched, no main merge.
