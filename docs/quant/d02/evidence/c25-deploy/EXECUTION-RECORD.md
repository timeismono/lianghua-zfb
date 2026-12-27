# C25 acceptance + switches-off deployment (2026-12-27)

Owner approval 2026-12-27 15:33 HKT: PC W1 + Docker 403
acceptance, then deploy C25 incl. pause-latch fix before the
21:10 NAV batch, switches all off.

## Candidate chain

- `43ee71e` C25 no-page 1-attempt exhaust; `0ad1886` archive;
  `c0b042c` pause-latch audit fix (nodes 403).
- First Docker run at `c0b042c`: W1 entry PASS, Docker FAIL
  400/403 (3 runner-loading nodes FileNotFound
  `/app/scripts/nav_batch_controlled.py`; whitelist/buildctx/
  Dockerfile excluded `backend/scripts/`). Failure retained in
  D02-C25 doc; deployment did not proceed.
- Fix candidate `d6e748282e88fc2dc69ae1725b50b4605a34420f`:
  whitelist exact runner path, buildctx maps `backend/scripts/`,
  Dockerfile `COPY scripts ./scripts`, regression assertion in
  existing classification node (count stays 403). Pushed; main
  `a0da1a2` untouched.

## Acceptance rerun (PC, independent clone)

Clone `C:\Users\Public\lianghua-c25-20261227`, HEAD d6e7482,
clean; business Compose dir never checked out.

- W1 entry PASS exit 0 (16:18-16:24 HKT), selftest 34/34 +
  static 52/52, preflight manifest
  `2b0bad43e5f2df454da5d3f05a4fb2d2a1b84ca0a28c0b4cf9d4d099f6248eeb`,
  w1-entry.log SHA256
  `cd4791d9f11c60a388c1147ba4419c3c9e717735bf7c0e4373711c35f7c7b268`.
- Docker full PASS exit 0 (16:25-16:38 HKT), pytest 403 passed,
  JUnit 403/0/0/0, junit SHA256
  `a7df443f877a5826e16f02a68baf3779446a91586214a60c12e2104d155e950a`,
  manifest SHA256 same as preflight `2b0bad43...`, acceptance.log
  SHA256
  `05cf07521b136e7c153ec0b0ef59d71238c8736288c04e9e3b7ba955a9815b03`,
  run dir `20261227162506-461675`.

## Deployment (16:39 HKT, switches off)

- Override repointed (dated backup kept) to C25 clone; filtered
  compose config: 23 switches false, 4 allowlists empty.
- api rebuilt `sha256:fda449ed96deb4e430ece9b343777afe995f417988d59070be9f11e36b0780ee`
  (was `4285537e...093b`); api/frontend recreated; db container
  id unchanged `cb447144...1853`, healthy; health 200,
  quant2 status 404.
- Counts before = after: funds 30915, nav_rows 773175,
  nav_funds 262, calendar 1460, lineage 23, announcements 4,
  reviews 4, snapshots 4, Alembic 0032.
- Runner synced after image: mounted
  `C:\Users\Public\pfm-nav-sync-20261225\nav_batch_controlled.py`
  old SHA256 `7aa36766...` backed up as
  `nav_batch_controlled.py.bak-20261227-c25`, new SHA256
  `ec28936bf783e752acecd49d3bf034cb04dcd67db6fdb959022627dd9dbccf99`
  (CRLF copy; LF blob `c1ce9eda...`), identical to image
  `/app/scripts/nav_batch_controlled.py`.
- Image check: `NO_PAGE_STOP_PER_BATCH=10`,
  classify no-page -> `upstream_no_nav_page`, 429 -> `rate_limit`.
- Batch readiness: `run-navsync.ps1 -Mode status` exit 0 via
  three-file compose one-off (new image + new mounted runner);
  queue 238, done 262, failed 43 (attempts=1, exhaust on next
  no-page failure), paused false, day_count 200 (2026-12-26).
  Tonight 21:10 batch will run the C25 code. No main merge, no
  business-data change, formal stays false, gates unchanged.
