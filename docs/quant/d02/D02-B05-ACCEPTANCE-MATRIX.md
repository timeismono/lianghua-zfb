# D02-B05 验收矩阵（21 项门禁独立记录）

工程机制与真实数据分开判定；开发环境真实 Docker/PowerShell
= NOT_RUN，待所有者 Windows 验收。

| # | 门禁 | 状态 | 依据 |
|---|---|---|---|
| 1 | ENGINEERING_GATE | CONDITIONAL_PASS（开发侧） | 服务/API/迁移/专项 45 节点通过；待所有者 Docker 验收确认 |
| 2 | SOURCE_LINEAGE_GATE | PARTIAL | 9 条接口谱系登记；上游授权 UNVERIFIED、更新/修订政策 UNKNOWN |
| 3 | SOURCE_INDEPENDENCE_GATE | UNKNOWN | 真实源对无独立性证据；同上游伪独立可识别 |
| 4 | UNIT_NORMALIZATION_GATE | PASS（工程） | 股/手、元/千元/万元、每股/每10股标准化+未知单位阻断测试 |
| 5 | SEMANTIC_COMPARABILITY_GATE | PASS（工程） | 复权口径隔离、因子基准、事件粒度、语义不一致阻断测试 |
| 6 | CROSS_SOURCE_ENGINE_GATE | PASS（工程） | 比较引擎三域接通、差异分类、证据 append-only |
| 7 | CROSS_SOURCE_VERIFIED_GATE | BLOCKED | 真实样本 VERIFIED_* = 0（无独立源对） |
| 8 | CONFLICT_GOVERNANCE_GATE | PASS（工程）/真实冲突未决 | 治理历史、候选选择不放行；300750 粒度冲突保留 |
| 9 | PIT_ENGINE_GATE | PASS（工程） | 四层严格 cutoff、未来阻断、A→B→A 复现测试 |
| 10 | HISTORICAL_PIT_DATA_GATE | BLOCKED | 补采 first-observed，历史可知未证 |
| 11 | DATA_COVERAGE_GATE | PARTIAL | 3 样本探针级，非全市场/全历史 |
| 12 | FACTOR_VERIFICATION_GATE | PARTIAL/BLOCKED | 600519/000001 当前语义沿 B04；300750 numeric FAIL 保留；历史 PIT BLOCKED |
| 13 | AUTHORITATIVE_CALENDAR_GATE | UNKNOWN | 除权日交易日属性未以权威日历核验 |
| 14 | MIGRATION_GATE | CONDITIONAL_PASS（开发侧） | 0024 单 head、往返/非空降级保护/隔离 PG 约束；待 Docker |
| 15 | SCHEMA_CONTRACT_GATE | PASS（开发侧） | 60 条契约 ORM/迁移/真实 PG 目录对账 |
| 16 | SQL_EXECUTION_CONSISTENCY_GATE | PASS（开发侧） | 模板单一来源、逐字执行、无位置 GROUP BY |
| 17 | FROZEN_BINARY_INTEGRITY_GATE | PASS（开发侧） | blob 二进制提取机制+原始哈希 6/6+只读挂载 |
| 18 | WINDOWS_PREFLIGHT_GATE | NOT_RUN | 脚本含预检；所有者 PC 未运行 |
| 19 | DOCKER_POSTGRESQL_GATE | NOT_RUN/BLOCKED | 开发环境无 Docker 验收；嵌入式 PG 不替代 |
| 20 | OWNER_ACCEPTANCE_GATE | BLOCKED | 待所有者验收，不自封 B05 |
| 21 | FORMAL_RESEARCH_GATE | BLOCKED | 未验证数据不进 Qlib/Chronos/正式研究 |

## 验收对象

- 分支 feature/d02-b05-cross-source-governance；候选 SHA 见
  TEST-REPORT/证据包（提交后锁定）。
- Alembic head 0024_quant2_d02b05_xsrc（单 head）。
- 专项节点 45（cross_source 34 + contracts 11，真实口径）。
- 验收脚本 D02-B05-Docker-PG-Acceptance.ps1（LF SHA256 见
  TEST-REPORT）。
