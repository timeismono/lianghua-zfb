# D02-A-R1 验收矩阵

| 门禁 | 结果 | 证据 |
|---|---|---|
| ENGINEERING_GATE | PASS | P0-01..P0-05、P1-01 代码修复；迁移 0017 单 head |
| IDENTITY_VERSION_GATE | PASS | 长度前缀身份逐域、往返/碰撞对/多版本测试 |
| PIT_GATE | PASS | 案例 C/D/H/I、跨源冲突隔离、假设 C 级披露、严格 cutoff |
| CONCURRENCY_GATE | PASS（嵌入式 PG） | 并发单当前、重叠拒绝、回滚无残留；Docker 待 PC |
| DATA_COVERAGE_GATE | PARTIAL | 六只 20,709 条已采集证据；目标 50/20 未达，不宣称通过 |
| SURVIVORSHIP_GATE | BLOCKED | SURVIVORSHIP_BIAS_UNRESOLVED 保留，无历史清盘全集源 |
| DOCKER_POSTGRESQL_GATE | BLOCKED / NOT_RUN | 脚本重做完成，VM 无 Docker/PS，待所有者 PC |
| OWNER_ACCEPTANCE_GATE | BLOCKED | 待独立审核及所有者 Docker PG 验收 |

限制披露：嵌入式 PG trigger 替代不等于 exclusion 正式路径通过；
真实业务数据库未升级 0016/0017；历史净值 available 为观察/假设级，
生产 PIT 历史截面在补采时点前不可用；A03/D02-B/C/ML 未批准。
