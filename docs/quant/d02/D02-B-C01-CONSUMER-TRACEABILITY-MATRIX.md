# D02-B-C01 消费链追溯矩阵

分类见 RESEARCH-GATE-CONTRACT。处置：BLOCK=服务层硬阻断；ARCHIVE=仅档案元数据；RAW/DIAG=保留并标记；OP=operator 白名单。

| 入口 | 调用链 | 数据表 | 分类 | 处置 | 权限 | 历史结果 | 测试节点 |
|---|---|---|---|---|---|---|---|
| screener_service.run_screening | route POST run → service | Quant2FundNav→run/result/snapshot/confidence | FORMAL_SCREENING | BLOCK（读取前） | 登录+CSRF+OP+开关+门禁 | 不生成新行 | c01_01/07/15、screener 旧节点 |
| screener_service.compare_funds | route compare → service | Quant2FundNav | FORMAL_SCREENING | BLOCK | 同上 | — | c01_07 |
| screener_service.walk_forward_validation | validation run → service | Quant2FundNav | FORMAL_BACKTEST | BLOCK | 同上 | — | c01_07、screener 旧节点 |
| screener_service.fund_analysis | route analysis → service | Quant2Fund 档案/Quant2FundNav 原始曲线 | RAW_BROWSE | RAW，factors=None，available_at_basis=UNKNOWN | 登录 | latest_screening 仅档案 | c01_16、screener 旧节点 |
| screener_service.coverage/coverage_summary | route coverage → service | Quant2Fund/Nav 计数 | QUALITY_DIAGNOSTIC | DIAG，eligible=false，legacy 计数单列 | 登录 | — | c01_16、screener 旧节点 |
| screener_service.research_report | route analysis → service | screening result | HISTORICAL_ARCHIVE | ARCHIVE，不输出评分/排名/置信 | 登录 | LEGACY_UNVERIFIED | c01_09 |
| screener_service.compute_factors/score_peers | 纯函数 | 无 DB | — | 保留纯数学，不授予资格 | — | — | 既有数学回归 |
| validation_service._eligible_items/stability_analysis/validation_v2 | route stability/validation → service | Quant2FundNav | FORMAL | BLOCK（建 run 行前） | 登录+CSRF+OP+开关+门禁 | 不生成新行 | c01_07/15、s021 旧节点 |
| validation_service.run_stability/run_validation | route run → service | stability/validation run | FORMAL | BLOCK | 同上 | — | s021 旧节点 |
| validation_service.coverage_detail | route coverage detail | 计数 | QUALITY_DIAGNOSTIC | DIAG，eligible_for_scoring=0 | 登录 | — | c01_16 |
| validation_service.latest_confidence | route confidence | confidence snapshot | HISTORICAL_ARCHIVE | ARCHIVE 计数，items=[] | 登录 | LEGACY_UNVERIFIED | c01_09 |
| validation_service.confidence_for | 纯诊断 | 无 DB | QUALITY_DIAGNOSTIC | 保留等级计算，formal=false 标记 | — | — | 既有节点 |
| factor_research_service.research_universe/build_panel | route research → service | Quant2FundNav | FORMAL | BLOCK | 登录+CSRF+OP+开关+门禁 | 不建 panel | c01_07/10、s022 旧节点 |
| factor_ic_table/factor_correlation/select_slim_factors/ablation_models/run_ablation/regime_analysis/nested_validation/judge_factors | service 内部/route | panel/experiment | FORMAL | BLOCK（函数体首行） | 同上 | 旧 payload 不再消费 | c01_10 |
| factor_research_service.run_factor_research | route research run | experiment/IC/correlation/ablation/registry | FORMAL | BLOCK | 同上 | 不生成新行 | c01_15、s022 旧节点 |
| factor_research_service.latest_experiment | route IC/correlation/validation/detail | factor experiment | HISTORICAL_ARCHIVE | _latest_result 恒 None，BLOCKED 档案 payload | 登录 | LEGACY_UNVERIFIED | c01_09/10 |
| screener_routes rankings/exclusions | GET rankings?run_id=/latest | screening result | HISTORICAL_ARCHIVE | ARCHIVE，total=0 items=[]，不按 score 排序 | 登录 | archived_results 计数 | c01_08/09 |
| screener_routes runs/status/configs | GET/POST | run/config | ARCHIVE/治理写 | runs 档案元数据 summary=None；config create OP；status 带 gate | 登录（写+CSRF+OP） | LEGACY_UNVERIFIED | c01_12 |
| factor_routes factors/detail/experiments | GET | registry/experiment | RAW/ARCHIVE | 注册表浏览保留，research=None，detail result=None | 登录 | LEGACY_UNVERIFIED | c01_10/16、s022 旧节点 |
| quant_service.build_snapshot/create_job | route jobs/backtests → service | QuantNavDisclosure→snapshot/job | FORMAL_BACKTEST_MODEL | BLOCK（idempotency replay/查基金前） | 登录+CSRF+OP+开关+门禁 | 旧 job 不复活 | c01_11/13/15、quant 旧节点 |
| quant_service.claim_next_job/process_job | scheduler/worker | QuantJob | FORMAL_BACKTEST_MODEL | BLOCK | 系统 | 排队任务不执行 | c01_14、quant 旧节点 |
| quant_service.run_once / quant_scheduler | 后台定时 | QuantJob/forecast | FORMAL_BACKTEST_MODEL | no-op 返回 None，worker 不调用 | 系统+开关 | job 保持 pending | c01_14 |
| quant_data.adapt/benchmark | snapshot 构建 | disclosure/benchmark | FORMAL 输入 | 严格 available_at<cutoff（等于排除） | — | — | c01_02 |
| api/quant forecasts | GET funds/{id}/forecasts | QuantForecast | HISTORICAL_ARCHIVE | ARCHIVE，forecasts=[]，不返回分位数 | 登录+owner 隔离 | LEGACY_UNVERIFIED | c01_09、quant 旧节点 |
| api/quant validation | GET quant/validation | job/forecast | HISTORICAL_ARCHIVE | ARCHIVED，scoring=None | 登录 | 不作预测证据 | quant 旧节点 |
| api/quant nav-stats/models | GET | 原始序列 | RAW_BROWSE | RAW+gate 标记 | 登录 | — | c01_16 |
| api/quant benchmark import | POST | benchmark | 治理写 | OP 后按原校验（409/422/404 保留） | 登录+CSRF+OP | — | quant 旧节点 |
| data/foundation/index/etf/stock/corporate_action/news/calendar 写端点 | route → 各 service | 治理表 | 治理写 | OP 统一（calendar review 保留 reviewer） | 登录+CSRF+OP+开关 | — | c01_12、b01/b02/s023b 旧节点 |
| B05/B06 governance 写 | route → service | cross-source/quality 表 | 治理写 | 各自白名单保留 | 登录+CSRF+OP | — | B06 92 节点 |
| news_fund_impact | GET | news impact | QUALITY_DIAGNOSTIC | signal_eligible 恒 false，formal=false，带 gate | 登录 | — | c01_16 |
| 个人 /funds /portfolio /accounts | route | 持仓/账务 | 个人 | 不变 | 登录 | — | c01_16 |

未发现：研究结果导出端点、服务端研究缓存层。未解决入口：直读 DB 的外部脚本不在服务控制面（流程约束）；纯数学 helper 保留理由见 SYSTEM-AUDIT 残余风险。
