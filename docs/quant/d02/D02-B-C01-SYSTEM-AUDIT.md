# D02-B-C01 系统审计：研究链门禁强制执行与 Legacy 消费链收口

- 基线：审计提交 c97f62662f9ae0db70281aaadab0f57f92a9afcc；封版 d02-b06-final=016619e4a37c3da14bc3bec53e6578d841aaa5e1；Alembic head 0025_quant2_d02b06_quality（单 head，本阶段无迁移）。
- 分支：feature/d02-b-c01-research-gate-enforcement（自 c97f626）。
- 范围：P0 安全工程。不扩数据、不新因子、不训练、不进 A03、不解除正式研究门禁、采集预算 0、开关默认关、不改 A02 冻结六文件、不改标签、不改业务库、不合并 main、不启动 C02、无实盘。

## 审计结论（G1 复核）

工程链闭环、数据链未闭环（见 D02-B-CLOSURE-AUDIT.md）：真实历史 PIT 合格量个位数、跨源 VERIFIED=0、商品 MISSING、行业 BLOCKED、覆盖 PARTIAL。技术封版不等于数据质量或研究许可。

最大风险 G1 经代码复核成立：screener / validation / factor_research 读取 legacy Quant2FundNav，仅以 nav_date <= as_of（及假设 T+N ASSUMED_AVAILABLE_AT）取数，不查 available_at、不查质量证据、不调用 B06 audit_section；FORMAL_RESEARCH=BLOCKED 原本只是声明，不是代码强制门。Quant/Qlib/Chronos 链另有绕行：quant_data 以 available_at > cutoff 才跳过（等于 cutoff 被纳入），benchmark 用 available_at <= cutoff，均不符合严格 PIT（available_at < cutoff）。

## 全面消费链审计范围

- Quant2：screener_service、validation_service、factor_research_service 全部公开函数；screener_routes、factor_routes 全部端点；历史排名/评分/置信度/稳定性/验证查询；因子实验/消融/IC/相关性/nested/regime；已持久化 screening run/result/factor snapshot/confidence snapshot、stability/validation run、factor experiment/IC/correlation/ablation。
- Quant/Qlib/Chronos：api/quant.py（models/jobs/backtests/forecasts/nav-stats/validation/benchmarks）、quant_service（build_snapshot/create_job/claim_next_job/process_job/run_once）、quant_scheduler 后台调用、quant_data 适配层。
- 批处理/定时/直接服务调用：quant_scheduler.run_once、Quant2 sync_jobs 名单（默认关、无研究执行）、服务层直接调用。
- 缓存/导出/模型输入：未发现研究结果导出端点或服务端缓存层；主要绕行面为 latest completed、旧 run_id、持久化 JSON、idempotency replay、排队 job、直接服务调用。
- 新闻链：news_fund_impact 原样返回持久化 signal_eligible，存在被误消费风险。
- 治理写入口：data/foundation/index/etf/stock/corporate_action/news/calendar 写端点原仅登录+CSRF，无 operator 白名单（B01–B04 权限不一致）。
- 个人持仓/账务/普通浏览：/funds、/portfolio、/accounts、原始净值浏览、覆盖诊断、基金档案、因子注册表浏览——必须保留可用。

入口级调用链、分类、处置、权限、历史结果处理与测试节点见 D02-B-C01-CONSUMER-TRACEABILITY-MATRIX.md。

## 处置原则

1. 服务层强制门禁（research_gate_service），非仅路由/前端；客户端参数、布尔值、管理员身份、开关、缓存均不能绕过。
2. Legacy 表（Quant2FundNav 等）禁止以 nav_date<=as_of、假设 T+N、最新净值、历史排名、既有评分、单一 quality_status 取得正式资格；正式入口硬阻断，不引入替代路径，不实现 A03 面板。
3. 复用 B05/B06，不重复实现：严格 available_at<cutoff；空/等于/晚于 cutoff、D 级、INVALID、QUARANTINED、未裁决冲突、身份/版本/哈希不一致、历史不可证、必需输入缺失、截面 FAIL 均无正式资格；research_input_eligible 与 formal_research_eligible 分离；B06 局部 PASS 不解除全局 BLOCKED。
4. 历史结果保留审计不删除，标 LEGACY_UNVERIFIED / ARCHIVED_CONDITIONAL，禁止作为正式排名/模型输入/研究结果/预测证据；旧 run_id、latest completed、缓存、复用、排队任务、直接调用均不绕。
5. 研究写操作：登录 + CSRF + operator 白名单（B05/B06 并集，空 fail-closed）+ 开关 + 正式门禁；B01–B04 治理写接口权限统一；普通只读保留。

## 残余风险（诚实标注）

- 纯数学 helper（compute_factors、score_peers、confidence_for 诊断等级、Pearson/Spearman、FDR、bootstrap、purge）保留可运行：只处理调用方传入数组/字典，不读 DB、不持久化、不授予资格；所有 DB 读取、持久化、服务返回、模型输入、排名/因子/回测生产入口均已门禁。panel/结果生产函数（factor_ic_table、factor_correlation、select_slim_factors、ablation_models、run_ablation、regime_analysis、nested_validation、judge_factors）已硬阻断，伪造 panel 或旧实验结果不能再消费。
- 历史行仍在 DB 中（审计保留）；任何绕过服务层直读 DB 的外部脚本不在本阶段控制面内，靠权限与流程约束。
- Docker/PowerShell 验收本环境 NOT_RUN，待所有者 PC 实跑；嵌入式 PG 结果不冒充 Docker 验收。
