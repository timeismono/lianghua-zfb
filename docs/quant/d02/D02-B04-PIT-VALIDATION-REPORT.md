# D02-B04 PIT 验证报告

- 严格 available_at < cutoff：等于 cutoff 阻断（专项覆盖）。
- 未知 available（D/NULL）永不选中、永不正式。
- 公告/登记/除权/实施/派息日与 available_at 分治；补采不回填，
  除权后、观察前 cutoff 查不到事件（专项覆盖）。
- 历史修订自带时点、A→B→A 任意 cutoff 复现、未来事件/未来
  证据不改变旧 cutoff 结果与旧验证证据（专项覆盖）。
- 跨源冲突隔离 DATA_SOURCE_CONFLICT，值不输出。
- 当前语义与历史 PIT 隔离：当前 PASS 不升历史；验证证据
  绑定版本哈希，未来修订只产生新证据行。
- 因子正式门禁不变：UNVERIFIED 因子在 B03 factor_pit/
  pit_return 继续 BLOCKED，B04 未放宽。
