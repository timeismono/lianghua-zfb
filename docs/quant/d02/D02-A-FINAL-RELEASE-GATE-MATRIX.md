# D02-A-FINAL 发布门禁矩阵

| 门禁 | 状态 | 证据 |
|---|---|---|
| ENGINEERING_GATE | PASS | backend 316 passed（开发环境） |
| DOCKER_POSTGRESQL_GATE | PASS | 所有者 PC Docker PG 16.16，Run 20261218104541-376255，27/27，JUnit problems=[] |
| MIGRATION_GATE | PASS | 单 head 0018；0015↔0018 隔离往返；alembic check 无差异；非空降级阻断已测 |
| PIT_GATE | PASS | 严格 < cutoff、A/B 与 C 假设分离、冲突隔离、案例 C/D/H/I |
| IDENTITY_VERSION_GATE | PASS | 长度前缀编码、A→B→A 保留、修订不继承 available_at |
| CONSTRAINT_GATE | PASS | GiST exclusion/partial unique/btree_gist 真实 Docker 验证 |
| EVIDENCE_INTEGRITY_GATE | PASS | Manifest/JUnit/脚本 SHA256 固化；分红完整性五态外部证据 |
| FROZEN_SPEC_GATE | PASS | A02 六文件 6/6 |
| DATA_COVERAGE_GATE | PARTIAL | 六只真实样本，50/20 门槛未达，不以工程通过代替 |
| SURVIVORSHIP_GATE | BLOCKED | SURVIVORSHIP_BIAS_UNRESOLVED |
| COST_DATA_GATE | PARTIAL | COST_DATA_INCOMPLETE 范围保留 |
| OWNER_ACCEPTANCE_GATE | PASS（仅 D02-A 技术封版） | 负责人 2026-12-18 批准；不含研究许可扩大/业务库升级/合并 main |
| A03_ML_GATE | BLOCKED | 未批准 |
