# D02-B05 测试报告（开发侧证据）

## 口径

- 既有 Backend 474 项（含 B04 专项 48）全部保留，未删除/跳过/
  弱化；仅 4 处 Alembic head 断言随 head 前移更新
  0023→0024（与历阶段做法一致，断言强度不变）。
- B05 新增专项 45 节点（真实口径）：
  `test_quant2_d02b05_cross_source.py` 34 +
  `test_quant2_d02b05_contracts.py` 11。
- 开发环境真实 Docker/PowerShell = NOT_RUN；嵌入式 PostgreSQL
  （pgserver）结果不冒充 Docker 验收。

## 专项覆盖（任务清单逐项）

同源伪独立识别、独立性未知、跨市场同码区分、不复权/复权口径
隔离、单位转换（手/万元）、合理舍入差异（600519 真实值）、
超容差数值冲突、数据源更新滞后（巨潮真实滞后）、缺失不补零、
复合公司行为及事件粒度差异（300750 年度+特别）、不同因子基准
比较（步进比例/未知基准阻断）、未来源记录阻断、未来验证证据/
治理阻断、A→B→A 版本复现、跨源冲突不错误放行（候选选择后仍
CONFLICTED）、历史 cutoff 严格边界、当前 vs 历史 PIT 隔离、
VERIFIED_HISTORICAL_PIT 仍非正式、superseded 派生、版本冲突、
服务权限及 CSRF（双开关默认关/登录/操作员白名单 fail-closed）、
真实 PostgreSQL 约束（formal 锁/VERIFIED 门/选择依据/独立计数/
谱系证据）、迁移往返+alembic check+非空降级保护、冻结六文件
原始哈希、脚本节点/head、契约三门禁（schema 60 条对账、SQL
模板逐字执行、冻结二进制机制、预检/清理结构）。

## 结果

- B05 专项：45 passed（开发侧，含嵌入式真实 PG）。
- 全量 Backend：518 passed / 1 failed / 0 skipped（474 既有 + 45 新增 = 519；分块运行并在块间清理嵌入式 PG 临时目录，/tmp 为 512M tmpfs）
- 唯一失败 `test_b02_api_default_off_and_auth` 为既有日期边界问题：2026-12-18 16:06 UTC（上海 12-19 00:06）映射 valid_from（上海日）与查询日（UTC 日）不一致返回 MISSING 而非 UNKNOWN；已在 B04 封版提交 fabb79d 上同条件复现，非 B05 回归，未擅自修改 B02 测试/服务，留待所有者裁定。
- 迁移：0024 单 head；upgrade/downgrade 0023/re-upgrade/
  alembic check 隔离验证通过；非空降级被阻断且数据保留。
- 验收脚本 LF SHA256：bfef1d1b53a5a1006faa7bfda66927ba6167199930dd076cc6894b74ff855e29。
- 候选 SHA：5f31e66ade43db23052f8b61de2a554082c09e29（证据包提交另行记录，代码不变）。
