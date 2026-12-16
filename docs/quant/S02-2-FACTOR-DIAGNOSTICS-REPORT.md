# S02.2 多因子有效性诊断与评分体系重构 — 报告

结论：**工程完成，研究结论为否定**。因子研究引擎（注册表/单因子 IC+FDR/
相关 VIF/消融/市场环境/Nested walk-forward/封存测试/六页前端）全部建成并
真实运行；但 704 次尝试经 BH FDR 校正**无一因子显著**（最小 q≈0.40），
原始评分与精简候选在封存期（2024–2026）IC 均显著反向（B=-0.189、
H=-0.122），**不支持据此调权重或上线新评分**。新评分 EXPERIMENTAL，
原始评分保留为历史描述工具，决策权重 0。没有有效因子不是工程失败——
本阶段证明了现有 13 因子评分体系（实际约 3 个独立维度）无统计显著预测价值。
未合并 main，五开关默认关，Qlib/Chronos 权重 0，S02.1 历史结果未改。

## 1. 基线与数据
- 基线 feature/quant-lab-2-s02-1-validation-expansion @
  fa836e918004dde04f7130b84b5ae0ac3ffe21cf（远程核对）；开发分支
  feature/quant-lab-2-s02-2-factor-diagnostics。迁移 head 0007→0008。
- 本 VM 无 S02.1 研究库，真实重采集（AKShare 1.20.81，nav_batch 1s 限流、
  无代理池）：档案 30,838 只；配额选 150 只采净值，144 只成功、
  256,395 条、142 只 ≥252 样本、6 只上游失败记录、4 只累计不完整排除。
  研究样本 137 独立主体（混合42/股票30/债券25/指数20/QDII11/FOF6/ETF4，
  货币型 0 只过门禁），半年 cutoff 25 个，面板 1708 行。
- 研究库为隔离 SQLite（非 PG 验收；迁移 0008 SQLite 升/降验，Docker/PG
  复验仍待所有者 PC）。公司/成立日/费率未补全（get_fund_info ~6s/只限流
  跳过），主体去重为名称口径，已声明。available_at ASSUMED T+2。
  幸存者 SURVIVORSHIP_BIAS_UNRESOLVED；费用 COST_DATA_INCOMPLETE。

## 2. 因子注册表（验收 1-2）
读代码盘点 34 条：22 IMPLEMENTED（13 评分因子 + 9 描述因子）、
12 NOT_COMPUTABLE（基准关联 6 + 持仓 2 + 费率单项 4，只登记不计算）。
详见 research/FACTOR-REGISTRY.md。

## 3. 单因子 IC 与 FDR（验收 3-6，重点一、二）
1/3/6/12 月 × pooled/类别内，尝试 704、491 个 p 值统一 BH 校正，
**无因子通过 FDR**。12m pooled 最强 return_6m IC=0.109（q=0.73）、
return_1y 0.106（q=0.73）；return_3y -0.136 反向（q=0.40）；
sharpe/sortino/calmar IC≈0.01。ETF EXPLORATORY（4 主体）。
详见 research/FACTOR-VALIDATION.md 与 s022-results.json。

## 4. 相关性/VIF/冗余（验收 7-9，重点三）
30 对 |rho|≥0.7，3 簇（质量/稳定性 9、风险 5、动量 2），
sharpe×sortino rho=0.988，VIF 最高 185，条件数 2048。
13 评分因子约 3 个独立维度，冗余是评分跑输等权的结构性原因之一。

## 5. 消融与增量（验收 10-11，重点四）
A 等权 Top20=8.41%；B 原始 IC=0.028 CI[-0.078,0.036] 超额 -0.73%；
C 动量 0.016、D 风险 0.050、E 稳定性 0.018、F 去维度 0.022–0.047、
G 原始+return_1y 0.087、H 精简 return_6m 0.109 CI[-0.008,0.116]。
全部 CI 跨零/贴零，无可重复增量。

## 6. 市场环境（验收 12）
内部等权代理（非市场指数，只用当时信息）：B 上涨 IC=0.095、
下跌 0.024、震荡 -0.101；15 因子 REGIME_DEPENDENT。

## 7. Nested walk-forward 与封存（验收 13-16，重点五）
60/20/20 时间序 + purge/embargo；选择只用 train、选模只用 validation、
封存只评估冻结方案。validation 选 B（0.239>H 0.189）；
**封存 B IC=-0.189 CI[-0.296,-0.092] 超额 -4.66%，H=-0.122**；
T+2/3/5 结论不变。原始 vs 候选均未优于等权，样本外验证为否定结果。

## 8. AI 因子研究报告（验收 17）
模板化解释（引用 run 5561a8c8 数值）：REGIME_DEPENDENT 15、WEAK 2
（return_6m、max_consecutive_losing_months）、REDUNDANT 2、UNPROVEN 2、
INSUFFICIENT_SAMPLE 1、NOT_COMPUTABLE 12、PROMISING/INVALID 0。
PROMISING 不等于盈利保证（本阶段无 PROMISING）。

## 9. 页面与截图（验收 18）
新增「因子研究」六页签（总览/单因子/相关性/类别内/组合实验室/市场环境），
真实 API；截图 docs/quant/screenshots/s02-2/ 01–07（含 390px 无溢出），
页面数值与 s022-results.json 断言 19/19 一致。单因子 Bootstrap CI
后端未持久化，页面明示并给 t 近似 CI，未前端自算冒充。

## 10. DB/API/测试（验收 19）
新表 5 张（factor_registry/ic_results/correlation_runs/ablation_runs/
experiments），Alembic 0008 只加表可降级；API /quant2/factors/* 全套
（关时 404、登录、CSRF、持久化读不重算）。backend **81 passed**
（70+11 新增）、quant 22 passed、前端 build PASS。Mock/合成仅 CI，
真实研究单独记录。回归：S01/S02/S02.1/七页/原系统/持仓账本/Q00-Q03 通过。

## 11. 未解决与风险（验收 20）
- 因子体系无显著预测价值：下一步若继续，应扩每类 ≥50 主体、补费率/
  基准/持仓历史时点数据、或转向不同信息源（非反复调权重）。
- 半年 cutoff 12m 标签重叠 50%，p 值偏乐观（已 purge 选择环节）；
  幸存者偏差未解决；货币型无样本、ETF 4 主体；研究同步执行约 141s
  无异步队列；Docker PG 复验待所有者 PC。
- 工程完成度：任务书 01–10 与验收 20 项均有交付物；研究有效性：
  UNPROVEN→封存反向，评分不得作投资信号。停在 S02.2 等验收，不进 S03。
