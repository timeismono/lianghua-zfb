# D02-B02 数据覆盖报告（五口径分开）

隔离探针库实测（2026-12-18，见 DATA-SOURCE-EVIDENCE）。
五口径严格分开、不放宽：采集 / 当前可见（NONE 口径生产
PIT）/ 历史 PIT（A 级 ORIGINAL_RULE 于自身历史截面选中）/
权威日历 / 跨源验证。

| ETF | 类别 | 采集行/日 | 口径 | 当前可见 | 历史 PIT | 跨源 | 日历 | 映射 |
|---|---|---|---|---|---|---|---|---|
| CN_SH:510300 | 宽基 | 29/15 | NONE 14 + UNKNOWN 15 | 14 | 1 | INSUFFICIENT_SINGLE_SOURCE | PARTIAL_UNKNOWN | UNKNOWN |
| CN_SH:512880 | 行业 | 15/15 | UNKNOWN 15 | 0 | 0 | INSUFFICIENT_SINGLE_SOURCE | PARTIAL_UNKNOWN | UNKNOWN |
| CN_SH:513100 | 跨境 | 15/15 | UNKNOWN 15 | 0 | 0 | INSUFFICIENT_SINGLE_SOURCE | PARTIAL_UNKNOWN | UNKNOWN |
| CN_SH:511010 | 债券 | 15/15 | UNKNOWN 15 | 0 | 0 | INSUFFICIENT_SINGLE_SOURCE | PARTIAL_UNKNOWN | UNKNOWN |
| CN_SH:518880 | 商品 | 15/15 | UNKNOWN 15 | 0 | 0 | INSUFFICIENT_SINGLE_SOURCE | PARTIAL_UNKNOWN | UNKNOWN |

口径说明：

- **采集覆盖**： distinct 采集日期（全版本全口径）。新浪
  UNKNOWN 口径计入采集，但不计入 NONE 当前可见——口径未
  验证不冒充不复权。
- **当前可见**：NONE 口径、A/B、严格 <cutoff 的生产 PIT
  选中日期（含 B 级补采）。仅 510300 东财样本 14 日。
- **历史 PIT**：每日期于自身 16:00 规则时刻后截面选中且为
  A 级 ORIGINAL_RULE。510300 的 2026-12-17 一日期（东财+
  新浪及时观察）；B 级补采历史截面不可用，不计。
- **权威日历**：D01.2 正式日历证据对账，探针区间
  PARTIAL_UNKNOWN（无完整权威证据），权威分母比率为
  UNKNOWN（None），不用工作日估计冒充。
- **跨源验证**：东财 NONE 与新浪 UNKNOWN 口径不同不可比，
  无同口径双源全字段一致日期 →
  INSUFFICIENT_SINGLE_SOURCE，不放宽。
- **映射覆盖**：5/5 UNKNOWN，0 已知关系。跟踪关系证据源
  未取得，属 BLOCKED 项，不凭名称补。

门禁：**PARTIAL**。工程底座完成；数据覆盖为小样本探针级，
东财限流、新浪口径未验证、映射/IOPV 证据缺失均如实保留，
未标合格、未大规模采集。
