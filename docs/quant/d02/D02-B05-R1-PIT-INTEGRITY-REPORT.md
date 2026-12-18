# D02-B05-R1 PIT 完整性报告

统一可见性谓词 `_pit_visible(available_at, cutoff, basis_level,
quality_status)`：available_at 严格早于 cutoff、basis 非 D、
quality 为 PASS/WARNING。覆盖对象：

| 对象 | 可见性规则 |
|---|---|
| 原始记录（日线/因子/公司行为） | 谓词 + 同刻异 payload 版本冲突哨兵 |
| 数据源谱系 | 谓词 + 同刻冲突 fail-closed；注册严格单调、禁倒签 |
| 交叉验证证据 | 谓词 + verification_cutoff 与 observed_at 均严格早于查询 cutoff + 绑定记录 available_at 严格早于 verification_cutoff |
| supersedes 替代 | 替代行本身 PIT 可见 + 关系校验（身份/领域/逻辑键/来源组合/范围/严格时间序） |
| 治理操作 | 谓词 + 严格晚于证据可用时间 + prev 链完整严格递增 |
| 历史状态查询 | 仅上述可见对象；有效状态与审计存储状态分开计数 |
| 冲突列表 | 当前有效冲突与已替代冲突分开 |
| 覆盖率统计 | 有效状态计数，已替代不充数 VERIFIED |

关键不变量与回归用例
（`backend/tests/test_quant2_d02b05_r1.py`）：

- 未来/伪造 supersedes 行在任何 cutoff 都不改变原冲突状态
  （`test_b05r1_forged_future_supersedes_never_rewrites`）。
- supersedes 错配证券、范围、来源组合、同 cutoff、目标
  不存在，写入时全部拒绝
  （`test_b05r1_supersedes_relation_validation`）。
- 治理只能选证据绑定记录；任意/未来 record_id、倒签
  observed_at、同刻第二操作全部拒绝；选中回填绑定 ID
  （`test_b05r1_governance_bound_candidate_and_strict_time`）。
- 伪造 prev 链/证据前治理操作在历史查询中隐藏
  （`test_b05r1_governance_forged_chain_hidden_at_cutoff`）。
- 已替代冲突不计当前冲突、已替代 VERIFIED 不充覆盖；
  `by_result` 与 `audit_by_stored_result` 分开
  （`test_b05r1_conflicts_coverage_audit_vs_current`）。
- 谱系同刻冲突 UNKNOWN、倒签注册拒绝、跨领域谱系不授予
  独立性（`test_b05r1_lineage_conflict_and_backdating_fail_closed`、
  `test_b05r1_cross_domain_lineage_never_grants_independence`）。
- 因子历史 PIT 四记录全 A 才 VERIFIED_HISTORICAL_PIT，
  B 级前序只到 PENDING_VERIFICATION
  （`test_b05r1_factor_historical_requires_all_a`）。
- 业务日期边界：上海跨日/UTC 跨日/naive 拒绝/历史查询
  严格 cutoff（`test_b05r1_business_date_shanghai_utc_boundaries`）。
- 既有 B05 PIT 用例（未来源记录、未来证据与治理、A→B→A
  修订复现、严格边界、当前一致不升级历史、替代 append-only）
  全部保留并通过。

结论：历史 cutoff 判断不可被未来证据、伪造替代关系或
倒签治理改写；当前有效状态与历史审计记录分开统计。
真实数据门禁仍阻断：`CROSS_SOURCE_VERIFIED_GATE=BLOCKED`、
`FORMAL_RESEARCH_GATE=BLOCKED`。
