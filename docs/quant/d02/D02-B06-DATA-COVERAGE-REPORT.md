# D02-B06 数据覆盖报告（口径）

`coverage_report(db, cutoff)` 对真实落库行统计七域：fund_nav、
index_daily、etf_daily、stock_daily、adjust_factor、
corporate_action、cross_source_evidence。每域：主体数、日期范围、
actual、valid_at_cutoff、current_visible vs historical_visible
（available_at<cutoff）、INVALID/QUARANTINED、重复载荷行、
basis/evidence 分布、来源清单、跨源 result_status 分布。

- expected/missing：权威日历 UNKNOWN，分母不可证，保持
  `expected=null, denominator_basis=UNKNOWN_AUTHORITATIVE_CALENDAR`，
  可解释/未知缺失不虚构；显式 expected_keys 时才计算。
- 空域 status=MISSING，有数据 PARTIAL（覆盖未证完整，永不 PASS）。
- commodity_contract=MISSING、industry_index=BLOCKED、
  historical_constituents=PARTIAL，未扩范围。
- 不用模拟数据算真实覆盖；开发库为空时如实 MISSING。
- formal_research_eligible 恒 false；FORMAL_RESEARCH_GATE=BLOCKED。
