# D02-B02-R1 Acceptance Matrix

| Gate | Status | Evidence |
|---|---|---|
| FUTURE_LEAKAGE | PASS | API JSON 全文回归 + 等号边界清除 |
| NAV_IDENTITY | PASS (engineering) | 0021 关联表、联接/跨市场/未验证负向测试 |
| CURRENCY_BASIS | PASS | 独立币种证据、未知/不一致阻断 |
| IOPV_ISOLATION | BLOCKED (by design) | 无受治理源，正式查询恒阻断 |
| COLLECTION_ISOLATION | PASS | provider 市场/币种验证、未完结隔离 |
| MAPPING_REVISION | PASS | 终止/更正防恢复、历史信念复现 |
| MIGRATION | PASS (SQLite+embedded PG) | 0021 单 head、非空降级阻断 |
| DATA_COVERAGE | PARTIAL | 维持 B02 口径，未放宽 |
| CROSS_SOURCE | BLOCKED | 维持 |
| AUTHORITATIVE_CALENDAR | UNKNOWN | 维持 |
| DOCKER_POSTGRESQL | BLOCKED / NOT_RUN | 等待所有者 PC 40 节点验收 |
| OWNER_ACCEPTANCE | BLOCKED | 等待重新审查，不自行封版 |
