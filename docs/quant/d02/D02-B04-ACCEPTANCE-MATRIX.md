# D02-B04 验收矩阵（正式封版后）

R3 Candidate `e8d6c341fed68d046ce6237d4d4ed19566968b71`；
封版报告 D02-B04-FINAL-REPORT.md；tag `d02-b04-final`。
工程验收通过 ≠ 真实数据质量验收通过；PARTIAL/BLOCKED/UNKNOWN
门禁不因封版升级。

| 门禁 | 状态 | 证据 |
|---|---|---|
| ENGINEERING_GATE | PASS | Backend 474 passed（开发侧）；Docker 专项 48/48（所有者终端报告，未归档原始文件） |
| LOCAL_EVIDENCE_GATE | PASS | 开发侧 Backend 474、冻结 blob 哈希 6/6、脚本 LF 哈希与所有者一致、远程 SHA 核对 |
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
| FORMAL_RESEARCH_GATE | BLOCKED | 未验证数据禁正式研究，Qlib/Chronos 不消费 |
| MIGRATION_GATE | PASS | 单 head 0023，往返+check，非空降级阻断 |
| SCHEMA_CONTRACT_GATE | PASS | 数据库结构契约 37/37（所有者 Run 20261218231637-306633） |
| FROZEN_SPEC_GATE | PASS | A02 六文件 Git blob 原始 SHA256 6/6（封版时重算） |
| DOCKER_POSTGRESQL_GATE | PASS | 所有者隔离 Docker PostgreSQL Run 20261218231637-306633，专项 48/48、结构契约 37/37、JUnit F/E/S=0/0/0、Manifest/JUnit Integrity PASS、idle-in-transaction=0、隔离资源及 frozen-ctx 清理通过、退出码 0、D02-B04-R3 EVIDENCE VERIFICATION: PASS；Manifest 87b9c454…01981；三次前置失败保留记录（见 FINAL-REPORT） |
| OWNER_ACCEPTANCE_GATE | PASS | 负责人 2026-12-18 正式批准技术封版（不批准合并 main/大规模采集/正式研究/实盘） |
