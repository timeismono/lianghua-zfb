# D02-B04-R2 Acceptance Matrix

| Gate / item | Result | Evidence |
|---|---|---|
| Owner failure reproduced verbatim | PASS | Extracted R1 PS SQL on real PG 16.2: identical GroupingError |
| GROUP BY aggregate fixed | PASS | Explicit column GROUP BY in `index_exact` template |
| All PS acceptance SQL executed verbatim on real PG | PASS | 9 templates + 2 identity statements, outputs vs PS expected |
| Schema contract entries (37) exact | PASS | TABLE/PK/INDEX/CHECK/FKCOUNT/UNIQUECOUNT strings equal |
| Similar-divergence audit | PASS | No other positional GROUP BY/aggregate constructs; all select accounted |
| Permanent regression (PS SQL == verified SQL) | PASS | 4 R2 nodes in required list (41 total) |
| Specialist B04+R1+R2 | PASS | 41 passed |
| Backend full | PASS | 467 passed (463+4), EXIT=0 |
| Migration roundtrip + alembic check | PASS | 0023 single head, check clean, non-empty downgrade guard in suite |
| Frozen A02 six files | PASS | SHA256 6/6 |
| Business/ORM/migration changes | NONE | Script + tests + docs only |
| DATA_COVERAGE | PARTIAL | unchanged |
| CROSS_SOURCE_VERIFIED | BLOCKED | unchanged |
| AUTHORITATIVE_CALENDAR | UNKNOWN | unchanged |
| FACTOR_HISTORICAL_PIT / FORMAL_RESEARCH | BLOCKED | unchanged |
| DOCKER_POSTGRESQL | BLOCKED / NOT_RUN | owner PC re-acceptance pending |
| OWNER_ACCEPTANCE | BLOCKED | pending |

No B04 seal, no B05, no main merge, no business-DB change.
