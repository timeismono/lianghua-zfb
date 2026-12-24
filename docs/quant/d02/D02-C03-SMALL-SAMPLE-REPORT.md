# C03 小样本双源比较报告

日期：2026-12-24（观察时间 UTC 见证据）。所有者授权自主决策后
按 `D02-C03-CROSS-SOURCE-FEASIBILITY.md` 方案执行。
证据目录 `evidence/c03/`（nav/calendar result.json+summary、
baostock-probe.txt，SHA256 见文末）。

## 1. 基金净值域：东财 vs 管理人官网

样本 5 只 × 最近 20 披露日 = 100 格（两源日期并集窗口）。
容差：差=0 EXACT，0<差≤0.00005 WITHIN_PRECISION，
>0.00005 CONFLICT；日期相等才比较。
available_at=观察时间，不倒填，真实披露时刻未知。

| 基金 | EXACT | WITHIN | CONFLICT | MISSING_A | MISSING_B |
|---|---:|---:|---:|---:|---:|
| 110011 易方达优质精选(QDII)A | 20 | 0 | 0 | 0 | 0 |
| 110020 易方达沪深300ETF联接A | 20 | 0 | 0 | 0 | 0 |
| 118001 易方达亚洲精选(QDII)A | 20 | 0 | 0 | 0 | 0 |
| 008969 睿远均衡价值三年持有A | 19 | 0 | 0 | 1 | 0 |
| 160119 南方中证500ETF联接(LOF)A | 0 | 0 | 0 | 0 | 20 |
| **合计** | **79** | **0** | **0** | **1** | **20** |

- 可比 79 格全部精确一致，零冲突。
- 008969 的 MISSING_A：官网已披露 2026-12-24 净值 1.4940，
  东财观察时最新为 12-23，属披露时滞/观察时点差，非冲突。
- 160119 源 B BLOCKED：南方官网详情页可达，净值接口
  POST 超时、XLS 下载截断、JSON 系统异常；未绕限流、
  未以第三方冒充官网。
- 源 A：东财上游 pingzhongdata（AKShare
  fund_open_fund_info_em 等价路径），每只 1 次、间隔 ≥3.5s，
  5/5 成功，等级 THIRD_PARTY_AGGREGATOR。
- 源 B：易方达官网 CDN 净值序列（官网净值 API 超时后改用
  官网基金页引用的官方 CDN，110011 基金页近 10 日与 CDN
  逐日一致旁证）MANAGER_OFFICIAL_CDN；睿远官网净值表接口
  MANAGER_OFFICIAL_SITE_API。

## 2. 日历域：2026 转录对账

| 市场 | 一致 | 冲突 | 缺失 |
|---|---:|---:|---|
| BSE 转录 vs 新浪 A股日历（365 天逐日） | 365 | 0 | 0 |
| NASDAQ 转录自洽（12 条） | 12 | 0 | UNKNOWN（无第二源） |

- BSE 转录：7 个休市段 + 6 个明示周末休市，无提前收盘、
  无调休开市，27 处星期标注全符；推导开市 242/休市 123。
  新浪单次请求覆盖至 2026-12-31，开市亦 242，逐日全一致。
- 口径：新浪为 A股（上海）统一日历，仓库适配器对 BSE
  BLOCKED；本次是跨市场佐证，非 BSE 权威证据。
- NASDAQ：休市 10 + 提前收盘 2（11-27、12-24 13:00），
  推导开市 251；联邦假日规则、Observed、Good Friday
  自洽 12/12；完整性不可证，缺失 UNKNOWN。
- 未重复访问交易所官网。

## 3. Baostock PC 单次探针

所有者 PC（SSH）单次 login+查询，**60 秒超时**，
exit 124，无 error_code/行数可观测（输出缓冲丢失），
未重试。baostock-0.9.4 本次 pip 单包安装。
结论：连通性仍未证，股票域第二源维持 BLOCKED；
再探需另行授权（无缓冲分段探针/TCP 连通性）。

## 4. VERIFIED 判定（B05 谱系规则）

**本次不产生任何 VERIFIED。** 理由：管理人官网/新浪的
独立性尚未完成 INDEPENDENT_EVIDENCED 谱系登记（生产链
证据引用、授权状态、修订政策未齐）；转录非原件；
数值一致只记 PENDING_VERIFICATION。真实 VERIFIED 仍 0，
CROSS_SOURCE_VERIFIED 维持 BLOCKED，门禁不变。
未注册 Tushare、未付费、未绕限流。

下一步（自主推进）：补管理人官网谱系登记（生产链/授权
条款逐家核查）→ 登记齐全后 79 格一致样本方可进入
VERIFIED 评审；南方官网净值接口另寻官方路径；
Baostock 再探与 Tushare 注册待所有者决策。

## 证据 SHA256

- nav-result.json 73e3a82d…876e
- nav-summary.md 117b7087…cef
- calendar-result.json f3ac37a2…b1c
- calendar-summary.md 776c4b44…514
- baostock-probe.txt ff2feeea…c58
