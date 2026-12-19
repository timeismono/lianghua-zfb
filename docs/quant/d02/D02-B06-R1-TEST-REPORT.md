# D02-B06-R1 测试报告

- B06 专项：51 passed（原 31 + R1 新增 20），1 warning
  （starlette/anyio BlockingPortal 弃用警告，无业务影响）。
- 全量：617 passed（原 597 + 20，B05 92 节点保留），分四块
  124+163+191+139；首次整组运行因 /tmp 填满在 sessionfinish
  失败，日志保留证据包，清理后分块整组重跑全过。
- 16 项强制反例全部真实执行：空域未知分母、零收盘、10->0、
  同载荷异版重复计数、同记录重复、A->B->A、未来版本存在
  不破坏历史、截面纳入未来整批失败、未来不掩盖过期、
  截止后不填缺失、应有集合变哈希、available 变哈希、
  CONFLICTED 不计有效、基金 daily_growth_pct ORM 适配、
  阈值 Infinity/NaN/负值、预检引用不存在文件负向。
  ORM/覆盖/run/历史/幂等场景均为 DB 级端到端。
- Schema 契约 29 条 ORM 对账 + PS SQL 模板原文在真实
  PostgreSQL（嵌入式 16.2，开发侧）逐字执行对期望；
  冻结六文件原始 SHA256 6/6；迁移 0025 往返+非空阻断。
- Docker/PowerShell 本环境 NOT_RUN，不冒充所有者验收。
