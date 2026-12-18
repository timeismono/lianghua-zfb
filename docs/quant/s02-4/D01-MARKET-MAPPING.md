# D01.1 Market Calendar Mapping（市场维度映射）

- 日期：2026-12-17；基线 `f97c217`；A02 R1.2 已冻结，本文不修改其
  规范性定义，只登记 D01 实际市场与冻结字典之间的映射。
- 原则：SSE/SZSE/BSE/HKEX 四市场独立数据保留，不合并、不删除；
  映射只发生在查询/注入层。

## 1. 市场映射

| D01 交易所市场 | A02 冻结 market | 时区 | 说明 |
|---|---|---|---|
| SSE 上海证券交易所 | CN_A | Asia/Shanghai | 官方 2026 已验证 |
| SZSE 深圳证券交易所 | CN_A | Asia/Shanghai | 官方 2026 已验证 |
| BSE 北京证券交易所 | CN_A | Asia/Shanghai | 官方直达 URL 未验证，隔离（见 §4） |
| HKEX 香港交易所 | HK | Asia/Hong_Kong | 官方 2026 已验证，含半日市 |
| （无） | US | — | **BLOCKED**：无数据源，不伪造 |

A02 字典 `market=CN_A（沪深北统一）` 是研究/基金申赎口径；D01 落库
粒度是交易所。CN_A 口径的某日状态 = SSE、SZSE、BSE 三所当日证据
**全部存在且一致**；任一缺失/冲突/不一致，该日 CN_A 状态为未知
（阻断），**禁止用 SSE 开市状态代表全部 CN_A 产品**。

## 2. 产品 → 日历选择（`calendar_service.PRODUCT_EXCHANGES`）

| product | 必须全部有证据且一致的交易所 | A02 market |
|---|---|---|
| `otc_fund_cn_a` 境内场外基金申赎 | SSE+SZSE+BSE | CN_A |
| `etf_sse` / `etf_szse` | SSE / SZSE 单所 | CN_A |
| `bse_stock` | BSE（当前权威查询 BLOCKED，见 §4） | CN_A |
| `hk_stock` / `hk_fund` | HKEX | HK |
| `qdii_hk` 港股 QDII 申赎 | SSE+SZSE+BSE+HKEX | CN_A+HK |
| `us_stock` | 无 | US **BLOCKED**，构建直接报错 |

注入入口：`calendar_service.build_trading_calendar(db, product=...,
as_of_cutoff=...)` 返回 strict-evidence `TradingCalendar`；
`trading_rules.execution_for_signal(..., calendar=该日历)`。
历史执行必须传历史 `as_of_cutoff`，未来日历修订不入历史截面。

## 3. 字段映射

| A02 字典字段 | D01 实际字段 | 对应关系 |
|---|---|---|
| `is_trading_day` | `is_open` | 同义；D01 可空，未验证日期 NULL+QUARANTINED，字典 boolean 为已证实行 |
| `day_type` | `day_type` | TRADING/WEEKEND/HOLIDAY/MAKEUP_WORKDAY/SUSPENDED_SPECIAL；D01 另有 HOLIDAY_OR_SUSPENDED（第三方源无法区分节假日/停市，不编造名称）、UNKNOWN |
| （无） | `session_type` | FULL/HALF_DAY/CLOSED/UNKNOWN；HKEX 半日市独立保留，注入后 `TradingCalendar.session_type()` 与 `OrderTiming.session_type` 可见 |
| `calendar_version` | `version` + `snapshot_id` | version=来源批次版本（如 `sse-notice-2026`）；snapshot_id 指向原始响应快照；同业务键多版本 append-only |
| `market` | `market`（交易所粒度） | 按 §1 映射聚合，不改行内值 |
| `published_at`/`available_at`/`available_at_basis` | 同名 | available=首次观察，不早于 fetched_at；basis_level A/B/C/D 同 A02 |
| `source`/`fetched_at`/`quality_status` | 同名 + `source_tier`/`calendar_basis` | tier OFFICIAL/THIRD_PARTY；calendar_basis 记录来源口径（如 `sina_calendar_unverified`） |

## 4. BSE 来源可信度（D01.1）

- 已验证官方源注册表 `VERIFIED_OFFICIAL_SOURCES`：SSE/SZSE/HKEX
  2026 公告（官网页/PDF 实测 200，公告号见 D01 报告）。
- BSE：2026-12-17 复核，bse.cn 首页返回 403，公告直达 URL 未找到，
  仅有第三方转载（东财/新浪/新京报转述北交所公告）。**未验证**，
  不因与沪深安排相同而认定官方。
- 未验证官方命名源（`bse_official_notice`）：优先级降为 80（低于
  第三方新浪 50），quality 不得 PASS；`authoritative_only=True`
  查询直接隔离（返回 MISSING）；快照 detail 保存
  `source_verification`（URL/公告号/抓取时间/原始载荷哈希/结果）。
- 后果（诚实标注）：`otc_fund_cn_a`/`qdii_hk` 权威日历因 BSE 缺证
  当前 **BLOCKED**；单所产品（etf_sse 等）与 HK 产品可用。
  BSE 官方 URL 验证通过并登记注册表后自动解除，无需改数据。
