# D02-B03 验收矩阵

| 门禁 | 状态 | 证据 |
|---|---|---|
| ENGINEERING_GATE | PASS | backend 全量见测试报告 |
| IDENTITY_GATE | PASS | MARKET:CODE，裸码/UNKNOWN 拒绝，跨市场同码区分 |
| PIT_GATE | PASS | 严格 <cutoff、D 恒 NULL、未来因子不改旧截面、A→B→A |
| FACTOR_VERIFICATION_GATE | BLOCKED | 新浪 hfq 约定已证、除权日语义未交叉核对，UNVERIFIED |
| DATA_COVERAGE_GATE | PARTIAL | 2 证券小样本 |
| CROSS_SOURCE_VERIFIED_GATE | BLOCKED | 东财限流/baostock 连接重置 |
| AUTHORITATIVE_CALENDAR_GATE | UNKNOWN | 保留 |
| MIGRATION_GATE | PASS | 单 head 0022，往返+check，非空降级阻断 |
| FROZEN_SPEC_GATE | PASS | A02 六文件 6/6 |
| DOCKER_POSTGRESQL_GATE | BLOCKED/NOT_RUN | 待所有者 PC 23 节点验收 |
| OWNER_ACCEPTANCE_GATE | BLOCKED | 待审查 |
