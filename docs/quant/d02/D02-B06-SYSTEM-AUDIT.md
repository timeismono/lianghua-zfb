# D02-B06 系统审计与架构复用矩阵

基线：B05 封版提交（tag `d02-b05-final`，candidate cf121df）。
依据：A02 六冻结文件（F 节数据质量体系）、A02-ACCEPTANCE-CRITERIA、
D02-B-00 计划（B06 六类质量门禁与覆盖报告，泄漏整批失败）、
D02-A 至 B05 封版报告。

## 既有机制审计

- `quant2_data_quality`（0005）：entity_type/entity_key/check_name/
  status/detail/source/checked_at，已被 sync 与 data_routes 使用；
  A02 F.1 明确质量检查入此既有表。**复用为 B06 问题存储**，
  check_name 前缀 `b06:<category>`，detail JSON 含 run_id 与证据。
- `quality_service.check_nav_series`：净值专用检查（重复/正值/跳变/
  陈旧 14 天），保留不改；B06 通用六类检查为新服务，不重复其逻辑。
- PIT 查询：各域版本表 available_at/basis_level/evidence_class
  （B01–B05）；B06 只读消费，严格 `< cutoff`，等于即泄漏。
- B04 公司行为/因子验证、B05 容差与冲突证据：异常跳变仅标记
  「须 B04 证据解释」，不调容差、不改验证状态。
- 数据源注册/冲突治理/采集任务：只读引用，不新增采集。
- 权限：沿用双开关默认关 + 操作员白名单 fail-closed + CSRF 模式。

## 新增（最小）

仅三表（迁移 0025）：`quant2_quality_rule_versions`（版本化规则/
阈值）、`quant2_quality_runs`（幂等运行，available_at=executed_at）、
`quant2_quality_adjudications`（append-only 裁决，DB 约束
formal_research_eligible 恒 false）。不建第二套问题管理系统。

## 复用矩阵

| 能力 | 复用 | 新增 |
|---|---|---|
| 问题存储 | quant2_data_quality | — |
| 规则版本/运行/裁决 | — | 0025 三表 |
| 六类检查 | B04/B05 证据引用 | quality_governance_service |
| 覆盖统计 | 各域版本表只读 | coverage_report |
| API 权限 | 双开关+白名单+CSRF 模式 | quality_governance_routes |
| 验收脚本 | B05 五门禁脚本结构 | B06 契约 29 条/节点 31 |
