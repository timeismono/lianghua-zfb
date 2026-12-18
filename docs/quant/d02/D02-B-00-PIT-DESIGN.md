# D02-B-00 PIT 设计（遵循 A02 R1.2 冻结，不改规则提覆盖）

> **B01 P0 纠正（2026-12-18）**：下文「当日收盘后观察为 B 级」与
> 「历史补采 available=首次观察」两处口径已被
> `D02-B01-PIT-ALIGNMENT.md` 取代：MARKET_CLOSE 为 A 级 16:00；
> 历史行情分四类证据（原始规则/补采未证/修订/D 级），不一律首次
> 观察、不一律倒填 16:00。指数类型补齐 STYLE。

- 行情版本 append-only：source_record_id 长度前缀编码（域+身份+trade_date+adjust/contract），version 独立，raw_payload_hash 完整 SHA256。
- available_at：当日收盘后观察为 B 级（MARKET_CLOSE 16:00 Asia/Shanghai 冻结值）；历史补采 available=首次观察，不倒填；无证据 D 级 NULL。
- 查询严格 `available_at < cutoff`；生产仅 A/B，C 假设（ASSUMED_T_PLUS_N）仅限定研究并标 N/日历依据。
- 跨源冲突：OHLCV 字段级容差登记，无登记优先级隔离 DATA_SOURCE_CONFLICT，不以 fetched_at 定胜负。
- 成分/分类：valid_from/valid_to 区间+available_at 双时态；当前快照 valid_from=观察日，不倒填历史。
- 复权：不复权为原始事实；复权因子版本化，派生序列 available=max(价格,因子) 实际使用集。
- 商品连续合约：拼接收益标 CONTINUOUS_UNVERIFIED，换月日收益单独标记，不作正式因子输入直至规则实证。
- 时间泄漏检查整批失败（B7），不静默降级。
