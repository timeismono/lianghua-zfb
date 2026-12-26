# C23 申万+股票谱系 seed + Docker 390 执行记录（2026-12-27）

所有者批准（2026-12-27，C23 一轮）：申万+股票相关谱系
seed 入业务库并继续下一域探针（见 D02-C23）。候选
`764b1a9380d0331d3e706d1aacb529f220682c77`，分支
feature/d02-b-c02-authoritative-calendar，main a0da1a2
不合并，开关全关，formal_use_allowed=false，VERIFIED 0。
PC 独立 clone `C:\Users\Public\lianghua-c23-20261227`
（HEAD 精确、porcelain 0；业务 Compose 目录未 checkout）。

批次避让：21:10 NAV 每日批次后执行，sync_running=0、
NAV 773,175 行/262 只、lineage 12、运行 api 23 开关全
false、health ok、quant2 status 404、alembic 0032。

## 1. W1 entry + Docker 全量（390 节点）

W1 entry PASS（selftest 34/34、static 52/52，
preflight manifest_sha256=
`c21ed7b30f1d9c13b332ac14bed59f9fbfa0211d62aca0b6a27bbbd4c0315ac2`，
日志 `AppData\Local\lianghua-d02bc02-w1\
20261227010002-665701\w1-entry.log`）。Docker 全量
**390 passed**（JUnit tests=390 failures=0 errors=0
skipped=0，junit_sha256=
`7d9c6fe7094732bdcb5598cf7e972b4b736d610e8cac99cf220f70a1f196732a`，
manifest_sha256 同上、manifest_files=275），
`D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`，exit 0；
验收日志在 PC `AppData\Local\lianghua-d02bc02\
20261227010636-717179\acceptance.log`。脚本 LF SHA256：
Docker
`e9b81ec61b8affe4713dc21b6b9ce11de244f2e7053a5b0ea57383cda6bf4f7f`、
readonly
`0d068109cb519f008f6b1783696e4cbedc3c9d8569f1a267f80bde9b1f8ee452`、
selftest
`23c87407f4018ce8aa48eac7a4eaa00ce60e5d6394cf97e15961e6ca40c3c115`。
验收后运行 api StartedAt `2026-12-26T04:32:41.332798125Z`
不变、23 开关全 false、health ok。

## 2. 申万+股票谱系 seed 入业务库（one-off，运行 api 未重启）

- 镜像 `lianghua-c23-api:764b1a9`
  （`sha256:744fa13f82900099400fbcf701f313c95043ab9bd473aac47b8415c9d79a110e`，
  候选 clone backend 构建）；临时开关仅 `QUANT2_ENABLED`
  + `QUANT2_CROSS_SOURCE_ENABLED`（其余 21 关），4 名单
  全空。每步前后复核运行 api 23 开关全 false、health
  `{"status":"ok"}`、quant2 status 404、StartedAt 全程
  不变。身份锁定 db=`private_fund_manager` user=`pfm`
  alembic=`0032_quant2_c09_cov`，sync_running=0。
  执行目录 `C:\Users\Public\pfm-c23-lineage-seed-20261227`，
  2026-12-27 01:20（Asia/Shanghai）完成，无并发写库。
- 四步 exit 均为 0：dry-run `DRY_RUN_WOULD_SEED`
  （lineage 12→12）→ seed **`SEEDED`**
  （四条 INSERTED v1，12→16）→ seed 再跑
  `ALREADY_SEEDED_IDEMPOTENT`（四条 DUPLICATE，零新行）
  → status 复核（16→16）。
- 登记行（available_at=`2026-12-26T17:20:06.115625+00:00`，
  basis FIRST_OBSERVED/B，不倒填至 C22 探针日）：
  - `akshare_sw_industry_index` INDEX_DAILY v1
    UNVERIFIED/UNKNOWN，id
    `05610407-b06e-4c6f-a1c9-fabb47f032cf`，
    raw_payload_hash
    `2702a641373de3b47130c42c88c017faeb639f1fef60aa4dcb07c55c32ae9152`
  - `akshare_sina` STOCK_DAILY v1 UNVERIFIED/UNKNOWN，id
    `763f70ba-9164-44c7-8615-2bcced9b23a6`，
    raw_payload_hash
    `ee654a66b4e749aab7da379a5fa8a19b9a6ff17399edddaa9302ccb1aac18cc3`
  - `akshare_tx` STOCK_DAILY v1 UNVERIFIED/UNKNOWN，id
    `04074412-2564-4dd5-84c1-91a9cdc005fb`，
    raw_payload_hash
    `25489f7f219a3ff88d461c9c1cd80db00eff27990f2cb5331461ec0c1b89a388`
  - `baostock` STOCK_DAILY v1 UNVERIFIED/UNKNOWN，id
    `d97c4b7b-6608-4083-9db1-26f54ef3a1b0`，
    raw_payload_hash
    `fc408d568d9f0e2ad91fa62d80b24b8ee0dc636967e0328b69e99d926ab193da`
- 五对独立性复核 UNKNOWN、independent_source_count NULL
  （股票三对 + 申万 vs 中证/新浪指数，不产生 VERIFIED）。
- 计数：lineage 12→16（INDEX_DAILY 4 + ETF_DAILY 2 +
  COMMODITY 7 + STOCK_DAILY 3；目录 26 条中东财/Tushare/
  因子/公司行为/净值 10 条未登记）；funds 30915 /
  nav 773175（262 只）/ holdings 268 / news 40 /
  links 97 / impacts 0 / announcements 4 / reviews 4 /
  snapshots 4 / trading_calendar 1460 / index_daily 0 /
  etf_daily 0 全程不变。

## 3. 门禁评估（不升级）

CROSS_SOURCE_VERIFIED 维持 **BLOCKED**（VERIFIED=0）：
授权 UNVERIFIED、独立性 UNKNOWN、修订政策 UNKNOWN、
腾讯/Baostock/申万量额单位未声明、申万二/三级空返回
BLOCKED_EMPTY、行业第二源东财限流 BLOCKED、分类 PIT
历史 UNKNOWN、公司行为原件缺失。AUTHORITATIVE_CALENDAR=
UNKNOWN、FORMAL_RESEARCH/A03/live BLOCKED 不变，formal
恒 false，权重 0。谱系入业务库仅使 PIT 证据可绑定，不
产生采集准入或研究许可；公司行为/净值/因子谱系入业务
库、官方正式准入、0033 仍待所有者裁决（D02-C23 §4）。

## 4. 执行材料与失败史

本目录：`lineage_seed_execute.py`、`compose.seed.yml`、
`run-seed.ps1` 与四份 JSON 结果
（dry-run/seed/seed-again/status），哈希见 `SHA256SUMS`。
PC 执行目录原件留存。失败史：申万二/三级探针 0 行空
返回 BLOCKED_EMPTY（未重试，见 evidence/c23）；东财
行业/股票 push2 限流、DCE 反爬 BLOCKED 沿用既往记录；
本地 B05 300750 既存 FAIL 保留，未删未弱化。
