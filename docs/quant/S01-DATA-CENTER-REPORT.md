# S01 — Quant Lab 2.0 基金自动数据中心报告

日期：2026-12-16。分支 `feature/quant-lab-2-s01-data-center`，基线
`feature/quant-lab-2-s00` @ `121fa7ff45353373dfa2412ba8de3e5b13d84080`（远程核对一致）。
未合并 main，未覆盖 S00，未启用生产功能，未改真实持仓/收益账本。
模型状态不变：Qlib MAE 0.02863 vs 零收益基线 0.02725、方向准确率 0.50、
未证明预测增益、决策权重 0；Chronos 工程通过、前瞻有效性待验证；整体 CONDITIONAL_PASS。

## 结论：PARTIAL（核心数据底座真实跑通；ETF/指数行情被上游限流）

## 开关（全默认关，独立于 QUANT_ENABLED）
`QUANT2_ENABLED=false`、`QUANT2_SCHEDULER_ENABLED=false`、
`AKSHARE_ENABLED=false`、`TUSHARE_ENABLED=false`。
QUANT2 关时 `/api/v1/quant2/data/*` 全部 404（与旧 quant 守卫一致）；
读接口需登录，同步/质检 POST 需 CSRF；AKSHARE 关时同步返回 409。

## 真实数据采集结果（2026-12-16 本 VM 隔离 SQLite 库，AKShare 1.20.81 真实接口）
- 基金列表：抓取 **30838** 只，入库 30838（`fund_name_em`）。
- 历史净值：110011 + 000001 + 161725 三只样本抓取 **13341** 条，入库 13341，
  异常判定 **0** 条 INVALID；质量发现 WARNING 4 条（异常跳变类，已记录）。
- 增量重复同步 110011：抓取 1 条（最新日复核）、新入库 **0**、跳过 1，防重复有效。
- 持仓披露：110011 抓取/入库 **123** 条（`fund_portfolio_hold_em`，2025 年各季度）。
- ETF/指数：**失败（BLOCKED-上游限流）**。`fund_etf_spot_em` 返回东财 push2 502，
  `fund_etf_hist_em`/`index_zh_hist_em` 返回 Push2RateLimitError（本 VM IP 被东财临时限流）。
  同步运行如实记为 failed，未伪造任何 ETF/指数数据；代码路径由 Mock 测试覆盖，
  限流解除后可在隔离环境重跑 `sync/market` 验证。

## AKShare 接口真实可用性（逐个实测，akshare==1.20.81 已固定依赖）
| 接口 | 结果 |
|---|---|
| fund_name_em | ✅ 30838 行 |
| fund_open_fund_info_em 单位净值走势 | ✅ 110011 共 4460 行 |
| fund_open_fund_info_em 累计净值走势 | ✅ 4460 行 |
| fund_portfolio_hold_em | ✅ 110011/2025 共 123 行 |
| fund_individual_basic_info_xq | ✅ 14 项（公司/经理/成立日等字段以实际返回为准） |
| fund_etf_spot_em | ❌ 东财 push2 502 |
| fund_etf_hist_em | ❌ Push2RateLimitError |
| index_zh_hist_em（1.20.44 起更名） | ❌ Push2RateLimitError |
| fund_open_fund_daily_em / index_zh_a_hist | 接口不存在/已更名，未使用 |

限流与重试：请求间隔默认 1s（`QUANT2_REQUEST_INTERVAL_SECONDS`），失败指数退避重试
默认 3 次（`QUANT2_MAX_RETRIES`），失败记录进 sync_runs.error 与数据源状态。

## 数据库（Alembic 0005_quant2，独立可回滚）
新增 10 表：quant2_funds、quant2_fund_nav、quant2_etfs、quant2_etf_daily、
quant2_indices、quant2_index_daily、quant2_fund_holdings、quant2_data_sources、
quant2_sync_runs、quant2_data_quality。
基金代码字符串保留前导零；A/C 份额由名称后缀推断并分行存储；
唯一约束 (fund_code, nav_date, source) 等防重复；unit_nav>0 校验。
时间字段：event_time / available_at / fetched_at 分离；AKShare 不提供真实披露时间，
available_at 保持 NULL + available_at_basis='unknown'，不伪造、不泄漏未来数据。
迁移证据：隔离 SQLite 上 upgrade head → downgrade 0004_quant → upgrade head 全通，
head=0005_quant2。本 VM 无 Docker/PostgreSQL，PG 实测待所有者隔离栈（PARTIAL）；
未对生产库执行任何迁移。

## 代码结构
- `backend/app/quant2/providers/`：base（DataProvider 抽象 + UNSUPPORTED 语义）、
  akshare_provider（真实接口）、tushare_provider（未采购占位，无 Token 明确
  not_configured、不伪造）、official_provider（S01 UNSUPPORTED）。
- `backend/app/quant2/services/`：sync_service（全量/增量/幂等 upsert/任务锁/
  cursor/运行记录/失败重跑）、quality_service（代码/正数/重复/跳变/未来日期/
  过期/A-C 混淆检测，PASS/WARNING/INVALID/STALE/UNKNOWN）。
- `backend/app/quant2/jobs/sync_jobs.py`：每日任务预留，调度默认关，不自动启动。
- `backend/app/quant2/api/data_routes.py`：status/funds/funds/{code}/funds/{code}/nav/
  etfs/indices/sources/sync/history/quality + POST sync/funds|nav|market、quality/check
  （路径按现有 /api/v1 前缀适配）。
- 前端：Quant Lab 新增「数据中心 2.0」页（总览 KPI/数据源状态/基金档案搜索/
  净值曲线与明细/同步中心/质量中心），真实 API，QUANT2 关时明确禁用空状态，
  无演示数据冒充。页面截图：本 VM 无可用浏览器（Playwright driver 权限被拒），
  截图 BLOCKED，待所有者隔离环境开启后截取；前端 build 通过。

## 测试
- 新增 `backend/tests/test_quant2_data_center.py` 8 项（Mock/固定样本，CI 不依赖外网）：
  代码/A-C 校验、UNSUPPORTED、Tushare 未配置、质量检测、同步幂等去重、
  INVALID 拒绝入库、失败恢复、AKShare 解析+重试、API 默认关 404/未登录 401/CSRF 403。
- 回归：backend **47 passed**（原 39 + 新 8），quant **22 passed**，前端 build 通过。
- 真实接口验收与 Mock 分开记录（见上），未用 Mock 代替真实结果。

## 未完成 / PARTIAL / BLOCKED
1. ETF 列表/日线、指数日线真实入库：BLOCKED（东财限流），待限流解除重跑。
2. 基金公司/经理/规模/费率全量字段：fund_name_em 仅代码/名称/类型；
   基本信息接口为单基金查询，全量补全需逐只抓取（限流下不可行），当前按需补全，PARTIAL。
3. PostgreSQL 迁移实测与页面截图：待所有者隔离栈，PARTIAL/BLOCKED。
4. 定时调度仅预留接口，默认关，未接真实调度器（按指令）。
5. 分钟行情未建设（按指令，不建分钟信号）。

## 风险与下一步
- AKShare 上游为公开网页接口，无 SLA、易限流；全量净值逐只抓取 3 万只不可行，
  S02 前需定增量策略（关注池优先 + 分批 + 缓存）。
- available_at 未知意味着 S02 筛选/回测必须用保守披露假设并标注，不得当真实披露时间。
- 下一步（待批准）：隔离栈开启 QUANT2+AKSHARE 复验 ETF/指数与截图；
  再进入 S02 全市场筛选。S01 不改变 Qlib/Chronos 决策权限。
