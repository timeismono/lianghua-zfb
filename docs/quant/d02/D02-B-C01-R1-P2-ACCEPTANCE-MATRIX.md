# D02-B-C01-R1-P2 Acceptance Matrix

| Item | Result |
|---|---|
| Request start / fund / model switch: gate unknown-BLOCKED + old forecast cleared synchronously | PASS (dev runtime+wiring) |
| Version token + AbortController: stale A ALLOWED cannot overwrite B BLOCKED | PASS (dev runtime race) |
| Only ALLOWED + formal_research_eligible=true consumes; UNKNOWN/PENDING/missing/contradictory BLOCKED | PASS (dev runtime matrix) |
| Historical real NAV retained while blocked | PASS (dev runtime) |
| PG identity mismatch (db/user/instance): CREATE=0 DROP=0, connection released | PASS (dev counting simulation) |
| Schema create/commit failure: no cleanup DROP | PASS (dev counting simulation) |
| Legit instance: re-verify then DROP only this run's created schema | PASS (dev simulation + embedded PG real) |
| External PG requires complete per-run identity credentials | PASS (dev) |
| Single-round full backend 700/700 f/e/s=0 | PASS (dev) |
| Specialized 42/42, frontend runtime + production build | PASS (dev) |
| Frozen 6/6, head 0025 single | PASS (dev) |
| Docker PostgreSQL 134 nodes | NOT_RUN (owner PC) |
| PowerShell 5.1 Parser | NOT_RUN (owner PC); static check only |
| FORMAL_RESEARCH / CROSS_SOURCE_VERIFIED / A03_ML / LIVE_TRADING | BLOCKED |

Script LF SHA256:
`0ca682a354a47d7d8b67a015c547f9ba232f2434875c04dbb20cfe34815722a8`.
Stop for independent re-audit; no self-seal, no C02, no main merge.
