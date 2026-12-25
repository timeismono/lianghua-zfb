# Deploy new code (73c6502) to business stack, all switches OFF — 2026-12-25

Owner approved deploying the new code and starting it, switches default off.
Executed by the assistant over SSH on the owner's PC. No NAV sync was run,
main was not merged, no DB rollback, no volume deletion (`down -v` never used).

## Preconditions (measured, identity-locked)

- Compose project `lianghua-s023`; labels `working_dir=C:\Users\曹天赐\lianghua-s023-review`,
  `config_files=docker-compose.yml,compose.s023.local.yml` (api `127.0.0.1:18000`,
  frontend `127.0.0.1:15173`; the local override previously set
  `QUANT2_ENABLED/NEWS_ENABLED/AKSHARE_ENABLED=true`).
- api/frontend exited, db running (healthy), volumes
  `lianghua-s023_postgres_data`, `lianghua-s023_frontend_node_modules`,
  network `lianghua-s023_default`.
- Business DB readonly check: `private_fund_manager` / user `pfm`,
  Alembic `0032_quant2_c09_cov`, 83 public tables,
  quant2_funds=30915, quant2_fund_nav=0, quant2_fund_holdings=268,
  quant2_news_items=40, quant2_news_entity_links=97, quant2_news_fund_impacts=0.
- Pre-upgrade backup present: `C:\Users\Public\lianghua-backups\pfm-business-0011-20261225-184308.dump`
  (621,984 bytes, SHA256 `429ce8d4345bb3989502fa7755283b97457977747622a576a480ef46d63783f3`).
- Independent clone `C:\Users\Public\lianghua-rehearsal-20261225` at
  `73c650257f808e1e9562da177a1d9d7b2bdb87e4`, clean tree. The business Compose
  directory was not checked out or reset.
- Switch inventory: `backend/app/config.py` defines exactly 22 `*_enabled`
  settings, all default `False`; no other `*_ENABLED`/formal switch exists in
  the codebase. Operator/reviewer allowlists
  (`CALENDAR_REVIEWER_USERNAMES`, `CROSS_SOURCE_OPERATOR_USERNAMES`,
  `QUALITY_OPERATOR_USERNAMES`, `CORP_ACTION_REVIEWER_USERNAMES`) default empty.

## Method

Deploy override written to `C:\Users\Public\pfm-deploy-20261225\compose.deploy.yml`
(outside the business directory), layered last:

```
docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml ^
  -f C:\Users\Public\pfm-deploy-20261225\compose.deploy.yml up -d api frontend
```

- `api.build.context` → independent clone `backend`; `frontend` volumes
  `!override` → independent clone `frontend:/workspace` +
  `frontend_node_modules:/workspace/node_modules`.
- All 22 switches set explicitly `"false"` in `api.environment`, overriding the
  old `true` values from `compose.s023.local.yml`; the 4 allowlists set `""`.
  `DATABASE_URL` and other secrets inherited from the existing business `.env`,
  never printed.
- `docker compose config` (filtered) verified before start: project name,
  volume/network names and published ports unchanged, 22×`false`, 4×empty.
- `docker compose build api` exit 0; image `lianghua-s023-api`
  `sha256:f0c68c4a53e6a01e3b4d7b918ca3ce38744fb4ac964e8204b8dacd520a237a96`
  (layers cached from the same 73c6502 content built earlier that day);
  verified inside the image: `0032_quant2_c09_coverage.py` present,
  22 `_enabled` definitions in `app/config.py`.
- `up -d api frontend` exit 0: db `Running`/`Healthy` (not recreated),
  api/frontend `Recreated` and started. New api container labels include the
  deploy override in `config_files`; `working_dir` unchanged.

## Verification (measured after start)

- `GET http://127.0.0.1:18000/health` → 200 `{"status":"ok"}`;
  `GET /ready` → 200 `{"status":"ready"}`.
- `GET http://127.0.0.1:15173/` → 200 (Vite dev page, new frontend code);
  `GET http://127.0.0.1:15173/health` → 200 via proxy to api.
- Switches actually off: `GET /api/v1/quant2/data/status` → 404,
  `GET /api/v1/quant/models` → 404, `GET /api/v1/quant2/news/items` → 404.
- Running api container `printenv`: all 22 `*_ENABLED=false`,
  all 4 `*_USERNAMES` empty.
- api logs: Alembic `Context impl PostgresqlImpl` / `Will assume transactional DDL`
  with no migration run (DB already at head 0032), uvicorn startup complete,
  no errors. Frontend logs: `npm ci` ok, Vite ready; one pre-existing Vue
  template warning in `DataCenterView.vue` (not a deploy failure).
- Readonly recount after start: Alembic `0032_quant2_c09_cov`, 83 tables,
  counts identical to baseline (30915/0/268/40/97/0).
- Independent clone still clean at 73c6502 after frontend start.

## State / gates

- Business stack now runs the new code with every quant/quant2/news/akshare/
  tushare/finnhub/LLM/scheduler switch off and empty operator/reviewer
  allowlists (fail-closed). Formal research remains BLOCKED; no collection,
  scheduler or NAV sync was started. First real NAV sync scope still needs
  separate owner approval.
- To restart later with the same posture, reuse the three-file compose command
  above from the business directory; starting with only the first two files
  would restore the old `true` switches and old code paths.
