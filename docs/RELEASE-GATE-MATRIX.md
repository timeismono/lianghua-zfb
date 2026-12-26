# 发布门禁矩阵（2026-12-26）

总判定：**NOT_READY_FOR_FORMAL_USE**。技术封存不扩大研究
许可；任一 BLOCKED/UNKNOWN 未经证据+所有者批准不得升级；
开关全关、formal_use_allowed=false、main 未合并。

| 门禁 | 状态 | 解除条件（证据，非声明） |
|---|---|---|
| DATA_EVIDENCE | PARTIAL | 各域原件/注册来源准入（异人审核）齐备 |
| HISTORICAL_PIT | PARTIAL | available_at 证据积累；历史永不倒填 |
| FUND_POLICY | PARTIAL | 逐基金 policy 覆盖扩样（预算批准） |
| AUTHORITATIVE_CALENDAR | UNKNOWN | SSE 官方原文取得+SZSE/HKEX 准入+美市 0033 裁决（暂缓中）；现 BSE 仅转录一致性 VERIFIED_INGESTED |
| CROSS_SOURCE_VERIFIED | BLOCKED | 独立第二源谱系证明（现 VERIFIED=0） |
| FORMAL_RESEARCH | BLOCKED | 上述门禁全解+服务层门禁放行（C01 硬阻断无绕过） |
| A03_ML | BLOCKED | A02 五项前置逐项验收+所有者批准 |
| 实盘/自动申赎 | BLOCKED（永久红线） | 不设解除路径；仅模拟/决策辅助 |
| 生产开关 | 全关（23 开关 false、4 白名单空） | 所有者逐项批准；日 NAV 批次为唯一已批准例外（一次性容器临时启用） |
| main 合并 | 未合并（a0da1a2） | 所有者批准 |
| 公开/云部署 | NO_GO | 所有者决策（备案/香港未决） |

## 验收证据口径

- Docker 必测集 346 节点（340 已 PC PASS @7052750 前序；
  C13 +6 节点待协调者 PC 验收，NOT_RUN 不得称 PASS）。
- 业务库已升级 0011→0032（备份+隔离恢复验证，开关全关
  部署；重启须三文件 compose）。
- 失败证据保留（B05 300750、HKEX ACCESS_DENIED、SSE
  未取得），不删除/放宽/改容差制造通过。
