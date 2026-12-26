# C20 ETF 谱系 seed + Docker 372 执行记录（2026-12-26）

所有者批准：ETF 谱系入业务库并继续下一域（商品，见
D02-C20）。候选 `52cb597febb9e75d5102bfa3b03245b972e83729`，
分支 feature/d02-b-c02-authoritative-calendar，main a0da1a2
不合并，开关全关，formal_use_allowed=false，VERIFIED 0。
PC 独立 clone `C:\Users\Public\lianghua-c20-20261226`
（HEAD 精确、porcelain 0；业务 Compose 目录未 checkout）。

批次避让：21:10 NAV 每日批次后 22:50 只读核验
sync_running=0、无 one-off 容器、NAV 773,175 行/262 只、
lineage 3（C18 INDEX_DAILY）、运行 api 23 开关全 false、
4 名单空、health ok、quant2 status 404、alembic 0032。

## 1. W1 entry + Docker 全量（372 节点）

- W1 entry **PASS**（PS5.1，selftest 34/34、static 52/52、
  preflight PASS，exit 0）；entry log
  `AppData\Local\lianghua-d02bc02-w1\20261226230216-352148\w1-entry.log`，
  preflight manifest_sha256=
  `f19b1e24f05ef929c922343a42933aa4cb67d22f5ce31985f8bc896a087f5c7e`。
  脚本 LF SHA256：Docker
  `ffe6f188efa2e1dfae8c9f9fcc98c3c033bea81a14a7d1dd37488a565881ecb1`、
  readonly
  `0d068109cb519f008f6b1783696e4cbedc3c9d8569f1a267f80bde9b1f8ee452`、
  selftest
  `23c87407f4018ce8aa48eac7a4eaa00ce60e5d6394cf97e15961e6ca40c3c115`。
- Docker 全量 **372 passed**（260.41s，JUnit tests=372
  failures=0 errors=0 skipped=0），
  `D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`，exit 0，
  首轮通过无失败史。junit_sha256=
  `b52a73d7e21f1948e14f7db77a562fd6c22a3b79a0094911e46e4f877d499bed`，
  manifest_sha256 同上；验收日志在 PC
  `AppData\Local\lianghua-d02bc02\20261226230641-750264\acceptance.log`。
  验收后只读核验：运行 api StartedAt
  `2026-12-26T04:32:41.332798125Z` 不变、23 开关全 false、
  health ok。

## 2. ETF 谱系 seed 入业务库（one-off，运行 api 未重启）

- 镜像 `lianghua-c20-api:52cb597`
  （`sha256:04c5be14e831c06dbb039b3e72125cc57fb749bd42827aa75db94e0612a2efda`，
  候选 clone backend 构建）；临时开关仅 `QUANT2_ENABLED`
  + `QUANT2_CROSS_SOURCE_ENABLED`（其余 21 关），4 名单
  全空。每步前后复核运行 api 23 开关全 false、名单空、
  health `{"status":"ok"}`、quant2 status 404、StartedAt
  全程不变。身份锁定 db=`private_fund_manager` user=`pfm`
  alembic=`0032_quant2_c09_cov`，sync_running=0。
  执行目录 `C:\Users\Public\pfm-c20-lineage-seed-20261226`，
  23:15 完成（NAV 批次结束后，无并发写库）。
- 四步 exit 均为 0：dry-run `DRY_RUN_WOULD_SEED`
  （lineage 3→3，would_register 两条）→ seed **`SEEDED`**
  （两条 INSERTED v1）→ seed 再跑
  `ALREADY_SEEDED_IDEMPOTENT`（两条 DUPLICATE，零新行）
  → status 复核。
- 登记行（available_at=`2026-12-26T15:15:21.078100+00:00`，
  basis FIRST_OBSERVED/B，不倒填至 C19 探针日）：
  - `akshare_em_etf` ETF_DAILY v1 UNVERIFIED/UNKNOWN，
    id `8c6806aa-b2ed-48bf-99ee-10ef67774318`，
    raw_payload_hash
    `7a572ddc71bb1e7e3f73d82c85acf7f04e0b5eb817633df1b6de8ce3c4edccc4`
  - `akshare_sina_etf` ETF_DAILY v1 UNVERIFIED/UNKNOWN，
    id `b23b0203-f2f6-4f5d-8707-3ed7ff3fb8e0`，
    raw_payload_hash
    `e63e09e26912e9b69f410e1d2d7fe3375d8463593adc986918a967785966c214`
- 对独立性复核 UNKNOWN、independent_source_count NULL
  （双聚合转载链未证；不产生 VERIFIED）。
- 计数：lineage 3→5（INDEX_DAILY 3 + ETF_DAILY 2，其余
  16 条目录未登记）；funds 30915 / nav 773175（262 只）/
  holdings 268 / news 40 / links 97 / impacts 0 /
  announcements 4 / reviews 4 / snapshots 4 /
  trading_calendar 1460 / index_daily 0 / etf_daily 0
  全程不变。

## 3. 门禁评估（不升级）

CROSS_SOURCE_VERIFIED 维持 **BLOCKED**（VERIFIED=0）：
授权 UNVERIFIED、独立性 UNKNOWN、修订政策 UNKNOWN、
量额单位未声明、新浪复权口径 UNKNOWN，五缺口未齐。
AUTHORITATIVE_CALENDAR=UNKNOWN、FORMAL_RESEARCH/A03/live
BLOCKED 不变，formal 恒 false，权重 0。谱系入业务库仅
使 PIT 证据可绑定，不产生采集准入或研究许可；商品谱系
入业务库/上期所正式准入、其余 13 条旧谱系、中证/国证与
东财 ETF 正式准入仍待所有者裁决（D02-C20 §6）。

## 4. 执行材料

本目录：`lineage_seed_execute.py`、`compose.seed.yml`、
`run-seed.ps1` 与四份 JSON 结果
（dry-run/seed/seed-again/status），哈希见 `SHA256SUMS`。
PC 执行目录原件留存。失败史：无（四步首轮通过；
东财商品探针双出口 BLOCKED 记录见 D02-C20 §3）。
