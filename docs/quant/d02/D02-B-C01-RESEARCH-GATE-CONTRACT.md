# D02-B-C01 统一服务端研究门禁契约

实现：backend/app/quant2/services/research_gate_service.py（规则版本 d02-b-c01-v1）；路由适配 backend/app/quant2/api/gate_deps.py。

## 分类

| 类别 | 含义 | 处置 |
|---|---|---|
| RAW_BROWSE | 原始浏览（基金档案、原始净值曲线、注册表） | 允许，gate_status=ALLOWED_RAW |
| QUALITY_DIAGNOSTIC | 质量/覆盖诊断 | 允许，formal_research_eligible=false |
| HISTORICAL_ARCHIVE | 历史档案元数据 | 允许元数据，archive_status=LEGACY_UNVERIFIED |
| FORMAL_SCREENING_RANKING_FACTOR | 正式筛选/排名/因子 | 硬阻断 403 |
| FORMAL_BACKTEST_MODEL | 正式回测/模型/预测 | 硬阻断 403 |

## 统一 payload 字段

gate_status、category、eligible、formal_research_eligible、research_input_eligible、reason_codes、data_snapshot_hash（存在时）、cutoff、evidence、rule_version、global_gates。

服务层抛 ResearchGateBlocked（携带完整 gate payload）；路由层转 HTTP 403，detail 为 gate dict。前端 api.ts 将 dict detail 格式化为 "gate_status: reason_codes"。

## 全局门禁（服务端写死，不读客户端参数/管理员/开关/缓存）

| 门禁 | 状态 |
|---|---|
| RESEARCH_CHAIN_ENFORCEMENT | PASS_PENDING_OWNER_ACCEPTANCE |
| FORMAL_RESEARCH | BLOCKED |
| CROSS_SOURCE_VERIFIED | BLOCKED |
| FACTOR_HISTORICAL_PIT | BLOCKED |
| A03_ML | BLOCKED |
| LIVE_TRADING | BLOCKED |
| AUTHORITATIVE_CALENDAR | UNKNOWN |
| DATA_COVERAGE | PARTIAL |

全局 reason_codes：FORMAL_RESEARCH_BLOCKED、CROSS_SOURCE_VERIFIED_BLOCKED、FACTOR_HISTORICAL_PIT_BLOCKED、AUTHORITATIVE_CALENDAR_UNKNOWN、DATA_COVERAGE_PARTIAL、LEGACY_PIT_UNVERIFIED。

## B05/B06 衔接

evaluate_section_evidence 复用 B06 quality_governance_service.audit_section_by_ids（B06 内部继续复用 B05 证据完整校验），返回本地 research_input_eligible、section_status、claimed/research-input IDs、B06 rule version、input_hash（作 data_snapshot_hash）、section audit 摘要/issues/classifications。即使 B06 局部 PASS：research_input_eligible=true，但 eligible=false、formal_research_eligible=false、gate_status=BLOCKED。

严格 PIT：available_at < cutoff；等于 cutoff 排除。quant_data.adapt 改 available_at >= cutoff 跳过；benchmark 查询改 available_at < cutoff。

## 历史结果契约

历史行不删除；路由只返回档案元数据与 gate，不再返回评分、排名、置信度等级、stability/validation result JSON、factor IC/correlation/ablation/nested payload、forecast 分位数、quant validation scoring。标记 archive_status=LEGACY_UNVERIFIED、archive_status_alt=ARCHIVED_CONDITIONAL、formal_use=PROHIBITED；summary/result/forecasts/scoring 置空或 None；rankings/exclusions total=0、items=[]，仅 archived_results 计数。

## Coverage 语义

coverage.eligible 恒 false、formal_research_eligible=false，原 legacy 覆盖门槛改名 legacy_coverage_eligible；coverage_summary/coverage_detail eligible_for_scoring=0、eligible_entities=0（正式），legacy 计数单列 legacy_coverage_eligible / legacy_eligible_entities。
