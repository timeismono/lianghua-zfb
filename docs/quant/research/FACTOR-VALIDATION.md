# Factor Validation — Quant Lab 2.0 S02.2

真实研究运行 run `5561a8c8`（2026-12-16 隔离研究库，AKShare 1.20.81 重采集）；
完整机器可读结果 `s022-results.json`（同目录）。方法：半年 cutoff
2014-06-30…2026-06-30 共 25 个，面板 1708 行、137 独立主体
（混合42/股票30/债券25/指数20/QDII11/FOF6/ETF4，货币型 0 只过累计完整门禁）；
因子只用 nav_date+T+2≤cutoff 数据（ASSUMED_AVAILABLE_AT），标签未来
1/3/6/12 月总回报 + 同类相对收益；相对基准指数 NOT_COMPUTABLE（无已验证基准序列）。
12m 标签半年 cutoff 重叠 50%：选择环节 purge/embargo + 非重叠敏感性，p 值仍偏乐观。
幸存者偏差 SURVIVORSHIP_BIAS_UNRESOLVED。费用 COST_DATA_INCOMPLETE（费率档案缺失）。

## 单因子 IC（pooled 同类标准化，12m，20 窗口，131 主体）

尝试总数 704（22 因子×4 周期×8 范围），491 个有 p 值统一 BH FDR 校正；
**无一因子通过 FDR**（最小 q≈0.40）。

| 因子 | Mean IC | Median | ICIR | 正IC比例 | p | BH q |
|---|---:|---:|---:|---:|---:|---:|
| return_3y | -0.136 | -0.191 | -0.64 | 0.31 | 0.011 | 0.40 |
| return_6m | 0.109 | 0.172 | 0.39 | 0.65 | 0.078 | 0.73 |
| return_1y | 0.106 | 0.159 | 0.40 | 0.75 | 0.077 | 0.73 |
| max_drawdown | 0.057 | 0.107 | 0.18 | 0.50 | 0.43 | 0.95 |
| annualized_volatility（方向调整） | 0.049 | 0.130 | 0.12 | 0.55 | 0.58 | 0.95 |
| rolling_1y_positive_ratio | 0.048 | 0.050 | 0.20 | 0.65 | 0.37 | 0.95 |
| return_1m | 0.039 | 0.067 | 0.12 | 0.65 | 0.59 | 0.95 |
| cvar_95_daily（方向调整） | 0.038 | 0.150 | 0.11 | 0.55 | 0.62 | 0.95 |
| positive_month_ratio | -0.021 | -0.002 | -0.09 | 0.50 | 0.69 | 0.96 |
| rolling_1y_median | -0.016 | 0.046 | -0.07 | 0.55 | 0.76 | 0.96 |
| sharpe | 0.010 | 0.010 | 0.05 | 0.50 | 0.83 | 0.96 |
| calmar | 0.009 | 0.023 | 0.04 | 0.55 | 0.84 | 0.96 |
| sortino | 0.007 | -0.002 | 0.03 | 0.50 | 0.89 | 0.96 |
| annual_fee_pct | INSUFFICIENT_SAMPLE（费率档案全缺失） | | | | | |

其余周期/类别内/五分组/Top-Bottom/换手见 s022-results.json 与因子研究页面。
类别内：ETF 仅 4 主体 EXPLORATORY；其余类别无 FDR 显著因子。
return_6m/return_1y 为最强正向信号但 q=0.73，远未达统计显著；
return_3y 显著反向的原始 p=0.011 经 FDR 后 q=0.40，亦不显著。

## 相关性与冗余

30 对 |Spearman rho|≥0.7；3 个簇：质量/稳定性 9 因子
（sharpe/sortino/calmar/positive_month_ratio/rolling_1y_positive_ratio/
rolling_1y_median/annualized_return/return_since_inception/positive_quarter_ratio，
sharpe×sortino rho=0.988）、风险 5 因子（max_drawdown/annualized_volatility/
cvar/downside/var）、动量 return_1y+return_6m。VIF 最高 downside_volatility
185、annualized_volatility 64；相关阵条件数 2048——因子体系高度共线，
13 个评分因子实际约 3 个独立信息维度。

## 消融（12m，一致样本 1554 行/131 主体，主体分组 Bootstrap）

| 模型 | Mean IC | Bootstrap 95% CI | Top20 超额 vs 等权 |
|---|---:|---|---:|
| A 同类等权 | — | — | 0（基准，Top20=8.41%） |
| B 原始多因子（13） | 0.028 | [-0.078, 0.036] | -0.73% |
| C 仅动量 | 0.016 | 跨零 | +1.40% |
| D 仅风险 | 0.050 | 跨零 | -1.41% |
| E 仅稳定性 | 0.018 | 跨零 | — |
| F 去单维度 | 0.022–0.047 | 跨零 | — |
| G 原始+return_1y | 0.087 | 跨零 | — |
| H 精简（训练段 return_6m，RELAXED） | 0.109 | [-0.008, 0.116] | +1.12% |

所有组合 CI 跨零或贴零；无可重复增量价值证据。

## 市场环境（内部等权代理，非市场指数）

原始评分 B：上涨 13 窗 IC=0.095、下跌 8 窗 0.024、震荡 4 窗 -0.101。
15 个因子判定 REGIME_DEPENDENT（环境间 IC 反号）。

## Nested walk-forward 与封存测试

train 2014–2021H1 / validation 2021H2–2023 / 封存 test 2024–2026
（各 purge 1 cutoff，embargo 365 天）。训练段仅 return_6m 过放松门槛
（q=0.059，RELAXED）构成 H；validation B IC=0.239 > H 0.189，冻结选 B。
**封存 test：B IC=-0.189（CI [-0.296,-0.092]，Top20 超额 -4.66%）、
H IC=-0.122**；T+3/T+5 延迟结论不变。原始评分与精简候选在封存期均反向，
不支持调权重或上线新评分；新评分状态 EXPERIMENTAL，原始评分保留为描述工具。

## 因子状态（规则预先声明，见 s022-results.json factor_status.rules）

REGIME_DEPENDENT 15、WEAK 2（return_6m、max_consecutive_losing_months）、
REDUNDANT 2、UNPROVEN 2、INSUFFICIENT_SAMPLE 1（annual_fee_pct）、
NOT_COMPUTABLE 12、PROMISING 0、INVALID 0。
没有有效因子不是工程失败；本阶段证明的是现有因子体系无统计显著预测价值。
