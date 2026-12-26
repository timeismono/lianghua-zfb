# C24 公司行为/净值/因子谱系 seed + Docker 396 执行记录（2026-12-27）

所有者批准（2026-12-27，C24 一轮）：公司行为等谱系入业务库
并继续下一域（见 D02-C24）。候选
`3b9f415f41e3c2f37358022570a4aac9ff55cb3f`，分支
feature/d02-b-c02-authoritative-calendar，main a0da1a2
不合并，开关全关，formal_use_allowed=false，VERIFIED 0。
PC 独立 clone `C:\Users\Public\lianghua-c24-20261227`
（HEAD 精确、porcelain 0；业务 Compose 目录未 checkout）。

批次避让：凌晨时段执行，sync_running=0、NAV 773,175 行/
262 只、lineage 16、运行 api 23 开关全 false、health ok、
quant2 status 404、alembic 0032。

## 1. W1 entry + Docker 全量（396 节点）

保留失败：首轮 W1 以 PC 工作区 CRLF 文件哈希作期望值，
被 LF 哈希门禁拒绝（W1_ENTRY_FAIL exit 1，日志
`AppData\Local\lianghua-d02bc02-w1\20261227015405-791393\`）；
改用 LF 哈希期望值复跑。W1 entry PASS（selftest 34/34、
preflight manifest_sha256=
`d5d50e10f9a0ff81e4194f9b97394522b891d45ad65698a0f2ac3458ab9d8760`，
日志 `AppData\Local\lianghua-d02bc02-w1\
20261227015424-194285\w1-entry.log`）。Docker 全量
**396 passed**（JUnit tests=396 failures=0 errors=0
skipped=0，junit_sha256=
`c9960c11e41bea2922b954b5bdbcadb4ca47df4b555aa00c09d638b7b1c379d6`，
manifest_sha256 同上），
`D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`，exit 0；
验收日志在 PC `AppData\Local\lianghua-d02bc02\
20261227020102-916421\acceptance.log`。脚本 LF SHA256：
Docker
`b964c6360932c2e068dac01a5a7d8c37f1ffc107bafb82a26ad1f29b44c569c6`、
readonly
`0d068109cb519f008f6b1783696e4cbedc3c9d8569f1a267f80bde9b1f8ee452`、
selftest
`23c87407f4018ce8aa48eac7a4eaa00ce60e5d6394cf97e15961e6ca40c3c115`。
验收后运行 api StartedAt `2026-12-26T04:32:41.332798125Z`
不变、23 开关全 false、health ok。

## 2. 净值第二源扩样探针（seed 前，PC 出口）

易方达官网 CDN vs 东财 pingzhongdata，110011/005827/110022，
间隔 ≥4s、无重试，6/6 HTTP 200。60 共同日逐格：单位净值
179 EXACT + 1 WITHIN_PRECISION + 0 CONFLICT，累计净值
180/180 EXACT。保留失败：初版 UTC 日期转换假冲突 179/180，
修正 Asia/Shanghai 后离线重对账（未重新请求）。证据
`../c24/`。数据未入库，PENDING_VERIFICATION，VERIFIED 0。

## 3. 谱系 seed 入业务库（one-off，运行 api 未重启）

- 镜像 `lianghua-c24-api:3b9f415`
  （`sha256:4e94b8b8e166ef4624c5a54ae50a3b2f5271653b5e07a25ecff0c6cdedecd3e0`，
  候选 clone backend 构建）；临时开关仅 `QUANT2_ENABLED`
  + `QUANT2_CROSS_SOURCE_ENABLED`（其余 21 关），4 名单
  全空。每步前后复核运行 api 23 开关全 false、health
  `{"status":"ok"}`、quant2 status 404、StartedAt 全程
  不变。身份锁定 db=`private_fund_manager` user=`pfm`
  alembic=`0032_quant2_c09_cov`，sync_running=0。
  执行目录 `C:\Users\Public\pfm-c24-lineage-seed-20261227`，
  2026-12-27 02:14（Asia/Shanghai）完成，无并发写库。
- 四步 exit 均为 0：dry-run `DRY_RUN_WOULD_SEED`
  （lineage 16→16）→ seed **`SEEDED`**
  （七条 INSERTED v1，16→23）→ seed 再跑
  `ALREADY_SEEDED_IDEMPOTENT`（七条 DUPLICATE，零新行）→
  status 复核（23→23，六对 UNKNOWN/独立源数 NULL）。
- 登记行（available_at=`2026-12-26T18:14:19.812568+00:00`，
  basis FIRST_OBSERVED/B，不倒填）：akshare_cninfo_dividend、
  akshare_sina_dividend、akshare_em_fhps（CORPORATE_ACTION）、
  eastmoney_fund_nav、efunds_official_nav、
  foresightfund_official_nav（FUND_NAV）、
  akshare_sina_factor（ADJUST_FACTOR），均 v1
  UNVERIFIED/UNKNOWN（id/hash 见 c24-2-seed.json）。
- 跳过：nffund_official_nav（无成功观察）、akshare_em
  （限流无样本）、tushare（BLOCKED），目录仅登记余 3 条。
- 计数前后不变（lineage 除外）：funds 30915、nav 773175
  （262 只）、holdings 268、news 40、links 97、impacts 0、
  announcements/reviews/snapshots 4、trading_calendar 1460、
  index_daily 0、etf_daily 0、sync_running 0。seed 后只读
  复核 lineage=23、23 开关全 false、health ok、api 未重启。
