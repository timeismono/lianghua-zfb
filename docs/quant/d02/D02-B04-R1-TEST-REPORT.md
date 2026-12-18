# D02-B04-R1 Test Report

- Specialist (28 B04 + 9 R1 contract): **37 passed**, 1 warning
  (starlette/anyio BlockingPortal deprecation, no business impact).
- Backend full: **463 passed** (454 retained + 9 new), 1 warning,
  EXIT=0, 524.38s. Earlier attempts in this session failed only
  from dev-environment /tmp (512M tmpfs) exhaustion during embedded
  pgserver initdb (3 PG tests) and a TMPDIR permission experiment;
  logs retained in evidence pack; final clean run above is the
  counted result. No test deleted/skipped/weakened.
- Real PostgreSQL catalog check: embedded pgserver (NOT Docker)
  dump in evidence pack: 19 pg_indexes rows (17 contract indexes +
  2 PK backing), 14 pg_constraint rows (12 CHECK + 2 PK);
  `ck_q2_factor_verify_identity` present as contype `c`, no
  `ix_q2_factor_verify_identity` anywhere.
- Migration: single head `0023_quant2_d02b04_corp_action`;
  upgrade head -> alembic check (no new operations) -> downgrade
  0022 -> re-upgrade head -> check, all EXIT=0 (SQLite isolated);
  non-empty downgrade block covered by existing specialist test.
- A02 frozen six files: 6/6 SHA256 unchanged.
- PowerShell syntax / Docker acceptance: **NOT_RUN** in dev
  environment (no PowerShell, no Docker); script Parser self-check
  runs in owner preflight. Embedded PG does not substitute.
