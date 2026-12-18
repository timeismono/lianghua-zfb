# D02-B05-R2 验收矩阵

实现候选 `64147dbf0815aedb26be5cf3690db32a48c05cc3`；
迁移 head `0024_quant2_d02b05_xsrc`；
脚本 LF SHA256
`2f9a57b06a03a17edce17c9841447e16063664202149ce3fde63e23eee2e3ce7`。

| # | 整改项 | 开发侧证据 | 状态 |
|---|---|---|---|
| 1 | 完整绑定记录 PIT 校验 | manifest 绑定全部参与记录；共享校验覆盖写入/读取/supersedes/治理/覆盖；次级晚于 cutoff、绑定缺失、版本哈希错配、伪造替代回归 fail-closed | PASS（开发侧） |
| 2 | 公司行为历史修订 | 先逻辑身份选最新再筛 ex_date；A→B、B→A、取消、同刻冲突各 cutoff 回归；子类型/币种/公告语义口径 | PASS（开发侧） |
| 3 | B04/B05 历史时点隔离 | 同 cutoff 查 B04 历史状态；当前 FAIL 仅 safety gate；300750 FAIL 保留、容差未放宽、七维不绕过 | PASS（开发侧） |
| 4 | 全量与专项回归 | 全量 560/0/0/0（原 543 保留，删除 0）；专项 86（原 69 保留 + R2 17） | PASS（开发侧） |
| 5 | Schema/SQL/冻结/Alembic | contract 60 原样；SQL 模板含 CREATE DATABASE 真实 PG 执行；冻结 blob 6/6；Alembic 往返与非空降级保护 | PASS（开发侧，嵌入式 PG） |
| 6 | Windows Docker PG 验收 | 所有者 PC 运行 `D02-B05-Docker-PG-Acceptance.ps1`（86 节点） | NOT_RUN |
| 7 | 所有者本地验收 | 待独立审查与本地验收 | BLOCKED |
| 8 | 真实数据 VERIFIED 样本 | 小样本 VERIFIED=0，未制造样本 | BLOCKED（门禁保持） |
| 9 | CROSS_SOURCE_VERIFIED_GATE | — | BLOCKED |
| 10 | FORMAL_RESEARCH_GATE | — | BLOCKED |
| 11 | 实盘交易能力 | 无交易路径 | BLOCKED |
| 12 | B05 封存 / B06 / 合并 main | 未批准 | 未执行 |

停止开发，等待独立审查及用户本地验收。
严禁提前宣称用户本地 Windows Docker 验收通过。
