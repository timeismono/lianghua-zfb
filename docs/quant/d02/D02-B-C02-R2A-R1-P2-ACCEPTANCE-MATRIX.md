# D02-B-C02-R2a-R1-P2 验收矩阵

| 项 | 状态 | 证据 |
|---|---|---|
| P1-01 来源分类/官方绑定/六状态 | 开发侧 PASS | r2ar1p2 节点 1 |
| P1-02 可信服务端时间/声明分离 | 开发侧 PASS | 节点 2 |
| P1-03 身份运行时类型/规范化分离 | 开发侧 PASS | 节点 3 |
| P1-04 重放语义校验/隔离/旧记录 | 开发侧 PASS | 节点 4–5 |
| P1-05 可写句柄 fsync/Windows 边界 | 代码+静态 PASS；Windows 实测 NOT_RUN | 节点 6 |
| P1-06 PS 13 场景/静态检查/exec 目标 | 合同 PASS；PS5.1 实跑 NOT_RUN | 节点 7 + 自测脚本 |
| 文档合同六文件/旧表述删除 | PASS | 节点 8 + 架构文档 |
| 原 763 测试保留 | 单轮全量 769/771，2 项 B05 日期滚动既存失败（基线同败） | JUnit |
| Docker 必测 197→205 | NOT_RUN | required-nodes 清单 |
| 业务库审计 | NOT_RUN | 待所有者 PC |
| 387,768 资产 | NOT_ACCESSIBLE | 不判丢失/恢复 |
| 正式研究/跨源/实盘 | BLOCKED | 门禁不变 |
| 日历权威 | UNKNOWN | 门禁不变 |

复审通过后所有者 PC：先 PS5.1 自测（假 docker），再
Docker preflight，再完整 Docker 验收；业务库只读核验
单独执行。不要 docker compose up。
