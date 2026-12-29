# 产品层真实净值描述分析（2026-12-28，产品先行轮）

停止多域扩样后的一轮：把筛选 / 评分 / 配置 / 模拟 / 操作计划 /
模拟账本确认从「调用方粘贴 JSON」打通到已入库真实净值
（`quant2_fund_nav`，业务库当时 376 只 / 1,095,875 行，今晚
21:10 起 400 只/天批次继续扩）。未部署；开关默认全关；
部署需所有者批准（见文末决策表）。

## 边界（不变）

- `FORMAL_RESEARCH` 保持 BLOCKED（D02-B-C01）：本层不是正式
  筛选 / 排名 / 因子 / 回测，历史 LEGACY_UNVERIFIED 档案不
  重新服务为排名。
- 真实净值行 `available_at=NULL` / basis unknown：本层永不
  伪造数据等级或 `available_at`、不回填、不升级；所有响应
  明示 `available_at=UNKNOWN`、`pit_qualified=false`。因此
  本层不进入 S03/S04/S07 既有准入路径（A/B/C 级 + PIT
  `available_at<cutoff`，对调用方数据保持 fail-closed）。
- 实验评分 `EXPERIMENTAL_UNVERIFIED`：同类百分位透明加权
  （Sharpe 描述值 30 / 最大回撤 20 / 波动 15 / 正收益月比
  15 / 近一年收益 10 / 年费率 10，缺失因子权重重归一、永不
  零填充；同类 <5 只时用全池百分位并明示 peer scope/count；
  评分随入池过滤变化）。S02.2 无 FDR 显著因子：评分未验证、
  非收益预测、非投资建议；Qlib/Chronos 决策权重恒 0。
- 操作计划恒 `NO_ACTION`：未验证评分 + 非 PIT 数据不能
  产生买卖建议；附带描述配置仅假设参考
  （`is_action_suggestion=false`），无执行路径。
- 空 / 样本不足诚实空状态：`EMPTY` / `NO_NAV_DATA` /
  `INFEASIBLE` / `INSUFFICIENT_SAMPLE` / `INVALID_INPUT`，
  永不填充演示数据。只读：不写业务库、不下单、不碰真实
  持仓；模拟账本仍与真实账本物理隔离。

## 后端 API（`/api/v1/quant2/product/nav/*`，登录；POST 需 CSRF）

| 接口 | 开关 | 说明 |
|---|---|---|
| `GET nav/coverage` | product_nav | 真实覆盖普查：档案/有净值/行数/日期范围/available_at 未知行/来源 |
| `GET nav/funds` | product_nav | 筛选：类别/搜索/最少样本/排序/分页；收益（1m/3m/6m/1y/3y/年化）/波动/最大回撤/Sharpe·Sortino·Calmar 描述值/正收益月比/费率/实验评分；无净值与样本不足计数明示 |
| `GET nav/funds/{code}` | product_nav | 单基金描述指标 + 真实净值序列尾部（累计净值口径优先，缺失明示 WARNING 单位净值） |
| `POST nav/allocation` | product_nav + allocation | 真实净值候选配置：风险档回撤上限（历史回撤描述统计，非预期预测）/单基金与类别上限/现金预留；不可行 INFEASIBLE 不强行产出 |
| `POST nav/simulation` | product_nav + simulation | 代码+权重读真实日收益联合 Bootstrap（整行重采样保相关性）；净值已含管理/托管费不重复扣，申赎费未计并明示；共同样本不足不产出 |
| `POST nav/recommendation` | product_nav + recommendation | 恒 NO_ACTION + 原因 + 假设性描述配置 |
| `POST sim/accounts/{id}/confirm-from-nav` | sim + product_nav | 按订单净值日查真实单位净值确认模拟订单；无净值行保持待确认并逐笔明示，永不用其他日期净值冒充 |

新开关 `quant2_product_nav_enabled` 默认关；主开关
`QUANT2_ENABLED=false` 时全部 404，功能开关关时 403
`DISABLED`（含门禁元数据）。计算池上限 2000 只（超限 422
明示收窄过滤），避免全市场扩容后单请求无界计算；376 只
规模下全池描述指标为秒级只读计算。重复净值日（多来源）
确定性取累计净值完整行并计数明示，不平均不合并。

既有调用方 JSON 接口（S03/S04/S07 compute、S09 confirm）
保留不变，准入规则不放松。

## 前端（Quant Lab）

- 基金筛选 2.0 页新增「真实净值筛选」面板：覆盖 KPI +
  类别/搜索/样本/排序 + 描述指标与实验评分表，空状态诚实。
- 智能组合配置 / 收益模拟 / 操作计划页新增真实净值主流程
  （配置按金额/期限/风险/类别；模拟按代码+权重行；操作
  计划恒 NO_ACTION 横幅），原 JSON 区降为「调用方提供数据」。
- 模拟持仓页新增「用真实入库净值确认到期订单」，无净值
  明细回显；各页 provenance 条显示 EXPERIMENTAL 标注 /
  available_at UNKNOWN / 正式研究 BLOCKED。
- 开关关时各真实净值区明示 DISABLED 及开关名，不展示
  演示组合/模拟/持仓。

## 测试

新增 `backend/tests/test_quant2_product_nav.py` 10 节点
（开关关 403/状态、空库诚实、覆盖计数、筛选指标与评分、
详情与缺失、真实净值配置、真实净值模拟、恒 NO_ACTION +
正式排名档案仍空、模拟真实净值确认、验收脚本节点计数），
Docker 必测集 473→483。S10 开关清单补齐后加开关
（含 product_nav），开关全关结论不变。

候选 5f9f2b6af5388553c4f7f0ee2470ef05319d8f19 已推送，
PC 独立 clone C:\Users\Public\lianghua-product-nav-20261228
（业务 Compose 目录未 checkout、业务库未连接未写）验收
2026-12-28 17:28–17:45 HKT：W1 entry PASS（selftest
34/34、static 52、preflight manifest fd3638bc…），Docker
全量 **483 passed**（392.47s，JUnit 483/0/0/0，
junit_sha256 342ba866…，manifest 同 fd3638bc…，run dir
20261228173426-570856），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，cleanup 已核。
本地：产品+S03/S04/S07/S08/S09/S10 66 passed、前端
vue-tsc+vite build PASS、quant-gate runtime PASS。
未部署，运行开关未改，21:10 批次未触碰。

## 部署决策（待所有者批准，本轮未部署）

部署范围建议：仅后端 api + 前端静态（无迁移、无新表、
业务库只读），三文件 compose 重启口径不变；开关分档：

| 档 | 开关 | 可用功能 | 风险 |
|---|---|---|---|
| A 只读筛选（推荐先行） | `QUANT2_ENABLED` + `QUANT2_PRODUCT_NAV_ENABLED` | 覆盖/筛选/详情 | 只读描述；注意主开关同时放行其他 quant2 只读接口（各自功能开关仍关） |
| B + 配置/模拟 | A + `QUANT2_ALLOCATION_ENABLED` + `QUANT2_SIMULATION_ENABLED` | 真实净值配置/模拟（及调用方 JSON 版） | 计算只读不落库；实验标注在页内明示 |
| C + 操作计划/模拟账本 | B + `QUANT2_RECOMMENDATION_ENABLED` + `QUANT2_SIM_ENABLED` | NO_ACTION 评估；模拟账户写 sim_* 隔离表 + 真实净值确认 | 唯一写路径为模拟账本隔离表；真实持仓/账本不碰 |

任何档都不解除正式研究门禁、不开采集/调度/交易开关；
21:10 净值批次与部署重启需避让（批次运行中不重启 api）。

## 部署记录（2026-12-28 C 档全套，所有者批准）

2026-12-28 20:17–20:19 HKT 部署完成（21:10 净值 400 批次前，
未并发触碰批次；批次代码不在本候选 diff 内）。三文件 compose
（业务目录 docker-compose.yml + compose.s023.local.yml +
C:\Users\Public\pfm-deploy-20261225\compose.deploy.yml）以
`up -d --no-deps --build api frontend` 重启；override 由旧
c33 clone 更新为独立 clone
C:\Users\Public\lianghua-product-nav-20261228（HEAD
5f9f2b6af5388553c4f7f0ee2470ef05319d8f19，工作区干净），
旧 override 备份为同目录 compose.deploy.yml.bak-20261228-preC
（回滚即恢复该文件后同口径重启，开关全关）。

开关（config.py 共 24 个 *_ENABLED，逐个核）：开 6 ——
QUANT2_ENABLED、QUANT2_PRODUCT_NAV_ENABLED、
QUANT2_ALLOCATION_ENABLED、QUANT2_SIMULATION_ENABLED、
QUANT2_RECOMMENDATION_ENABLED、QUANT2_SIM_ENABLED；
其余 18 个 false（含 QUANT/AKSHARE/TUSHARE/NEWS 系/调度/
采集/跨源/质量/观察/ETF/行业/商品/系统验收/公司行为证据/
覆盖扩展/日历 intake）；4 白名单（calendar reviewer /
cross-source operator / quality operator / corp-action
reviewer）全空。容器 env 与 settings 双核一致。

验证：db 容器未重建（ID cb447144c6b2…、StartedAt
2026-12-28T00:49:33Z 前后不变）；计数前后不变 ——
quant2_funds 30,915、净值 376 只 / 1,095,875 行、
quant2_fund_holdings 268、holding_entries 0、
trading_calendar 1,460、lineage 23、sim_accounts/orders 0/0、
alembic 0032_quant2_c09_cov。health/ready 200、前端
http://127.0.0.1:15173/ 200（PC 本机访问，登录后用）；
未登录 GET /api/v1/quant2/product/nav/coverage 返回 401。
容器内只读事务普查（未索取凭证、未写库）：coverage
376/30,915 只、1,095,875 行、2001-12-18 至 2026-12-25、
available_at unknown 1,095,875 / known 0、来源 akshare；
screening status OK、pool 376、no_nav 30,539 明示、
label EXPERIMENTAL_UNVERIFIED；7 条 product/nav +
confirm-from-nav 路由存在；前端源码含真实净值四视图。
模拟写路径未实际建账户（隔离测试已覆盖，sim 计数仍 0）。
正式研究门禁仍 BLOCKED、操作计划恒 NO_ACTION 不变。

## 可用性轮（2026-12-28 晚，未部署）

筛选→详情→自选篮一轮：coverage 增类别 facets（有净值/≥252 样本
计数）、覆盖率；screening 增指标过滤（评分/波动/回撤/近1年/费率/
陈旧，过滤在同类评分之后、缺失指标不通过、accounting 明示
metric_filtered_out 与 filters_applied）、分页元数据
（has_more/page/pages）、排序增近3月/Sharpe/费率/新鲜度；
详情增全历史 chart（口径值+运行回撤，≤750 点抽样并披露
chart_downsample_step，末点必保留）。前端：类别下拉（只列有净值
类别）、快捷预设（低波动/均衡/长样本/低费率）、高级过滤、分页、
空状态一键放宽、失败保留上次结果+重试、详情净值/回撤双图
（3M/6M/1Y/3Y/全部）、自选篮（≤10，只在本页内存）一键篮内配置
与等权模拟（现金 5%）。

修复真实缺陷：显式自选篮 2–3 只时画像单只上限（20–40%）永远
凑不满可投资权重，配置恒 INFEASIBLE。现仅显式篮子（fund_codes）
按篮子规模放宽单只/类别上限并披露
cap_widened_for_explicit_basket/per_fund_cap_effective，历史回撤
上限不放宽；自动配置仍严格上限。实验标注/NO_ACTION/formal
BLOCKED/权重 0 不变。Docker 必测集 483→486。本轮未部署，
部署需所有者批准（避让 21:10 净值批次）。

验收（2026-12-28 20:43–20:57 HKT，21:10 批次前完成，未触碰
批次/业务库）：候选 c0df86f7e398eed4040cd09d937f33fc1edaab99
已推送；PC 全新独立 clone
C:\Users\Public\lianghua-usability-20261228（已部署 clone
lianghua-product-nav-20261228 未更新，避免变相部署；业务
Compose 目录未 checkout）。W1 entry PASS（20:47:49，
selftest 34/34、static 52、preflight manifest
729fd8e144a7241601cd72b252a48be10f466e9695d8497370eff9131ee7bace）；
Docker 全量 **486 passed**（321.94s，JUnit tests=486
errors/failures/skipped=0/0/0，run dir
20261228204751-276319，manifest 同 729fd8e1…，cleanup 完成，
包装脚本 exit 0）。本地：product-nav 13 passed、前端
vue-tsc+vite build PASS、quant-gate runtime PASS。
**未部署**：运行中仍为 5f9f2b6 C 档 6 开关；部署本轮需
所有者批准（仅 api+frontend 三文件 compose 重启、无迁移、
开关不变、避让批次运行期）。

## 可用性轮部署记录（2026-12-28 晚，所有者批准）

净值批次（400/天首跑）：21:10 前队列 39/done 376；21:15–21:16
首个子批次处理 20 只、成功 0、全部上游失败（Eastmoney 返回
HTML/WAF 页，Data_netWorthTrend 未定义/SyntaxError '<'），
no-page 零成功熔断置 paused，覆盖不变 376 只/1,095,875 行；
队列经 refill 1,000 后为 1,020、failed 记录 124。随后
paused 被清除（C37 队列头重排，见 fc3254d），但至 22:47
无 one-off 容器、sync_running=0、day_count 仍 20，批次
未再运行；部署在批次非运行期执行，未并发写库。批次未完成
400 额度，如实保留，不冒充成功。

2026-12-28 22:50–22:52 HKT 部署完成：三文件 compose
（业务目录 docker-compose.yml + compose.s023.local.yml +
C:\Users\Public\pfm-deploy-20261225\compose.deploy.yml）以
`up -d --no-deps --build api frontend` 重启；override 由
lianghua-product-nav-20261228（5f9f2b6）更新为独立 clone
C:\Users\Public\lianghua-usability-20261228（HEAD
c0df86f7e398eed4040cd09d937f33fc1edaab99，工作区干净），
旧 override 备份为同目录
compose.deploy.yml.bak-20261228-preUsability（回滚即恢复
该文件后同口径重启）；业务 Compose 目录未 checkout/reset。

开关不变（24 个 *_ENABLED 逐个核，容器 env 与 compose
config 双核）：开 6 —— QUANT2_ENABLED、
QUANT2_PRODUCT_NAV_ENABLED、QUANT2_ALLOCATION_ENABLED、
QUANT2_SIMULATION_ENABLED、QUANT2_RECOMMENDATION_ENABLED、
QUANT2_SIM_ENABLED；其余 18 个 false；4 白名单全空。

验证：db 容器未重建（ID cb447144c6b2…、StartedAt
2026-12-28T00:49:33Z 前后不变）；计数前后不变 ——
quant2_funds 30,915、净值 376 只/1,095,875 行、
quant2_fund_holdings 268、holding_entries 0、
trading_calendar 1,460、lineage 23、sim_accounts/orders
0/0、alembic 0032_quant2_c09_cov、sync_running=0。
health/ready 200、前端 http://127.0.0.1:15173/ 200
（PC 本机访问，登录后用）；未登录 GET
/api/v1/quant2/product/nav/coverage 返回 401。容器内
只读事务普查：coverage 376/30,915（1.2162%）、
1,095,875 行、2001-12-18 至 2026-12-25、available_at
unknown 1,095,875/known 0、来源 akshare；类别 facets
债券179/混合138/指数31/股票19/QDII9（均 ≥252 样本）；
screening（min_samples=60）status OK、pool/total 376、
no_nav 30,539 明示、label EXPERIMENTAL_UNVERIFIED。
正式研究门禁仍 BLOCKED、操作计划恒 NO_ACTION 不变。

## 按需单只查看 + 对抗审计修复轮（2026-12-29，未部署）

简化路线「数据按需」增量：尚未同步进 376 只池子的单只基金可
按需只读查看。`POST /quant2/product/nav/ondemand/{code}`
（登录+CSRF）：复用既有 AKShare `get_fund_nav` 路径单只取数
（retries=1），内存计算描述指标+净值/回撤图，**不落业务库**
（quant2_fund_nav/SyncRun/质量表零写入，测试断言计数不变）、
不扩大批量采集、不引入新数据源。单只无同类池，**不给实验
评分**（experimental_score=null 并注明原因），不能进自选篮/
配置/模拟；available_at=UNKNOWN、pit_qualified=false、
fetched_at 仅服务器观察时刻，EXPERIMENTAL_UNVERIFIED、
formal BLOCKED、权重 0 不变。档案缺失 404 且不调上游；
无净值页（货币/后端收费）422 明示、限流 429、其他上游失败
502、空序列 422，失败诚实不伪造；累计净值缺失降级 WARNING
单位净值口径明示；样本<2 为 INSUFFICIENT_SAMPLE 指标为空。

开关：新增专用 `quant2_product_nav_ondemand_enabled` 默认关，
与 product_nav 叠加。刻意不借 product_nav 静默上线（其语义
为已入库行），也不翻 akshare_enabled（会连带放行全部 AKShare
路由）；本开关只开这一条窄路径，akshare_enabled 继续只管
批量/同步。进程内限频：并发 1、两次间隔 ≥10 秒、每日 ≤50
次（Asia/Shanghai，重启清零，非审计计数）。前端筛选页新增
「按需查看单只基金」入口与 NO_NAV 详情内按钮，未落库/未评分/
限频口径明示，DISABLED 时明示开关名。**部署需所有者批准：
api+frontend 三文件 compose 重启 + 运行开关 6→7（仅多开
ondemand 一个），无迁移；避让 21:10 净值批次。**

对抗性自审 c0df86f 修复（每条先复现后修，回归节点
test_product_nav_audit_regressions）：①未来日期净值被当
「超新鲜」——stale_days 为负通过新鲜度过滤且配置不拒绝；
现 latest_nav_in_future 明示、过滤失败、配置拒绝。②模拟
计算量无界（20000 路径×任意期限可钉住 worker）；现期限
≤3650 且路径×期限 ≤2000 万步。③极小金额分币舍入可使现金
为负；现从最大仓位扣回并披露 amount_rounding_adjusted。
④篮子未入选基金静默消失、类别上限放宽未披露；现
not_selected_fund_codes 逐只列明、category_cap_effective
恒披露、cap_widened 涵盖类别上限，前端结果区同步展示
被拒绝/未入选，篮内样本/新鲜度放宽口径在页内明示。
⑤模拟确认重复（基金,日期）多来源取价与产品序列口径
不一致（按来源名字母序）；现统一累计净值完整行优先。
⑥前端详情失败清空上次结果、筛选并发响应可乱序覆盖；
现失败保留+重试文案、请求序号守卫。红线复核：formal
gate 未被绕开、权重恒 0、available_at 未倒填、NO_ACTION
未突破、鉴权/CSRF/owner 隔离无 P0。

测试：新增 3 节点（ondemand 成功不落库/开关矩阵、错误映射
与限频、审计回归），Docker 必测集 486→490，acceptance
清单/计数同步点已更新。本地 product-nav 17 passed、
相关 S03/S04/S07/S08/S09/S10 合计 72 passed、前端
vue-tsc+vite build PASS、quant-gate runtime PASS。
候选 dd29284 已推送当前分支。PC W1+Docker 验收本轮
**NOT_RUN**：本会话出口策略拦截到 PC 的 SSH（连接被拒，
非 PC 故障证据），未冒充通过；部署前须在 PC 独立 clone
补跑 W1+Docker 490 并避让 20:35 探针/21:10 批次。
未部署，运行开关未改（仍 6 开/18 关）。
复审补修：计算池上限 2000 会随 400/日覆盖增长在数日内让
默认筛选整体 422；现上限 10000 + 单基金指标进程内缓存
（净值指纹键+1 小时过期，stale 字段恒按 as_of 重算）+
评分百分位 bisect 与 scope 预计算（原 O(n²log n)）。
冷启动全池计算仍重，持久化指标快照（需迁移批准）为
后续项，如实保留。
复审补修二：评分基准改为全 eligible 池（搜索/类别/篮子
不再重定基准，篮内评分与筛选页一致，accounting 明示
score_pool_size/score_basis）；评分门槛 ≥60 样本且 ≥3
因子，薄样本基金不进同类分布、评分置空注明原因（费率
单因子不得刷高分）；模拟收益改按连续共同日期计算，
缺口基金不再把多日收益冒充单日（common_days 如实
缩减）。
复审补修三：模拟共同日期间隔 >7 天的区间排除并计数
（excluded_gap_intervals），不再冒充单日收益；入池/样本
统计改按去重净值日期计数，多源重复日不虚增样本；
类别评分须 ≥5 只分布合格同类，score_peer_count 按
合格同类计。
复审补修四：分配水填充改轮次快照（同分基金权重不再按
排序递减）；自选篮回撤剔除后按当前规模重算放宽上限，
缩减组合复检可行性，不再误报 INFEASIBLE。
复审补修五：篮内无净值/样本不足基金逐只列明排除原因
（accounting.excluded_requested，前端结果区渲染）；
篮子变更即失效旧配置/模拟结果，不冒充当前篮子结论。
本轮终态：候选链 dd29284（增量+首轮审计修复）→ bddc2df
（池上限/缓存）→ 077c012（评分基准/门槛/模拟对齐）→
6255b08（样本/间隔/同类计数）→ e82674b（分配偏倚/篮子
缩减）→ 2c5d55a（篮内排除披露/结果失效），多轮对抗
复审终审无 P0/P1。本地 product-nav 17 passed、相关
S03/S04/S07/S08/S09/S10 合计 73 passed、前端 build+
runtime PASS。PC W1+Docker 490 仍 NOT_RUN（本会话
出口拦截 PC SSH），未部署，开关仍 6 开/18 关；部署
（含 ondemand 开关 6→7）与 PC 验收待所有者批准，
避让 20:35 探针/21:10 批次。
完整审计补修六：金额上限 1e11（超限 422 不再 quantize
500）且金额按分量化披露；自动配置类别集中时 shrink
重试不再假 INFEASIBLE；confirm-from-nav 拒绝未来 as_of、
披露所用净值 source/quality/fetched_at 与 late_arriving
标记；_nav_meta 只查最新净值日、详情单基金聚合、开关
关静态 meta 不扫库；ondemand 60 秒 deadline（504）、
provider 形状异常统一 502、WAF 与无净值页不可区分明示
（UPSTREAM_HTML_OR_NO_NAV_PAGE_UNRESOLVED）；前端 api
层 429 仅 auth 路径报登录限流（ondemand 重试秒数可达）、
账目对账口径、配置表补最新净值日/口径列、金额/风险
变更失效旧结果、pageSize 变更重置 offset。Docker
必测集 490→491。
终态更新：完整审计 P1 补修后候选 2fb6a3d，本地
product-nav 18 passed、相关合计 74 passed、前端
build+runtime PASS，Docker 必测集 491。PC W1+Docker
仍 NOT_RUN（会话出口拦截 PC SSH），未部署，开关
6 开/18 关，部署含 ondemand 6→7 待所有者批准。
