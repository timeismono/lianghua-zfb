# D02-B06 PIT 验证报告

- 严格 `available_at < cutoff`：等于 cutoff 即泄漏，整批 FAIL（测试覆盖）。
- NULL/D 级/INVALID/QUARANTINED  claimed 入研究截面整批 FAIL；
  验证证据 available_at>=cutoff 同样阻断。
- 历史 stale 按 cutoff 评价，不用当前系统时间（同数据早 cutoff 不 stale）。
- 回填行 claimed 入历史截面整批 FAIL；当前一致性不证明历史一致性；
  不修改原始 available_at/valid_from。
- 质量运行 available_at=executed_at，裁决 append-only 带自身
  available_at；historical_quality 严格 `< cutoff` 可见，
  等于时刻不可见（测试覆盖）。
- 同刻冲突/跨源证据不可见沿用 B05 治理，B06 不放行。
- 裁决不能授予正式研究资格（服务拒绝 + DB CHECK 恒 false）。
