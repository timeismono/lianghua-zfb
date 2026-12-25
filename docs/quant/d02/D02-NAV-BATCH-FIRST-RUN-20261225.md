# Full-market NAV batch sync — first run (2026-12-25)

Owner approved batched full-market NAV sync. Executed by the assistant over
SSH on the owner's PC against the business stack (`lianghua-s023`,
working_dir `C:\Users\曹天赐\lianghua-s023-review`, three-file compose
including `C:\Users\Public\pfm-deploy-20261225\compose.deploy.yml`,
business DB Alembic `0032_quant2_c09_cov`). This is batch 1 only:
**98 of 30,915 funds done; full market is NOT complete.**

## Existing semantics audited before running (no new collection logic)

- Queue: `nav_batch_service` stores queue/done/failed/paused/day counters
  in `quant2_sync_runs.params` (job `nav_batch`), priority order
  P0 watchlist / P1 holdings / P2 key pool / P3 rest, **checkpoint after
  every fund**, `batch_size=20`, `daily_limit=200` attempts/day
  (settings defaults; failures count against the day), failed funds move
  to the queue tail and stay in the failed record; after
  `quant2_max_retries=3` attempts a fund leaves the queue but remains in
  the failed record (re-enqueueable).
- Per fund: `sync_service.sync_nav` — one transaction per fund,
  idempotent upsert, quality checks (INVALID rows excluded, WARNING kept
  and recorded). Incremental start = max stored `nav_date`.
- PIT / `available_at`: AKShare provides no disclosure time.
  Legacy `quant2_fund_nav.available_at` stays **NULL** with basis
  `unknown` for every row (never fabricated, never backfilled).
  Append-only `quant2_fund_nav_versions` gets `available_at` = trusted
  server first-observed time: basis `BACKFILL_FIRST_OBSERVED` (level B)
  for history older than 7 days, `FIRST_OBSERVED` (level A) for recent
  rows; `disclosed_at`/`disclosed_on` stay NULL. The assumed T+2 value
  lives only in `assumed_*` fields and never upgrades basis.
- AKShare authorisation: personal research/data collection only
  (owner, 2026-12-16); no redistribution, no bypassing upstream limits.
  Provider default is 1s interval / 3 retries; this run was more
  conservative: **2s minimum interval, retries=1** (a failed fund is
  retried on a later run via the queue, never in a retry storm).
  Known provider gap: if the accumulated-NAV call fails it is swallowed
  and `accumulated_nav` stays NULL for that fund's rows (counted below).
- Switches: collection ran in a **one-off compose container**
  (`compose run --rm --no-deps`) whose env temporarily set only
  `QUANT2_ENABLED=true` + `AKSHARE_ENABLED=true`. The runner script
  asserts exactly those two are on and the other 20 `*_enabled`
  switches (incl. scheduler and observation) are off, and refuses
  otherwise. The long-running api service was never restarted and kept
  all 22 switches off (verified after: 22×`false`, 0 on,
  `GET /api/v1/quant2/data/status` → 404, `/health` → 200).
  Observation registration stayed off (version table already records
  first-observed time; per-row observation rows would add ~1 row per
  NAV row). No production scheduler was enabled.
- Controlled runner: `backend/scripts/nav_batch_controlled.py`
  (SHA256 `7aa3676630457bb38bda5934b250b78de91ea39e9442cae2473712d69f56b2f9`),
  copied to `C:\Users\Public\pfm-nav-sync-20261225\` with
  `run-navsync.ps1` (identity-locks project/labels/deploy override,
  ASCII paths). Queue refill is chunked at 500 codes (deterministic
  code order, P1 = funds with portfolio-holdings rows first) instead of
  enqueueing all 30,915 at once, because `params` JSON is rewritten at
  every checkpoint. Selection skips funds with NAV rows, queued/done
  funds, and exhausted-failed funds (`--include-failed` re-queues those
  explicitly after a cooldown).
- Stop rules in the runner: any rate-limit-looking error, or ≥3
  "other"-class failures in one batch, pauses the queue (stop latch)
  and stops. Fund-specific "no NAV page" failures (below) are counted
  separately and do not trip the latch by themselves.

## Preconditions (measured, identity-locked, read-only)

- Alembic `0032_quant2_c09_cov`, 83 public tables, DB size 20 MB.
- `quant2_funds=30915` (placeholder names 0), `quant2_fund_nav=0`,
  `quant2_fund_nav_versions=0`, `quant2_fund_holdings=268` (1 fund:
  `012650`), news 40 / links 97 / impacts 0.
- Sync history: `sync_funds` succeeded ×1, `sync_holdings` ×6,
  `sync_market` failed ×2, `sync_nav`/`nav_batch` never run.
- Pre-upgrade backup present:
  `C:\Users\Public\lianghua-backups\pfm-business-0011-20261225-184308.dump`.
- Independent clone `C:\Users\Public\lianghua-rehearsal-20261225` clean
  at `73c6502`; business Compose directory not checked out/reset.

## Execution (2026-12-25, Asia/Shanghai)

1. Enqueued first chunk: 500 codes (P1 `012650` first, then P3 by code),
   run_id `450bbf97-5908-4933-be6c-27245781e7c8`, 30,415 not yet queued.
2. Probe batch 5: 4 succeeded / 1 failed (`000002`, HTML page), 65.3s,
   14,014 NAV rows.
3. Batch 20: 16 succeeded / 4 failed, 192.6s. Failures ≥3 tripped the
   stop latch; queue paused at done=20, day_count=25. Failure pattern
   was fund-specific (below) with 11 consecutive successes after the
   cluster, so after a cooldown and adding failure classification to
   the runner, collection resumed under the same daily cap.
4. Four more batches of 20 (80 attempts). An SSH/runtime interruption
   during this phase did not stop the one-off container on the PC; it
   kept checkpointing per fund and finished normally (verified by
   read-only checks before any further action; nothing was re-run).

## Results (measured after)

| Metric | Before | After |
|---|---:|---:|
| funds | 30,915 | 30,915 |
| NAV rows (legacy) | 0 | 308,260 |
| NAV funds covered | 0 | 98 (0.32%) |
| NAV version rows | 0 | 308,260 |
| holdings_q2 / news / links / impacts | 268/40/97/0 | 268/40/97/0 |
| DB size | 20 MB | 336 MB |
| Alembic | 0032 | 0032 |

- Attempts today: **105 / 200 daily limit**; succeeded 98, failed 7,
  **error rate 6.7%**. Queue: 402 remaining in chunk, done 98,
  failed record 7 (attempts=1 each, still queued at tail),
  `day=2026-12-25`, `day_count=105`, paused=false.
- `sync_nav` runs: 98 succeeded / 7 failed; invalid rows 0.
- NAV dates 2001-12-18 .. 2026-12-25; per-fund rows 784 .. 6,073;
  92/98 funds have latest NAV ≥ 2026-12-24 (6 older — not investigated
  further, recorded as-is).
- Quality: PASS 308,254 / WARNING 6 (abnormal-jump findings recorded,
  e.g. `000001:2007-01-12` +46.6%, `000030:2016-05-17` +46.0%).
- `accumulated_nav` NULL rows: 180 (early-history rows; the swallowed
  accumulated-call failure mode cannot be distinguished per row).
- PIT distribution: legacy `available_at` NULL 308,260/308,260,
  basis `unknown` 308,260. Versions: `BACKFILL_FIRST_OBSERVED`
  (level B) 307,763, `FIRST_OBSERVED` (level A) 497,
  `available_at` NULL 0, disclosed fields NULL 308,260/308,260.
  No disclosure time was fabricated or backfilled.
- Sample (latest NAV): `012650` 1,277 rows 2021-07-20..2026-12-24
  unit 1.243000; `000001` 6,073 rows 2001-12-18..2026-12-24 unit
  0.989000 accum 3.562000; `000141` 3,193 rows ..2026-12-25 unit
  1.004900 accum 1.470300.
- Real holdings/ledger untouched (`holding_entries` not written;
  sim/ledger switches stayed off). Main not merged. Formal-research /
  cross-source / weight gates unchanged (BLOCKED / weight 0); this
  collection does not expand research permission.

## Failures — fund-specific "no NAV page" segment

All 7 failures are the same class: eastmoney page shape via AKShare
`fund_open_fund_info_em` — money-market funds have no
`Data_netWorthTrend` variable; back-end-load share classes return an
HTML page instead of the JS payload. Neighbouring funds succeeded, so
this is not evidence of a global rate limit (no 429 seen).

| Code | Type | Name |
|---|---|---|
| 000002 | 混合型-灵活 | 华夏成长混合(后端) |
| 000009 | 货币型-普通货币 | 易方达天天理财货币A |
| 000010 | 货币型-普通货币 | 易方达天天理财货币B |
| 000012 | 混合型-灵活 | 华夏大盘精选混合A(后端) |
| 000013 | 货币型-普通货币 | 易方达天天理财货币R |
| 000108 | 债券型-混合二级 | 富国稳健增强债券A/B(后端) |
| 000140 | 债券型-中短债 | 富国国有企业债债券A/B(后端) |

Universe exposure: money-type funds 981, back-end-load names 190
(overlap unknown). Classification is suspected-deterministic, not
proven. These funds remain in the queue tail with attempts=1; they
will consume attempts (cap 3) and daily quota on later runs unless a
provider path for money-market / back-end-load NAV is added or the
segment is explicitly excluded by owner decision. NAV must never be
faked as 1.0 for money funds.

## Multi-day plan / progress

At the existing quota the full market cannot finish quickly:
30,915 funds / 200 attempts per day = **≥155 days** if run to the cap
every day (failures and retries consume attempts). One day at cap is
roughly 35–50 minutes of collection (observed ~10s per successful old
fund, dominated by per-row version ingest). Storage growth observed:
+316 MB for 98 old funds; younger funds have shorter histories, but
full-market storage will be many GB (C: free 47.9 GB at run time) —
monitor before each refill.

| Date | Attempts (day_count) | Done (cum.) | Failed record | NAV rows | Queue | Note |
|---|---:|---:|---:|---:|---:|---|
| 2026-12-25 | 105/200 | 98 | 7 | 308,260 | 402 | batch 1; stop latch tripped once, resumed after cooldown |

Remaining: 30,817 funds not done (402 queued + 30,415 unqueued +
7 failed-in-queue counted in queue). Next chunk refill when queue
runs low; each refill re-derives selection from DB state, so progress
survives restarts and the checkpoint is the DB itself.

Decisions needed from owner before accelerating (none taken here):
raising `quant2_nav_daily_limit` / batch size, a provider path or
explicit exclusion for the money/back-end segment, ingest
optimisation, and any long-running scheduler (currently **manual
resume only; production scheduler NOT enabled**).

## Manual resume commands (owner PC, PowerShell)

```powershell
# status / report (read-only)
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\Public\pfm-nav-sync-20261225\run-navsync.ps1 -Mode status
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\Public\pfm-nav-sync-20261225\run-navsync.ps1 -Mode report
# refill next 500-code chunk when queue is low
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\Public\pfm-nav-sync-20261225\run-navsync.ps1 -Mode enqueue -Extra "--limit 500"
# collect up to 5 batches x 20 (daily cap 200 enforced in DB state)
powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\Public\pfm-nav-sync-20261225\run-navsync.ps1 -Mode run -Extra "--batches 5 --batch-size 20"
```

Each run is a one-off container with only QUANT2+AKSHARE temporarily
on; the running api stays all-switches-off. Stop rules and checkpoint
behaviour are as described above. If a run is interrupted, check
`-Mode status` first — per-fund checkpoint means done funds are never
recollected and failed funds keep their attempt count.

Evidence note: probe/batch stdout logs from the first phase were lost
in a VM runtime restart; all numbers above were re-measured from the
business DB (`quant2_sync_runs`, NAV/version tables) after the run and
cross-checked read-only. No log was reconstructed or fabricated.
