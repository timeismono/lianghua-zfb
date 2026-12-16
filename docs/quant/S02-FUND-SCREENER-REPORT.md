# S02 全市场基金智能筛选与多因子量化评分 — 报告

结论：**PARTIAL**。筛选/评分/排名/对比/报告/页面全链真实跑通，但正式评分
样本仅 13 只（覆盖率门禁所致，如实呈现），历史验证样本小（15 只）只能
PARTIAL；Docker PG 补充验证所有者尚未在 PC 完成，本阶段迁移在嵌入式
真实 PostgreSQL 16.2 验证，证据等级标注如下。未合并 main，未启用生产。

## 1. 基线与分支
- 基线：feature/quant-lab-2-s01-1-acceptance @
  18fe33e8316377125098a16d79fa95a3688ec3f1（远程核对，报告/截图/代码在远程）
- 开发分支：feature/quant-lab-2-s02-fund-screener（从基线 HEAD 创建）
- main 未改（a0da1a2），S00/S01/S01.1 报告未覆盖。

## 2. 新增/修改文件
新增：backend/app/quant2/services/screener_service.py（分类/覆盖/因子/
评分/对比/walk-forward/模板研究报告）、backend/app/quant2/api/
screener_routes.py、backend/alembic/versions/0006_quant2_screener_*.py、
backend/tests/test_quant2_screener.py、
frontend/src/modules/quant/views/ScreenerView.vue（六页签）、
docs/quant/screenshots/s02/01..06-*.png、本报告。
修改：backend/app/models.py（+4 表）、backend/app/main.py（注册路由）、
frontend QuantLab.vue/data.ts（新增「基金筛选 2.0」入口）、HANDOFF.md。

## 3. 数据库迁移
Alembic 0006_quant2_screener（down_revision=0005_quant2）新增
quant2_screening_configs / quant2_screening_runs /
quant2_fund_screening_results / quant2_fund_factor_snapshots。
隔离嵌入式真实 PG 16.2 实测：upgrade head → downgrade 0005_quant2 →
upgrade head 全通（非 Docker 证据；所有者 PC Docker PG 补验仍待，
清单见 S01.1 补验文档）。不改旧业务表，不删 S01 数据。

## 4. 数据覆盖率（真实，2026-12-16 隔离 PG）
AKShare 1.20.81 重新同步基金档案 30838 只；复用 nav_batch（P2 队列、
日额度内）受控扩样本：S01 三只 + 按类型从真实档案选取份额已确认基金
12 只（代码来自档案，未编造），共 15 只基金、净值 53790 条。
覆盖等级 A=12、B=2、C=1、D=30823；类别分布：混合 10595、债券 8014、
指数 7857、股票 1344、FOF 1442、货币 980、QDII 440、其他 108、
UNKNOWN 58。档案数 ≠ 可评分基金数，页面与 API 均明示。

门禁修正记录：完整率期望样本原按 252 交易日/年估算，真实基金年净值
约 243 条，完整率上限约 0.96 会误杀全部真实基金；改为 243/年并在
代码注释。正式门禁：样本 ≥252、完整率 ≥98%、陈旧 ≤14 天、累计净值
完整（总回报口径）、类别与份额确认；不满足 INSUFFICIENT_DATA，
不进正式排名。000001 因份额类别未确认被排除（原因可追溯）。

## 5. 实际参与评分
13 只：债券 2、混合 3、指数 4、股票 3、QDII 1。排除 30825 只，
绝大多数为无净值历史（D 级）。同类百分位标准化，权重
风险调整 30/风险控制 25/稳定性 20/持续性 15/成本 10（类别覆盖：
债券/货币/指数/ETF 不同权重），配置版本化 default-v1，缺失因子
权重重归一不填零。费率档案缺失时成本维度缺失并明示，不猜测。
QDII 仅 1 只同类样本，百分位恒 50，置信度解读须谨慎（已在 rationale
记录 peer_count）。
评分前列（历史描述，非预测）：000003 中海可转债债券A 73.2（债券 1/2）、
161725 招商中证白酒指数(LOF)A 67.9（指数 1/4）、000042 64.9、
000006 62.3、000309 57.4、000011 54.3、110011 50.0（QDII 1/1）。
完整结果在 quant2_fund_screening_results，指标快照可复现（同条件
重跑分数一致，单元测试覆盖）。

## 6. 因子与收益口径
收益 1M/3M/6M/1Y/3Y/成立以来/年化/滚动 1Y；风险：年化波动、下行波动、
最大回撤及恢复天数、Sharpe/Sortino/Calmar、VaR/CVaR(95% 日)；稳定性：
正收益月/季占比、滚动正收益比、最大连亏月、收益分布、历年收益；
成本：管理/托管/申购/赎回（缺失 N/A）。总回报用累计净值口径并标注
nav_basis；累计不完整标 WARNING 并排除正式评分；S01.1 四条
CORPORATE_ACTION 原始记录未删。市场关联（Beta/Alpha/相关性/跟踪误差/
持仓重叠/行业集中）无可靠基准与持仓连接，明确 NOT_COMPUTABLE，
不编造。

## 7. 历史验证（walk-forward，PARTIAL）
15 只长历史基金，年度截点 2014–2025 共 12 窗：评分仅用
nav_date+2 天 ≤ 截点的数据（ASSUMED_AVAILABLE_AT 保守假设，非真实
披露时间），前瞻 365 天总回报。Mean Rank IC = 0.0932，各窗 IC
-0.57..+0.51 符号不稳定；Top10% 后续收益多窗跑赢等权但样本仅
10–15 只、Top10% 实际为 1–2 只，统计意义弱。结论：描述性评分的
历史区分度证据不足以宣称预测能力，状态 PARTIAL；扩覆盖（nav_batch
P0–P3 持续采集至 ≥30 只长历史）后重验。幸存者偏差：档案外已清盘
基金无法重构，偏差仍在（报告与 API 明示）；申赎费用净口径验证
NOT_TESTED（渠道费率不在档案）。Qlib（MAE 0.02863 vs 0.02725、
方向 0.50）与 Chronos（前瞻待验证）决策权重保持 0，未作评分因子。

## 8. API 与页面
API /api/v1/quant2/screener/{status,categories,coverage,run,runs,
runs/{id},rankings,funds/{code}/analysis,compare,configs,exclusions,
validation}；登录必需，run/compare/configs 需 CSRF，分页与参数校验，
QUANT2_ENABLED=false 时 404。任务状态 PENDING/RUNNING/COMPLETED/
FAILED/CANCELLED（同步执行，失败落库 error）。定时预留默认关，
不每分钟全市场。
页面「基金筛选 2.0」六页签：全市场扫描/排行榜/深度分析（净值+回撤
曲线、因子、模板研究报告）/横向对比 2–10/筛选记录/覆盖与排除。
Playwright 真实浏览器 + 真实 PG 数据截图 6 张
docs/quant/screenshots/s02/，390px 无横向溢出。AI 报告为模板化生成
（无外部 LLM），只引用真实指标与日期，标注不构成投资建议。

## 9. 测试
- backend 全量 **59 passed**（S01.1 的 51 + 新增筛选 8：分类、因子
  已知值、总回报口径/分红、覆盖门禁、同类评分与缺失因子、筛选运行
  与排除、复现性、验证 BLOCKED、API 禁用/启用/CSRF）。
- quant 全量 **22 passed**（Qlib/Chronos 不变）。
- 前端 build PASS。真实数据验收与 CI 合成样本分开记录（本报告 §4–7）。
- 原基金管理/持仓/收益/旧七页：backend 回归覆盖，未改相关代码。

## 10. 安全与未解决
五开关（QUANT/QUANT2/调度/AKSHARE/TUSHARE）默认全关；无自动交易/
申赎/资金分配/买卖信号；未改持仓账本；未采购 Tushare；未进 S03。
未解决：①可评分样本仅 13 只，扩覆盖依赖持续 nav_batch 采集；
②历史验证 PARTIAL（样本小、IC 不稳定）；③Docker PG 补验待所有者 PC；
④费率/规模/经理档案完整度低，成本维度常缺失；⑤市场关联因子
NOT_COMPUTABLE（待基准指数数据，ETF/指数仍受上游限流，S01.1 BLOCKED
延续）；⑥available_at 仍为假设口径。
下一步建议：按 P0/P1 关注与持仓基金优先扩净值覆盖至 ≥100 只长历史
后重跑验证；完成 Docker PG 补验；再议 S03。
