# D02-B-C01 验收矩阵

| 项 | 状态 | 证据 |
|---|---|---|
| RESEARCH_CHAIN_ENFORCEMENT | PASS（待所有者验收） | 本报告 + 112 节点 Docker 脚本待实跑 |
| FORMAL_RESEARCH | BLOCKED | gate 全局状态 + 反例 1/6/7/13 |
| CROSS_SOURCE_VERIFIED | BLOCKED | 未解除，VERIFIED 仍 0 |
| FACTOR_HISTORICAL_PIT | BLOCKED | legacy panel/因子链硬阻断 |
| A03_ML | BLOCKED | 未进 A03，未训练 |
| LIVE_TRADING | BLOCKED | 无实盘代码路径变更 |
| AUTHORITATIVE_CALENDAR | UNKNOWN | 未变 |
| DATA_COVERAGE | PARTIAL | 未变，采集预算 0 |
| SCHEMA_CONTRACT | 继承 B06 29 条对象契约于验收脚本 | 脚本静态核对，Docker NOT_RUN |
| SQL_EXECUTION_CONSISTENCY | 继承 B06 SQL templates 机制 | 同上 |
| FROZEN_BINARY_INTEGRITY | A02 六文件 raw SHA256 6/6；脚本二进制提取+只读挂载 | 开发环境哈希核对 PASS |
| WINDOWS_PREFLIGHT | 脚本含 PreflightOnly + PS 5.1 语法自检 | NOT_RUN（待所有者 PC） |
| EVIDENCE_AND_CLEANUP | 证据包 zip + SHA256SUMS；脚本清理反向验证 | 证据包见交付 |
| Alembic head | 0025_quant2_d02b06_quality 单 head，无迁移 | alembic heads 实测 |
| 全量后端 | 678 节点开发环境全过（650+23+5，环境失败日志保留） | TEST-REPORT |
| 前端 build | PASS | npm run build |
| Docker PG 验收 | NOT_RUN | 待所有者 PS 5.1 实跑，marker D02BC01_DOCKER_POSTGRESQL_ACCEPTANCE_PASS |

停在审计验收：不自封、不进入 C02/A03、不合并 main、不改业务库。
