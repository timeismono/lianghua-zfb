# C25 — NAV no-NAV-page failures exhaust after one attempt

Status: candidate `43ee71e57eba3aff517853c0371c93dbd3b4a4c1` on
`feature/d02-b-c02-authoritative-calendar` (base `5ca5ff1`), pushed and
ls-remote verified. **NOT deployed.** Deployment needs owner approval
(steps below). Gates unchanged by this change: cross-source VERIFIED
0, formal false; no business-DB write in C25. Switch state was last
read-only verified 23×false in the C24 execution record; this round's
background session could not reach the PC (egress denied,
read_only_preparation), so switches/queue counts were NOT re-verified
live in C25.

## Problem (measured, 2026-12-26 batch log)

Daily batch processed 200, succeeded 164, failed 36 — of which 34 were
the fund-specific "no NAV page" class (24× `Data_netWorthTrend is not
defined`, 10× `Unexpected token '<'`; the other 2 were connect
timeouts). All failures were attempts=1. Queue after the run: 238 =
195 unprocessed fresh funds + 43 failed awaiting retry (7 from
2026-12-25 + 36 from 2026-12-26), because the 500-code chunk had 98
done before the day started and the day's 200 attempts were all fresh
funds ahead of the failed tail.

`run_batch` applied one cap (`quant2_max_retries=3`) to every failure,
so a suspected-deterministic no-page fund burned 2 further daily slots
(attempts 2 and 3) before leaving the queue. The runner already
classified this class (`NO_NAV_PAGE_RE`) but only for the stop latch.

## Change

- Classification single source of truth moved into
  `nav_batch_service` (`RATE_LIMIT_RE`, `NO_NAV_PAGE_RE`,
  `classify_nav_failure`, rate-limit precedence preserved). The
  controlled runner imports them; its stop-latch behaviour is
  unchanged and cannot drift from the exhaustion class.
- `run_batch`: `upstream_no_nav_page` failures exhaust after ONE
  attempt (cap 1); transient/other failures keep
  `quant2_max_retries` (3) with queue-tail rotation. The failed record
  keeps the original error verbatim plus `failure_class`/`exhausted`;
  results carry the same fields. Exhausted funds stay out of default
  refill and remain re-queueable via the runner's explicit
  `--include-failed`.
- Classification remains **suspected-deterministic, not proven**: it
  only shortens the retry cap. It never excludes a fund, upgrades any
  status, or grants formal use. Money-fund NAV is never faked.
- Pre-existing queue entries (attempts=1, 43 funds) are not rewritten
  retroactively; a no-page fund among them exhausts on its next
  failure (attempts=2).
- Latent bug fixed on the way (found by the C25 `--include-failed`
  regression test): `_state()` shallow-copied `params`, sharing
  queue/done/failed with the ORM JSON value, so an enqueue into an
  existing active run mutated the list in place, compared equal
  old-vs-new, and SQLAlchemy skipped the UPDATE — the enqueue reported
  `added>0` but never landed (reproduced locally). This would have
  silently broken the next 500-code refill into the live queue as
  well. `_state()` now deep-copies and `_save()` flags `params`
  modified. No queue data was lost by this bug so far: refills to date
  created a fresh run (insert path), and `run_batch` checkpoints also
  change top-level counters, which forced the UPDATE.

## Quantified saving (corrected口径, upper bound)

Per fund: a newly encountered no-page fund saves **2** future slots
(attempts 2+3 never spent); a fund already queued at attempts=1 saves
**1** slot (exhausts at attempt 2 instead of 3).

Universe exposure (2026-12-25 first-run doc): money-type 981 +
back-end-load names 190 = 1,171, **overlap unknown**, and not every
such fund is proven no-page (classification unproven; some may have a
working page, and no-page failures could also occur outside the
segment). Already attempted no-page: 41 (7 + 34). So the saving is at
most roughly (1,171 − 41) × 2 + 41 × 1 = **2,301 slots ≈ 11.5 days**
of the 200/day quota — slightly less than the naive 1,171 × 2 = 2,342
≈ 12 days, which double-counts the already-attempted funds and assumes
zero overlap / full determinism. Realised saving will be lower if
overlap is material or some segment funds succeed; it is also spread
over the ≥155-day full-market horizon as the queue reaches those
funds, not taken up front.

Near term: tonight's (2026-12-27 21:10) processed count is 200 either
way (195 fresh + ~5 oldest retries). If deployed before tonight,
tonight's fresh no-page failures (34/200 = 17% on 2026-12-26 vs
7/105 ≈ 7% on 2026-12-25 — code-order clustering, so only an
order-of-magnitude guide: roughly 10–35 funds) exhaust immediately,
freeing 2 future slots each, and up to 5 queued retries exhaust at
attempts=2 freeing 1 each. From tomorrow night onward the 200 slots
contain correspondingly fewer repeat no-page retries and more fresh
funds. If deployment waits, each additional day costs roughly that
day's fresh no-page count × 2 future slots (the attempts=1 cohort
grows, but each still saves 1 slot whenever deployed before its
attempt 3).

## Tests / acceptance

New `backend/tests/test_quant2_c25_nav_no_page_exhaust.py` (6 nodes,
Docker required set 396 → 402): both no-page variants exhaust after
one attempt with failed record + original error retained; transient
failure rotates to tail and retries to cap 3; pre-existing attempts=1
exhausts on next no-page failure without retroactive rewrite;
exhausted fund skipped by default enqueue and re-queued by
`--include-failed` (this node caught the `_state` shallow-copy bug);
success path unchanged; classifier single-source identity between
runner and service. Local run (VM venv, sqlite): C25 + nav_batch +
stale-lock suites 14 passed (first run 1 failed — the
`--include-failed` node exposed the `_state` shallow-copy bug above;
failure retained here, fixed, rerun green). **PC W1 + Docker full
acceptance: NOT_RUN** — this background session's egress to the PC
tailnet address was denied (read_only_preparation), so no independent
clone/W1/Docker run happened in C25 and none is claimed. Required
before deployment: independent clone at candidate SHA (never checkout
in the business Compose directory), W1 entry (LF script hashes), then
Docker acceptance expecting JUnit 402/0/0/0 and
`D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`; append the execution
record with log paths/hashes, and only then update the matrices'
PASS line (current PASS remains 396 @ `3b9f415`).

## Deployment (owner approval required — NOT executed in C25)

Both halves must land before the next 21:10 batch, in this order:

1. Rebuild the api image from the candidate commit and restart the
   business stack switches-off with the three-file compose (incl.
   `C:\Users\Public\pfm-deploy-20261225\compose.deploy.yml`); verify
   health 200 and all 23 switches false. (Service-side exhaustion
   lives in the image.)
2. Sync the mounted runner: copy the candidate
   `backend/scripts/nav_batch_controlled.py` over
   `C:\Users\Public\pfm-nav-sync-20261225\nav_batch_controlled.py`
   (keep a dated backup of the old copy; update any hash pin in
   `run-navsync.ps1` if present). Required for single-source
   classification. **Order matters:** the new runner imports
   `batch.RATE_LIMIT_RE`/`classify_nav_failure`, so syncing it before
   the image rebuild would crash the next batch; conversely the old
   runner against the new image still works (its regex is identical
   today) but reintroduces drift risk until synced.
3. Read-only verify: runner `status` mode, queue/done/failed counts
   unchanged (238 / 262 / 43 at C25 writing), switches off.

Rollback: restart the previous api image (switches-off, three-file
compose) and restore the backed-up runner copy. Queue state is
backward compatible (old code ignores `failure_class`/`exhausted`
keys); funds already exhausted under C25 stay out of the queue after
rollback and can be re-queued explicitly with `--include-failed` if
the owner wants the old 3-attempt behaviour for them. No DB migration
in either direction.

## Audit addendum (2026-12-27 afternoon, pre-deployment)

Adversarial self-audit of candidate `43ee71e` found one hole before
owner approval: no-page failures do not trip the runner stop latch,
so an upstream-wide HTML/WAF response (every fund returning
`Unexpected token '<'`) would exhaust up to the whole night's 200
funds after one attempt each, and default enqueue would then skip
them silently forever -- pre-C25 they stayed queued and self-healed.
Fix: runner trips the pause latch when a sub-batch has >=10 no-page
failures with zero successes (`NO_PAGE_STOP_PER_BATCH`), bounding
damage to one sub-batch (20) whose exhausted funds stay re-queueable
via `--include-failed`; a legit dense money/back-end cluster with
neighbouring successes does not trip it. New regression node:
Docker required set 402 -> 403. Local: C25 + nav_batch suites
11 passed. PC W1 + Docker 403 acceptance still NOT_RUN; deployment
still requires owner approval, and the candidate to deploy is this
addendum commit, not `43ee71e` alone.

## Acceptance failure + layout fix (2026-12-27 afternoon)

Owner approved PC W1 + Docker 403 acceptance then switches-off
deployment before the 21:10 batch. W1 entry PASS (selftest 34/34,
static 52/52, preflight manifest
`37482cf1268492f37b4cc9d3def3cb636d8b80c305cd38fb1eda9e2eb5b833f5`).
Docker full acceptance at `c0b042c` FAILED honestly: 400 passed,
3 failed — the three C25 nodes that load the runner died
`FileNotFoundError: /app/scripts/nav_batch_controlled.py`. Root
cause: the acceptance candidate whitelist (`Test-CandidatePath`)
excluded `backend/scripts/`, the build-context mapping copied only
`backend/app|alembic`, and `backend/Dockerfile` never copied
`scripts/`, so the runner existed on the host/VM (local tests
green) but not in the candidate image. Fix: whitelist the exact
runner path, map `backend/scripts/` into the build context,
`COPY scripts ./scripts` in the Dockerfile (deployed image then
also carries the runner), and a regression assertion inside the
existing classification node (node count stays 403). Deployment
did NOT proceed on the failed candidate; rerun entry -> Docker on
the fix commit is required before any deploy.
