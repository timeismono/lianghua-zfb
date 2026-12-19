# D02-B-C01 测试报告

## 节点数

- 基线既有：658（收集验证）。C01 新增：20（16 反例 + gate contract + frozen + script nodes + PG）。全量收集：678。
- Docker 验收固定节点：112（B06 92 保留 + C01 20）。
- Alembic heads：0025_quant2_d02b06_quality 单 head。A02 冻结六文件 raw SHA256 6/6 与冻结记录一致。
- 前端：npm run build（vue-tsc -b && vite build）PASS，53 modules。

## 16 反例（test_quant2_d02bc01_research_gate.py）

1 legacy 完整历史无 PIT 阻断；2 available_at=恰 cutoff 排除；3 cutoff 后修订不可主张；4 D 级/NULL available 阻断；5 隔离与跨源冲突阻断；6 B06 局部 PASS 全局仍 BLOCKED；7 直接服务函数阻断；8 旧 run_id 排名仅档案；9 latest/缓存路径仅档案；10 因子实验再消费阻断；11 参数伪造 eligible 阻断；12 普通用户治理写被拒；13 operator/管理员+开关全开仍被数据门拒绝；14 排队后台任务永不执行；15 BLOCKED 不生成新正式结果（DB 计数验证，非仅 HTTP）；16 合法原始浏览/个人路径可用。另：gate contract 字段与全局状态、frozen spec 未变、script 节点/head/env 门、真实 PG 门禁（Docker 时 D02BC01_PG_TEST_URL 必填、缺失硬 FAIL；开发环境嵌入式 PG 不冒充 Docker）。

## 全量结果（开发环境，非 Docker 验收）

- 全量一轮（TMPDIR=~/tmp-c01）：650 passed，16 failed，12 errors，575.91s。28 个未通过全部为嵌入式 PG 节点，根因同一环境问题：platformdirs 拒绝 group-writable home 下的 runtime 目录（PermissionError，日志 84 处），与 C01 代码无关；失败日志保留于证据包。
- 同 28 节点 TMPDIR=/tmp 重跑：23 passed，5 failed（/tmp tmpfs 512M 被嵌入式 PG 数据填满至 99%）；清理 /tmp 后该 5 节点重跑 5 passed。
- 合计 678/678 节点在开发环境通过（650+23+5）。C01 专项 20/20 含于全量通过集（PG 节点嵌入式 PG 实跑通过）。
- Docker/PowerShell：NOT_RUN（本环境无 Docker/PS 5.1），待所有者 PC 按验收脚本实跑；嵌入式 PG 不冒充。

## 旧测试预期变化（保留全部原节点名，加负向/DB 断言，不弱化 PIT）

| 文件/节点 | 变化 | 原因 |
|---|---|---|
| test_quant2_screener::test_coverage_gates | eligible 改 legacy_coverage_eligible + formal=false 断言 | coverage 不再冒充正式资格 |
| test_run_screening_and_exclusions | 期望 ResearchGateBlocked + DB 无 run/result 新增（复跑两次） | 正式筛选硬阻断 |
| test_validation_blocked_with_few_funds | 返回 BLOCKED dict 改抛 gate | 服务层强制 |
| test_api_disabled_and_enabled | operator 设置；POST run 403；rankings 档案空；analysis factors=None | 门禁+档案化 |
| test_quant2_s021::test_stability_and_validation_v2 / test_walk_forward_no_lookahead / test_validation_blocked_few_entities | 抛 gate；未来 NAV 腐蚀后仍阻断 | 无正式 walk-forward（强于 no-lookahead） |
| test_api_s021 | POST 三入口 operator+CSRF 仍 403；rankings/confidence 档案；stability/validation NOT_RUN | 门禁 |
| test_quant2_s022::test_panel_availability_labels_no_leakage | build_panel/research_universe 抛 gate | 假设 T+2 非 PIT |
| test_run_factor_research_synthetic / test_research_blocked_empty_db | 抛 gate，experiment/IC 计数 0 | 不生成正式结果 |
| test_api_factor_routes | IC/correlation/validation BLOCKED 档案；research/ablation/create 403；注册表浏览保留 | 门禁+档案化 |
| test_quant_api enabled fixture | 增加 operator 白名单 owner | 研究写需 operator |
| test_auth_csrf_and_validation | 不存在 fund/历史不足改 403 formal gate（门禁先于业务校验） | 服务层门禁顺序 |
| test_job_lifecycle_idempotency_and_owner_isolation | create/replay 403 不建 job；seeded legacy job 档案化+owner 隔离；forecasts 空 | 旧 job 不复活 |
| test_worker_failure_is_isolated_and_backtest_type | backtest 403，run_once None，worker 不调用 | 后台 no-op |
| test_stale_claim_recovery | claim_next_job 抛 gate，状态/attempts 不变 | 排队不执行 |
| test_validation_pending_then_partial_scoring | state=ARCHIVED，scoring 恒 None | 不作预测证据 |
| test_quant2_d02b01_index::test_b01_api_default_off_and_auth | seed 前设置 operator | B01 治理写统一 |
| test_quant2_d02b02_etf::test_b02_api_default_off_and_auth | mapping/collect 前设置 operator | B02 治理写统一 |
| test_quant2_s023b::test_holdings_api_gates_and_validation | holdings sync 前设置 operator | 治理写统一 |

benchmark import 成功/409/422/404、nav-stats 原始浏览等原断言保留并通过。
