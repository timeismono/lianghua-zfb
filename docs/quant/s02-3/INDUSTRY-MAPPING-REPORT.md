# S02.3 行业/公司/基金关联报告（2026-12-17）

## 行业分类

复用统一分类法 17 行业：半导体/人工智能/新能源/光伏/储能/电力设备/有色金属/黄金/
石油石化/化工/医药/消费/军工/银行/券商/房地产/汽车，含别名表；不明标 UNKNOWN 不乱认。
实跑行业关联 54 条（半导体 48、人工智能 3、消费 3）。

## 公司识别

依据持仓披露 security_name 命中新闻文本（名称/代码），防同名误关联：
无披露证据不识别。实跑公司关联 33 条（贵州茅台 600519）。
关系存 quant2_news_entity_links：entity_type/id、relation_type、confidence、
evidence_source、exposure、data_as_of、available_at_basis。

## 基金关联（持仓披露证据）

- 依据：110011 真实持仓披露 123 条（2025 年各期，AKShare fund_portfolio_hold_em）。
- 实跑基金关联 33 条：新闻→贵州茅台(600519)→110011 易方达优质精选混合（QDII）A，
  证据「holds 贵州茅台(600519) weight=8.7800% period=2025年1季度股票投资明细」，
  confidence 0.75，available_at_basis=ASSUMED_AVAILABLE_AT（真实披露时间未知，不伪造）。
- 当前持仓不回填历史时点；不凭基金名推持仓；无真实数据不生成关联。
- ETF 跟踪指数/指数成分/投资范围关联：数据未备（指数成分源 BLOCKED），本阶段未实现，标未解决。

## 模型隔离

新闻情绪/事件/关联为独立研究数据层：不入正式评分、不产生买卖信号、
不改评分公式/模型权重/持仓、不接交易。S02.2 结论不变（FDR 无显著、封存 IC -0.189/-0.122、
新评分 EXPERIMENTAL、决策权重 0、Qlib/Chronos 0）。增量价值待 S02.4 验证。
