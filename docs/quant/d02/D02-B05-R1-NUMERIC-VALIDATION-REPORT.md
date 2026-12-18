# D02-B05-R1 数值验证报告

## 机制

- 精度证据：`detail.reported_precision[field] =
  {unit, decimal_places, evidence_ref}`，随原始记录入库并
  进入 payload hash（版本化声明）。校验：unit 等于记录
  实际单位、值在所称精度下可表示、evidence_ref 非空、
  decimal_places 为 0–12 整数。禁止由存储值推断精度。
- 舍入界：两侧半单位按各自原始单位换算后求和，超过
  profile 上限则整界作废（fail-closed），缺任一侧证据
  无舍入解释。
- 分类：diff==0 → EXACT；≤舍入界 → ROUNDING；≤容差 →
  WITHIN_TOLERANCE；其余 CONFLICT。差异类对应
  EXACT_MATCH（全字段精确才有）/ ROUNDING_DIFFERENCE /
  WITHIN_TOLERANCE_DIFFERENCE / NUMERIC_CONFLICT。
- 容差 profile v2（数值未放宽）：价格 0.01 CNY、舍入界
  上限 0.01；量 1 股、额 max(1 CNY, 相对 1e-6)；现金
  0.00005/股、舍入界上限 0.0001/股；份额比例 1e-8；
  因子相对 1e-6（B04 原值，300750 rel diff 2.34e-5 仍 FAIL）。

## 用例证据（R1 专项）

| 用例 | 结果 |
|---|---|
| 股价 10.00 vs 10.40（无精度证据） | CONFLICTED / NUMERIC_CONFLICT，非 ROUNDING 非 EXACT |
| 股价 10.00 vs 10.40（恶意 0dp 精度声明） | 界超 profile 上限作废，仍 CONFLICTED |
| 600519 分红 280.2423 vs 280.242（无证据） | 无 ROUNDING 制造，界为 None |
| 600519 分红（4dp vs 3dp 证据） | ROUNDING，界 (0.00005+0.0005)/10=0.000055/股 |
| 精度证据单位错配 / 值不可表示 / 缺 evidence_ref | 全部拒绝，无 ROUNDING |
| 每10股 100.001(3dp) vs 每股 10.00014(5dp) | 分别换算，界 0.000055，diff 0.00004 → ROUNDING |
| 价格差恰 0.01（一 tick） | WITHIN_TOLERANCE_DIFFERENCE，非 EXACT_MATCH |
| 金额差 rel 8e-7 / 2e-4 | WITHIN_TOLERANCE / CONFLICT（相对容差生效） |
| 因子步进比率精确/容差内/超差 | EXACT / WITHIN_TOLERANCE_DIFFERENCE / NUMERIC_CONFLICT |

真实数据状态不变：小样本 VERIFIED=0，300750 因子 FAIL
保留，未为提高覆盖率制造样本或放宽任何容差。
