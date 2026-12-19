# D02-B06 质量规则矩阵（rule_version=b06-v1）

| 类别 | 检查 | 状态 | 门禁动作 |
|---|---|---|---|
| missing | expected/actual/valid 分母依据；可解释（停牌/未上市/未披露/采集失败/非交易日）vs 未知；字段空值；NULL 不填零；日历不可证 expected=UNKNOWN | WARNING/INVALID | 未知缺失 INVALID |
| anomaly | 价格≤0、OHLC、负量、币种/单位、涨跌超限、规模跳变；公司行为解释须 B04 证据；不调 B05 容差 | INVALID/WARNING | 隔离待裁决 |
| stale | 域阈值（净值14/指数ETF股票7/因子公司行为400/跨源30 天，可版本化配置）；按 cutoff 评价不用当前时间；业务/披露/可用/采集时间分开 | STALE | 研究禁用 |
| duplicate | 业务+版本+载荷哈希；同载荷不重复聚合/覆盖/研究；同身份异载荷=修订保留；弱身份不合并（B05） | WARNING | 去重计数 |
| leakage | available_at<cutoff 严格，等于违规；NULL/D/INVALID/QUARANTINED 禁入截面；未来修订/证据/治理不可见 | INVALID | **整批 FAIL** |
| backfill | 真实/首次观察/补采/假设/不可证区分；BACKFILL 比例与 basis 分布；当前一致不证历史；不改 available_at/valid_from | WARNING/INVALID | 入历史截面整批 FAIL |

配置校验：未知键、负阈值、比例越界拒绝；规则版本同名异配置拒绝。
裁决：append-only，formal_research_eligible 恒 false（服务+DB 双约束），
不得绕 PIT/独立性/硬约束/研究门；原始行永不修改。
