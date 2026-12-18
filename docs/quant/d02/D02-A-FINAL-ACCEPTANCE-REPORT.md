# D02-A-FINAL 技术封版验收报告

- 封版决定：项目负责人 2026-12-18 批准 D02-A 技术封版收尾；不批准扩大研究许可、不批准业务数据库升级、不批准合并 main。
- 候选分支：`feature/d02-a-fund-profile-nav-pit-foundation`
- 候选 SHA：`445b56aedb8c88600266b87d213d37acc140258b`
- 验收 Run ID：`20261218104541-376255`
- 最终标记：`D02A_DOCKER_POSTGRESQL_ACCEPTANCE_PASS` / `LOCAL D02-A ACCEPTANCE PASS`

## 1. 所有者 PC 真实 Docker PostgreSQL 证据（最高证据等级）

| 项 | 结果 |
|---|---|
| 环境 | Windows PowerShell 5.1 + Docker PostgreSQL 16.16 隔离环境 |
| Alembic | 单 head `0018_quant2_d02a_r11`；0015→0018→0015→0018 隔离迁移往返通过；`alembic check` 无新增迁移差异 |
| 隔离专项 | 27 passed / 0 failure / 0 error / 0 skipped |
| JUnit | expected=27，seen=27，problems=[]；JUnit SHA256 `2b01f927a0da40f509a0985036d568c369e417c626c800c47e6ff84a8101627d` |
| Manifest SHA256 | `70b4faf2bfbb83255d90c0738464df601627ea90c65f9f7cb204ac327d032116` |
| 约束 | GiST exclusion 真约束、partial unique index、btree_gist 均验证通过 |
| 事务/清理 | 空闲事务 0；临时容器、卷、网络、镜像、凭据文件和构建目录均确认清理 |
| 脚本 LF SHA256 | `87064e2c351cd1d9db64ca2d46f43d63b38c7d4e24d681264cbed9a8997beb0b` |

## 2. 开发环境证据（与 Docker 证据分开标注）

- backend 全量 316 passed（开发环境实跑，非 Docker）。
- SQLite/嵌入式 PostgreSQL 测试仅作开发回归，不替代所有者 PC Docker PostgreSQL 验收结论；两者证据等级不混淆。
- A02 六份冻结文件 SHA256 重算 6/6 与冻结记录全等（2026-12-18 本轮复核）。

## 3. 封版范围

D02-A 八项（档案 SCD Type 2、生命周期、档案补全、净值 PIT 版本、分红、费率、覆盖口径、类型规范化）及 R1/R1.1 完整性修复（身份长度前缀编码、A→B→A 修订保留、PIT 冲突隔离、覆盖门禁、分红完整性外部证据、跨源多字段裁决、迁移回滚阻断）。

## 4. 保留限制（封版不解除）

- `DATA_COVERAGE_GATE=PARTIAL`：真实小样本六只基金、20,709 条版本记录仅为已采集证据，每类 50 / ETF 20 冻结门槛未达。
- `SURVIVORSHIP_BIAS_UNRESOLVED`：历史清盘全集无源，不得宣称解决幸存者偏差。
- `COST_DATA_INCOMPLETE` 适用范围不得擅自解除；费率部分成功仍标记不完整。
- 分红采集哈希仅证明采集记录与入库事件一致，不得解释为独立的外部数据源真实性认证。
- 未证实完整分红历史不得输出正式总收益（TOTAL_RETURN）因子，保持 UNIT_NAV。
- 真实业务数据库未升级至 0018；业务库净值仍为 0 条的覆盖风险不变。
- 不批准 A03 因子开发、不批准 ML、不批准实盘交易；新闻利好不得直接推导基金上涨。

## 5. 标签

- `d02-a-final` annotated tag 指向封版提交（本报告提交后创建，禁止覆盖已有标签、禁止强推）。
