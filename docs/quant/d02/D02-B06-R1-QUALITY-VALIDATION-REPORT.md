# D02-B06-R1 质量验证报告

统一判定 `evaluate_records`（census/pit/section 三模式）为
check 与 coverage 唯一消费机制。有效 = PIT 选中版本且无
不合格原因且主体未过期，按逻辑记录计数。

不合格原因全集：必需字段 NULL、非法/非有限数值、非正价格/
因子、负成交量/金额/比例、OHLC 关系、币种异常、
INVALID/QUARANTINED、basis 非 A/B、D 级证据类、弱身份、
同刻冲突、因子/公司行为未 VERIFIED、事件类型 UNKNOWN、
跨源非 VERIFIED 或独立性/可比性未证或绑定不可见、
证据/谱系/治理时间不可见、主体过期。

门禁：missing_ratio_limit（未知缺失率）、backfill_ratio_limit、
change_pct_limit、scale_jump_ratio、stale_days（分域默认）、
基金 daily_growth_pct 20% 冻结线。配置严格校验
（类型/有限/范围），规范化哈希。

覆盖率七域同口径输出 raw/version/logical/PIT-visible/
selected/qualified/invalid/重复/superseded/冲突/过期/分布/
来源/规则/哈希；分母 UNKNOWN 如实，商品 MISSING、行业
BLOCKED、成分 PARTIAL 不变，不用模拟数据。
