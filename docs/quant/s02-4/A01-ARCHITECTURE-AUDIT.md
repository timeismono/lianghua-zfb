# S02.4-A / A01 现有量化系统架构全面审计

- 审计日期：2026-12-17
- 审计基线：`f97c217a2ef1e5651c7a218f0e32b426770a1579`
- 本地分支：`feature/quant-lab-2-s02-4-a-factor-research-foundation`（本地创建指向 f97c217；远程尚无此分支）
- 性质：严格只读审计。未改业务代码、未新增迁移、未改数据、未提交/推送本报告。
- 状态标记：`IMPLEMENTED` 代码已实现 / `TESTED` 自动化测试通过 / `DATA_VERIFIED` 真实数据已验证 / `PARTIAL` 部分实现或明确缺口 / `MISSING` 未实现 / `BLOCKED` 外部条件阻断。

## 0. 基线核对与证据口径

所有者称基线 f97c217 在新分支上；实测远程新分支尚不存在，f97c217 是
`feature/quant-lab-2-s02-3-financial-news-center` 的远程 HEAD，本地此前在 `59fb8be`。
`59fb8be..f97c217` 共 2 个提交：

1. `5f5ea72 fix(quant2): resolve news queue deadlock and finalize S02.3-E`（所有者本地提交）：
   `news_fetch_queue._ProviderState.lock` 由 `Lock` 改 `RLock` 修复 status 重入死锁并加回归测试
   `test_status_reentrant_provider_lock_does_not_deadlock`；`news_routes.py` 将
   `GET /quant2/news/{news_id}` 移到 time-quality 静态路由之后（与 59fb8be 同一修复的另一实现，
   merge 后 `news_detail` 重复定义两次、第二份为不可达死代码，见 §10）；新增空 `backend/tests/__init__.py`。
2. `f97c217` merge 提交，合并上述与 59fb8be。

证据口径（重要）：本 VM 无所有者数据库。`DATA_VERIFIED` 分三档：①VM 隔离库真实采集
（SQLite/嵌入式 PG 16.2，非 Docker）；②所有者回报（VM 不可复核）；③接口探针成功未落库。
表/字段/API 存在 ≠ 数据完整/功能验证。2026-12-16/17 的采集数字是时点证据。
所有者库最近回报停在 Alembic `0009`（档案 30,915、012650 持仓 183 条、新闻链接 97 条）；
`0010/0011` 迁移、97 条链接回填、561980 修复、Docker PG 结果均未回报。

本次测试实跑（/tmp 隔离 venv，依赖按 requirements 固定版本，未装 akshare/pandas）：
backend **160 passed / 1 failed**，唯一失败 `test_akshare_provider_parsing_and_retry`
因环境缺 pandas（`ModuleNotFoundError`），非代码失败；quant 22 项未在本环境复跑
（引用既往报告）。另发现：`backend/tests/__init__.py` 使标准 `pytest tests` 收集时
7 个文件因 `from conftest import ...` 失败，须 `PYTHONPATH=tests:.` 才能跑——测试入口已损坏，见 P1。

**总判断**：现有体系是「数据中心 + 描述性评分 + 因子诊断 + 新闻研究层 + T+1 规则库」，
不是已验证的预测/组合系统。研究脚手架（PIT 面板、IC/FDR/VIF/消融/nested walk-forward/
封存测试、available_at 时间引擎、证券身份、T+1 规则）真实且可复用；但因子集本身经
704 次尝试 FDR 校正无一显著、封存期 IC 反向，Qlib 未胜零收益基线、Chronos 无未来实际值，
三者决策权重均为 0。距所有者目标（为什么涨/哪些因素/预期收益/上涨概率/可信度/环境稳健性）
的主要差距不在算法，而在：时点数据不可证（净值披露时刻、持仓披露日、权威日历全缺）、
市场/行业/商品数据无落库底座、样本太小、无组合回测引擎、新闻情绪无人工验证。

## 1. 当前系统架构图

```text
数据源层（providers/，11 源注册表 registry.py，健康状态机）
  AKShare 1.20.81（个人研究授权）│ Google News RSS / GDELT / RSSHub / AKShare新闻
  新浪/腾讯直连（探针，未接线）  │ Baostock（VM 网络 BLOCKED）│ Tushare/Finnhub/NewsAPI/NewsData（KEY_REQUIRED）
        │                              │
数据中心（quant2/services/sync_service, nav_batch_service）   新闻层（news_fetch_queue → news_service）
  基金档案/净值/ETF/指数/持仓同步，幂等+质量检查              队列/429冷却/四级去重/规则情绪/22类事件
        │                              实体关联（security_identity）/ time_engine 五时间 / news_impact 传导
        ▼                              ▼
PostgreSQL（41 表，Alembic 0001→0011 单链单头；旧 quant 体系与 quant2 双轨无映射）
        │
计算层
  screener_service（13 评分因子+9 描述，compute_factors 唯一入口）
  factor_research_service（34 因子注册表、IC/FDR/相关/VIF/消融/nested/封存）
  validation_service（walk-forward v2、Bootstrap、可信度、成本公式）
  quant/ 隔离 worker：Qlib+LightGBM（单基金时序）/ Chronos-3 Mini（分位预测）权重均 0
  trading_rules.py（T+1 统一规则层+模拟账本；仅 time_engine 实际调用）
        │
API/前端：FastAPI（登录+CSRF，九开关默认全关）+ Vue Quant Lab 七页 + 新闻八页
调度：无真实调度实现（开关存在，sync_jobs 仅名单；新闻靠手动 collection/run）
```

## 2. 数据库表结构清单（41 表，`backend/app/models.py`）

| 组 | 表 | 迁移 |
|---|---|---|
| 业务基础 6 | users、user_sessions、accounts、funds、daily_quotes、holding_entries | 0001–0003 |
| 旧 quant 4 | quant_model_versions、quant_jobs、quant_forecasts、benchmark_observations | 0004 |
| quant2 数据中心 10 | quant2_funds、quant2_fund_nav、quant2_etfs、quant2_etf_daily、quant2_indices、quant2_index_daily、quant2_fund_holdings、quant2_data_sources、quant2_sync_runs、quant2_data_quality | 0005（0010 改持仓） |
| 筛选 4 | quant2_screening_configs/runs、quant2_fund_screening_results、quant2_fund_factor_snapshots | 0006 |
| 验证 3 | quant2_fund_confidence_snapshots、quant2_factor_stability_runs、quant2_validation_runs | 0007 |
| 因子研究 5 | quant2_factor_experiments/registry/ic_results/correlation_runs/ablation_runs | 0008 |
| 新闻/市场 9 | quant2_market_data_providers、quant2_stock_daily、quant2_news_sources/fetch_runs/items/events/sentiment_snapshots/entity_links/fund_impacts | 0009（0011 加 impacts） |

Alembic 单链单头至 `0011_quant2_s023e`，全部 additive；嵌入式 PG 升/降/升各阶段通过，
**Docker PG 始终 BLOCKED 待所有者 PC**；0010 downgrade 在跨市场同码行存在时会失败（迁移内已注明）。

关联与约束要点：
- 主链 FK 齐备（nav/holdings→funds.code、新闻链→news_items.id 等）；唯一约束为幂等根基
  （`uq_q2_nav`、`uq_q2_holding` 含 market、`uq_q2_news_src_url` 等）`IMPLEMENTED+TESTED`。
- 无 FK 裸引用多处：screening/confidence 的 fund_code、impacts 的 fund_code/security_id、
  stock_daily.symbol、holdings.security_id、etfs.tracking_index——证券无主数据表是根源 `PARTIAL`。
- 可空列进唯一约束漏洞（PG NULL 互不相等）：holdings.security_code、sentiment.entity_id、
  impacts.security_id 为 NULL 时不防重，靠应用层 guard `PARTIAL`。
- 索引单列为主；`available_at/disclosed_on/report_period/fetched_at` 等时点列无索引，
  扩容后时点过滤将全表扫 `PARTIAL`。Check 约束稀疏。
- 时间字段：新闻族治理最完整（published/fetched/available+basis/mode）；净值/行情族仅 fetched_at 真实，
  event_time/available_at 全 NULL；档案族无字段级 as_of。
- 冗余：旧 quant vs quant2 双轨（funds↔quant2_funds、daily_quotes↔quant2_fund_nav、
  benchmark_observations↔quant2_index_daily 无映射）；双数据源健康表；
  筛选/因子/实验大量 JSON 快照与结构化列并存；links 与 impacts 信息重叠。

## 3. 数据资产清单与来源质量

### 3.1 基金数据

| 项 | 状态 | 证据（路径/表/API） | 真实数据 | 缺口 |
|---|---|---|---|---|
| 代码/名称/类型/份额 | IMPLEMENTED+TESTED+DATA_VERIFIED | `akshare_provider.get_fund_list`→`sync_service.upsert_funds`→`quant2_funds`；`POST /quant2/data/sync/funds` | 隔离库 30,838→30,927；所有者回报 30,915 唯一、缺名 0 | 份额为名称后缀推断；status 恒 unknown、无清盘标记→幸存者偏差未解决；无基准/币种/风险等级 |
| 公司/经理/成立日/规模 | PARTIAL（落库链断） | `get_fund_info`（雪球）字段齐全 | S02.1 合格 116 只六字段 100%（一次性脚本） | 仓内无 enrich 服务/API，`upsert_funds/sync_nav` 丢弃 manager/established/scale，**当前代码无法重演**；规模无时点、经理无任期，作因子有前视风险 |
| 费率四项 | MISSING（数据） | 字段+成本公式已备 | 全档案完整度 0%，`COST_DATA_INCOMPLETE` | 无任何费率数据源；无生效期/阶梯结构 |
| 历史净值（单位+累计） | IMPLEMENTED+TESTED+DATA_VERIFIED（样本） | `get_fund_nav`→`sync_nav/nav_batch_service`→`quant2_fund_nav` | 144 只/387,768 条（2004–2026），增量幂等实证 | 覆盖约 0.47%；累计接口失败静默降级；dividend 从不填充 |
| 日涨跌 | IMPLEMENTED+DATA_VERIFIED | `daily_growth_pct` 上游原值落库 | 随净值样本 | 与净值自算无交叉校验 |
| 净值 available_at | PARTIAL（诚实不可用） | sync 写 NULL/unknown；研究用 ASSUMED T+2 | 全量 NULL；旧体系 110011 的 T+2 零点亦为假设 | 不能直接进时点严格回测；双轨净值无同步 |
| 历史持仓（股票） | IMPLEMENTED+TESTED+DATA_VERIFIED（单基金） | `get_fund_holdings`→`sync_holdings`→`quant2_fund_holdings`；身份标准化 S02.3-D | 110011/2025 123 条；012650/2025 183 条所有者入库幂等；2026 探针 85 条 | 仅股票明细、无资产/行业配置；report_period 字符串；覆盖个位数基金（禁止批量） |
| 披露日期 disclosed_on | BLOCKED | provider 预留探测列；无披露日→WARNING | 183/183、85/85 全 NULL | 持仓只能作研究线索，历史可用性不可证；无公告数据源 |

### 3.2 市场数据

| 项 | 状态 | 说明 |
|---|---|---|
| 宽基指数日线 | PARTIAL+BLOCKED | `get_index_daily`→`quant2_index_daily`（仅 close/change/amount）；东财 push2 限流史贯穿 S01–S02.3-C；**指数档案无创建路径**（无 get_index_list，sync 要求预存档案）→当前代码实际不可入库；新浪/腾讯 6 指数×60 日探针一致未接线未落库；无成分权重 |
| 行业/概念指数 | MISSING（落库） | 仅板块快照探针函数；`GET /quant2/market/industries` 返回新闻 17 类 taxonomy 非行情；无行业日线/成分/分类历史 |
| ETF 列表/行情 | PARTIAL+BLOCKED | 东财单路（现货 502、日线间歇成功 510300 12 行）；561980 所有者库仍占位待修复；tracking_index/状态从不填充；latest_price 不更新；无 IOPV/折溢价/份额 |
| 股票日线 | PARTIAL | 东财/Baostock/新浪腾讯三路函数，仅 cross-check 单只落库；`get_stock_daily_alt` 无调用方且北交所前缀推断错误、复权口径不一致；无股票主数据/市值/换手/停牌 |
| 商品/有色价格 | MISSING | 无 provider/表/API，仅新闻关键词 |
| 宏观/债券/资金流 | PARTIAL（探针） | 实时透传不落库，无 available_at 治理 |
| 交易日历 | PARTIAL | `TradingCalendar` 可注入，默认 weekday-only，basis 全程标注；无权威源/日历表；假期周执行日系统性偏差 |
| Provider 治理 | IMPLEMENTED+PARTIAL | 11 源注册表+健康机；但 registry 能力声明与实现不符（baostock trade_dates 等未实现），声明不可信 |

### 3.3 新闻与事件数据

| 项 | 状态 | 说明 |
|---|---|---|
| 采集队列/429 冷却/退避 | IMPLEMENTED+TESTED | `news_fetch_queue` 全局队列、per-provider 并发 1/间隔 5s、429 冷却 900s+Retry-After+持久化恢复、有界重试 3 次、单源隔离；所有者库 429 真实触发/恢复待回报 |
| 去重 | IMPLEMENTED+TESTED+PARTIAL | 四级（canonical_url/hash/标题 0.92/摘要 0.90）+唯一约束幂等；相似比对仅最近 200 条、跨源旧闻漏检；重复条目仍入情绪统计（overview 未排除 duplicate_of） |
| 情绪规则 | IMPLEMENTED+TESTED；准确率 BLOCKED | rule-v1 词表子串，score=(pos−neg)/(pos+neg)，单正词即 1.0 strong；**人工标签 0/260，准确率 NOT_TESTED** |
| 正文 | MISSING（标注诚实） | 无 provider 抓正文；metadata_only 全链路标注、has_full_text=false |
| 事件分类/方向/强度 | IMPLEMENTED+TESTED；质量未验证 | 22 类关键词；方向由新闻级情绪阈值决定（非事件级）；无人工事件标签 |
| 行业关联 | IMPLEMENTED+TESTED | 17 类 taxonomy，行业新闻只建行业链接不推断公司/基金 |
| 公司关联 | IMPLEMENTED+TESTED+PARTIAL | 代码/名称/别名须对真实持仓校验，security_id 市场维度、A/H 不合并、AMBIGUOUS 降置信、占位不关联；公司实体仅来自持仓覆盖，无公司主数据；指数链接未实现 |
| 基金关联/影响传导 | IMPLEMENTED+TESTED；隔离核实 | 持仓传导证据含权重/报告期/披露/新鲜度；impact-v1 多因子乘积可解释、UNKNOWN/AMBIGUOUS 封顶且 signal_eligible=false；**新闻不入正式评分已代码核实** |
| available_at 时间引擎 | IMPLEMENTED+TESTED+DATA_VERIFIED（VM 样本） | 五时间分离；实时=FIRST_OBSERVED、补采=BACKFILL 不伪造、未知披露=NULL+UNKNOWN_DISCLOSED_ON；存量 97 条回填规则内置 0011，所有者库核对未回报 |

## 4. 已有因子清单与计算逻辑

唯一入口 `screener_service.compute_factors()`；注册表 `factor_research_service._DEFS`
（factor-registry-v1）登记 34 个：22 实现（13 评分+9 描述）、12 NOT_COMPUTABLE。

13 评分因子（维度权重人工设定、从未数据估计）：risk_adjusted 30（sharpe/sortino/calmar）、
risk_control 25（max_drawdown/annualized_volatility/cvar_95）、stability 20
（positive_month_ratio/rolling_1y_positive_ratio/max_consecutive_losing_months）、
persistence 15（return_1y/return_3y/rolling_1y_median）、cost 10（annual_fee_pct，覆盖 0% 从未验证）。
9 描述：return_1m/3m/6m、annualized_return、return_since_inception、downside_volatility、
var_95、positive_quarter_ratio、drawdown_recovery_days。
12 不可算：beta/alpha/tracking_error/information_ratio/benchmark_correlation/peer_correlation
（无基准序列）、holdings_overlap/industry_concentration（无披露时点 join）、四项单项费率。

口径：累计净值总回报（不完整排除正式评分）；同类百分位标准化（无 winsorize，z-score 仅研究 pooled）；
缺失不填零、维度权重重归一；门禁样本≥252/完整率≥98%/陈旧≤14 天；一主体一代表去重；
跨类别分数不可比。**结构性缺陷**：9 个评分因子全历史回望（年龄不可比、近期不敏感，
S02.1 窗口 Spearman 0.63–0.79 实证）；费率/类别/公司为当前快照套历史（前视）；
无持久化因子值面板表（build_panel 内存重算约 141s，中间值不可复现审计）。

证据链（否定结论，DATA_VERIFIED）：
- S02：13 只评分，walk-forward Mean Rank IC 0.0932 符号不稳定 `PARTIAL`。
- S02.1：116 只评分，IC 0.021、Bootstrap CI [-0.024,0.055] 跨零、Top20 跑输等权 -1.21%；
  权重扰动 Spearman≥0.983（调权重无意义）；可信度 MEDIUM 116/HIGH 0。
- S02.2：137 主体/1,708 面板行/25 cutoff；**704 尝试 BH FDR 无一显著（min q≈0.40）**；
  30 对 |rho|≥0.7、VIF 最高 185、条件数 2048，13 因子约 3 独立维度；
  消融全部 CI 跨零；nested 封存 2024–2026 原始评分 **IC -0.189（CI 不跨零、反向）**、精简 -0.122；
  状态 REGIME_DEPENDENT 15/WEAK 2/REDUNDANT 2/PROMISING 0；新评分 EXPERIMENTAL（仅文档标记，
  代码无新评分实现），原始评分描述工具、**决策权重 0**。
- Qlib：110011 真实 20 折 MAE 0.02863 vs 零基线 0.02725、方向 0.50，未胜基线，权重 0。
- Chronos：分位预测已产出，无未来实际值精度未验证，预训练截止 2025-01-15 非严格样本外，权重 0。
  两者与横截面因子是独立体系，无共享特征层。

回测现状：因子层三代 walk-forward（年度窗→Bootstrap→半年面板+nested purge/embargo/封存）
`IMPLEMENTED+TESTED+DATA_VERIFIED`；**组合回测引擎 MISSING**（仅 Top20% 前瞻均值/等权回撤/重合换手，
无逐日持仓/再平衡/现金份额/申赎确认/sizing）；成本公式有、数据全缺（毛收益）；
基准仅同类等权/中位数；幸存者偏差未解决；trading_rules 未接入因子验证
（前瞻收益无 15:00 截止/确认延迟）；标签重叠 50% p 值偏乐观（已声明）。

## 5. 交易规则体系

`backend/app/trading_rules.py`（290 行）`IMPLEMENTED+TESTED`：15:00 上海截止定净值日、
T+1 确认才改正式份额、缺净值保持 pending 不用后续净值、赎回确认与到账分离（滞后须调用方传入不假设）、
周末/注入节假日顺延、信号执行取 max(signal, available) 防盘后泄漏、模拟账本现金预留/份额冻结/费用、
转换双腿。`PARTIAL`：日历 weekday-only（权威日历 BLOCKED）；赎回 cash_arrival 为 None 时应收款消失无补记；
可赎回日/转换时刻为假设值；费率单一比例无持有期分档；**全仓仅 time_engine 调用**，
筛选/因子/验证/quant 回测/账本均未接入，「统一规则层」目前是约定非落地；无持久化订单表（内存模拟，符合不实盘定位）。

## 6. 测试与运行体系

后端 20 文件 144 个 test 函数（参数化后约 161 收集项），quant 4 文件 22 项。
本次实跑 backend 160 passed/1 环境失败（缺 pandas）；`tests/__init__.py` 破坏标准收集入口（P1）。
覆盖：同步幂等/队列断点/质量/身份/新闻全链/T+1/因子 panel 防泄漏较扎实；
API 覆盖 PARTIAL（collection 成功/429 持久化、fund-impact、backfill 端点、events/sentiment/intelligence 未测）；
新闻信号→回测端到端 MISSING；情绪/事件质量 BLOCKED（无人工标签）。
运行：九开关默认全关 `IMPLEMENTED`；**新闻/Quant2 定时调度 MISSING**（仅开关与名单，手动采集）；
采集同步阻塞 API worker（pacing/退避 sleep 占用请求）；RUNNING 行无 stale 回收（崩溃后同源恒 409）；
ingest 异常冒泡 500 且整批回滚无断点；队列进程内单例多 worker 不共享。
性能风险：`_link_entities` 每条新闻全量加载持仓（≤20000 静默截断）+全量基金（约 3 万）+全量 ETF 做子串扫描
（最严重）；去重 O(n×200) SequenceMatcher；`_item_out` N+1（200 条约 600 查询）；
overview/行业/事件全表聚合无时间窗；多处时点列缺索引。

## 7. 时间穿越风险分析

| 风险 | 等级 | 现状 |
|---|---|---|
| 净值披露时刻未知 | 高 | available_at 全 NULL，研究靠 ASSUMED T+2 假设（敏感性已做）；宣称时点严格即为穿越 |
| 持仓披露日全空 | 高 | 已守住：UNKNOWN_DISCLOSED_ON、available NULL、signal_eligible=false；但持仓因子历史研究整体不可做 |
| 档案当前值套历史 | 高 | 费率/类别/公司/经理/规模当前快照进历史面板，潜在前视（费率覆盖 0% 尚未实际污染结论） |
| 新闻回填伪装时点已知 | 中（已防） | BACKFILL_FIRST_OBSERVED+usable_at 守卫；存量 mentions 回填为 fetched_at 观察时间非历史可用，口径诚实 |
| 新闻 published 当可用 | 中（已防） | available=fetched_at 从不声称 published 可用；published 未知/时钟异常降可信度 |
| 交易日历 weekday-only | 中 | 假期周 execution/confirm 系统性错位，basis 标注、CONDITIONAL |
| 因子验证未接 T+1 | 中 | 前瞻收益按 cutoff 后净值直算，无截止/确认延迟，乐观偏差未量化 |
| 幸存者偏差 | 高 | 无清盘标记，样本为存续长历史基金，全部历史结论偏乐观无法排除 |
| 标签重叠/选择偏差 | 中 | 半年 cutoff+12m 标签重叠 50%；选择环节 purge+封存已防，p 值仍偏乐观 |
| Chronos 预训练截止 | 中 | 2025-01-15 前历史非样本外，禁止用其历史拟合宣称精度 |

结论：**严格历史时点数据集当前不能建立**。可建立的是「带明确假设标注的近似 PIT 数据集」
（净值 T+2 假设、新闻观察时间、持仓线索级），所有研究结论必须携带限定。

## 8. 重点十问与所有者五查回答

1. **已具备多因子能力**：因子计算原语、注册表、PIT 面板、IC/FDR/相关/VIF/消融/regime/nested/封存、
   主体去重与门禁、Bootstrap——研究脚手架完整；已验证有效的因子为零。
2. **可直接复用**：compute_factors 原语、total_return 口径、build_panel、factor_ic_table+bh_fdr、
   correlation/VIF、ablation、nested purge/封存、judge_factors、注册表机制、cost 公式、
   confidence 硬上限、trading_rules、time_engine、security_identity、隔离 worker 与快照哈希模式。
3. **需重新设计**：回望窗（全历史→固定滚动窗并版本化）、维度去冗余（每簇留 1 代表，先于权重）、
   档案 PIT 版本化、新信息源因子（基准/持仓/行业/规模/经理/资金流）、组合回测引擎、因子面板落库。
4. **数据具备/缺失**：具备——全市场档案列表、144 只长净值、个位数基金持仓、新闻实时流与关联；
   缺失——费率、披露时刻/披露日、权威日历、指数/行业/商品行情落库、规模经理可复现补全、
   公司主数据、新闻正文与人工标签、清盘标记。
5. **严格历史时点数据集**：不能（见 §7）；近似 PIT 可建且已在用，限定必须明示。
6. **未来函数风险**：存在且已定位（档案套历史、T+2 假设、日历、幸存者）；新闻侧防线最完整。
7. **新闻利好误映射上涨**：当前不会——情绪/影响与正式评分代码隔离、UNKNOWN/AMBIGUOUS 不出信号、
   impact 是研究量非收益；风险在未来接入时把 direction/intensity 当 alpha，须以因子验证（IC/FDR/封存）为门。
8. **区分行业/基金/相对收益**：部分——同类等权/中位数相对收益有；行业收益无数据底座，
   基金收益与行业 beta 分解（alpha/beta/TE）NOT_COMPUTABLE。
9. **区分短中长期目标**：部分——因子 IC 已分 30/91/182/365 天、Qlib/Chronos horizon 1–60 披露日；
   无统一目标定义（绝对/相对/超额、概率/分位）与分期限标签体系。
10. **距 ML 缺什么**：横截面 ML 基础设施（backend 无 numpy/pandas/sklearn）、持久化 PIT 特征/标签存储与
    快照冻结、样本量（137 主体、每类<50、ETF 4/货币 0）、有效特征（现有因子无显著预测力，换算法不解决信息缺失）、
    模型注册/校准/漂移治理。五者皆不具备，现阶段训练 ML 只会把偏差学进去。

五查结论：数据**不够**（样本级而非全市场、市场数据无底座）；时间**部分正确**
（新闻侧严格、净值/持仓/日历靠假设或缺失）；因子**已证无效/冗余**（FDR 无显著、3 独立维度、封存反向）；
预测**尚不存在**（无概率/预期收益输出，利好=上涨已被隔离防住）；回测**因子层可、组合层不可**
（无引擎/成本/基准/T+1 接入）。

距最终目标差距：为什么涨——无归因（行业/风格分解缺数据）；哪些因素——候选因子全未验证；
预期收益/上涨概率——无校准预测输出（Chronos 分位未验证、Qlib 未胜基线）；可信度——有 confidence
硬上限框架但无预测校准；环境改变有效性——regime 分析显示 15 因子环境反号，无稳健因子。

## 9. 能力清单（汇总标记）

| 能力 | 标记 |
|---|---|
| 基金档案列表/净值同步/批量队列 | IMPLEMENTED+TESTED+DATA_VERIFIED（样本） |
| 规模/经理/成立日补全 | PARTIAL（链断不可复现） |
| 费率数据 | MISSING |
| 持仓同步/证券身份 | IMPLEMENTED+TESTED+DATA_VERIFIED（单基金） |
| 持仓披露日 | BLOCKED |
| 指数/行业/ETF/股票行情落库 | PARTIAL+BLOCKED（东财限流+接线缺失） |
| 商品/有色价格 | MISSING |
| 交易日历（权威） | BLOCKED（weekday-only PARTIAL） |
| 新闻采集/去重/关联/时间引擎 | IMPLEMENTED+TESTED（真实触发待所有者回报） |
| 情绪/事件质量 | BLOCKED（人工标签 0/260） |
| 新闻正文 | MISSING |
| 因子计算/注册表/诊断脚手架 | IMPLEMENTED+TESTED+DATA_VERIFIED（否定结论） |
| 评分有效性 | PARTIAL（EXPERIMENTAL，决策权重 0） |
| Qlib/Chronos | IMPLEMENTED+TESTED，验证 PARTIAL，权重 0 |
| 组合回测引擎 | MISSING |
| T+1 规则库 | IMPLEMENTED+TESTED，接入 PARTIAL |
| 定时调度 | MISSING |
| Docker PG 验收 | BLOCKED（待所有者 PC） |

## 10. 技术债务与 P0/P1/P2 风险清单

**P0（阻断研究有效性）**
- P0-1 净值 available_at 全 NULL + 持仓 disclosed_on 全空：时点严格研究不可做。
- P0-2 无权威交易日历：所有 execution/confirm 日期假期周错位。
- P0-3 指数档案无创建路径、行业/商品无落库：市场/行业因子无底座，beta/归因不可算。
- P0-4 幸存者偏差未解决且无清盘数据：历史结论系统性偏乐观。
- P0-5 样本量：137 主体、每类<50、净值覆盖 0.47%：统计功效不足，ML 必过拟合。

**P1（工程正确性/可复现）**
- P1-1 `tests/__init__.py` 破坏标准 pytest 收集（7 文件 conftest 导入失败）。
- P1-2 `news_detail` 重复定义死代码+operationId 重复（merge 产物）。
- P1-3 规模/经理补全链断裂，S02.1 完整度不可重演；registry 能力声明与实现不符。
- P1-4 新闻采集 RUNNING 无 stale 回收、ingest 异常 500+整批回滚、同步阻塞 worker、pause 语义不拦截。
- P1-5 `_link_entities` 每条全量档案扫描+持仓 20000 静默截断；_item_out N+1；时点列缺索引。
- P1-6 双轨体系无映射（旧 quant vs quant2）、双健康表、JSON 快照堆积、无因子面板落库。
- P1-7 trading_rules 未接入验证/回测；赎回无到账日应收款消失；费率模型粗糙。
- P1-8 所有者库状态未确认（0010/0011/回填/561980/Docker PG），VM 证据不能替代。

**P2（质量与体验）**
- P2-1 去重窗口有限、重复条目污染 overview 统计；事件方向新闻级共用；行业反向对仅一对。
- P2-2 情绪规则粒度粗（单词 1.0）、无否定语境；公司匹配上限 10 顺序任意。
- P2-3 API 测试覆盖缺口（collection/impact/backfill/intelligence 端点）。
- P2-4 可空唯一约束漏洞、Check 约束稀疏、索引冗余。
- P2-5 alt 行情北交所前缀错误、复权口径不一致（未接线，启用前须修）。

## 11. 数据缺口清单（A02 输入）

按研究价值排序：①权威交易日历（节假日/调休）②宽基+行业指数日线可复现落库（含档案创建与备源接线）
③基金费率（含生效期）④持仓披露日（公告源）⑤净值披露时刻或可辩护的保守口径升级
⑥规模/经理时点版本与可复现补全链 ⑦清盘/合并标记（幸存者）⑧公司主数据与行业分类成员历史
⑨商品/有色价格 ⑩新闻正文（许可内）与人工标签 ⑪ETF 跟踪指数/IOPV/份额 ⑫股票主数据/市值/换手。

## 12. S02.4 后续建议与 A02 方案

原则：先数据与时点，后因子；先单因子 FDR，后组合；先样本外，后 ML。所有者偏好 2–3 个
已验证因子胜过 20 个未验证——审计证据完全支持。

A02 数据基础设计建议（仅方案，待批准）：
1. 研究数据规范：PIT 字段标准（event/available/fetched/basis 四件套推广到净值/持仓/档案/市场）、
   档案时点版本表设计、因子面板长表（fund×cutoff×factor+版本+快照哈希）与标签表设计。
2. 交易日历：评估 AKShare/Baostock trade_dates 等来源的授权与准确性，设计日历表与回填校验，
   接入 trading_rules 并保留 basis 标注直至验证通过。
3. 市场数据接线：指数档案种子+创建路径、新浪/腾讯备源正式接线（修北交所前缀/复权口径）、
   行业指数选型（申万/中信授权评估）、商品价格源评估；全部走 provider 健康与限流治理。
4. 样本扩容计划：nav_batch 队列渐进扩净值（目标每类≥50 主体、ETF≥20），持仓维持指定基金不批量；
   规模/经理补全链修复为可复现服务；费率数据源调研（不采购先行评估）。
5. 历史时点数据集定义：明确 ASSUMED 口径的适用边界、回填数据标记规范、封存期与 purge 规则沿用 S02.2。
6. 验收门：A02 只产出规范与设计+数据探针证据，不建因子表、不训练模型（与阶段规划一致）。

后续阶段风险提示：A03 因子引擎应先做固定窗版本化与去冗余；A04 必须复用 FDR/封存纪律，
新闻因子作为新信息源候选须过同一道门；A06 回测须新建组合引擎并接 T+1/成本/日历；
A07/A08 ML 前置条件为样本扩容+PIT 补全+至少个别因子过 FDR，未满足前不训练。

---
审计到此停止，不自动进入 A02。本报告未提交、未推送，等待项目负责人验收。
