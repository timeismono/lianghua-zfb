# D02-B05-R1 验收矩阵

实现候选 `01a49dc35fc9e6798004720f55cdb1dc5f3e8b64`；
迁移 head `0024_quant2_d02b05_xsrc`；
脚本 LF SHA256
`ef3d5d109a0d11ddb8c5a3ae91414f82015c1d13043c16b1fa4e1464754ab420`。

| # | 整改项 | 开发侧证据 | 状态 |
|---|---|---|---|
| 1 | 全量回归失败（UTC/上海业务日期） | B04+B05 双基线复现日志；确定性时钟；跨日边界测试；全量 543/0/0/0，原 519 保留 | PASS（开发侧） |
| 2 | 数值精度与容差 | 精度证据制、界上限、EXACT/WITHIN/ROUNDING/CONFLICT 严格区分；10.00/10.40 与恶意声明用例 | PASS（开发侧） |
| 3 | 因子阶跃与历史证据链 | 前序严格早于、版本冲突阻断、四记录口径检查与绑定、历史全 A、B04 FAIL 阻断、300750 FAIL 保留 | PASS（开发侧） |
| 4 | PIT 替代与治理链 | 统一谓词、supersedes 全校验、治理绑定候选严格时间、审计/当前分开统计 | PASS（开发侧） |
| 5 | 独立性与数据口径 | 领域/上游/版本绑定、跨领域不授予、同刻冲突 fail-closed、不复权隔离、公司行为币种/状态/组成/配股 | PASS（开发侧） |
| 6 | 验收基础设施 | 专项 69（45 保留+24 R1）、schema contract 60、SQL 模板含 CREATE DATABASE 真实 PG 执行、冻结 blob 6/6、Alembic 往返 | PASS（开发侧，嵌入式 PG） |
| 7 | Windows Docker PG 验收 | 所有者 PC 运行 `D02-B05-Docker-PG-Acceptance.ps1` | NOT_RUN |
| 8 | 所有者本地验收 | 待独立审查与本地验收 | BLOCKED |
| 9 | 真实数据 VERIFIED 样本 | 小样本 VERIFIED=0，未制造样本 | BLOCKED（门禁保持） |
| 10 | CROSS_SOURCE_VERIFIED_GATE | — | BLOCKED |
| 11 | FORMAL_RESEARCH_GATE | — | BLOCKED |
| 12 | 实盘交易能力 | 无交易路径 | BLOCKED |
| 13 | B05 封存 / B06 / 合并 main | 未批准 | 未执行 |

停止开发，等待独立审查及用户本地验收。
严禁提前宣称用户本地 Windows Docker 验收通过。
