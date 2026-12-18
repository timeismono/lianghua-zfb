# D02-0 数据源矩阵（探针更新版）

- 日期：2026-12-18。授权口径沿用 S02.3 授权矩阵与 A02 矩阵，
  本文件不扩大授权：AKShare CONDITIONAL（个人研究）、新浪/腾讯
  RESTRICTED、Baostock UNKNOWN（VM 阻断）、Tushare KEY_REQUIRED
  不采购。未验证源不得宣称可用。
- 本轮探针：2026-12-18 只读单次（akshare 1.20.81 隔离 venv，
  每接口 1 次、失败不重试、未落库）。

## 1. 本轮探针记录

| # | 接口 | 参数 | 结果 | 证据 |
|---|---|---|---|---|
| P1 | `fund_fee_em` | 110011/申购费率 | ✅ 2.5s，3 行 | 适用金额阶梯+原费率/优惠费率；无历史生效期 |
| P2 | `index_hist_sw` | 801010/day | ❌ ProxyError | swsresearch 域名 VM 不通（与 A02 一致） |
| P3 | `fund_open_fund_info_em` | 110011/分红送配详情 | ✅ 2.6s，4 行 | 权益登记日/除息日/每10份分红/发放日 |
| P4 | `fund_overview_em` | 110011 | ✅ 1.4s，1 行 18 字段 | 规模带截止日、经理、费率、基准、跟踪标的；类型 QDII-混合偏股（转型实证） |
| P5 | `fund_announcement_dividend_em` | 110011 | ✅ 0.7s，6 行 | 公告标题/公告日期/报告ID（分红公告，非持仓披露） |

签名核查（未调用）：`fund_scale_change_em()`、`fund_manager_em()`
为全量表无单基金参数；`fund_overview_em(symbol)` 单基金快照。

## 2. 矩阵总览（D02 相关域）

| 数据 | 主源 | 备用 | 授权 | 历史覆盖 | 状态 |
|---|---|---|---|---|---|
| 基金档案列表 | AKShare `fund_name_em` | — | CONDITIONAL | 仅现存基金 | 可用；清盘全集无源 BLOCKED |
| 档案详情/规模/经理/费率快照 | `fund_overview_em`（P4 实测） | 雪球 basic info（既有） | CONDITIONAL | 当前快照，规模带截止日 | 快照自建历史，8 季度门禁 |
| 费率阶梯 | `fund_fee_em`（P1 实测） | 公告/招募书人工 | CONDITIONAL | 当前表无生效期 | OBSERVED 版本，历史成本带限定 |
| 单位/累计净值 | `fund_open_fund_info_em` | — | CONDITIONAL | 样本 2004 起 | 可用；披露时刻无源，C 级假设 |
| 分红事件 | 同上分红送配详情（P3） | 分红公告（P5） | CONDITIONAL | 全历史事件 | 可用，支撑总收益口径 |
| 持仓明细 | `fund_portfolio_hold_em` | — | CONDITIONAL | 季频 | 可用；披露日无列 D 级 |
| 持仓披露日期 | 无现成源 | 巨潮/管理人报告（待评估） | UNKNOWN | — | BLOCKED |
| 宽基指数日线 | 新浪 `index_zh_daily_sina` | 东财（限流） | CONDITIONAL/RESTRICTED | 2002 起 | 既往实测可用 |
| 行业指数（申万） | `index_hist_sw` | 东财板块/中证行业（待探针） | UNKNOWN 条款 | 全历史 | VM 不通 MISSING，待 PC 验证 |
| 行业成员历史 | 申万成分（未探针） | 中证成分 | UNKNOWN | — | 未验证，不设计依赖 |
| ETF 列表/日线 | 东财（既有） | 新浪（待探针） | CONDITIONAL | 上市以来 | 间歇限流，队列治理 |
| 商品主力连续 | 新浪 `futures_zh_daily_sina` | 东财期货待评估 | CONDITIONAL/RESTRICTED | 2005 起 | 既往实测可用 |
| 股票日线 | 东财/新浪/腾讯（既有） | Baostock 阻断 | CONDITIONAL/RESTRICTED | 上市以来 | 限指定证券集 |
| 交易日历 | D01.2 封版体系 | — | — | 2026 官方验证 | 已封版，BSE/US BLOCKED |
| 基金合同开放日 | 管理人官网/巨潮（R6） | — | 公开披露只读 | 逐基金 | 待 R6 批准取证 |
| 管理人暂停公告 | 无源 | 管理人官网（待评估） | UNKNOWN | — | BLOCKED（D02-C 前置） |

## 3. 逐域要点

- **净值**：单位+累计双指标同源；累计净值口径（分红再投资）
  以分红事件表交叉审计，除息日跳变核对；修订 append-only
  版本行，available 按 ASSUMED_T_PLUS_N 物化（C 级）。
- **分红**：P3 事件字段完整；公告日（P5）可作披露证据候选，
  但分红公告日 ≠ 净值披露时刻，不升级净值 basis。
- **费率**：P1 阶梯文本须结构化解析（金额区间/费率/固定额），
  解析失败入隔离不猜测；优惠费率非合同费率，成本模型用原费率
  并标注；valid_from=观察日 OBSERVED。
- **规模/经理**：P4 规模带截止日可作 scale_as_of；经理无任期
  起止，版本 valid_from=观察日；快照频率季度（报告期后）。
- **行业**：P2 失败维持 MISSING。D02-B 行业部分开工条件：
  所有者 PC 单次验证成功，或备源探针成功（二选一实测证据）。
- **冲突策略**：逐域登记优先级/容差/对齐键（矩阵 §2.8 冻结
  规则）；未登记默认隔离。已知登记：日历、宽基（A02）。
  D02 新增登记：净值（东财单源，修订版本规则）、档案
  （overview 主、雪球核对）、费率（fee_em 主、overview 核对）。
- **采集治理**：per-provider 并发 1、最小间隔、429 冷却、
  有界退避、断点续传、fetch_runs 记录；东财 push2 低频增量，
  禁全市场遍历；全量表接口（scale_change/manager_em）调用前
  评估体积与频率，默认不用。
