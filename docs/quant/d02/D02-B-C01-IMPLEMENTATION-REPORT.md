# D02-B-C01 实施报告

## 新增

- backend/app/quant2/services/research_gate_service.py：统一门禁契约（规则版本 d02-b-c01-v1）、全局门禁、archive payload、B06 section evidence 复用、operator 并集。
- backend/app/quant2/api/gate_deps.py：require_operator（CSRF+白名单）、blocked_http（gate→403）。
- backend/tests/test_quant2_d02bc01_research_gate.py：16 反例 + 4 contract/PG 节点 = 20 节点。
- docs/quant/d02/D02-B-C01-Docker-PG-Acceptance.ps1：仿 B06 结构，112 节点（B06 92 + C01 20），env 挂载脚本与冻结目录，缺挂载硬 FAIL。

## 修改（封堵清单）

- screener_service：run_screening/compare_funds/walk_forward_validation 硬阻断；fund_analysis 原始浏览化（factors=None）；research_report 档案化；coverage 语义修正。
- validation_service：_eligible_items/stability_analysis/validation_v2/run_stability/run_validation 硬阻断；latest_confidence 档案化；coverage_detail 正式计数归零；confidence_for 加 formal/archive 标记。
- factor_research_service：research_universe/build_panel/factor_ic_table/factor_correlation/select_slim_factors/ablation_models/run_ablation/regime_analysis/nested_validation/judge_factors/run_factor_research 全部函数体首行硬阻断。
- quant_data：严格 PIT（available_at>=cutoff 跳过，benchmark available_at<cutoff）。
- quant_service：build_snapshot/create_job/claim_next_job/process_job 硬阻断；run_once 后台 no-op。
- screener_routes/factor_routes/api/quant：研究写 OP+CSRF+403 gate；rankings/exclusions/confidence/IC/correlation/validation/experiments/forecasts/quant validation 档案化，不再返回评分/排名/置信/分位数/scoring；_latest_result 恒 None。
- 治理写路由 operator 统一：data/foundation/index/etf/stock/corporate_action/news/calendar（sync/ingest）；calendar review 保留 reviewer 白名单。
- news_routes：news_fund_impact signal_eligible 恒 false + formal=false + gate。
- 前端最小展示：ScreenerView/FactorView 增加 FORMAL_RESEARCH BLOCKED（D02-B-C01）横幅与 Legacy 标签；api.ts 格式化 gate detail。前端 build 验证见 TEST-REPORT。

## 不变项

Alembic head 0025_quant2_d02b06_quality 单 head，无新迁移；A02 冻结六文件未改（SHA256 6/6，见 TEST-REPORT）；开关默认关；业务库未连未改；main 未合并；历史行未删除。

## 门禁矩阵

RESEARCH_CHAIN_ENFORCEMENT=PASS（待所有者验收）；FORMAL_RESEARCH=BLOCKED；CROSS_SOURCE_VERIFIED=BLOCKED；FACTOR_HISTORICAL_PIT=BLOCKED；A03_ML=BLOCKED；LIVE_TRADING=BLOCKED；AUTHORITATIVE_CALENDAR=UNKNOWN；DATA_COVERAGE=PARTIAL。

停在审计验收：不自封、不进入 C02/A03。Docker/PowerShell 本环境 NOT_RUN。
