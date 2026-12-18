# D02-B05-R3 验收矩阵

实现候选 `6f66005ad628e056cc103b2b41f4a33ef9720a28`；
R2 基线 `64147dbf0815aedb26be5cf3690db32a48c05cc3` /
验收锁定 `c7f2353d4ef435a2643aef64a2531d5a0067b6e5`；
迁移 head `0024_quant2_d02b05_xsrc`；
脚本 LF SHA256
`d1d13a8e03beed3f49c6b29f3b49de9c822d9a74f9a11dbc4b27db25da539741`。

| 项目 | 状态 | 证据 |
|---|---|---|
| 明确不同 logical_event_id 禁止合并 | PASS（开发侧） | R3 专项节点 1/2 |
| 弱键（公告日期+子类型）不作修订证明 | PASS（开发侧） | R3 专项节点 5；union-find 已删除 |
| 无身份行不桥接明确身份 | PASS（开发侧） | R3 专项节点 3 |
| 身份不确定独立保留且禁 VERIFIED | PASS（开发侧） | R3 专项节点 3/5 |
| 同一明确事件 A→B→A 修订复现 | PASS（开发侧） | R3 节点 4；R2 修订节点保留 |
| 入库/PIT/聚合身份策略一致 | PASS（开发侧） | 三函数同策略，专项覆盖 |
| 全量后端 566（560 保留 + 6 新增） | PASS（开发侧） | JUnit 566/0/0/0，节点 diff 删除 0 |
| B05 专项 92（86 保留 + 6 新增） | PASS（开发侧） | JUnit 92/0/0/0 |
| Schema contract 60 项 | PASS（开发侧） | contracts 节点，嵌入式 PG |
| 冻结规范 blob 原始 SHA256 6/6 | PASS（开发侧） | frozen-blob-sha256.txt |
| Alembic 往返 + check | PASS（开发侧） | 隔离 SQLite 日志 |
| 历史 migration 未改 / 容差未放宽 | PASS | diff 范围核对 |
| WINDOWS_PREFLIGHT | NOT_RUN | 待所有者本地执行 |
| DOCKER_POSTGRESQL | NOT_RUN | 待所有者本地执行 |
| OWNER_ACCEPTANCE | BLOCKED | 待独立审查与本地验收 |
| CROSS_SOURCE_VERIFIED_GATE | BLOCKED | 真实 VERIFIED 样本仍为 0 |
| FORMAL_RESEARCH_GATE | BLOCKED | 未解除 |
| 实盘交易能力 | BLOCKED | 无新增 |

完成后停止开发，进入所有者 Windows Docker PostgreSQL
验收审批；不封存 B05、不进入 B06、不合并 main。
