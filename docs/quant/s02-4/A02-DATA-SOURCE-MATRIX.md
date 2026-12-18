# S02.4-A / A02 数据源矩阵（市场/档案/日历）

- 日期：2026-12-17；基线 `f97c217`。
- 授权口径沿用 `docs/quant/s02-3/DATA-SOURCE-LICENSE-MATRIX.md`（2026-12-17 查询）：
  AKShare CONDITIONAL（个人学术研究、数据权利归上游）、新浪/腾讯 RESTRICTED
  （非开放 API、系统性落库未获明确授权，个人研究受限使用）、Baostock UNKNOWN、
  Tushare KEY_REQUIRED（不采购）、GDELT ALLOWED（新闻）。
  本矩阵不扩大授权：所有落库均为个人研究范围，商业/对外分发须另行授权。
- 探针：2026-12-17 只读单次探针（akshare 1.20.81，/tmp venv），每接口最多 1 次，
  失败未重试、未落库。证据档位：实测成功 / 实测失败 / 仅签名源码。

## 1. 矩阵总览

| 数据 | 主源（设计） | 备用源 | 授权 | 频率 | 历史覆盖 | 探针证据 |
|---|---|---|---|---|---|---|
| 交易日历 | AKShare `calendar_trade_date_hist_sina`（新浪） | 交易所官网公告人工年度核对；Baostock 已排除（VM 阻断） | AKShare CONDITIONAL / 新浪 RESTRICTED | 年度+月度校验 | 1990-12-19~2026-12-31（含未来排期） | ✅ 实测成功 8,797 行单列 trade_date |
| 宽基指数日线 | AKShare `index_zh_daily_sina`（新浪） | `index_zh_hist_em`（东财，字段更全含成交额/涨跌幅） | 同上 | 日频，收盘后 | 沪深300 2002-01-04 起全历史 | 新浪 ✅ 6,054 行 OHLCV；东财 ❌ Push2RateLimitError |
| 行业指数（申万一级） | `index_hist_sw`（申万宏源）——**VM 不通，待所有者 PC 验证** | 东财行业板块指数 / 中证行业指数（待评估探针） | AKShare CONDITIONAL；申万指数使用条款 UNKNOWN 待查 | 日频 | 接口全历史无区间参数 | ❌ ProxyError 域名不通；字段仅源码确认 |
| 股票日线 | AKShare 东财（既有 get_stock_daily） | 新浪/腾讯直连（仅交叉核对）、Baostock（阻断） | CONDITIONAL / RESTRICTED / UNKNOWN | 日频，限指定证券集 | 上市以来 | 既往实证（S02.3 交叉核对）；alt 路径缺陷待修（A01 P2-5） |
| ETF 列表/日线 | AKShare 东财（既有） | 新浪 ETF 行情（待探针） | CONDITIONAL | 日频 | 上市以来 | 既往：现货 502、日线间歇成功（510300 12 行） |
| 商品期货主力连续 | AKShare `futures_zh_daily_sina`（新浪） | 东财期货（待评估） | CONDITIONAL / RESTRICTED | 日频 | 沪铜 CU0 2005-01-04 起 | ✅ 实测成功 5,341 行 OHLCV+hold+settle |
| 基金净值/档案列表/持仓 | AKShare 东财/天天（既有链） | 雪球基本信息（既有 get_fund_info） | CONDITIONAL | 日频/季频 | 净值 2004 起样本 | 既往 DATA_VERIFIED（A01 §3.1） |
| 基金费率 | `fund_fee_em`（天天基金，多 indicator） | 基金公告/招募说明书（人工） | CONDITIONAL | 低频（变更时+季度校验） | 当前费率表，无历史生效期 | ⚠️ 仅签名，未实测（东财限流保护） |
| 基金规模/经理 | `fund_overview_em` 快照自建历史 | `fund_scale_change_em`/`fund_manager_em` 全量表筛选 | CONDITIONAL | 月度/季度快照 | 无单基金历史接口，快照起积累 | ⚠️ 仅签名，未实测 |
| 持仓披露日期 | 无现成源（公告源调研项） | 巨潮/基金公司公告（授权与结构待评估） | UNKNOWN | 季频 | — | BLOCKED（183/183 全空） |
| 新闻 | Google News RSS / GDELT / AKShare 新闻（既有） | RSSHub 自托管（待建） | RESTRICTED / ALLOWED / CONDITIONAL | 队列限频（E01 已实现） | 实时流，无历史回填真实性 | 既往实证；429 冷却已实现 |

函数名纠正（1.20.81 实际）：`calendar_trade_date_hist_sina`（非 tool_trade_date_hist_sina）、
`index_zh_hist_em`、`index_zh_daily_sina`、`index_hist_sw`/`index_spot_sw`。
registry 能力声明须与实际函数对齐（A01 P1-3），落地时逐项加声明-实现一致性测试。

## 2. 各源设计要点

### 2.1 交易日历
- 新浪日历仅交易日清单：非交易日靠缺失推导，day_type（周末/节假日/调休）
  需与国务院假期安排交叉标注，调休上班日不是交易日必须显式区分。
- 权威性：新浪为转载源，basis 升级条件 = 与交易所公告年度核对一致；
  未核对前 basis=`sina_calendar_unverified`，仍保留 CONDITIONAL，
  优于 weekday-only 但不宣称权威。
- 未来排期至年末：execution 计算可用；跨年排期未发布时回退 weekday 规则并标注。
- 版本与历史信息环境（FINAL REVIEW）：每版本记录 published_at/fetched_at/
  available_at，历史查询只取 as_of 时已发布版本，禁止用未来发布/修订的
  日历版本模拟当时信息环境（PIT 规范 §3.1）；实际交易日事实与当时版本
  差异并存记录。

### 2.2 宽基指数
- 新浪源无成交额/涨跌幅、早期 volume=0：字段缺失按质量规则标注，
  涨跌幅由 close 自算并标 derived；东财源恢复后作字段补全与交叉核对，
  冲突标 DATA_SOURCE_CONFLICT 不混合（S02.3 纪律）。
- 全历史单请求返回：采集时本地切片增量入库，禁止反复全量请求。

### 2.3 行业指数（风险项）
- 申万域名 VM 不通是当前最大底座风险：落地前必须在所有者 PC 单次验证
  `index_hist_sw`，或完成东财行业板块/中证行业指数备源探针（二选一有实测成功）
  才可进入工程阶段；未验证前行业因子/归因维持 MISSING 标注。
- 申万指数授权条款 UNKNOWN：个人研究使用前查 swsresearch 使用声明。

### 2.4 商品期货
- 主力连续换月跳空：收益计算须用 settle 或标记换月日剔除跳空，
  口径入 factor_version；早期 settle=0 按缺失处理。

### 2.5 费率/规模/经理
- 费率每 indicator 一次请求：全量 3 万基金不可行，范围限定研究样本基金
  + 限频缓存；费率无历史生效期，版本 valid_from=观察日
  （valid_from_basis=OBSERVED、BACKFILL 诚实标注，禁止倒填生效日），
  历史成本回测仍带限定。
- 规模/经理无历史接口：快照自建历史意味着规模/经理因子在积累足够快照前
  （至少 8 个季度）不得作历史因子，只能作当前截面描述。

### 2.6 披露日期
- 无源期间持仓维持 D 级（PIT 规范）；公告源调研列为独立评估项
  （巨潮资讯结构化公告、基金公司定期报告），授权与可得性未证前不设计依赖。

## 2.7 派生使用约束（R1.1）

- 本矩阵各源数据进入因子/标签计算时受依赖完整性原则约束
  （PIT 规范 §2.4）：必需输入 D 级（如披露日期源缺失期间的持仓）
  阻断派生量生成，D 级不得经派生计算变成可用数据（聚合、插值、模型推断均不改变 basis_level）；
  可选输入降级须在 factor_version/label_version 预先声明。
- 各域 source_record_id/version 构造映射见设计文档 §D.3.1
  （长度前缀无歧义编码，R1.2），新源/新域接入须先登记映射与
  授权，再进入采集与哈希构成。
- 因子可用时刻引用（R1.2）：因子 available_at=max(全部实际使用
  输入 available_at)（必需+实际纳入的可选），basis_level 继承
  实际使用输入最低者；可选输入 as_of 后才可用禁止入历史截面
  （PIT 规范 §2.4）。各源 available_at 口径（MARKET_CLOSE 16:00、
  ASSUMED_T_PLUS_N 09:00、披露/观察）直接决定因子可用时刻，
  源口径变更须升 PIT 规则版本并重算受影响面板。

## 2.8 修订版本与跨源冲突策略（R1.2）

- append-only：同 source+domain+source_record_id 的修订只追加新
  版本行（独立 available_at/basis），不覆盖原始行；PIT 查询取
  as_of 时已可用的最新有效版本（PIT 规范 §5）。修订时刻不可证
  时 available_at=首次可验证观察时间，禁止倒填原始披露/事件
  时刻、禁止伪造历史披露时间。
- 跨源优先级：每 domain/字段在接入登记时声明版本化优先级表
  （源序 + 容差 + 对齐业务键），优先级变更升登记版本并记录
  生效时刻；未声明优先级的域/字段超容差冲突一律隔离
  （DATA_SOURCE_CONFLICT/QUARANTINED）待裁决。禁止以最新
  fetched_at 定胜负，禁止静默覆盖、禁止跨源拼字段冒充单源。
  已知登记示例：交易日历以交易所公告核对版为最高优先级、新浪
  日历为采集源（§2.1）；宽基指数新浪为主源、东财为字段补全与
  交叉核对源，冲突标 DATA_SOURCE_CONFLICT 不混合（§2.2）；
  其余域在工程落地接入时逐域登记，未登记前默认隔离策略。
- 同一 available_at 多个不同载荷无法判定先后：全部隔离
  （DATA_SOURCE_CONFLICT/QUARANTINED），该业务键在相应 as_of
  返回缺失，裁决后以新版本行恢复，不改写历史行。

## 3. 采集治理（全源共用）

复用 S02.3-E 新闻队列模式推广到市场数据：per-provider 并发 1、最小间隔可配置、
429/限流冷却+Retry-After、指数退避抖动有界重试、断点续传、单源隔离、
fetch_runs 记录失败原因与重试数。东财 push2 已处 IP 限流（探针首次请求即限流，
提示勿重复调用）：落地采集必须低频+缓存+增量，禁止全市场遍历式抓取。

## 4. 探针记录（2026-12-17，只读）

| # | 接口/上游 | 参数 | 结果 | 行数/覆盖 | 字段 |
|---|---|---|---|---|---|
| 1a | calendar_trade_date_hist_sina/新浪 | 无参 | ✅ 成功 5.9s | 8,797；1990-12-19~2026-12-31 | trade_date |
| 1b | Baostock query_trade_dates | 2026-12-07~17 | ❌ login 网络接收错误连接 reset | — | — |
| 2a | index_zh_hist_em/东财 push2 | 000300 日线 20261207~17 | ❌ Push2RateLimitError | — | 源码：日期/开/收/高/低/量/额/振幅/涨跌幅/涨跌额/换手 |
| 2b | index_zh_daily_sina/新浪 | sh000300 | ✅ 成功 2.0s | 6,054；2002-01-04~2026-12-17 | date/open/high/low/close/volume |
| 3 | index_hist_sw/申万 | 801030 day | ❌ ProxyError 域名不通 | — | 源码：代码/日期/开/高/低/收/量/额 |
| 4 | futures_zh_daily_sina/新浪 | CU0 | ✅ 成功 4.3s | 5,341；2005-01-04~2026-12-17 | date/open/high/low/close/volume/hold/settle |
| 5a | fund_fee_em/天天 | 仅签名 | ⚠️ 未调用（限流保护） | — | indicator 七类费率表 |
| 5b | fund_overview_em 等 | 仅签名 | ⚠️ 未调用 | — | 无单基金规模/经理历史接口 |

结论：日历与宽基、商品有实测可用主源；行业指数源 VM 阻断须备源/PC 验证；
费率接口存在待实测；规模/经理按快照自建历史设计；Baostock 排除。
