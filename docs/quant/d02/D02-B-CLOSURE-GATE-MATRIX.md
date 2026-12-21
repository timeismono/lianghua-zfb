# D02-B 收口门禁矩阵

- 基线：tag `d02-b06-final` → `016619e4a37c3da14bc3bec53e6578d841aaa5e1`，验收候选 `0968e3c37ce0d1961ad076d54dfb91389ed16ed1`，Alembic `0025_quant2_d02b06_quality` 单 head。
- 性质：只读审计与工程设计；不改标签/冻结规范/业务代码/迁移/测试，不合并 main，不升级业务库，不大采集，不训练模型，不启动 A03/B07，不开放实盘。
- 证据口径：开发侧代码/Git/测试收集为本轮实测；所有者 Docker 证据为终端报告固化，原始日志未入仓；模拟数据不计真实覆盖，未知记 UNKNOWN。

| 门禁 | 状态 | 依据 |
|---|---|---|
| ENGINEERING_CHAIN | PASS | 线性封版/单head/冻结6/6/658节点 |
| DOCKER_OWNER_ACCEPTANCE | PASS(终端报告) | B01-B06 Run固化,原始文件待归档 |
| PIT_ENGINE | PASS | 严格<cutoff三模式截面审计 |
| RESEARCH_CHAIN_ENFORCEMENT | PASS | C01封存 d02-b-c01-final,候选a36065a,Owner Run 20261219205442-935797,Docker134/134(终端报告) |
| AUTHORITATIVE_CALENDAR | UNKNOWN | BSE/US/历史/R1-R6 |
| DATA_COVERAGE | PARTIAL | 分母UNKNOWN,商品MISSING行业BLOCKED |
| CROSS_SOURCE_VERIFIED | BLOCKED | 真实VERIFIED=0 |
| FACTOR_HISTORICAL_PIT | BLOCKED | 历史可得UNKNOWN |
| FORMAL_RESEARCH | BLOCKED | 未验证不进模型 |
| A03_ML | BLOCKED | 前置未满足未批准 |
| LIVE_TRADING | BLOCKED | 无实盘能力 |
| MAIN_MERGE/BUSINESS_DB | NOT_APPROVED | 未合并未升级 |

## C02-R1-P1 封存更新（2026-12-21）

验收 Candidate `b26ebacec9769d65d0fb62135bf2cbd5c21df833`，
Owner Run `20261221095527-783846`，Docker 166/166、Manifest
201/201、冻结 6/6、证据上下文 4/4（所有者 PC 终端输出与哈希
核验，原始日志未入仓）；Backend 全量 732/732 为开发环境证据。
工程验收 PASS ≠ 数据验收 PASS ≠ 正式研究准入（仍 BLOCKED）。
详见 D02-B-C02-R1-P1-FINAL-REPORT.md。

| 门禁 | 状态 | 依据 |
|---|---|---|
| ENGINEERING | PASS | C02-R1-P1 封存 |
| DOCKER_ACCEPTANCE | PASS | Owner Run 20261221095527-783846 |
| EVIDENCE_INTEGRITY | PASS | Manifest/JUnit 哈希核验 |
| C02_R1_P1 | CLOSED | 工程整改封存 |
| DATA_EVIDENCE | PARTIAL | 转录非原件、未审核准入 |
| HISTORICAL_PIT | PARTIAL | 历史年度证据缺失 |
| FUND_POLICY | PARTIAL | 无持久化、无真实样本 |
| AUTHORITATIVE_CALENDAR | UNKNOWN | BSE/NYSE 未准入、R1-R6 未裁决 |
| CROSS_SOURCE_VERIFIED | BLOCKED | 独立性不可证、VERIFIED=0 |
| FORMAL_RESEARCH | BLOCKED | 未解除 |
| LIVE | BLOCKED | 无实盘能力 |
