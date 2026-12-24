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

## 5. 谱系登记与 VERIFIED 评审（2026-12-24 续）

按 B05 谱系结构在 `SOURCE_LINEAGE` 目录新增 4 条 FUND_NAV
登记（目录 9→13 条），隔离 PostgreSQL（alembic head 0026）
seed 13/13 INSERTED，observed_at=2026-12-24T13:56:07Z：

| provider_id | upstream | 角色 | 授权 | 独立性 |
|---|---|---|---|---|
| eastmoney_fund_nav | eastmoney | AGGREGATOR | UNVERIFIED | UNKNOWN |
| efunds_official_nav | efunds | OFFICIAL | UNVERIFIED | UNKNOWN |
| foresightfund_official_nav | foresightfund | OFFICIAL | UNVERIFIED | UNKNOWN |
| nffund_official_nav | nffund | OFFICIAL | UNVERIFIED | UNKNOWN（接口 BLOCKED） |

登记含域/接口/口径（管理人披露净值 vs 转载）/单位/观察证据
引用（evidence/c03、evidence/r6）与缺口 detail。
`independence_assessment` 实测四对（东财 vs 易方达/睿远/
南方、易方达 vs 睿远）全部 UNKNOWN、独立源数 NULL。

**VERIFIED 评审结论：79 格维持 PENDING_VERIFICATION，
不产生 VERIFIED。** 缺口（任一未齐即不升）：
1. 东财生产链未证：其净值是否转载同一管理人披露未经
   证据证明，与管理人官网可能同源，数值一致不能排除
   同源转载；
2. 四方授权条款均 UNVERIFIED（官网系统性采集条款、
   东财上游许可均未取得原文）；
3. 修订政策四方 UNKNOWN（净值更正/重述如何传播未登记）。
管理人是净值计算/披露者有招募说明书条款支撑，但 B05
规则要求双方 INDEPENDENT_EVIDENCED+证据引用，当前不齐，
禁止以品牌/角色制造 VERIFIED。真实 VERIFIED 仍 0，
CROSS_SOURCE_VERIFIED 维持 BLOCKED，门禁不变。
回归：test_quant2_d02b05_cross_source 33 passed，
1 failed 为既有保留的 300750 B04 FAIL。

## 6. R6 BLOCKED 低频重试（2026-12-24，每只 ≤2 次）

- 110017 易方达增强回报债券A：官网基金页 200 → 官网 CDN
  招募说明书 PDF（2026-11-30 更新，118 页）200，
  SHA256 788ce232…267b。原文核定第九节（三）开放日
  SSE+SZSE 同时开放、T+1 日内公告。证据升级
  OFFICIAL_ORIGINAL，隔离库补录 version=1
  （available_at=2026-12-24T13:49:50Z 不倒填，
  raw_payload_hash=证据文件 SHA256 1ff84ded…e833），
  PIT 选版通过、cutoff=available_at 不可见。R6 录入
  9→10 只。
- 005215 南方全天候策略(FOF)A：官网详情页仅 shell、
  官网定向搜索无招募说明书；保持 BLOCKED。
- 160119 南方净值接口：POST 25s 超时、XLS 仍截断
  4096 B；净值源维持 BLOCKED（政策 R6 已录入）。
业务库 0011 未动。
