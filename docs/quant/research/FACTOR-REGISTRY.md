# Factor Registry — Quant Lab 2.0 S02.2

来源：实际阅读 `screener_service.compute_factors` / `_DIM_FACTORS` 盘点（非文档猜测）。
注册表版本 factor-registry-v1；available_at 一律 ASSUMED_AVAILABLE_AT（nav_date+T+2，真实披露时点未知）。
IMPLEMENTED=代码真实计算；NOT_COMPUTABLE=无数据支持，只登记不参与计算/评分。

| factor_id | 名称 | 类别 | 评分维度 | 状态 | 方向 | 回望 | 计算方法 |
|---|---|---|---|---|---|---|---|
| sharpe | Sharpe 比率 | 质量 | risk_adjusted | IMPLEMENTED | 1 | 全历史 | 年化收益/日收益年化波动（无风险利率取 0，与 compute_factors 一致） |
| sortino | Sortino 比率 | 质量 | risk_adjusted | IMPLEMENTED | 1 | 全历史 | 年化收益/下行波动 |
| calmar | Calmar 比率 | 质量 | risk_adjusted | IMPLEMENTED | 1 | 全历史 | 年化收益/|最大回撤| |
| max_drawdown | 最大回撤 | 风险 | risk_control | IMPLEMENTED | 1 | 全历史 | 累计净值峰谷最大跌幅（负值，越接近 0 越好，方向 +1） |
| annualized_volatility | 年化波动率 | 风险 | risk_control | IMPLEMENTED | -1 | 全历史 | 日收益总体标准差×√252 |
| cvar_95_daily | CVaR95（日） | 风险 | risk_control | IMPLEMENTED | -1 | 全历史 | 日收益最差 5% 均值的相反数 |
| positive_month_ratio | 正收益月占比 | 稳定性 | stability | IMPLEMENTED | 1 | 全历史 | 月末净值环比为正的月份比例 |
| rolling_1y_positive_ratio | 滚动1年正收益占比 | 稳定性 | stability | IMPLEMENTED | 1 | 全历史 | 所有滚动 365 天收益为正的比例 |
| max_consecutive_losing_months | 最长连续亏损月 | 稳定性 | stability | IMPLEMENTED | -1 | 全历史 | 月收益连续为负的最长月数 |
| return_1y | 近1年收益 | 动量 | persistence | IMPLEMENTED | 1 | 365天 | 累计净值 365 天总回报 |
| return_3y | 近3年收益 | 动量 | persistence | IMPLEMENTED | 1 | 1096天 | 累计净值 1096 天总回报 |
| rolling_1y_median | 滚动1年收益中位数 | 动量 | persistence | IMPLEMENTED | 1 | 全历史 | 所有滚动 365 天收益的中位数 |
| annual_fee_pct | 年费率合计 | 成本 | cost | IMPLEMENTED | -1 | 档案当前值 | 管理费+托管费（档案百分比，两者齐全才计算，绝不猜测） |
| return_1m | 近1月收益 | 动量 | - | IMPLEMENTED | 1 | 30天 | 累计净值 30 天总回报 |
| return_3m | 近3月收益 | 动量 | - | IMPLEMENTED | 1 | 91天 | 累计净值 91 天总回报 |
| return_6m | 近6月收益 | 动量 | - | IMPLEMENTED | 1 | 182天 | 累计净值 182 天总回报 |
| annualized_return | 年化收益 | 收益 | - | IMPLEMENTED | 1 | 全历史 | (末值/初值)^(1/年数)-1，年数>0.25 才计算 |
| return_since_inception | 成立以来收益 | 收益 | - | IMPLEMENTED | 1 | 全历史 | 末值/初值-1 |
| downside_volatility | 下行波动率 | 风险 | - | IMPLEMENTED | -1 | 全历史 | sqrt(mean(min(r,0)^2))×√252 |
| var_95_daily | VaR95（日） | 风险 | - | IMPLEMENTED | -1 | 全历史 | 日收益 5% 分位数的相反数 |
| positive_quarter_ratio | 正收益季占比 | 稳定性 | - | IMPLEMENTED | 1 | 全历史 | 季末净值环比为正的季度比例 |
| drawdown_recovery_days | 回撤修复天数 | 稳定性 | - | IMPLEMENTED | -1 | 全历史 | 最大回撤谷底到净值回到峰值的交易日数，未修复为缺失 |
| benchmark_correlation | 基准相关性 | 基准关联 | - | NOT_COMPUTABLE | 1 | — | 需已验证基准收益序列与基金对齐，S02 无此数据 |
| beta | Beta | 基准关联 | - | NOT_COMPUTABLE | -1 | — | 需基准收益序列回归，S02 无此数据 |
| alpha | Alpha | 基准关联 | - | NOT_COMPUTABLE | 1 | — | 需基准收益序列回归，S02 无此数据 |
| tracking_error | 跟踪误差 | 基准关联 | - | NOT_COMPUTABLE | -1 | — | 需基准收益序列，S02 无此数据 |
| information_ratio | 信息比率 | 基准关联 | - | NOT_COMPUTABLE | 1 | — | 需基准收益序列，S02 无此数据 |
| peer_correlation | 同类相关性 | 基准关联 | - | NOT_COMPUTABLE | -1 | — | 需同类组合收益序列口径定义，S02 未实现 |
| holdings_overlap | 持仓重叠度 | 资金持仓 | - | NOT_COMPUTABLE | -1 | — | 需持仓披露对齐（报告期/披露日），S02 无可靠 join |
| industry_concentration | 行业集中度 | 资金持仓 | - | NOT_COMPUTABLE | -1 | — | 需持仓行业分类 join，S02 无可靠数据 |
| management_fee_pct | 管理费率（单项） | 成本 | - | NOT_COMPUTABLE | -1 | 档案当前值 | compute_factors 可输出，但档案覆盖稀疏，单项不参与研究 |
| custody_fee_pct | 托管费率（单项） | 成本 | - | NOT_COMPUTABLE | -1 | 档案当前值 | compute_factors 可输出，但档案覆盖稀疏，单项不参与研究 |
| subscription_fee_pct | 申购费率 | 成本 | - | NOT_COMPUTABLE | -1 | 档案当前值 | 渠道/持有期相关且档案覆盖稀疏，不参与因子研究 |
| redemption_fee_pct | 赎回费率 | 成本 | - | NOT_COMPUTABLE | -1 | 档案当前值 | 渠道/持有期相关且档案覆盖稀疏，不参与因子研究 |

## 明细

### sharpe — Sharpe 比率

- 类别/维度：质量 / risk_adjusted；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：年化收益/日收益年化波动（无风险利率取 0，与 compute_factors 一致）
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### sortino — Sortino 比率

- 类别/维度：质量 / risk_adjusted；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：年化收益/下行波动
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### calmar — Calmar 比率

- 类别/维度：质量 / risk_adjusted；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：年化收益/|最大回撤|
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### max_drawdown — 最大回撤

- 类别/维度：风险 / risk_control；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：累计净值峰谷最大跌幅（负值，越接近 0 越好，方向 +1）
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### annualized_volatility — 年化波动率

- 类别/维度：风险 / risk_control；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：日收益总体标准差×√252
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### cvar_95_daily — CVaR95（日）

- 类别/维度：风险 / risk_control；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：日收益最差 5% 均值的相反数
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### positive_month_ratio — 正收益月占比

- 类别/维度：稳定性 / stability；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：月末净值环比为正的月份比例
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### rolling_1y_positive_ratio — 滚动1年正收益占比

- 类别/维度：稳定性 / stability；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：所有滚动 365 天收益为正的比例
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### max_consecutive_losing_months — 最长连续亏损月

- 类别/维度：稳定性 / stability；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：月收益连续为负的最长月数
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### return_1y — 近1年收益

- 类别/维度：动量 / persistence；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：累计净值 365 天总回报
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 365天；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### return_3y — 近3年收益

- 类别/维度：动量 / persistence；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：累计净值 1096 天总回报
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 1096天；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### rolling_1y_median — 滚动1年收益中位数

- 类别/维度：动量 / persistence；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：所有滚动 365 天收益的中位数
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### annual_fee_pct — 年费率合计

- 类别/维度：成本 / cost；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：管理费+托管费（档案百分比，两者齐全才计算，绝不猜测）
- 输入：quant2_funds.management_fee_pct, quant2_funds.custody_fee_pct；所需数据：档案费率字段齐全
- 频率/回望：档案快照（非时变） / 档案当前值；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：档案抓取时点；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### return_1m — 近1月收益

- 类别/维度：动量 / 不参与评分；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：累计净值 30 天总回报
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 30天；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### return_3m — 近3月收益

- 类别/维度：动量 / 不参与评分；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：累计净值 91 天总回报
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 91天；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### return_6m — 近6月收益

- 类别/维度：动量 / 不参与评分；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：累计净值 182 天总回报
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 182天；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### annualized_return — 年化收益

- 类别/维度：收益 / 不参与评分；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：(末值/初值)^(1/年数)-1，年数>0.25 才计算
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### return_since_inception — 成立以来收益

- 类别/维度：收益 / 不参与评分；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：末值/初值-1
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### downside_volatility — 下行波动率

- 类别/维度：风险 / 不参与评分；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：sqrt(mean(min(r,0)^2))×√252
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### var_95_daily — VaR95（日）

- 类别/维度：风险 / 不参与评分；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：日收益 5% 分位数的相反数
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### positive_quarter_ratio — 正收益季占比

- 类别/维度：稳定性 / 不参与评分；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：季末净值环比为正的季度比例
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### drawdown_recovery_days — 回撤修复天数

- 类别/维度：稳定性 / 不参与评分；状态 IMPLEMENTED；版本 factor-registry-v1
- 计算：最大回撤谷底到净值回到峰值的交易日数，未修复为缺失
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：累计净值完整且样本≥252（研究样本门禁）
- 频率/回望：日频净值，截面时点计算 / 全历史；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### benchmark_correlation — 基准相关性

- 类别/维度：基准关联 / 不参与评分；状态 NOT_COMPUTABLE；版本 factor-registry-v1
- 计算：需已验证基准收益序列与基金对齐，S02 无此数据
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：已验证基准/持仓数据（当前缺失）
- 频率/回望：日频净值，截面时点计算 / —；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### beta — Beta

- 类别/维度：基准关联 / 不参与评分；状态 NOT_COMPUTABLE；版本 factor-registry-v1
- 计算：需基准收益序列回归，S02 无此数据
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：已验证基准/持仓数据（当前缺失）
- 频率/回望：日频净值，截面时点计算 / —；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### alpha — Alpha

- 类别/维度：基准关联 / 不参与评分；状态 NOT_COMPUTABLE；版本 factor-registry-v1
- 计算：需基准收益序列回归，S02 无此数据
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：已验证基准/持仓数据（当前缺失）
- 频率/回望：日频净值，截面时点计算 / —；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### tracking_error — 跟踪误差

- 类别/维度：基准关联 / 不参与评分；状态 NOT_COMPUTABLE；版本 factor-registry-v1
- 计算：需基准收益序列，S02 无此数据
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：已验证基准/持仓数据（当前缺失）
- 频率/回望：日频净值，截面时点计算 / —；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### information_ratio — 信息比率

- 类别/维度：基准关联 / 不参与评分；状态 NOT_COMPUTABLE；版本 factor-registry-v1
- 计算：需基准收益序列，S02 无此数据
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：已验证基准/持仓数据（当前缺失）
- 频率/回望：日频净值，截面时点计算 / —；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### peer_correlation — 同类相关性

- 类别/维度：基准关联 / 不参与评分；状态 NOT_COMPUTABLE；版本 factor-registry-v1
- 计算：需同类组合收益序列口径定义，S02 未实现
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：已验证基准/持仓数据（当前缺失）
- 频率/回望：日频净值，截面时点计算 / —；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### holdings_overlap — 持仓重叠度

- 类别/维度：资金持仓 / 不参与评分；状态 NOT_COMPUTABLE；版本 factor-registry-v1
- 计算：需持仓披露对齐（报告期/披露日），S02 无可靠 join
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：已验证基准/持仓数据（当前缺失）
- 频率/回望：日频净值，截面时点计算 / —；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### industry_concentration — 行业集中度

- 类别/维度：资金持仓 / 不参与评分；状态 NOT_COMPUTABLE；版本 factor-registry-v1
- 计算：需持仓行业分类 join，S02 无可靠数据
- 输入：quant2_fund_nav.accumulated_nav, quant2_fund_nav.nav_date；所需数据：已验证基准/持仓数据（当前缺失）
- 频率/回望：日频净值，截面时点计算 / —；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：nav_date（净值日期）；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### management_fee_pct — 管理费率（单项）

- 类别/维度：成本 / 不参与评分；状态 NOT_COMPUTABLE；版本 factor-registry-v1
- 计算：compute_factors 可输出，但档案覆盖稀疏，单项不参与研究
- 输入：quant2_funds.management_fee_pct；所需数据：档案费率字段齐全
- 频率/回望：档案快照（非时变） / 档案当前值；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：档案抓取时点；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### custody_fee_pct — 托管费率（单项）

- 类别/维度：成本 / 不参与评分；状态 NOT_COMPUTABLE；版本 factor-registry-v1
- 计算：compute_factors 可输出，但档案覆盖稀疏，单项不参与研究
- 输入：quant2_funds.custody_fee_pct；所需数据：档案费率字段齐全
- 频率/回望：档案快照（非时变） / 档案当前值；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：档案抓取时点；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### subscription_fee_pct — 申购费率

- 类别/维度：成本 / 不参与评分；状态 NOT_COMPUTABLE；版本 factor-registry-v1
- 计算：渠道/持有期相关且档案覆盖稀疏，不参与因子研究
- 输入：quant2_funds.subscription_fee_pct；所需数据：档案费率字段齐全
- 频率/回望：档案快照（非时变） / 档案当前值；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：档案抓取时点；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）

### redemption_fee_pct — 赎回费率

- 类别/维度：成本 / 不参与评分；状态 NOT_COMPUTABLE；版本 factor-registry-v1
- 计算：渠道/持有期相关且档案覆盖稀疏，不参与因子研究
- 输入：quant2_funds.redemption_fee_pct；所需数据：档案费率字段齐全
- 频率/回望：档案快照（非时变） / 档案当前值；标准化：同类内百分位（评分）/ 同类内 z-score（pooled IC 与相关）
- 适用类型：股票型, 混合型, 债券型, 指数型, ETF, QDII, 货币型, FOF, 其他
- 缺失策略：缺失不填零、不插值：该基金在该因子截面中剔除，维度权重重归一
- event_time：档案抓取时点；available_at：ASSUMED_AVAILABLE_AT: nav_date+T+2（真实披露时点未知，保守假设）
