# C11 BSE 审核执行记录（2026-12-26）

Owner 裁决（2026-12-26）：**只批准 BSE 准入，0033 暂缓**
（不做 US 市场扩展迁移）。审核决定为 owner 本人裁决，代理仅
按裁决执行，未自审。NASDAQ/NYSE 未动，仍 `BLOCKED_SCHEMA`。

## 1. 审核分离校验（前置）

- 提交 `5a2c0a59c986be3165c32e0299648a3796e1b516` 已推送：
  `review_announcement` 服务层 fail-closed 比对 reviewer 与
  `submitted_by`（归一化 strip+casefold，控制/格式字符拒绝）；
  相同、submitted_by 缺失/非法、reviewer 非法均
  `PermissionError` 且不改状态、不写 review 行。
- 新增 5 回归节点，Docker 必测节点 332→337。
- PC 实机 Docker 337 PASS：W1 entry PASS，JUnit 337/0/0/0，
  acceptance log SHA256
  `322847e633a2e23f7ad7cf05a9298dc9b35e9f2e1c134e2691283e9880255a49`，
  manifest SHA256
  `6e931faa01af1af0ff8684df4e54ab333a332bc7154662f817a8368ecee0d634`，
  候选 5a2c0a5，Alembic head `0032_quant2_c09_cov`。

## 2. 部署（开关全关）

- 独立 rehearsal clone 更新至 5a2c0a5（干净），三文件 compose
  （docker-compose.yml + compose.s023.local.yml +
  pfm-deploy-20261225/compose.deploy.yml）build+up api/frontend。
- deploy override 补 `QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED=false`；
  运行 api 23 开关全 false、4 白名单空、health ok、
  quant2 status 404、镜像内 separation_check=True。
- api image
  `sha256:4285537e17cb961c47a7879651e6f72d439794bdafe7fe922462037da6da093b`。

## 3. BSE 审核执行（one-off 容器）

- 临时开关仅 `QUANT2_ENABLED` +
  `QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED`，审核名单仅 owner
  用户名 `3266492408`（≠ submitted_by `claude-dev-agent`）；
  运行 api 未重启，执行后复核 23 开关全 false、名单空、
  health ok、quant2 404。
- dry-run `DRY_RUN_PENDING`（零写入）→ execute
  `VERIFIED_INGESTED` → rerun `ALREADY_DECIDED`（幂等）。
- verified_by=`3266492408`，
  verified_at=`2026-12-26T04:33:39.924202+00:00`，
  method=`MANUAL_STRUCTURED_TRANSCRIPTION_REVIEW`（转录与官方页
  一致性，非原件认证；evidence 仍 `STRUCTURED_TRANSCRIPTION`，
  `source_document_sha256=NULL`）。
- ingest 全年 365 行：open 242 / closed 123（工作日假期 19；
  公告区间休市共 39 含周末枚举），snapshot
  `46311a86-4d64-4373-91d4-3df52095e186`，
  authority=`UNKNOWN`、verification=`PENDING`、quality=`WARNING`，
  `formal_use_allowed=false`，
  admission_reasons=`[source_not_registered_verified_official]`。
- 计数：announcements 1、reviews 0→1、snapshots 0→1、
  trading_calendar 0→365；funds 30915 / nav 308260 /
  holdings 268 / news 40 / links 97 / impacts 0 不变。

## 4. 门禁（不变）

`AUTHORITATIVE_CALENDAR=UNKNOWN`（SSE/SZSE 2026 官方日历缺失、
BSE 源未注册 VERIFIED_OFFICIAL）；formal 研究 / B6 / A03 / live
BLOCKED；权重 0；不合并 main；业务库 0032；0033 暂缓，
NASDAQ/NYSE 保持 `BLOCKED_SCHEMA`。

## 5. 执行材料哈希（原件留存执行机/工作区）

| 文件 | SHA256 |
|---|---|
| bse_review_execute.py | ced3624305ce193df21039b3c61c955477f7cf14256b6a4512d80e1d2bb9dd27 |
| compose.review.yml | 1ca7b81691a1f9c77a1635a1a8c6e1c37620bf2b8ba46064a117846a03bec9b0 |
| run-review.ps1 | 8ae0a35d7f0724ddffce7034f3d375812d19daa8fcbb7eefa0e88b5092acbfda |
| run-review.log | 9f18faa2d0cb4574ad92b2b94cdb2827afa0eb788759366dceb4602814887a03 |
| deploy337.log | 08d6ccd8cce19a27fd1da3d0e1bee6e55ffedb5f9a21f608de8b0190433b5cd8 |
| docker337.log | 511b6f48f4e22a9c46a4ed4099802664ab37af89666a86f8de84d3225b11a02f |
| fetched.txt（三份 JSON） | 3341de4da934d6627d3e1abfc16b8a49044f364e32c91269228596466b10bf65 |

三份 JSON 结果摘要：dryrun `DRY_RUN_PENDING`；execute
`VERIFIED_INGESTED` inserted=365 formal_use_allowed=false；
rerun `ALREADY_DECIDED` 计数不变。
