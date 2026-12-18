# D02-B04-R3 Acceptance Matrix（正式封版后）

R3 Candidate `e8d6c341fed68d046ce6237d4d4ed19566968b71`；
封版报告 D02-B04-FINAL-REPORT.md；tag `d02-b04-final`。

| Gate | State | Evidence |
|---|---|---|
| FROZEN_BLOB_INTEGRITY | PASS | locked-commit blob raw SHA256 6/6 = freeze record（封版时重算） |
| FROZEN_WORKTREE_CRLF_RULE | PASS | LF/CRLF accepted, tamper blocked (R3 tests)；所有者 Run 20261218231637-306633 通过 |
| FROZEN_MANIFEST_CONSISTENCY | PASS | manifest = freeze = controlled copy; tamper detected；Manifest/JUnit Integrity PASS（所有者终端报告，未归档原始文件） |
| FROZEN_CONTROLLED_MOUNT | PASS | only frozen-ctx mounted ro; work tree never mounted |
| FROZEN_CLEANUP | PASS | cleanup list + absence verify; failure blocks PASS；所有者隔离资源及 frozen-ctx 清理通过 |
| ENGINEERING | PASS | backend 474（开发侧）, fixed nodes 48 |
| LOCAL_EVIDENCE | PASS | 开发侧 Backend 474、冻结 blob 6/6、脚本 LF SHA256 9d7eb005…cc6d 与所有者一致 |
| MIGRATION | PASS (unchanged) | head 0023_quant2_d02b04_corp_action, no seal migration change |
| SCHEMA_CONTRACT | PASS | 数据库结构契约 37/37（所有者 Run） |
| PIT / DATA_QUALITY / FORMAL_RESEARCH | unchanged | PARTIAL/BLOCKED/UNKNOWN retained, not relaxed |
| DOCKER_POSTGRESQL | PASS | 所有者隔离 Docker PostgreSQL Run 20261218231637-306633，专项 48/48、JUnit F/E/S=0/0/0、idle-in-transaction=0、清理通过、退出码 0、D02-B04-R3 EVIDENCE VERIFICATION: PASS（所有者终端报告，未归档原始文件） |
| OWNER_ACCEPTANCE | PASS | 负责人 2026-12-18 正式批准 D02-B04 技术封版 |

三次前置失败（脚本错误引用 ix_q2_factor_verify_identity；
R1 PowerShell SQL GROUP BY 聚合错误；R2 Windows CRLF 冻结
哈希不一致）保留记录于 D02-B04-FINAL-REPORT.md，不删除、
不掩盖。No main merge, no large-scale collection, no formal
research, no live trading; business DB untouched. B05 自封版
提交建分支 feature/d02-b05-cross-source-governance。
