# D02-B06-R3-P2 验收矩阵

| 项 | 结果 | 证据 |
|---|---|---|
| 截面 PIT 上下文防缩小申报绕跳变（股票） | PASS（开发侧） | test_b06r3p2_section_context_scale_jump_not_bypassed |
| 截面 PIT 上下文防绕净值跳变（基金） | PASS（开发侧） | test_b06r3p2_section_context_fund_nav_scale |
| 上下文不进入研究输入 | PASS（开发侧） | 同上：ids 仅申报 / FAIL 时为空 |
| NOT_LISTED 自动验证关闭（DB+纯字典） | PASS（开发侧） | test_b06r3p2_not_listed_auto_verification_closed |
| 无独立前期基准保持待裁决（基金/股票） | PASS（开发侧） | test_b06r3p2_no_independent_prior_stays_pending |
| 异源/未来/同刻冲突/价格百分比不一致前期 | PASS（开发侧） | 同上 |
| ETF 独立前期收盘可解释 | PASS（开发侧） | test_b06r3p2_etf_prior_close_baseline |
| 脚本节点清单与计数（92） | PASS（开发侧） | test_b06r3p2_script_nodes_include_r3p2_and_count |
| 专项测试 | 92 passed | 证据包 specialized.log / JUnit |
| 完整后端测试 | 658 passed | 单次完整运行，证据包 full.log/JUnit |
| 冻结规范 | 6/6 | test_b06_frozen_spec_unchanged |
| Alembic Head | 0025_quant2_d02b06_quality 单 head | 无新迁移 |
| Docker PostgreSQL | NOT_RUN | 待所有者 Windows 本地验收 |
| CROSS_SOURCE_VERIFIED_GATE | BLOCKED | 未解除 |
| FORMAL_RESEARCH_GATE | BLOCKED | 未解除 |
