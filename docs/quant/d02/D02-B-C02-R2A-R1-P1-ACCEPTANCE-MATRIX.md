# D02-B-C02-R2a-R1-P1 验收矩阵

| 项 | 状态 | 证据 |
|---|---|---|
| P0-01 索引八场景恢复 | 开发侧 PASS | r2ar1p1 节点 1–3 |
| P0-02 业务库身份锁定无 fallback | 代码+静态节点 PASS；PC 实测 NOT_RUN | 脚本+节点 10 |
| P0-03 $matches 消除+JSON 标签 | PASS（静态）；PS5.1 自测 NOT_RUN | 节点 10+自测脚本 |
| P1-01 可信审核+五状态 | 开发侧 PASS | 节点 4–5 |
| P1-02 可信边界文档 | PARTIAL（诚实标注） | 架构/迁移设计修订 |
| P1-03 跨进程单写者 | 开发侧 PASS | 节点 6–9 |
| P1-04 七状态无无条件 DONE | 代码 PASS；PC 实测 NOT_RUN | 脚本 |
| 原 753 测试保留 | 见 TEST-REPORT 单轮全量 | JUnit |
| Docker 必测 187→197 | NOT_RUN | required-nodes 清单 |
| 业务库审计 | NOT_RUN | 待所有者 PC |
| 387,768 资产 | NOT_ACCESSIBLE | 不判丢失/恢复 |
| 正式研究/跨源/实盘 | BLOCKED | 门禁不变 |
| 日历权威 | UNKNOWN | 门禁不变 |

复审通过后所有者 PC：先跑 PS5.1 自测（假 docker，不触
真实容器），再按 TEST-REPORT 命令跑 Docker 验收；业务库
只读核验单独执行并回传 BUSINESS_DB_AUDIT_STATUS 行。
