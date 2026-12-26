# C16 SSE 准入审核+归档执行记录（2026-12-26）

Owner 裁决：**批准 SSE 日历准入审核，owner 为审核人
（3266492408 ≠ submitted_by claude-dev-agent），formal 默认
false、不单独 formal 化，0033 暂缓，NASDAQ/NYSE 仍
BLOCKED_SCHEMA，不合并 main，开关全关。** 审核决定为 owner
本人裁决，代理仅按裁决执行，未自审。执行基线 HEAD
`2a458b87958811f95b59ab465c195a46a34a621c`（后端自
`df8707c` 未变，镜像复用 C15 已核镜像）。

## 1. 登记/证据现状（防重复）

- SSE 已登记 PENDING（C15）：pk
  `0deb736b-e612-4ff9-b9fc-8e39a22fa070`，上证公告
  〔2025〕45号，evidence_type=`ORIGINAL_DOCUMENT`，
  `source_document_sha256=8adf4e5e2c283c886c169bc95f89b23a25c82f8e74bb94520d7e308a5723959d`，
  submitted_by=`claude-dev-agent`，显式休市 39 日，
  全年 242 开/123 闭。structured_payload_sha256
  `03beac36d8771c499740652b32e4b3bab23248e22c93934a3a236436f711b03f`；
  本目录脚本 `build_payload` 与 C15 逐字一致（转录+原件
  双路解析三方对账），本地复算 content 哈希与已登记一致。
- 执行前计数：announcements=4（BSE/SZSE/HKEX VERIFIED、
  SSE PENDING）、reviews=3、snapshots=3、
  trading_calendar=1095（BSE/SZSE/HKEX 各 365，SSE 0）；
  funds 30915 / nav 308260 / holdings 268 / news 40 /
  links 97 / impacts 0；alembic `0032_quant2_c09_cov`；
  sync_running=0。

## 2. 业务库审核（one-off 容器，运行 api 未重启）

- 镜像 `lianghua-sse-api:df8707c`
  （`sha256:fdcd05f64a381f8009e2c0323929366beaae0995bebf3601b244fdcd592b6c07`，
  PC 实机 ID 前缀与 C15 记录一致）；临时开关仅
  `QUANT2_ENABLED` + `QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED`
  （其余 21 关），审核名单仅 review 模式为 owner
  `3266492408`（dry-run/status 为空，服务层分离校验
  fail-closed）。每步前后复核运行 api 23 开关全 false、
  审核名单空、health ok、quant2 status 404、StartedAt
  `2026-12-26T04:32:41.332798125Z` 全程不变。身份锁定
  db=`private_fund_manager` user=`pfm`
  alembic=`0032_quant2_c09_cov`，sync_running=0。
  证据文件经 git blob 二进制导出后 Base64 传输，PC 端
  SHA256 与锁定值逐份一致（转录 a45fa4a2…、原件
  8adf4e5e…、脚本 44b7fee2…）。
- dry-run `DRY_RUN_WOULD_REVIEW`（零写入）→ review
  **`VERIFIED_INGESTED`** → review 再跑 `ALREADY_DECIDED`
  （幂等零写入）→ status 复核，四步 exit 均为 0。
- verified_by=`3266492408`，
  verified_at=`2026-12-26T06:47:41.699659+00:00`，
  method=`MANUAL_ORIGINAL_DOCUMENT_REVIEW`（原件审核，
  与转录型三市场不同）；evidence 仍 `ORIGINAL_DOCUMENT`，
  原件哈希不变。
- ingest 全年 365 行：open 242 / closed 123。snapshot
  `77459866-94ff-44bf-8369-9118259d0111`，
  source=`sse_official_notice_transcription`（未注册源，
  与 SZSE 同理：虽有原件，formal 化须单独裁决，本次
  不做；已注册 `sse_official_notice` 刻意不用），
  calendar_basis=`sse_official_notice_2026`，
  authority=`UNKNOWN`、verification=`PENDING`、
  quality=`WARNING`，`formal_use_allowed=false`，
  admission_reasons=`[source_not_registered_verified_official]`，
  available_at=verified_at（不倒填至公告日 2025-12-22）。
- 跨市场逐日对账（review 事务内 + status 复核）：
  SSE vs BSE joined 365 / is_open diff=0；SSE vs SZSE
  joined 365 / diff=0（仅佐证，不证明数据源独立性）。
- 计数：announcements 4→4（不变）、reviews 3→4、
  snapshots 3→4、trading_calendar 1095→1460
  （SSE 365，开 242/闭 123）；funds 30915 / nav 308260 /
  holdings 268 / news 40 / links 97 / impacts 0 全程不变。

## 3. 门禁评估（四市场齐 ≠ 权威 formal）

SSE/SZSE/BSE/HKEX 2026 日历现已齐（各 365 行，
VERIFIED_INGESTED），但 `AUTHORITATIVE_CALENDAR` 维持
**UNKNOWN**，不升级，理由：① 四市场 snapshot 均为
UNKNOWN/PENDING/WARNING、formal_use_allowed=false
（源未注册 formal 化，SSE formal 化须 owner 单独裁决）；
② NASDAQ/NYSE 仍 BLOCKED_SCHEMA，0033 暂缓中。
formal 研究 / CROSS_SOURCE_VERIFIED / A03 / live 仍
BLOCKED，权重 0；不合并 main；业务库 0032；运行 api
未部署新代码、开关全关。

## 4. 后续不受阻塞任务：387,768 资产 PC 侧定位复核

此前盘点仅覆盖 VM 与仓库（2026-12-24，B7 文档明示
资产可能在 owner PC）。本轮 PC 只读清单（不读文件内容、
不启停容器）：Docker 卷仅 `lianghua-s023_postgres_data`、
`lianghua-quant-review_postgres_data` 及两个
node_modules 卷；`C:\Users\Public\lianghua-backups` 仅
已知 0011 备份 `pfm-business-0011-20261225-184308.dump`
（621,984 字节，2026-12-25）；Public 深度≤3 内无
>1MiB 的 dump/backup/sql/sqlite/db/parquet 文件，
深度≤4 内无 `PG_VERSION`。结论：PC Public 范围内无
387,768 候选，状态继续 **NOT_ACCESSIBLE**（不判丢失、
不判可恢复）。范围限制如实保留：未扫全盘/D 盘/用户
文档目录，旧 VM 快照与临时目录仍不可见；即使将来
找到，available_at 全 NULL 仍须先做 PIT 治理。

## 5. 执行材料

本目录：`sse_review_execute.py`、`compose.review.yml`、
`run-review.ps1` 与四份 JSON 结果（dry-run/review/
rerun/status），哈希见 `SHA256SUMS`。PC 执行目录
`C:\Users\Public\pfm-sse-review-20261226` 原件留存。
失败史：首探 SSH 用户名误用 3266492408 被拒，改 owner
中文用户名后通（业务库未触碰）；其余步骤无失败。
