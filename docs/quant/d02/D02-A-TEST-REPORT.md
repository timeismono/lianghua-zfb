# D02-A 测试报告

- 专项 `tests/test_quant2_d02a_foundation.py`：13 passed（真实执行，
  无跳过冒充）。覆盖 SCD 关旧开新/PIT 严格截止/同日重复与冲突隔离/
  倒填拒绝回滚/清盘保留与幸存者标记/分类映射/enrich 幂等/
  净值修订案例 C/同载荷 H/D 级/分红转换与总收益向量/费率解析隔离/
  覆盖去重/API 默认关 404。
- 真实 PostgreSQL（嵌入式 pgserver，非 Docker）：迁移 0016 全链
  upgrade、区间重叠 DB 拒绝（嵌入式无 btree_gist，走触发器+
  advisory lock 兜底路径实测；Docker 官方镜像走 exclusion 路径待
  所有者 PC 验证）、partial unique、双连接并发至多一当前版。
- Alembic：单 head `0016_quant2_d02a_foundation`；SQLite 升/降/升
  （既有迁移测试更新 head 预期）；`alembic check` 无模型差异。
- Backend 全量：见 ACCEPTANCE-MATRIX（基线 277，修复两处回归后重跑：
  head 预期更新、无效净值不入版本表）。
- Docker PostgreSQL：脚本交付，VM NOT_RUN / BLOCKED，不以嵌入式代替。
- 真实采集小样本：6 只隔离库成功（见 DATA-COVERAGE），失败项
  （费率 indicator）如实记录并已加兜底。
