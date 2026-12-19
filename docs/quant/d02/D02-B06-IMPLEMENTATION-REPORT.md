# D02-B06 实施报告 — 数据质量门禁与覆盖率治理

- 分支 `feature/d02-b06-data-quality-governance`（自 B05 封版提交）。
- 服务 `quality_governance_service`：六类检查纯函数 + 持久化运行
  （问题入既有 `quant2_data_quality`）+ 版本化规则 + append-only
  裁决 + 七域覆盖报告 + 历史时点质量查询。
- 迁移 `0025_quant2_d02b06_quality` 单 head，非空降级阻断，
  历史迁移未改，原始数据语义未改、信任等级未提升。
- API `/api/v1/quant2/quality-governance/*`：双开关默认关 404，
  读登录，写操作员白名单（空=无人）+CSRF。无交易/正式研究放行。
- 永久门禁继承：SCHEMA_CONTRACT（29 条）、SQL 单一模板、
  FROZEN_BINARY_INTEGRITY（6/6）、WINDOWS_PREFLIGHT、
  EVIDENCE_AND_CLEANUP；env 挂载路径、Docker 模式缺失硬 FAIL、
  禁 fallback/skip/xfail。
- Docker/PowerShell 开发环境 NOT_RUN，待所有者验收；不自封 B06。
- 门禁保留：COVERAGE=PARTIAL、CROSS_SOURCE/FORMAL_RESEARCH=BLOCKED、
  CALENDAR=UNKNOWN、真实 VERIFIED=0、模型/策略/实盘未开启。
