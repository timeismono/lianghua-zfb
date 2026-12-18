# D02-B02-R1 PIT Validation Report

- 严格边界：available_at < cutoff 全路径（价格、净值、身份关联、
  映射、IOPV 观测）；等于 cutoff 即泄漏阻断且数值清除。
- 不可见数据清除：未来/未知可用时间的净值与价格不进入响应数值
  字段、因子、标签、特征、缓存或正式研究输出；blocker 仅诊断。
- 身份 PIT：关联证据 available_at < cutoff 且区间覆盖 trade_date
  才可消费净值；证据后到不回填先前截面。
- 映射历史信念：终止/更正修订在其 available_at 之前不可见，旧信念
  可复现；修订知晓后旧区间不复活；不同时段合法映射保留。
- IOPV：观测与可用均严格早于 cutoff、可用不早于观测、会话一致；
  正式查询无受治理源恒 BLOCKED。
- 采集：未完结/未来 bar 不入正式 PIT；UNKNOWN 复权不作正式研究；
  D 级恒 NULL 不变。覆盖/跨源/日历限制维持 PARTIAL/BLOCKED/UNKNOWN。
