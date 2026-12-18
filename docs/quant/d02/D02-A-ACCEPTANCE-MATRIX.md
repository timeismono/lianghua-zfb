# D02-A 验收矩阵

| 门禁 | 结果 | 证据 |
|---|---|---|
| ENGINEERING_GATE | PASS | A1–A8 落实，API 开关默认关，写接口登录+CSRF |
| SCD_CONSTRAINT_GATE | PASS（嵌入式 PG） | 重叠拒绝/partial unique/并发单当前版；exclusion 路径待 Docker |
| PIT_GATE | PASS | 案例 C/D/H/I 适用域，严格 < cutoff，生产/假设分离 |
| MIGRATION_GATE | PASS | 0016 单 head，升降升，alembic check 无差异 |
| REGRESSION_GATE | PASS | backend 290 passed（基线 277+13），EXIT=0 |
| FROZEN_DOCS_GATE | PASS | A02 六文件 SHA256 6/6 全等 |
| DATA_COVERAGE_GATE | PARTIAL | 小样本 6 只合格主体 1–2/类，目标 50/20 未达 |
| SURVIVORSHIP_GATE | BLOCKED | 无清盘全集源，标记保留 |
| DOCKER_POSTGRESQL_GATE | BLOCKED / NOT_RUN | 脚本交付，待所有者 PC 实跑 |
| OWNER_ACCEPTANCE_GATE | BLOCKED | 待 D02-A 整体审核 |

限制：业务库未升级 0016、未批量写入；正式逐基金开放日待 R1/R2；
经理/规模 8 季度前禁历史因子；A03/ML 仍受数据门禁，未启动
D02-B/C。
