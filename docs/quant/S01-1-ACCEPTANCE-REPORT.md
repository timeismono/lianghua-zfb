# S01.1 — Quant Lab 2.0 数据中心补充验收与封版报告

日期：2026-12-16。分支 `feature/quant-lab-2-s01-1-acceptance`，基线 S01 分支
`feature/quant-lab-2-s01-data-center` @ `80f28395c1b404af30e22a029e8c0f034db6a30a`
（远程核对一致）。未改 main，未覆盖 S00/S01 历史报告，未启用生产功能，
未改真实持仓/收益账本。任务书所写 Alembic `0005_quant` 实际 revision 为
`0005_quant2`，以代码为准。S01 历史结果原样保留（基金 30838、样本净值 13341、
持仓 123、增量重复新增 0、INVALID 0、WARNING 4、新表 10、backend 47、
quant 22、build PASS），未将 PARTIAL 改为 PASS。
模型状态不变：Qlib MAE 0.02863 vs 零收益基线 0.02725、方向 0.50、未证明
增益、决策权重 0；Chronos 工程通过、前瞻待验证。

## 结论：CONDITIONAL_PASS

核心验收（PG 迁移/回滚、WARNING 复核、增量采集机制、浏览器验收、回归、
开关默认关）全部通过；ETF 现货/指数日线仍受东财上游限流，单独保留
BLOCKED（ETF 日线接口本身已实证可用，见下），故按任务书 §十二为
CONDITIONAL_PASS，不伪造 PASS。

## 1. PostgreSQL 迁移与恢复验证（S01.1-01）— PASS

本 VM 无 Docker/psql；使用嵌入式 PostgreSQL（pgserver 打包的真实
PostgreSQL 16.2 二进制，独立实例、独立库 `s011_quant2_test`、独立用户，
密码经环境变量注入、未入 Git；非 Docker 容器，证据等级如实标注，
所有者 PC Docker 复验仍建议补跑）。真实日志要点：

- `alembic upgrade head`：0001→0002→0003→0004_quant→0005_quant2，
  `alembic current` = `0005_quant2 (head)`，PostgresqlImpl 事务 DDL。
- 10 张 quant2 表齐全；唯一约束 uq_q2_nav/uq_q2_etf_daily/uq_q2_index_daily/
  uq_q2_holding + 数据源名唯一；索引 31 个（含 ix_q2_nav_fund_date）。
- 经真实 sync_service 写入基金+净值；重复增量同步 fetched=1 inserted=0
  skipped=1，幂等有效；available_at 保持 NULL。
- `alembic downgrade 0004_quant` 后 quant2 表全部删除，原业务表
  （users/funds/daily_quotes/holding_entries/quant_jobs/quant_forecasts 等）
  完好；再次 `upgrade head` 回到 0005_quant2、10 表恢复。
- 随后真实数据全量入 PG：基金 30838、净值 13341（见 §4）。

## 2. ETF 与指数接口复验（S01.1-02）— BLOCKED（上游限流）

AKShare 1.20.81，接口签名核对无改名（fund_etf_spot_em()、
fund_etf_hist_em(symbol,period,start_date,end_date,adjust)、
index_zh_hist_em(symbol,period,start_date,end_date)）。受控复验
（间隔 2–3s、重试 ≤2、无代理池/绕过）：

- 2026-12-16T14:06Z `fund_etf_hist_em` 510300：✅ 成功返回 12 行日线
  （2026-12-01 起，收盘/成交量/成交额/涨跌幅齐全）——接口与字段可用。
- `fund_etf_spot_em`：❌ 东财 push2delay 502（三次尝试均然）。
- `index_zh_hist_em` 000300 及随后 sync_market 入库：❌ Push2 限流
  （"当前 IP 被临时限流…反复触发可能 40 分钟以上"），14:12Z 复验仍限流，
  同步运行如实记 failed，etf_daily/index_daily 入库 0，未伪造。
- 替代源评估（本阶段不购买）：Tushare 基金/指数日线需积分档（S00 已评估
  约 ¥200/年起）；新浪系 AKShare 接口（fund_etf_category_sina 等）可作
  后续评估，未在本阶段接入以免未经验证替换。限流解除后重跑
  `sync/market` 即可入库，代码路径已由真实接口成功样本+Mock 测试覆盖。

## 3. 四条 WARNING 逐条复核（S01.1-03）— 全部 CORPORATE_ACTION

以真实接口复查（fund_open_fund_info_em 分红送配详情/拆分详情），
原始 WARNING 记录保留，复核结论以 check_name=warning_review 追加记录
（不删原始记录）：

| 基金/日期 | 前日→当日单位净值 | 累计净值 | 日增长率 | 证据 | 结论 |
|---|---|---|---|---|---|
| 000001 2007-01-12 | 1.834→0.979（-46.6%） | 2.184→2.160 连续 | -1.3086% | 除息日 2007-01-12，每10份派 8.3100 元（0.831/份） | CORPORATE_ACTION（分红） |
| 161725 2017-09-26 | 1.500→1.000（-33.3%） | 1.537→1.531 连续 | -0.3865% | 份额折算日 2017-09-26，比例 1:1.4942 | CORPORATE_ACTION（折算） |
| 161725 2019-07-02 | 1.5448→1.000（-35.3%） | 2.1037→2.1158 连续 | +0.7808% | 份额折算日 2019-07-02，比例 1:1.5569 | CORPORATE_ACTION（折算） |
| 161725 2020-08-26 | 1.5018→1.000（-33.4%） | 2.6279→2.6242 连续 | -0.24% | 份额折算日 2020-08-26，比例 1:1.4982 | CORPORATE_ACTION（折算） |

四条均为真实公司行为、非上游错误、非市场暴跌；单位净值跳变在后续
收益计算中必须用累计净值/总回报口径，原始记录不修正、不删除。

## 4. 净值批量采集策略（S01.1-04）— PASS（实现+真实样本）

新增 `backend/app/quant2/services/nav_batch_service.py`：优先级队列
P0 关注/P1 持仓/P2 重点池/P3 其他；队列状态持久化于 quant2_sync_runs
（job_type=nav_batch，params 存 queue/done/failed/paused/日额度），
不新增表；分批、每只基金后 checkpoint（断点续传）、失败重试至
QUANT2_MAX_RETRIES 后记录保留、入队去重（含已完成批次）、手动暂停/恢复、
每日额度。配置：`QUANT2_NAV_BATCH_SIZE=20`、`QUANT2_NAV_DAILY_LIMIT=200`
（新增，保守默认）、`QUANT2_REQUEST_INTERVAL_SECONDS=1.0`、
`QUANT2_MAX_RETRIES=3`。API：GET nav-batch/status、POST
nav-batch/enqueue|run|pause|resume（登录+CSRF，QUANT2 关时 404）。
禁止一次抓全部 30838 只历史——队列+额度即为护栏。

真实样本验收（PG 隔离库）：入队 110011(P0)/000001(P1)/161725(P2)，
batch_size=2 首跑处理 2 只（4460+6067 条）后中断，次跑续传处理
161725（2814 条），队列清空；重复运行 processed=0；净值总计 13341 条，
与 S01 一致。单元测试覆盖优先级/去重/拒绝、断点续传、暂停/恢复、
日额度与跨日重置、失败重试耗尽。

## 5. 前端浏览器验收（S01.1-05）— PASS

Playwright + Chromium headless shell，真实后端（PG 真实数据，
QUANT2/AKSHARE 仅隔离验收进程显式开启）+ 前端 build 产物。
登录、导航至数据中心 2.0、总览 KPI（基金 30838/净值 13341）、
110011 搜索、基金详情、净值曲线与明细（来源 akshare、available_at
未知标注）、同步中心（sync_market failed 如实显示）、数据质量中心、
数据源状态（akshare configured v1.20.81、tushare not_configured）
均真实渲染；390px 移动视口无横向溢出。截图
`docs/quant/screenshots/s01-1/01..07-*.png`（7 张，真实运行截图）。
顺带修复质量评分口径：原按 finding 统计（仅异常记录）恒为 0，
改为按已存净值行 quality_status 分布计算。

## 6. 完整回归测试

- backend 全量：**51 passed**（S01 的 47 + 新增批量 4），未删/跳旧测试。
- quant 全量：**22 passed**（Qlib/Chronos 相关不变）。
- 前端 build：PASS。
- Alembic：PG upgrade/downgrade/upgrade 实测（§1）；SQLite 路径由既有测试覆盖。
- 原基金管理/持仓/收益/旧 Quant Lab 七页：backend 回归含原功能测试，
  浏览器验收中旧页面导航正常，QUANT_ENABLED=false 提示如实显示。

## 7. 生产安全检查

QUANT_ENABLED/QUANT2_ENABLED/QUANT2_SCHEDULER_ENABLED/AKSHARE_ENABLED/
TUSHARE_ENABLED 代码默认全 false（config.py 核对）；验收仅在隔离进程
显式开启，未改生产配置/生产库/真实持仓/账本；无自动下单/申赎/调度；
无 Token/密码入 Git（验收密码仅隔离库、未提交）；AKShare 数据未对外分发。

## 8. 新增/修改文件

- 新增：backend/app/quant2/services/nav_batch_service.py、
  backend/tests/test_quant2_nav_batch.py、
  docs/quant/S01-1-ACCEPTANCE-REPORT.md、docs/quant/screenshots/s01-1/（7 张）
- 修改：backend/app/config.py（批量配置两项）、
  backend/app/quant2/api/data_routes.py（nav-batch 接口+质量评分口径）、
  docs/quant/HANDOFF.md（追加 S01.1 记录）

## 9. 未解决 / 后续建议

1. ETF 现货列表与指数日线入库 BLOCKED（东财限流）；ETF 日线接口已实证
   可用，限流解除（或所有者 PC 网络）后重跑 sync/market 入库复验。
2. PG 验证为嵌入式 PostgreSQL 16.2 非 Docker；建议所有者在隔离栈
   Docker PG 上补跑 upgrade/downgrade 一次留档。
3. 基金公司/经理/规模/费率全量补全仍 PARTIAL（单基金接口，S01 已述），
   可借批量队列按 P0/P1 优先逐只补全。
4. available_at 仍未知（上游不提供），S02 筛选/回测须用保守披露假设并标注。
5. 停在 S01.1 等所有者验收，不进 S02；模型决策权限不变。
