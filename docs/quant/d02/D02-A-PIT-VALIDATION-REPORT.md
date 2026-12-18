# D02-A PIT 验证报告

冻结规范执行点（fund_foundation_service 单一实现）：

- 严格小于：profile_as_of / nav_pit 均 `available_at < cutoff`，
  等于截止排除（测试实证）。
- 案例 C（修订选版）：净值修订为新版本行，历史截面选当时版，
  修订 available/assumed 不早于其首次观察，不复用早期假设时间。
- 案例 D（D 级）：UNKNOWN basis、available NULL 行永不入生产 PIT；
  档案 OBSERVED 不倒填，观察日前截面返回缺失不回退当前版。
- 案例 H（同载荷多版本）：同载荷重观察 deduped 不重复计入；
  档案同载荷 UNCHANGED 只更新 last_seen_at。
- 案例 I（身份）：source_record_id 含载荷哈希前缀，不同载荷不碰撞；
  跨源同日冲突隔离观察可审计（SAME_DAY_CONFLICT/CROSS_SOURCE_CONFLICT）。
- 生产 vs 假设分离：production 只取 A/B；assumed_research 显式模式
  带假设声明，N 可敏感性重算（N=0/2 实证），日历依据
  weekday_only_holidays_not_configured 明示非权威。
- 补采：BACKFILL_FIRST_OBSERVED available=观察时刻，历史截面禁用。
- 披露：DISCLOSED_AT 精确时刻与 DISCLOSED_DATE_ONLY（当日 23:59:59
  上海）分列，不拼造时刻。
- 派生阻断：经理/规模 8 季度门禁、总收益事件完整门禁、
  费率解析失败 COST_DATA_INCOMPLETE，D 级不经派生变可用。
