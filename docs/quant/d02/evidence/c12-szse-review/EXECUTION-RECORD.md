# C12 SZSE 准入审核执行记录（2026-12-26）

Owner 裁决：**批准 SZSE 准入审核，owner 为审核人，
formal 恒 false，0033 暂缓，SSE/NASDAQ/NYSE 不动，不解除
正式研究/权重/实盘门禁。** 审核决定为 owner 本人裁决，
代理仅按裁决执行，未自审。

## 1. 官方源修正（前置提交）

- 提交 `971f6a41b760e5b49f082b371de486944b45c7ed` 已推送，
  远程 HEAD 一致。intake MANIFEST 的 SZSE `source_url` 由
  cninfo http PDF 改为官方页
  `https://www.szse.cn/disclosure/notice/t20251222_618087.html`
  （2026-12-26 复核：休市区间与转录逐项一致，39 休市日）；
  cninfo 保留为 `corroborating_source_url`（佐证 provenance，
  非官方域名，`validate_official_url` 拒绝，新增回归节点
  锁定）。转录文件未改，SHA256
  `df3952d606c07839fe7a54480039630f895b1ef761f12ce9d950aa4f3fd5fabf`。
- 落款差异如实记录：cninfo PDF 落款 2025-12-18，官方页
  落款 2025-12-22；`claimed_publication_date=2025-12-22`，
  `available_at` 永不倒填。
- Docker 必测节点 346→347（+1 SZSE 官方域名门），验收 ps1
  清单/计数、W1 注释、5 处静态断言、rehearsal
  `EXPECTED_NODES` 同步。本地 C10 15 节点 + 静态契约 7 节点
  全过。

## 2. PC Docker 验收（候选 971f6a4）

独立 clone（`lianghua-b5b6-final-review-20261224-170954`，
干净后 ff 更新，未在业务 Compose 目录 checkout）SSH 实机：
W1 entry PASS（selftest 34/34、static 52/52、preflight
347 节点），Docker PG **347 passed**（JUnit tests=347
failures=0 errors=0 skipped=0，
`D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`，DOCKER_EXIT=0）；
manifest SHA256
`c7a62ccba440ba1ae848d16715f5756a639c39d55dd18d6963634aea882b259f`，
JUnit SHA256
`905014692e049f71dff51863ca8f664ddf4d6f7194efc71f538d000063c0ad7d`。
失败史保留：业务执行首跑 dry-run 因 PC clone autocrlf 使
转录工作区副本 CRLF 化、哈希不符 fail-closed（零写入）；
改以 git blob 二进制导出后重跑通过。

## 3. 业务库登记+审核（one-off 容器）

- 镜像 `lianghua-szse-api:971f6a4`
  （`sha256:acf449af83f2cd93535cafc79973372c99f9c55f8b870aee48e4794be9bce534`，
  由候选 clone 构建）；临时开关仅 `QUANT2_ENABLED` +
  `QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED`，审核名单仅
  register/dry-run/status 为空、review 为 owner
  `3266492408`（≠ submitted_by `claude-dev-agent`，分离
  校验服务层生效）。运行 api 未重启（StartedAt 前后一致），
  每步前后复核 23 开关全 false、审核名单空、health ok、
  quant2 status 404。身份锁定 db=`private_fund_manager`
  user=`pfm` alembic=`0032_quant2_c09_cov`，sync_running=0。
- dry-run `DRY_RUN_WOULD_REGISTER`（零写入）→ register
  `REGISTERED_PENDING`（pk
  `b57a5004-7c49-4541-85fd-64562171ac4f`）→ review
  `VERIFIED_INGESTED` → rerun `ALREADY_DECIDED`（幂等
  零写入）→ status 复核。
- verified_by=`3266492408`，
  verified_at=`2026-12-26T05:29:34.652931+00:00`，
  method=`MANUAL_STRUCTURED_TRANSCRIPTION_REVIEW`（转录与
  官方页一致性，非原件认证；evidence 仍
  `STRUCTURED_TRANSCRIPTION`，`source_document_sha256=NULL`，
  structured_payload_sha256
  `ea64728412fbe753818bb63e5a3629591e1229cdc6c859e46f016e60e7723523`）。
- ingest 全年 365 行：open 242 / closed 123，与 BSE 逐日
  对照 same_open=365、diff=0（佐证 only，独立性 UNKNOWN）。
  snapshot `362e2838-5e28-4da3-b372-299d044ab5de`，
  source=`szse_official_notice_transcription`（未注册转录
  源，刻意不用已注册 `szse_official_notice`：无原件字节的
  转录一致性审核不得 formal 化），authority=`UNKNOWN`、
  verification=`PENDING`、quality=`WARNING`，
  `formal_use_allowed=false`，
  admission_reasons=`[source_not_registered_verified_official]`，
  available_at=verified_at（不倒填）。
- 计数：announcements 1→2、reviews 1→2、snapshots 1→2、
  trading_calendar 365→730；funds 30915 / nav 308260 /
  holdings 268 / news 40 / links 97 / impacts 0 全程不变。
- 已知口径差（记录不掩盖）：`announcement_audit()` 以已注册
  源 id 假设计算 formal，对 SZSE VERIFIED 转录会报 true，
  与 snapshot/PIT 行的 UNKNOWN/formal false 不一致；实际
  数据行与门禁均 formal false。修复该审计口径需单独一轮
  （含 Docker 节点同步），列为下一步候选。

## 4. 门禁（不变）

`AUTHORITATIVE_CALENDAR=UNKNOWN`（SSE 2026 官方原文仍
未取得：2026-12-26 低频重试仅定位到沪港通港股通安排与
第三方转述，官方休市通知页未索引到，维持
BLOCKED_OFFICIAL_NOT_RETRIEVED，不以第三方冒充；HKEX
PENDING 待 owner 批准；NASDAQ/NYSE BLOCKED_SCHEMA，
0033 暂缓）；formal 研究 / B6 / A03 / live BLOCKED；
权重 0；不合并 main；业务库 0032；运行 api 仍为此前
部署代码（开关全关，本次未部署新代码）。

## 5. 执行材料

本目录：`szse_review_execute.py`、`compose.review.yml`、
`run-review.ps1` 与五份 JSON 结果（dry-run/register/
review/rerun/status），哈希见 `SHA256SUMS`。PC 执行目录
`C:\Users\Public\pfm-szse-20261226` 原件留存。
