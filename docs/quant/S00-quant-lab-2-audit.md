# Quant Lab 2.0 — S00 架构审计与方案设计

- 日期：2026-12-16
- 基线：main `a0da1a2`（Quant Lab api2 合并后）；分支 `feature/quant-lab-2-s00`
- 范围：仅 S00 审计与设计。未实现 S01+ 任何功能，未改业务代码，未启用生产功能，`QUANT_ENABLED` 默认仍为 false。
- 方法：逐项读代码（`backend/app/`、`frontend/src/modules/quant/`、`quant/`、`backend/alembic/`、compose 文件、`docs/quant/` 既有报告）；数据源成本经公开网络检索核实并标注来源与不确定性（检索于 2026-12-16，价格/政策可能变动，采购前须以官网为准）。

## 0. 不得美化的真实状态（审计前提）

- Qlib：MAE 0.02863 vs 零收益基线 0.02725，方向准确率 0.50，`beats_zero_baseline_mae=false`。**未证明预测增益，不得作为已验证的正式投资信号，不得获得生产决策权重。**
- Chronos-3 Mini：工程链路通过（110011，1275 点快照，20 步，中位趋势 −0.44%，q10 路径最大回撤 −8.7%）；前瞻有效性待未来 20 个披露日实际值验证，未验证前只作研究展示。
- `available_at` 为保守 T+2 假设，非真实披露时刻；无真实交易日历（步数=披露次数，`quant_forecasts.target_date` 为 NULL）。
- Q00–Q03 整体 CONDITIONAL_PASS，不得改 PASS。
- 线上站点经 Cloudflare Tunnel 映射所有者 PC 隔离栈（仅 110011 验收数据）；PC 关机/休眠/网络拦 7844 即下线（2026-12-16 已多次 530），不具备分钟级监测的可用性前提。

### ⚠️ 待所有者确认的指令冲突（AKShare）

所有者 2026-12-16 此前明确：**不采用 AKShare 抓取第三方基金数据**、不未经授权获取第三方基金数据。本次 2.0 规格第 03 节要求"优先研究并接入 AKShare/Tushare/基金公司官方披露/上交所/深交所"并遵守授权。两者冲突。**本审计不默认已获授权**，仅做成本/合规评估；S01 启动前须所有者明确：是否撤销此前禁令、允许范围（仅个人研究？可否对外展示？）、可接受的数据源清单。未确认前，S01 不得接入任何第三方抓取。

## 1. 现有能力清单（代码核对）

状态：已有 / 部分 / 缺失。

| 能力 | 状态 | 证据（代码位置） |
|---|---|---|
| 认证/会话/CSRF/限流 | 已有 | `api/auth.py`、`security.py`、`rate_limit.py`；无注册接口 |
| 账户/基金/持仓账本 | 已有 | `api/accounts.py`、`api/funds.py`、`api/portfolio.py`；`holding_entries`（kind nav/etf） |
| 净值导入（CSV/本地/日频同步） | 部分 | `api/csv_quotes.py`、`api/local_quotes.py`、`api/daily_quotes.py`（POST /sync 为所有者提交数据，非第三方抓取）；`daily_quotes` 为 JSON payload，无结构化 source/available_at 列（量化适配器从 payload 读） |
| 基金主数据（类型/A-C/规模/费用/持仓披露） | 缺失 | `funds` 仅 market/code/share_class/name/fund_type/currency；无规模、费用、经理、申赎规则、交易限制 |
| NAV 适配器（A/C、available_at、双白名单） | 已有 | `quant_data.py`：`QUANT_FUNDS`/`QUANT_SOURCES` 默认空、cutoff 过滤、披露滞后校验、quality_status |
| Qlib+LightGBM walk-forward | 已有（未证明增益） | `quant/baseline.py`，qlib-worker Py3.11 隔离，`compose.quant.yml` profile=quant |
| Chronos-3 Mini q10/q50/q90 | 已有（前瞻未验证） | `quant/mini.py`，chronos-worker Py3.12，权重本地 SHA256 校验、不入 Git |
| 量化任务调度（SKIP LOCKED/幂等/失败隔离） | 已有 | `quant_scheduler.py`、`quant_service.py`；轮询式，非分钟级行情调度 |
| 量化 API（默认关 404、owner 隔离） | 已有 | `api/quant.py` 9 条路由（见 §2） |
| nav-stats / validation 前瞻评分 | 已有 | api2 新增；仅成熟步评分（available_at 已过） |
| Quant Lab 七页前端 | 已有 | `frontend/src/modules/quant/`（Overview/Forecast/Fund/Risk/Models/Validation/History），hash 子路由，无 vue-router |
| 备份/恢复（restic） | 部分 | `docker-compose.yml` backup profile + `scripts/p01-*.ps1`；真实恢复验证 PASS（快照 5ae8ba22，2s，小库）；**无定时计划、生产 RPO 未评估**（阶段 B 未做） |
| Alembic 迁移 | 已有 | 0001–0004_quant（只加表）；api 启动自动 `alembic upgrade head`——原目录 compose-up 会迁移真实库，门禁保留 |
| 全市场基金筛选 Screener | 缺失 | 无因子计算、无排行、无排除原因 |
| 组合优化（PyPortfolioOpt 等） | 缺失 | 未引入任何优化库 |
| 收益情景模拟（相关性/Bootstrap） | 缺失 | 仅单基金分位带展示 |
| ETF 分钟行情/分钟模型 | 缺失 | 无分钟数据、无交易日历、无盘中监测 |
| Minute Scheduler / 信号去重/失效 | 缺失 | 现调度器仅量化任务队列 |
| Action Engine（条件式建议） | 缺失 | 新建预测按钮仍只提示不触发任务 |
| 模拟持仓（与真实严格区分） | 缺失 | 仅真实 `holding_entries` |
| 交易日历（节假日/午休/停牌） | 缺失 | 步数=披露次数 |
| DataProvider 统一接口 | 缺失 | 数据入口为所有者提交（CSV/本地/sync/benchmarks） |

**缺口结论**：2.0 的十页体验中，现有系统只覆盖"单基金日频预测展示 + 验证"一小块；数据中心、筛选、优化、模拟、分钟监测、操作建议、模拟持仓全部缺失，且全部依赖 §3 的数据源决策。

## 2. 数据接口清单

### 2.1 现有全部 API 路由（`backend/app/main.py` 前缀 `/api/v1`）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health`、`/ready` | 运维探针（无前缀） |
| POST/GET/POST | `/auth/login`、`/auth/me`、`/auth/logout` | 会话认证 |
| GET/POST/PATCH/DELETE | `/accounts[/{id}]` | 账户 CRUD |
| GET/POST/PUT/DELETE | `/funds[/{id}]` | 基金 CRUD |
| POST | `/daily-quotes/csv` | CSV 净值导入 |
| GET/POST | `/daily-quotes`、`/daily-quotes/sync` | 日频净值查询/所有者提交同步 |
| GET | `/local-quotes` | 本地净值查询 |
| GET/POST/DELETE | `/portfolio`、`/portfolio/entries[/{id}]` | 持仓账本（真实） |
| GET | `/quant/models` | 模型清单（默认关 404） |
| POST/GET | `/quant/jobs`、`/quant/jobs/{job_id}` | 量化任务创建/列表/详情 |
| POST | `/quant/backtests` | 回测任务 |
| GET | `/funds/{fund_id}/forecasts` | 单基金预测 |
| GET | `/quant/funds/{fund_id}/nav-stats` | 真实净值统计 |
| GET | `/quant/validation` | 前瞻评分（成熟步） |
| POST | `/quant/benchmarks` | 所有者提交授权基准序列 |

### 2.2 2.0 需新增接口草案（均默认关、owner 隔离、写操作 CSRF+幂等）

- 数据中心：`GET /quant2/data/providers`（源状态/延迟/质量）、`POST /quant2/data/sync-jobs`、`GET /quant2/funds/search?code=`（代码验证，禁止 LLM 编造）、`GET /quant2/funds/{code}/master|nav|fees|holdings`
- 筛选：`POST /quant2/screeners/run`、`GET /quant2/screeners/{id}`（候选+依据+排除原因）、`GET /quant2/rankings`
- 优化：`POST /quant2/portfolios/optimize`（输入资金/期限/风险/最大亏损/流动性；不可行返回 infeasible，不强行生成）、`GET /quant2/portfolios/{id}`
- 模拟：`POST /quant2/simulations`（7/30/90/180/365 天情景，相关性联合模拟）、`GET /quant2/simulations/{id}`
- 监测：`GET /quant2/monitor/status`（日历/休市/数据延迟）、`GET /quant2/monitor/signals`（去重/有效期/失效）
- 操作建议：`GET /quant2/actions`、`POST /quant2/actions/{id}/confirm|dismiss`（用户确认，不下单）
- 模拟持仓/复盘：`GET/POST /quant2/paper/positions`、`GET /quant2/reviews`（与真实账本物理隔离）

## 3. 数据源成本评估（2026-12-16 公开检索，采购前以官网为准）

| 源 | 覆盖 | 成本 | 授权/合规 | 频率/延迟 | 分钟行情 |
|---|---|---|---|---|---|
| AKShare | 基金净值/持仓、ETF 行情等 2000+ 接口（封装东财/新浪/交易所公开页） | 免费、无 token | **库 MIT，但官方声明数据"仅用于学术研究，不可商业用途"**；本质是抓取第三方站点，上游改版/限流即失效，批量抓取易封 IP；与所有者此前禁令冲突（见 §0） | 无 SLA；须自加间隔/退避/断点续传 | 有 ETF/股票分钟接口（轮询快照式），稳定性与延迟无保证 |
| Tushare Pro | fund_basic/fund_nav/fund_daily/fund_div（2000 积分）、fund_portfolio/fund_adj（5000 积分起）、指数/交易日历 | 积分≈1 元/10 分/年：2000 分 ¥200/年、5000 分 ¥500/年；**分钟/实时为独立权限：历史分钟 ¥2000、实时分钟 ¥1000/月、ETF 实时日线 ¥200/月、ETF IOPV ¥300/月**（来源：tushare.pro 权限文档及公开整理，2026 年口径） | 付费授权、个人价（机构 10 倍）；token 须保密存放 | 2000 分 200 次/分、10 万次/接口/天；5000 分 500 次/分常规无上限；日频盘后更新 | 有，但贵：历史分钟年费 2000 元量级，实时分钟 1000 元/月量级，远超学生预算 |
| 基金公司官方披露 | 单公司净值/公告/持仓（季报） | 免费（官网公开） | 官方披露、合规性最高；但逐公司格式不一、无统一 API、规模/费用需解析定期报告 | 日频净值晚间披露；持仓季频滞后 | 无（场外基金无分钟净值；盘中估算不得冒充官方净值） |
| 上交所/深交所 | ETF/指数行情、公告 | 交易所不直接向个人售卖实时行情，经券商/数据商授权分发；Level-1 券商免费、Level-2 付费（几十至上百元/月量级）；直连/商用授权费用高 | 个人自用与二次分发/对外信号授权范围不同，商用须单独申请 | 免费源多为延迟或轮询；实时推送需付费套餐 | 经数据商可得，成本与合规门槛最高 |

来源（检索结果，2026-12-16）：tushare.pro/document/1?doc_id=108（权限表：fund_nav 2000 分等）；公开整理 github.com/dreamcats/tushare-cli permissions.md（积分档与独立权限价格，抓取自官方文档 2026-05-24）；知乎数据源对比专栏（AKShare 官方"仅学术研究"声明、Tushare 档位价）；A 股实时数据收费公开文章（交易所授权分发模式）。**不确定性**：价格为公开整理口径，可能已调价；AKShare 接口可用性随上游变化；交易所个人授权细节未逐项核实官网条款。

**推荐排序（待所有者决策）**：
1. 场外日频主线：基金公司官方披露（合规、免费、与现有 110011 验收路径一致）+ 所有者提交导入；缺点是覆盖慢、需逐公司适配。
2. 若批准付费：Tushare 2000 积分档（¥200/年）覆盖 fund_nav 等日频全市场，是性价比最高的合规批量源；5000 档才有持仓/复权因子。
3. AKShare：仅当所有者明确撤销禁令且限定个人研究、接受无 SLA 与上游失效风险时，作为补充源；不得对外分发。
4. 分钟/实时（S05/S06 前提）：所有合规路径都贵（Tushare 实时分钟 ¥1000/月量级）或无授权（抓取）；**建议 S05/S06 在数据源决策前冻结**，或降级为"延迟分钟/盘后分钟复盘"并明确标注，不得冒充实时监测。

## 4. 现有模型适用性评估

- **Qlib+LightGBM（日频场外）**：工程可用、增益未证明（MAE 劣于零收益基线、方向 0.50）。2.0 中只能作研究展示与因子实验框架，**决策权重为 0**，直至样本外（含前瞻）证明增益。扩到全市场筛选需先有合规批量净值 + 真实 available_at + 交易日历，否则因子含未来数据风险。
- **Chronos-3 Mini（日频场外）**：分位预测工程通过，前瞻待验证；可作情景模拟的候选输入之一，但中位数≠数学期望、单基金分位数不可直接相加为组合分位数（规格 §08），组合模拟须联合相关性建模（Bootstrap/联合概率），Chronos 输出不能替代。
- **分钟 ETF**：现有两模型**均不适用**，禁止日频模型未经训练验证直接用于分钟预测。S05 须独立历史分钟数据、滚动回测、交易成本（佣金/滑点/最小交易单位）验证，且先解决分钟数据源授权（§3）。
- **PyPortfolioOpt**（MIT，v1.6.0 2026-02，维护放缓但未归档）：均值-方差/Black-Litterman/HRP/CVaR 齐全，适合 S03 首选；注意可选 extras 含 GPLv3 的 ecos/cvxopt，须固定依赖、只装核心。优化器输入（预期收益）若来自未验证模型会放大误差——S03 须以历史收益/风险平价/等权基准为主，模型预期收益权重默认 0。
- **Riskfolio-Lib**（BSD-3，v7.4.0 2026-10，活跃）：风险度量更全（CVaR/CDaR 等），可作 S03 后续评估；依赖 cvxpy 较重，须隔离 worker、锁版本。
- **NeuralForecast / TimesFM**：仅研究候选。引入前须核许可证、权重来源与校验、CPU 推理成本，并走与 Chronos 相同的样本外+前瞻验证门禁；不得因"新模型"跳过验证。当前阶段不引入。

## 5. 数据库扩展方案（草案，未建表）

原则：新表全部带 `source/event_time/available_at/fetched_at/data_quality/stale_status`（行情/净值类）；用户相关表带 `owner_id` 隔离；模拟与真实物理隔离（独立表、独立 API 前缀，禁止写 `holding_entries`）；迁移走 Alembic 新版本、只加表、可回滚，**生产库迁移须阶段 B 门禁（备份+批准）**，api 启动自动迁移风险保留提示。

草案表：`fund_master`（代码/类型/A-C/规模/费用/申赎规则/交易限制）、`fund_nav_history`（单位/累计净值/分红，结构化列替代 JSON payload）、`etf_minute_bars`、`index_minute_bars`（分区/保留策略待定，分钟数据量级：单 ETF 约 240 根/日）、`trading_calendar`、`fund_factors`（因子值+计算时点+数据截止）、`screener_runs`/`screener_results`（候选/依据/排除原因）、`portfolio_plans`（输入参数/权重/金额/现金/不可行状态）、`simulations`（情景分位/费用后收益/方法与种子）、`paper_positions`/`paper_trades`（模拟）、`monitor_signals`（触发/去重键/有效期/失效原因）、`action_recommendations`（规格 §10 全字段+review_status）、`data_sync_jobs`（源/延迟/质量/失败重试）。

## 6. API 设计（草案）

- `DataProvider` 接口：`fetch_fund_master/nav/minute_bars/calendar/announcements`，每实现声明 source、授权范围、频率上限、延迟特征；所有返回强制带 event_time/available_at/fetched_at/data_quality；盘中估算净值单独字段与标签，禁止写入官方净值列。
- Screener/优化/模拟/监测/Action Engine 接口见 §2.2；统一策略：`QUANT_ENABLED=false` 时全部 404（或独立 `QUANT2_ENABLED` 默认关，二选一待定）；登录+owner 隔离；写操作 CSRF+幂等键；金额合计校验≤投入资金；不可行返回明确 infeasible；数据陈旧/休市/模型未验证时监测与 Action Engine 禁止产生正式信号，只返回 NO_ACTION/RISK_ALERT 说明。
- LLM 边界：只能引用接口返回的基金代码与数据，禁止编造代码/收益/准确率；生成文本须带数据时间戳与来源。

## 7. 页面设计方案（10 页与现有七页映射）

| 2.0 页面 | 现有基础 | 差距 |
|---|---|---|
| AI 投资工作台 | 无（Overview 部分） | 全新：参数输入+流水线状态 |
| 全市场基金扫描 | 无 | 全新，依赖 S01/S02 |
| 基金排行榜 | 无 | 全新，依赖因子 |
| 智能组合配置 | 无 | 全新，依赖 S03 |
| 收益模拟 | Forecast 分位带部分 | 组合级情景全新 |
| 分钟级市场监控 | 无 | 全新，依赖 S05/S06+数据源 |
| 操作计划 | 无 | 全新，依赖 S07 |
| 持仓诊断 | Fund/Risk 页部分 | 真实持仓只读诊断可复用 nav-stats |
| 模型中心 | ModelsView 已有 | 扩展模型状态/权重门禁展示 |
| 投资复盘 | Validation/History 已有 | 扩展模拟持仓复盘 |

规范：所有真实数据必显时间戳+来源+stale 状态；占位/演示数据必须显式标注（延续 api2 做法）；深色专业终端风格与现有 quant.css 作用域隔离延续；响应式与交互图表在 S08 统一。

## 8. 分阶段开发计划（未经批准不跨阶段）

| 阶段 | 范围 | 依赖 | 验收要点 | 主要风险 |
|---|---|---|---|---|
| S01 数据中心 | DataProvider+首个合规源+主数据/净值落库 | **所有者数据源决策（§0 冲突）** | available_at 真实口径、质量/延迟字段、频率合规 | 授权、抓取失效、成本 |
| S02 扫描筛选 | 因子+Screener+排行 | S01 全市场数据 | 排除原因可追溯、与简单基准比较、无未来数据 | 幸存者偏差、因子过拟合 |
| S03 资金配置 | PyPortfolioOpt+约束+不可行处理 | S02 候选 | 金额合计≤投入、等权基准对照、费用计入 | 预期收益误差放大 |
| S04 收益模拟 | 联合相关性情景 | S03 | 分位数不直接相加、中位数≠期望、禁止承诺收益文案审查 | 误导性展示 |
| S05 ETF 分钟模型 | 独立训练/滚动回测/成本验证 | **分钟数据源授权** | 样本外+交易成本后仍优于基准才谈信号 | 数据贵/无授权、过拟合 |
| S06 分钟监测 | 日历/休市/延迟/去重/失效 | S05+可用性（单机隧道不满足，见 §9） | 陈旧/休市禁止正式信号 | 误导"实时"、运维 |
| S07 操作建议 | Action Engine+用户确认 | S03/S04/S06 | 每条可追溯、NO_ACTION 默认、无触发不编造 | 投顾合规边界 |
| S08 页面集成 | 10 页 | S01–S07 接口 | 时间戳/来源全覆盖、占位标注 | 视觉冒充真实 |
| S09 模拟复盘 | 模拟持仓+历史复盘 | S07/S08 | 模拟/真实隔离审计 | 账本污染 |
| S10 综合验收 | 全链路测试+报告 | 全部 | 未验证能力不标 PASS | — |

## 9. 风险和合规分析

- **数据授权**：AKShare 抓取与"仅学术研究"声明、交易所二次分发限制、Tushare 个人/机构价差；对外展示（quant 子域名）可能超出个人研究范围，须所有者确认使用边界。
- **投顾合规**：系统输出"操作建议"接近投资顾问业务边界；定位必须为个人研究/决策辅助、用户确认、不承诺收益、不自动下单/申赎；若对外开放给他人使用，合规风险显著上升，须另行评估。
- **模型误用**：Qlib 未证明增益、Chronos 前瞻未验证；任何把两者包装成正式信号/决策权重的设计均违规。优化器与模拟会放大输入误差，须基准对照与不可行返回。
- **分钟监测误导**：分钟监测≠分钟预测准确；延迟/轮询数据冒充实时、盘中估算冒充官方净值，都是明确禁止项；信号须带 data_as_of、有效期与失效条件。
- **成本与运维**：合规分钟数据年费千元量级、Tushare 日频 200–500 元/年；单机+隧道可用性（PC 休眠、网络拦 7844、代理 TUN 冲突）不满足分钟监测与对外服务，S06 前须决策是否上云服务器（涉及备案/香港节点与费用，所有者此前未定）。
- **灾备与迁移**：阶段 B 未完成（无定时备份、生产 RPO 未评估）；2.0 新表迁移前必须先过备份+批准门禁，禁止原目录直接 compose-up 迁移真实库。
- **安全**：token/密钥只进 .env/安全存储不入 Git/聊天；建议接口默认关；模拟与真实账本隔离防误写。

## 10. 待所有者决策事项

1. **AKShare 冲突**：是否撤销"不采用 AKShare 抓取"禁令？若允许，范围限定（仅个人研究/可否对外展示）？
2. **Tushare 付费**：是否购买 2000 积分档（约 ¥200/年）作日频全市场主源？或坚持官方披露+手动导入？
3. **分钟数据**：S05/S06 分钟/实时数据来源与预算（合规路径千元量级/年或百元量级/月），或冻结/降级为延迟复盘？
4. **可用性**：是否上云服务器（国内备案 vs 香港节点、费用），还是接受单机隧道下线即停？
5. **使用边界**：仅本人使用，还是对外开放（影响数据授权与投顾合规评估）？
6. **阶段 B 顺序**：2.0 新表迁移前，是否先完成阶段 B（定时备份/RPO/RTO/启停机制）？
7. **开关策略**：2.0 接口复用 `QUANT_ENABLED` 还是独立 `QUANT2_ENABLED`（均默认关）？

S00 到此停止，等待所有者批准与上述决策，不擅自进入 S01。
