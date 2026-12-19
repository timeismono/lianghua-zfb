# D02-B06-R1 PIT 完整性报告

- 严格 available_at < cutoff，等于即不可见；NULL/D/INVALID/
  QUARANTINED 不入有效截面。
- 普查（census）与 PIT 检查与截面审计（section）分离：
  未来版本存在不自动泄漏；PIT 先选版再判定，未来行不填
  缺失、不掩盖过期、不影响异常/去重/覆盖；实际 claim 入
  截面的未来/不合格/重复/superseded/冲突/过期行整批 FAIL。
- 版本选择：同逻辑键同源最新 available 胜出，修订不继承
  旧 available，A->B->A 保留全史；同刻异载荷冲突隔离。
- 绑定证据、谱系、治理动作各自 PIT 可见性；跨源证据
  left/right available 与 verification_cutoff 须 < cutoff。
- input_hash 覆盖全部决策输入，历史结果可复现、不可被
  未来修订追溯改写；裁决 append-only 且恒不能授予正式资格。
- CROSS_SOURCE_VERIFIED_GATE=BLOCKED、
  FORMAL_RESEARCH_GATE=BLOCKED、权威日历 UNKNOWN 保留。
