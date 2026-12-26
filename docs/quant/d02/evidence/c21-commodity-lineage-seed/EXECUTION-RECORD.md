# C21 商品谱系 seed + Docker 378 执行记录（2026-12-26/27）

所有者批准：商品谱系入业务库并继续下一域（四所官方，
见 D02-C21）。候选 `49aef51708cdde624aaf13394590b47bbd059778`
（首候选 f0d991a + seed 预检修复，见失败史），分支
feature/d02-b-c02-authoritative-calendar，main a0da1a2
不合并，开关全关，formal_use_allowed=false，VERIFIED 0。
PC 独立 clone `C:\Users\Public\lianghua-c21-20261226`
（HEAD 精确、porcelain 0；业务 Compose 目录未 checkout）。

批次避让：21:10 NAV 每日批次后执行，sync_running=0、
NAV 773,175 行/262 只、lineage 5、运行 api 23 开关全
false、health ok、quant2 status 404、alembic 0032。

## 1. W1 entry + Docker 全量（378 节点）

- 首候选 f0d991a：W1 entry PASS（manifest_sha256=
  `7e8e8ecaf2fc5b2f1ff91522af35180e556a4abbacbf6ba5c7afc37d9d40b501`），
  Docker 全量 **378 passed**（JUnit tests=378 failures=0
  errors=0 skipped=0，junit_sha256=
  `63f88b11ad48ddf7ffb0b8c52a54ddca4d8d47e747b0777ad84d8f359d8cf3b9`），
  exit 0。
- seed dry-run 首跑 FAILED（失败史，零写入）：预检把
  lineage version 当整数 1，实际为字符串 `v1`
  （`akshare_cni version v1 != 1`，exit 1，lineage 仍 5，
  运行 api 23 开关/health/404 不变）。修复为 `v1` 后
  新候选 49aef51 全量复跑：W1 entry PASS（log
  `AppData\Local\lianghua-d02bc02-w1\20261226235346-275161\w1-entry.log`），
  Docker 全量 **378 passed**（JUnit 378/0/0/0，
  junit_sha256=
  `a82ecff3bae38806a34278dd6f95c18b09f85654eed6c2b909dfa3e4a0d01dd6`，
  manifest_sha256 同上），
  `D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`，exit 0；
  验收日志在 PC `AppData\Local\lianghua-d02bc02\
  20261226235918-182865\acceptance.log`。脚本 LF SHA256：
  Docker
  `df0c56c82b0482c0fc35024b2e81b05636c2e4942322e6a3445c429f89856a41`、
  readonly
  `0d068109cb519f008f6b1783696e4cbedc3c9d8569f1a267f80bde9b1f8ee452`、
  selftest
  `23c87407f4018ce8aa48eac7a4eaa00ce60e5d6394cf97e15961e6ca40c3c115`。
  验收后运行 api StartedAt `2026-12-26T04:32:41.332798125Z`
  不变、23 开关全 false、health ok。

## 2. COMMODITY 谱系 seed 入业务库（one-off，运行 api 未重启）

- 镜像 `lianghua-c21-api:49aef51`
  （`sha256:0cc045c7159d2d3101c80cc68be15de778bb49d951d523724ab3e68aa0cb2b40`，
  候选 clone backend 构建）；临时开关仅 `QUANT2_ENABLED`
  + `QUANT2_CROSS_SOURCE_ENABLED`（其余 21 关），4 名单
  全空。每步前后复核运行 api 23 开关全 false、health
  `{"status":"ok"}`、quant2 status 404、StartedAt 全程
  不变。身份锁定 db=`private_fund_manager` user=`pfm`
  alembic=`0032_quant2_c09_cov`，sync_running=0。
  执行目录 `C:\Users\Public\pfm-c21-lineage-seed-20261226`，
  2026-12-27 00:09（Asia/Shanghai）完成，无并发写库。
- 四步 exit 均为 0：dry-run `DRY_RUN_WOULD_SEED`
  （lineage 5→5，would_register 三条）→ seed **`SEEDED`**
  （三条 INSERTED v1）→ seed 再跑
  `ALREADY_SEEDED_IDEMPOTENT`（三条 DUPLICATE，零新行）
  → status 复核（8→8）。
- 登记行（available_at=`2026-12-26T16:09:19.454235+00:00`，
  basis FIRST_OBSERVED/B，不倒填至 C20 探针日）：
  - `akshare_sina_futures_main` COMMODITY v1
    UNVERIFIED/UNKNOWN，id
    `e9246ec7-9ebe-4ec3-ad77-9a6a8be4c281`，
    raw_payload_hash
    `84089faaeccbecf146a34ad33eef657834a06db72d1db90a72724753e4014337`
  - `akshare_em_futures` COMMODITY v1 UNVERIFIED/UNKNOWN，
    id `3fe3f39f-80b9-4a78-92e2-efcb1340a16c`，
    raw_payload_hash
    `a5cd6059ad8bbf141a5e217d3a27bb7bd2f838508435ab19ec31e3f3ffc1df43`
  - `akshare_shfe_daily` COMMODITY v1 UNVERIFIED/UNKNOWN，
    id `1b84a47a-a3c5-4642-89f1-576a6562b686`，
    raw_payload_hash
    `59db2f34d4bc1dc509b8212a60524085de52bff8ae5b22236215bfc894e543af`
- 三对独立性复核 UNKNOWN、independent_source_count NULL
  （不产生 VERIFIED）。
- 计数：lineage 5→8（INDEX_DAILY 3 + ETF_DAILY 2 +
  COMMODITY 3；目录 25 条中四所官方 4 条仅登记、其余
  13 条未登记）；funds 30915 / nav 773175（262 只）/
  holdings 268 / news 40 / links 97 / impacts 0 /
  announcements 4 / reviews 4 / snapshots 4 /
  trading_calendar 1460 / index_daily 0 / etf_daily 0
  全程不变。

## 3. 门禁评估（不升级）

CROSS_SOURCE_VERIFIED 维持 **BLOCKED**（VERIFIED=0）：
授权 UNVERIFIED、独立性 UNKNOWN、修订政策 UNKNOWN、
量额持仓单位未声明、换月规则未披露、DCE 反爬 BLOCKED。
AUTHORITATIVE_CALENDAR=UNKNOWN、FORMAL_RESEARCH/A03/live
BLOCKED 不变，formal 恒 false，权重 0。谱系入业务库仅
使 PIT 证据可绑定，不产生采集准入或研究许可；四所官方
谱系入业务库/正式准入、其余 13 条旧谱系、中证/国证与
东财 ETF 正式准入仍待所有者裁决（D02-C21 §5）。

## 4. 执行材料与失败史

本目录：`lineage_seed_execute.py`、`compose.seed.yml`、
`run-seed.ps1` 与四份 JSON 结果
（dry-run/seed/seed-again/status），哈希见 `SHA256SUMS`。
PC 执行目录原件留存。失败史：①seed dry-run 首跑
version 类型预检 FAILED（零写入，修复后新候选全量
复跑，见 §1）；②DCE 官方探针双出口 BLOCKED（VM 超时、
PC 反爬 412，未绕过）、GFEX VM 超时/空（PC 出口 OK），
见 D02-C21 §3；③本地 B05 300750 既存 FAIL 保留，
未删未弱化。
