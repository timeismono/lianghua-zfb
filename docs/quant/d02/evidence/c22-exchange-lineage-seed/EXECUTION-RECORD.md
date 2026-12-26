# C22 四所官方谱系 seed + Docker 384 执行记录（2026-12-27）

所有者批准：四所官方谱系入业务库（DCE 无样本如实标注）
并继续行业/股票域探针（见 D02-C22）。候选
`81482e90cbda49ae451819bf31c10ab27ec6663d`（首候选
641fd08 Docker 381/384 失败保留，见失败史），分支
feature/d02-b-c02-authoritative-calendar，main a0da1a2
不合并，开关全关，formal_use_allowed=false，VERIFIED 0。
PC 独立 clone `C:\Users\Public\lianghua-c22-20261227`
（HEAD 精确、porcelain 0；业务 Compose 目录未 checkout）。

批次避让：21:10 NAV 每日批次后执行，sync_running=0、
NAV 773,175 行/262 只、lineage 8、运行 api 23 开关全
false、health ok、quant2 status 404、alembic 0032。

## 1. W1 entry + Docker 全量（384 节点）

- 首候选 641fd08：W1 entry PASS（manifest_sha256=
  `c31273c0d51486a9087585d73030ac99555a61537f6c1a60a4398effb2ab22d0`），
  Docker 全量 **381 passed / 3 failed**（C18 三节点：
  申万新增第 4 条 INDEX_DAILY 后 C18「恰 3 条」域过滤
  断言失效），exit 1，失败保留未删未弱化。
- 修复 C18 范围为明示三 provider（申万目录登记不改变
  C18 seed 范围）后新候选 81482e9 全量复跑：W1 entry
  PASS（selftest 34/34、static 52/52，manifest_sha256=
  `867c6ddce2458f658913a20dce3c686688e1ce285395841779a851c5caf0fd49`，
  manifest_files=274），Docker 全量 **384 passed**
  （JUnit tests=384 failures=0 errors=0 skipped=0，
  junit_sha256=
  `c00094a5af165ef203abf1b5626f5d66b4b507e12c31e3c6f2170ebee9a48e27`），
  `D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`，exit 0；
  验收日志在 PC `AppData\Local\lianghua-d02bc02\
  20261227004637-903989\acceptance.log`。脚本 LF SHA256：
  Docker
  `b62ad72e00f987fe748f18797cd298beb4f10bde41b90479dcb94df018899af1`、
  readonly
  `0d068109cb519f008f6b1783696e4cbedc3c9d8569f1a267f80bde9b1f8ee452`、
  selftest
  `23c87407f4018ce8aa48eac7a4eaa00ce60e5d6394cf97e15961e6ca40c3c115`。
  验收后运行 api StartedAt `2026-12-26T04:32:41.332798125Z`
  不变、23 开关全 false、health ok。

## 2. 四所官方谱系 seed 入业务库（one-off，运行 api 未重启）

- 镜像 `lianghua-c22-api:81482e9`
  （`sha256:4f36f1ffb93fe342c15d8621389caf5d39d65b35956b87fb0cf46ed3db2f2c0a`，
  候选 clone backend 构建）；临时开关仅 `QUANT2_ENABLED`
  + `QUANT2_CROSS_SOURCE_ENABLED`（其余 21 关），4 名单
  全空。每步前后复核运行 api 23 开关全 false、health
  `{"status":"ok"}`、quant2 status 404、StartedAt 全程
  不变。身份锁定 db=`private_fund_manager` user=`pfm`
  alembic=`0032_quant2_c09_cov`，sync_running=0。
  执行目录 `C:\Users\Public\pfm-c22-lineage-seed-20261227`，
  2026-12-27 00:55（Asia/Shanghai）完成，无并发写库。
- 四步 exit 均为 0：dry-run `DRY_RUN_WOULD_SEED`
  （lineage 8→8，would_register 四条）→ seed **`SEEDED`**
  （四条 INSERTED v1）→ seed 再跑
  `ALREADY_SEEDED_IDEMPOTENT`（四条 DUPLICATE，零新行）
  → status 复核（12→12）。
- 登记行（available_at=`2026-12-26T16:55:03.353931+00:00`，
  basis FIRST_OBSERVED/B，不倒填至 C21 探针日）：
  - `akshare_dce_daily` COMMODITY v1 UNVERIFIED/UNKNOWN
    （无数值样本，BLOCKED 文案保留），id
    `469e23a2-f5e3-4589-b4d7-06bce6f064b8`，
    raw_payload_hash
    `62148891746c86ae3722b64ef97b7397228ea1138dd900757b430ff6a6d8a863`
  - `akshare_czce_daily` COMMODITY v1 UNVERIFIED/UNKNOWN，
    id `ca25e089-cf54-4098-b64f-1143953f3048`，
    raw_payload_hash
    `d5901686000bf9ebd3501e669c5a93b62e80a4ca6ecb00ea0b63408f5da21215`
  - `akshare_ine_daily` COMMODITY v1 UNVERIFIED/UNKNOWN，
    id `5fc9839a-90a1-4f8e-9d95-d34eaf0ad465`，
    raw_payload_hash
    `88edae4202e816995b351d22eb6498ce28fa0db3a7d3920b1f6a9c7616f35ed6`
  - `akshare_gfex_daily` COMMODITY v1 UNVERIFIED/UNKNOWN，
    id `e48f69c6-dbad-44fb-b071-4e3d5afce3e0`，
    raw_payload_hash
    `75e6f275fdbb1720bcc5a238648791a382f0af7e67339d9f3a7cbe0e0ac3e735`
- 五对独立性复核 UNKNOWN、independent_source_count NULL
  （新浪主连 vs 四所官方 + CZCE vs INE，不产生 VERIFIED）。
- 计数：lineage 8→12（INDEX_DAILY 3 + ETF_DAILY 2 +
  COMMODITY 7；目录 26 条中申万/股票等 14 条未登记）；
  funds 30915 / nav 773175（262 只）/ holdings 268 /
  news 40 / links 97 / impacts 0 / announcements 4 /
  reviews 4 / snapshots 4 / trading_calendar 1460 /
  index_daily 0 / etf_daily 0 全程不变。

## 3. 门禁评估（不升级）

CROSS_SOURCE_VERIFIED 维持 **BLOCKED**（VERIFIED=0）：
授权 UNVERIFIED、独立性 UNKNOWN、修订政策 UNKNOWN、
量额单位未声明、换月规则未披露、DCE 反爬 BLOCKED 无
样本、行业第二源东财限流 BLOCKED、分类 PIT 历史
UNKNOWN。AUTHORITATIVE_CALENDAR=UNKNOWN、
FORMAL_RESEARCH/A03/live BLOCKED 不变，formal 恒
false，权重 0。谱系入业务库仅使 PIT 证据可绑定，不
产生采集准入或研究许可；申万/股票谱系入业务库、官方
正式准入、其余 14 条旧谱系、中证/国证与东财 ETF 正式
准入仍待所有者裁决（D02-C22 §5）。

## 4. 执行材料与失败史

本目录：`lineage_seed_execute.py`、`compose.seed.yml`、
`run-seed.ps1` 与四份 JSON 结果
（dry-run/seed/seed-again/status），哈希见 `SHA256SUMS`。
PC 执行目录原件留存。失败史：①首候选 641fd08 Docker
381/384（C18 三节点域计数断言，修复后新候选全量复跑，
见 §1）；②东财行业板块探针 push2 限流 BLOCKED（未
重试）、DCE 官方探针 C21 双出口 BLOCKED（未绕过），
见 D02-C22 §2；③本地 B05 300750 既存 FAIL 保留，
未删未弱化。
