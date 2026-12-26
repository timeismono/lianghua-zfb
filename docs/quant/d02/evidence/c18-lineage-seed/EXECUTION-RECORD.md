# C18 谱系 seed + Docker 358 执行记录（2026-12-26）

所有者批准：中证/国证准入**准备**与 INDEX_DAILY 谱系入
业务库（条款核查结论见 D02-C18：书面许可口径、未持有
许可、授权维持 UNVERIFIED）。候选
`498d1cf4beac558304564338d98e5b6000fc3211`，分支
feature/d02-b-c02-authoritative-calendar，main a0da1a2
不合并，开关全关，formal_use_allowed=false，VERIFIED 0。
PC 独立 clone `C:\Users\Public\lianghua-c18-20261226`
（HEAD 精确、porcelain 0；业务 Compose 目录未 checkout）。

## 1. W1 entry + Docker 全量（358 节点）

- W1 entry **PASS**（PS5.1，selftest 34/34、static 52/52、
  preflight PASS，exit 0）；entry log
  `AppData\Local\lianghua-d02bc02-w1\20261226190909-262111\w1-entry.log`，
  preflight manifest_sha256=
  `b826b077bc24e0392390eebeae653c5bbe2b972d8018da42901677f181c5c3cb`。
  脚本 LF SHA256：Docker
  `3ed79398b38dedf3be66d428a0f5d10007c6d2c862a3cd0463bc731fc7fba448`、
  readonly
  `0d068109cb519f008f6b1783696e4cbedc3c9d8569f1a267f80bde9b1f8ee452`、
  selftest
  `23c87407f4018ce8aa48eac7a4eaa00ce60e5d6394cf97e15961e6ca40c3c115`。
- Docker 全量 **358 passed**（539.90s，JUnit tests=358
  failures=0 errors=0 skipped=0），
  `D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`，exit 0，
  首轮通过无失败史。junit_sha256=
  `06fed74f5633b456d6d9a2de669be1f627b2447326d1608c2efa967c867c02b5`，
  manifest_sha256 同上；验收日志在 PC
  `AppData\Local\lianghua-d02bc02\20261226191523-853253\acceptance.log`。

## 2. 谱系 seed 入业务库（one-off，运行 api 未重启）

- 镜像 `lianghua-c18-api:498d1cf`
  （`sha256:7696c9466348e5b60c54b1417bf91562070e46f3cc91bc801f651e724338deed`，
  候选 clone backend 构建）；临时开关仅 `QUANT2_ENABLED`
  + `QUANT2_CROSS_SOURCE_ENABLED`（其余 21 关），4 名单
  全空。每步前后复核运行 api 23 开关全 false、名单空、
  health `{"status":"ok"}`、quant2 status 404、StartedAt
  `2026-12-26T04:32:41.332798125Z` 全程不变。身份锁定
  db=`private_fund_manager` user=`pfm`
  alembic=`0032_quant2_c09_cov`，sync_running=0。
  执行目录 `C:\Users\Public\pfm-c18-lineage-seed-20261226`，
  19:30–19:32 完成（21:10 NAV 批次前，无并发写库）。
- 四步 exit 均为 0：dry-run `DRY_RUN_WOULD_SEED`
  （lineage 0→0，would_register 三条）→ seed **`SEEDED`**
  （三条 INSERTED v1）→ seed 再跑
  `ALREADY_SEEDED_IDEMPOTENT`（三条 DUPLICATE，零新行）
  → status 复核。
- 登记行（available_at=`2026-12-26T11:31:37.926078+00:00`，
  basis FIRST_OBSERVED/B，不倒填至 C17 探针日）：
  - `akshare_sina_index` INDEX_DAILY v1 UNVERIFIED/UNKNOWN，
    id `53011288-60df-439d-a9e6-f020e841a1d2`，
    raw_payload_hash
    `4160e121e38722c2c7171ddc0d662355a59e84a8ff1859337cbd5d6f3ebf9559`
  - `akshare_csindex` INDEX_DAILY v1 UNVERIFIED/UNKNOWN，
    id `d7ed802c-544e-4aaa-b502-7d809e66834a`，
    raw_payload_hash
    `6813ba13a96d186a8ea176603a1de730f4cdd75570303ebbc016d7d84ba1733d`
  - `akshare_cni` INDEX_DAILY v1 UNVERIFIED/UNKNOWN，
    id `e8dd73e3-6137-4616-8199-510266673105`，
    raw_payload_hash
    `c09b822609f9a1eb47ab112da0679953e85a8e161ec68b20e3e05a3987601c52`
- 三对独立性复核均 UNKNOWN、independent_source_count
  NULL（新浪为持牌转载，负证据；不产生 VERIFIED）。
- 计数：lineage 0→3（仅 INDEX_DAILY，其余 13 条未登记）；
  funds 30915 / nav 308260 / holdings 268 / news 40 /
  links 97 / impacts 0 / announcements 4 / reviews 4 /
  snapshots 4 / trading_calendar 1460 / index_daily 0
  全程不变。

## 3. 门禁评估（不升级）

CROSS_SOURCE_VERIFIED 维持 **BLOCKED**（VERIFIED=0）：
授权 UNVERIFIED（书面许可未持有）、独立性 UNKNOWN、
修订政策 UNKNOWN、量额单位未声明，四缺口未齐。
AUTHORITATIVE_CALENDAR=UNKNOWN、FORMAL_RESEARCH/A03/live
BLOCKED 不变，formal 恒 false，权重 0。谱系入业务库仅
使 PIT 证据可绑定，不产生采集准入或研究许可；中证/国证
正式准入、其余 13 条谱系、授权询价/Tushare 仍待所有者
裁决（D02-C18 §4）。

## 4. 执行材料

本目录：`lineage_seed_execute.py`、`compose.seed.yml`、
`run-seed.ps1` 与四份 JSON 结果
（dry-run/seed/seed-again/status），哈希见 `SHA256SUMS`。
PC 执行目录原件留存。失败史：无（四步首轮通过）。
