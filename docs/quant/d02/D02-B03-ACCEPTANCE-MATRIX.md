# D02-B03 验收矩阵（正式封版后）

Candidate `387f6e486450dbe0cea5056cfd7b3b40aaea762f`；
封版报告 D02-B03-FINAL-REPORT.md；tag `d02-b03-final`。

| 门禁 | 状态 | 证据 |
|---|---|---|
| ENGINEERING_GATE | PASS | backend 426 passed（开发证据） |
| IDENTITY_GATE | PASS | MARKET:CODE，裸码/UNKNOWN 拒绝，跨市场同码区分 |
| PIT_GATE | PASS | 严格 <cutoff、D 恒 NULL、未来因子不改旧截面、A→B→A |
| FACTOR_VERIFICATION_GATE | BLOCKED | 新浪 hfq 约定已证、除权日语义未交叉核对，UNVERIFIED |
| DATA_COVERAGE_GATE | PARTIAL | 2 证券小样本 |
| CROSS_SOURCE_VERIFIED_GATE | BLOCKED | 东财限流/baostock 连接重置 |
| AUTHORITATIVE_CALENDAR_GATE | UNKNOWN | 保留 |
| FORMAL_RESEARCH_GATE | BLOCKED | 未验证因子禁正式研究，Qlib/Chronos 不消费 |
| MIGRATION_GATE | PASS | 单 head 0022，往返+check，非空降级阻断 |
| FROZEN_SPEC_GATE | PASS | A02 六文件 6/6（封版时重算） |
| DOCKER_POSTGRESQL_GATE | PASS | 所有者 PS5.1 Docker PG16 Run 20261218171621-177008，专项 23 passed 1 warning（starlette/anyio 弃用警告，无业务影响），JUnit 全过 F/E/S=0，idle-in-txn=0，清理验证不存在，EVIDENCE VERIFICATION PASS，Manifest b1dbbd2d…75e0b；两次参数缺失前置失败保留记录 |
| OWNER_ACCEPTANCE_GATE | PASS | 负责人正式批准技术封版（工程验收≠数据质量） |
