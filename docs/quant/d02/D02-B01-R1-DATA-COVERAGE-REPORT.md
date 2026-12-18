# D02-B01-R1 数据覆盖报告（五口径）

数据基础：B01 隔离开发库实测（新浪单源 8 只、43,111 行；业务库
未动）。五口径由 `coverage_report.coverage_bases` 输出，本报告
数值由 B01 实测计数按新口径严格派生；原始上游数据不随报告分发。

口径定义：

- **COLLECTED_COVERAGE**：已采集 distinct trade_date（全版本）。
- **CURRENT_VISIBLE_COVERAGE**：cutoff 时点生产 PIT 可选中日期
  （含 B 级补采；只证明现在可见，不证明历史时点已知）。
- **HISTORICAL_PIT_COVERAGE**：A 级 ORIGINAL_RULE 且 available_at
  不晚于自身 MARKET_CLOSE 规则时刻的日期（B 级补采不计）。
- **AUTHORITATIVE_CALENDAR_COVERAGE**：D01.2 权威日历正式准入
  证据覆盖的日历日 / 合格区间总日历日；未覆盖为 UNKNOWN，
  不以工作日估计填充。
- **CROSS_SOURCE_VERIFIED_COVERAGE**：PIT 日期中独立来源字段级
  一致的日期 / 当前可见日期。

## 汇总（8 只合计）

| 口径 | 日期数 | 分母 | 比率 |
|---|---|---|---|
| COLLECTED_COVERAGE | 43,111 | 43,111 | 100%（行数同为 43,111） |
| CURRENT_VISIBLE_COVERAGE | 40,604 | 43,111 | 94.18% |
| HISTORICAL_PIT_COVERAGE | 8 | 40,604 | 0.02% |
| AUTHORITATIVE_CALENDAR_COVERAGE | 0 | 61,007 指数-日历日 | 0%（UNKNOWN） |
| CROSS_SOURCE_VERIFIED_COVERAGE | 0 | 40,604 | 0%（BLOCKED） |

说明：当前可见 40,604 = A 级 8 + B 级 40,596；差额 2,507 为发布前
回算 D 级隔离。历史 PIT 每指数仅 1 日（2026-12-17 及时观察）。
权威日历在 B01 隔离数据集中未做对账，61,007 为各指数合格区间
日历日合计，全部记 UNKNOWN（代码已接入 D01.2 authoritative
pit_query，待日历证据同库后自动出数）。交叉验证探针证据
（2 指数 × 13 日 OHLC）未入库，不计入覆盖。

## 分指数

| index_id | COLLECTED | CURRENT_VISIBLE | HISTORICAL_PIT | 日历区间日数 | CROSS_VERIFIED |
|---|---|---|---|---|---|
| SSE:000001 | 8,787 | 8,643（98.36%） | 1 | 12,940 | 0 |
| SZSE:399001 | 8,695 | 7,737（88.98%） | 1 | 11,652 | 0 |
| CSI:000300 | 6,054 | 5,272（87.08%） | 1 | 7,924 | 0 |
| CSI:000905 | 5,333 | 4,843（90.81%） | 1 | 7,277 | 0 |
| CSI:000852 | 2,960 | 2,960（100%） | 1 | 4,445 | 0 |
| SZSE:399006 | 4,019 | 4,019（100%） | 1 | 6,044 | 0 |
| SSE:000016 | 5,576 | 5,576（100%） | 1 | 8,386 | 0 |
| SSE:000688 | 1,687 | 1,554（92.12%） | 1 | 2,339 | 0 |

每条数据保留 source、raw_payload_hash、version、available_at、
basis_level/evidence_class、quality_status（B01 模型不变）。

## 门禁

DATA_COVERAGE_GATE=PARTIAL；CROSS_SOURCE=BLOCKED；
AUTHORITATIVE_CALENDAR=UNKNOWN。采集跨度达十年/发布以来不等于
历史 PIT 覆盖达标；工程通过不代替数据覆盖。
