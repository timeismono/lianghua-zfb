# Restic 真实备份恢复验证 · 2026-12-16

环境：所有者 Windows PC 隔离目录 `lianghua-quant-review`（独立 Compose 项目、隔离数据库），分支 `feature/q00-q03`。全程未覆盖隔离主库、未触碰现有/生产数据库、未删除任何备份、未做生产切换。备份口令与数据库密码均未写入本报告或 Git。

## 结论

**真实备份恢复验证 PASS（隔离环境）。** Q02/Q03 仍为 CONDITIONAL_PASS 不变（Qlib 未跑赢零收益基线、Chronos 精度待未来实际值）；合并 main、对现有库启用量化、Q04 仍待所有者批准。

## 1. 备份仓库初始化

隔离目录此前未初始化备份仓库。所有者运行 `scripts/p01-backup-init.ps1` 初始化加密 restic 仓库：

- 仓库 ID：`42cae9949a`
- 口令 ≥32 位，存于 `.secrets/restic-password`（本机明文密钥文件、NTFS ACL 限制，未入 Git）；丢失口令将无法解密备份，需离线另存。

## 2. 真实备份

所有者运行 `scripts/p01-backup.ps1`（pg_dump custom archive 流式进入加密 restic 仓库，宿主机不落明文 dump），成功：

- 快照 ID：`5ae8ba22`
- 时间：2026-12-16 09:50:57 CST
- 大小：137.207 KiB
- Manifest tags：`schema=0004_quant, users=1, accounts=0, funds=1, quotes=1276, holdings=0, quant_model_versions=2, quant_jobs=4, quant_forecasts=60, benchmark_observations=0`
- 备份后 `restic check`：no errors were found

## 3. 恢复验证（restore-verify）

运行 backup 服务 `restore-verify latest true`：

- 仓库完整性检查（`restic check --read-data-subset=10%`）：no errors were found
- 恢复目标：同 PostgreSQL 实例内的隔离库 `pfm_restore_verify_20261216015137_1`（新建隔离库，未覆盖隔离主库或现有库；`true` 表示验证后保留该隔离库供 API 读取验证）
- 结果：`RESTORE_VERIFY_PASS manifest=verified schema=0004_quant users=1 accounts=0 funds=1 elapsed_seconds=2`
- 校验内容：恢复库 Alembic 版本与 manifest `schema=0004_quant` 一致；核心表齐全；`0004_quant` 四表（quant_model_versions / quant_jobs / quant_forecasts / benchmark_observations）齐全；manifest 计数逐项核对（users/accounts/funds、quotes=1276、holdings=0、量化四表计数）与恢复库实际行数零差异。

## 4. API 读取验证

在 api 容器内以 uvicorn 线程启动应用并将连接指向恢复库 `pfm_restore_verify_20261216015137_1`，实测：

- `HEALTH 200 {'status': 'ok'}`
- `LOGIN 200`
- `FUNDS 200 count=1`
- `FORECASTS 200 count=20`（最新任务 20 步预测）

## 5. RTO / RPO 实测

- **RTO 实测：2 秒**（恢复 + 全部校验，`elapsed_seconds=2`）。注意这是 137 KiB 小库的实测值，不代表大库恢复时间；数据量增长后需重新测量。
- **RPO 实测：本次快照包含备份时刻全部数据**，恢复结果与 manifest 零差异，即对该快照而言无数据丢失。但当前仅有单个手动快照、隔离环境未装定时备份计划，实际 RPO 上界取决于备份频率；生产启用前需安装定时备份计划并另行评估 RPO，不能以本次单快照推断生产 RPO。

## 6. 异常与备注

- 初始化首次尝试因口令不足 32 位被脚本拒绝，重设后成功；无其他异常。
- 恢复验证隔离库 `pfm_restore_verify_20261216015137_1` 按 `keep=true` 保留在隔离实例中，可由所有者手动删除；隔离主库与现有库均未修改。
