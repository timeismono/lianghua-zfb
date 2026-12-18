# D02-B04 验收矩阵（候选，待所有者验收）

| 门禁 | 状态 | 证据 |
|---|---|---|
| ENGINEERING_GATE | PASS | 专项 28 passed；全量见测试报告 |
| IDENTITY_GATE | PASS | MARKET:CODE，裸码/UNKNOWN 拒绝 |
| CORPORATE_ACTION_GATE | PARTIAL | 八类事件模型+三样本；二级聚合、无官方原件、配股/拆股未证实 |
| FACTOR_CONVENTION_GATE | PARTIAL | CUMULATIVE 两样本数值精确，300750 偏差未决 |
| FACTOR_EVENT_MAPPING_GATE | PARTIAL | 变动日=除权日三样本；同日多事件 subtype 区分 |
| FACTOR_NUMERIC_GATE | PARTIAL | 600519/000001 PASS，300750 FAIL（2.34e-5） |
| FACTOR_HISTORICAL_PIT_GATE | BLOCKED | 补采 first-observed，历史可知/修订完整性未证 |
| PIT_ENGINE_GATE | PASS | 严格 <cutoff、D 恒 NULL、A→B→A、冲突隔离、未来不改旧截面 |
| DATA_COVERAGE_GATE | PARTIAL | 3 样本探针级 |
| CROSS_SOURCE_VERIFIED_GATE | BLOCKED | 巨潮/新浪差异实证，BaoStock 重置，东财未接 |
| AUTHORITATIVE_CALENDAR_GATE | UNKNOWN | 保留 |
| MIGRATION_GATE | PASS | 单 head 0023，往返+check，非空降级阻断 |
| FROZEN_SPEC_GATE | PASS | A02 六文件 6/6 |
| DOCKER_POSTGRESQL_GATE | BLOCKED/NOT_RUN | 待所有者 PC 28 节点验收 |
| OWNER_ACCEPTANCE_GATE | BLOCKED | 待审查；不自封 B04 |
