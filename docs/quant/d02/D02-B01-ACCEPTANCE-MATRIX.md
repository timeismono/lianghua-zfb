# D02-B01 验收矩阵

| 门禁 | 结果 | 证据 |
|---|---|---|
| ENGINEERING_GATE | PASS | 档案/别名/版本/PIT/冲突/API 全实现，专项 17 例 |
| PIT_GATE | PASS | MARKET_CLOSE A 16:00、四类证据、严格 <cutoff、泄漏整批失败 |
| IDENTITY_GATE | PASS | 命名空间身份、别名碰撞拒绝、裸代码拒绝 |
| CONFLICT_GATE | PASS | 字段级容差、单位不直比、无优先级隔离、批准优先级确定性 |
| MIGRATION_GATE | PASS | 0019 单 head、往返+check 无差异、非空降级阻断 |
| DATA_COVERAGE_GATE | PARTIAL | 采集十年/发布以来；双源缺失、amount/change_pct 缺失、历史 A 级每指数 1 日 |
| CROSS_SOURCE_GATE | BLOCKED | 东财限流未取得，INSUFFICIENT_SINGLE_SOURCE |
| DOCKER_POSTGRESQL_GATE | BLOCKED/NOT_RUN | 脚本已备（17 节点），待所有者 PC 实跑 |
| OWNER_ACCEPTANCE_GATE | BLOCKED | 待负责人本地 Docker 验收，不自行封版 |

保留限制：上游授权 UNVERIFIED；种子档案属性待发布机构核实；
工作日缺失为估计非权威日历；B 级补采历史截面不可用；
未推进 B02–B06/A03/ML/实盘/合并/业务库升级。
