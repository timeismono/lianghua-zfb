# D02-B03 数据覆盖报告

隔离小样本（2026-12-18，非业务库）：

| 口径 | 值 |
|---|---|
| COLLECTED bar versions | 60（2 证券 × 30 行） |
| CURRENT_VISIBLE NONE bars | 60 |
| HISTORICAL_PIT (A 级) bars | 2 |
| COLLECTED factor versions | 65（33+32，哨兵跳过） |
| VERIFIED factor versions | 0 |
| CURRENT_VISIBLE verified factors | 0 |
| CROSS_SOURCE_VERIFIED | BLOCKED |
| AUTHORITATIVE_CALENDAR | UNKNOWN |
| DATA_COVERAGE_GATE | PARTIAL |

B 级补采不计历史 PIT 合格；未验证因子不生成正式研究序列；
legacy quant2_stock_daily 保留未升级。未大规模采集。
