# C14 HKEX 准入审核执行记录（2026-12-26）

Owner 裁决：**批准 HKEX 日历准入，owner 为审核人
（3266492408 ≠ submitted_by claude-dev-agent），formal 恒
false，0033 暂缓，SSE/NASDAQ/NYSE 不动，不解除正式研究/
权重/实盘门禁。** 审核决定为 owner 本人裁决，代理仅按
裁决执行，未自审。执行代码为已核对提交
`9a141a3a0f5db8c745dd72949e31c76026de5b09`。

## 1. 登记/证据现状（防重复）

- 执行前业务库 announcements=2（BSE/SZSE 均 VERIFIED，
  source_document_sha256=NULL），HKEX 未登记、无重复；
  reviews=2、snapshots=2、trading_calendar=730
  （BSE/SZSE 各 365，开 242/闭 123）；funds 30915 /
  nav 308260 / holdings 268 / news 40 / links 97 /
  impacts 0；alembic `0032_quant2_c09_cov`；sync_running=0。
- HKEX 2026 转录（SEHK 通告 CT/075/25，claimed
  publication 2025-06-02）SHA256
  `7097a40e402ee8c769bcd29ec59d12cecd741a21fcb46fcbbaf6ba0984215a88`
  锁定未改：全天休市 14 + 半日市 3（2026-02-16/12-24/
  12-31，分开标注永不合并）。官方 PDF 单次低频下载
  ACCESS_DENIED（Akamai，2026-12-26），原件未取得、未
  绕过，`source_document_sha256=NULL`，available_at 首次
  观察/审核时点不倒填。

## 2. PC Docker 验收（候选 9a141a3）

独立 clone（`lianghua-b5b6-final-review-20261224-170954`，
干净后 ff 更新至 9a141a3，未在业务 Compose 目录
checkout）SSH 实机：W1 entry PASS（selftest 34/34、
static 52/52、preflight 347 节点），Docker PG **347
passed**（JUnit tests=347 failures=0 errors=0 skipped=0，
`D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`，DOCKER_EXIT=0）；
manifest SHA256
`c7a62ccba440ba1ae848d16715f5756a639c39d55dd18d6963634aea882b259f`，
JUnit SHA256
`4aa65554be2200e7eb1907017949b4da4477344656214ee5946d34b89a234ba6`。
失败史保留：首次 SSH 因缺用户名被拒（root 默认用户），
改 owner 用户名后通；scp 下载方向中文用户名解析失败，
改 SSH+Base64 拉取 JSON，内容长度逐份核对一致。

## 3. 业务库登记+审核（one-off 容器）

- 镜像 `lianghua-hkex-api:9a141a3`
  （`sha256:0f18331167f362b8c342fafee657d1621daa503a9fdcab5b307b796dbfd6a875`，
  由候选 clone backend 构建）；临时开关仅 `QUANT2_ENABLED` +
  `QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED`，审核名单仅
  review 为 owner `3266492408`（分离校验服务层生效）。
  运行 api 未重启（StartedAt 前后一致），每步前后复核
  23 开关全 false、审核名单空、health ok、quant2
  status 404。身份锁定 db=`private_fund_manager`
  user=`pfm` alembic=`0032_quant2_c09_cov`，sync_running=0。
- dry-run `DRY_RUN_WOULD_REGISTER`（零写入）→ register
  `REGISTERED_PENDING`（pk
  `7bba61b6-b602-4eb1-a1e8-570f5e575895`）→ review
  `VERIFIED_INGESTED` → rerun `ALREADY_DECIDED`（幂等
  零写入）→ status 复核。
- verified_by=`3266492408`，
  verified_at=`2026-12-26T05:53:11.589530+00:00`，
  method=`MANUAL_STRUCTURED_TRANSCRIPTION_REVIEW`（转录
  一致性，非原件认证；evidence 仍
  `STRUCTURED_TRANSCRIPTION`，`source_document_sha256=NULL`，
  structured_payload_sha256
  `e94cd72f1dfe8a1fc40390aff10b92a5668c47933959255586380183262a6fe9`）。
- ingest 全年 365 行：open 247（含半日市 3）/ closed 118
  （周末 104 + 全天休市 14）。snapshot
  `83926146-9f8b-4c59-b30f-53543e66bb7c`，
  source=`hkex_official_notice_transcription`（未注册转录
  源，刻意不用已注册 `hkex_official_notice`：无原件字节的
  转录一致性审核不得 formal 化），authority=`UNKNOWN`、
  verification=`PENDING`、quality=`WARNING`，
  `formal_use_allowed=false`，
  admission_reasons=`[source_not_registered_verified_official]`，
  available_at=verified_at（不倒填）。
- 半日市口径实测（review 事务内 + status 复核）：
  2026-02-16/12-24/12-31 均为 is_open=true、
  session_type=`HALF_DAY`；`build_trading_calendar`
  （hk_stock、非权威 PIT）下 2026-02-16
  exchange_session_close=effective_cutoff=`12:00`
  Asia/Hong_Kong，全日 2026-02-13 为 `16:00`，
  authority=`UNKNOWN`、formal=false。
- 计数：announcements 2→3、reviews 2→3、snapshots 2→3、
  trading_calendar 730→1095（HKEX 365，开 247/闭 118/
  半日 3）；funds 30915 / nav 308260 / holdings 268 /
  news 40 / links 97 / impacts 0 全程不变。

## 4. 门禁（不变）

`AUTHORITATIVE_CALENDAR=UNKNOWN`（SSE 2026 官方原文仍
未取得 BLOCKED_OFFICIAL_NOT_RETRIEVED；NASDAQ/NYSE
BLOCKED_SCHEMA，0033 暂缓；BSE/SZSE/HKEX 均为转录
一致性 VERIFIED_INGESTED、源未注册 formal 化）；formal
研究 / B6 / A03 / live BLOCKED；权重 0；不合并 main；
业务库 0032；运行 api 仍为此前部署代码（开关全关，
本次未部署新代码）。

## 5. 执行材料

本目录：`hkex_review_execute.py`、`compose.review.yml`、
`run-review.ps1` 与五份 JSON 结果（dry-run/register/
review/rerun/status），哈希见 `SHA256SUMS`。PC 执行目录
`C:\Users\Public\pfm-hkex-20261226` 原件留存。

## 6. 后续不受阻塞任务：announcement_audit formal 口径修复

- 问题：`announcement_audit()` 以已注册源 id +
  OFFICIAL_VERIFIED 假设计算 formal，SZSE/HKEX VERIFIED
  转录（实际 snapshot UNKNOWN/PENDING/formal false）会报
  true，与 snapshot/PIT 行不一致。
- 修复（`28c105774f7c88ff2503e1e5bb2b7fc2ba254a18`）：
  formal 由实际 linked snapshot 逐个经
  `authority_admission` 判定（源/authority/verification/
  quality/证据哈希/available_at 全核）；无 snapshot 或
  转录源 snapshot 恒 false 并给出
  `formal_admission_reasons` + `ingested_snapshots` 明细；
  空 raw_payload 的 legacy 行不得凭源名 formal。
  回归节点
  `test_announcement_audit_formal_derived_from_actual_snapshot`
  （HKEX/SZSE 转录 false、无 snapshot false、注册源
  OFFICIAL_VERIFIED true 正对照、空 payload false；
  旧代码下该节点实测 FAIL）。Docker 节点 347→348 全同步。
- 失败史保留：首跑 Docker 348（run
  20261226140119-949658）因 348 节点拼 host argv 超
  Windows 命令行上限，`STEP FAILED TO START: required
  D02-B-C01 tests ... filename or extension is too long`，
  DOCKER_EXIT=1（业务库未触碰、清理完成）。根因修复
  （`7235fb09bfbaecf67bb34eade67c2ae0df819d9d`）：节点改经
  `required_nodes.txt` 文件传入容器 helper
  `run_required_pytest.py` 读取（与 check_junit 同一文件，
  空/重复 fail-closed），host argv 不再随节点数增长。
- 重跑 PC 实机：W1 entry PASS，Docker PG **348 passed**
  （`required_nodes_from_file=348`，JUnit tests=348
  failures=0 errors=0 skipped=0，DOCKER_EXIT=0）；
  manifest SHA256
  `122fba61e125bc805db60287b3b8802b9f69f47bb1ded29299d56a856fb4e536`，
  JUnit SHA256
  `d21fe9dffaef0a0aa6ffde7d4d17ae7d4b0c0aa99bde9d31e5e150c78ae88279`。
  本修复未部署到运行 api（开关全关、代码未上线），
  门禁不变。
