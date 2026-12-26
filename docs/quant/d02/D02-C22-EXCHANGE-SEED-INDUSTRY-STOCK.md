# C22 四所官方谱系入业务库 + 行业/股票域探针报告

日期：2026-12-27。分支 feature/d02-b-c02-authoritative-calendar，
基线 7fbce9f（C21 归档），main a0da1a2 不合并，开关全关，
formal_use_allowed=false 全域不变，VERIFIED 仍 0。

所有者批准（2026-12-27）：4 条四所官方谱系 seed 入业务库
（DCE 无样本如实标注）并继续行业/股票域实质探针。本轮不做
新源正式准入、不扩大采集、不自授 VERIFIED；申万/股票谱系
入业务库仍须所有者另行裁决（见 §5）。

## 1. 四所官方谱系 seed 入业务库（4 条）

范围：`akshare_dce_daily` / `akshare_czce_daily` /
`akshare_ine_daily` / `akshare_gfex_daily` 四条，不 seed
全目录（目录本轮 25→26，含 §2 申万 1 条仅登记；业务库
此前 8 条 = INDEX_DAILY 3 + ETF_DAILY 2 + COMMODITY 3）。
DCE 无数值样本（C21 双出口 BLOCKED：VM 超时、PC 反爬
HTTP 412，未绕过），seed 脚本硬校验其记录保留
BLOCKED/no numeric sample 文案才允许登记。执行材料
`evidence/c22-exchange-lineage-seed/`（脚本/compose/
runner/结果 JSON/SHA256SUMS），one-off 容器临时开关仅
QUANT2_ENABLED + QUANT2_CROSS_SOURCE_ENABLED，名单全空，
运行 api 未重启，身份锁定 db=private_fund_manager
user=pfm alembic=0032_quant2_c09_cov，sync_running=0
才写（21:10 NAV 批次避让），available_at=登记观察时间
（FIRST_OBSERVED/B），不倒填至 C21 探针日。授权
UNVERIFIED、独立性 UNKNOWN、价/量/额/持仓单位 UNKNOWN
不变；seed 后五对独立性复核 UNKNOWN、独立源数 NULL。

执行结果（2026-12-27 00:55 Asia/Shanghai，批次结束后）：
dry-run `DRY_RUN_WOULD_SEED`（8→8）→ seed **`SEEDED`**
（四条 INSERTED v1，lineage 8→12，available_at=
2026-12-26T16:55:03.353931+00:00 FIRST_OBSERVED/B）→
seed 再跑 `ALREADY_SEEDED_IDEMPOTENT`（四条 DUPLICATE）
→ status 复核五对 UNKNOWN/独立源数 NULL。四步 exit 0，
运行 api 未重启、23 开关全 false、health ok、quant2
404；funds 30915/nav 773175（262 只）/holdings 268/
news 40/links 97/impacts 0/calendar 1460/index_daily 0/
etf_daily 0 不变。首候选 Docker 381/384 失败保留，修复
后新候选全量复跑。详见
`evidence/c22-exchange-lineage-seed/EXECUTION-RECORD.md`。

## 2. 行业域：申万探针 + 谱系目录登记

AKShare 1.20.81，2026-12-26T16:21:11Z–16:21:36Z PC 出口
one-off 容器（无 DB、运行 api 未重启），间隔 ≥4s、失败
即停不重试、不绕限流。证据 `evidence/c22/`。

- `index_first_info_sw` OK：一级行业 31 行，成份合计
  5,225。
- `index_hist_sw(801030 基础化工)` OK：6,515 行全历史
  日线，尾 10 日 OHLC 自洽 10/10。
- `index_component_sw(801030)` OK：413 行，与一级表
  成份个数 413 一致（同源内部一致性，非独立第二源）。
- 东财行业板块 `stock_board_industry_name_em`：
  **BLOCKED** push2 限流，未重试；行业第二源样本仍无。

目录 25→26，新增 `akshare_sw_industry_index`
（shenwan / index_hist_sw / INDEX_DAILY /
ORIGINAL_SUPPLIER / PRICE_INDEX_PUBLISHER /
UNVERIFIED / UNKNOWN，量额单位 UNKNOWN）。行业分类/
成份无 lineage 域枚举（INDUSTRY 域需迁移，0033 所有者
暂缓不触碰），仅行业指数日线登记；分类版本与成份 PIT
历史 UNKNOWN，现成份永不倒填为历史成员；AKShare 对
www.swsresearch.com 未验证 HTTPS 警告如实记录。仅目录
登记，**未入业务库**（seed 脚本硬校验目录 26 条、
COMMODITY 7 条，seed 范围严格四所官方 4 条；业务库出现
申万/股票任一即 unexpected 失败）。

## 3. 股票域第二源探针与逐格对账

sh600519 未复权 2026-12-14→25（10 个交易日），同上低频
协议：新浪 `stock_zh_a_hist_sina(adjust="")` OK 10 行；
腾讯 `stock_zh_a_hist_tx(adjust="")` OK 10 行（2026-12-18
曾超时 BLOCKED）；Baostock
`query_history_k_data_plus(adjustflag=3)` OK 10 行
（2026-12-18 曾登录连接重置 BLOCKED）。目录中
akshare_tx / baostock 探针记录同步更新（两条均未入业务
库，payload 更新不产生版本冲突；已入业务库 8 条 payload
未改）。

逐格对账（新增纯函数 `compare_stock_daily_sample`，
EXACT 仅零差、量额单位未声明恒 UNRESOLVED、复权口径
门禁同 ETF）：

| 对照 | OHLC | 量 | 额 |
|---|---:|---|---|
| 新浪 vs 腾讯 | **40/40 EXACT** | 腾讯四舍五入至百位，差 ≤45（10/10 非零）UNRESOLVED | 差 ≤46 UNRESOLVED |
| 新浪 vs Baostock | **40/40 EXACT** | 10/10 全等，单位未声明仍 UNRESOLVED | 亚元差最大 0.50 UNRESOLVED |

两对均 PENDING_VERIFICATION，blockers=
INDEPENDENCE_UNKNOWN / VOLUME_UNIT_UNVERIFIED /
AMOUNT_UNIT_UNVERIFIED（复权同为明确请求的 NONE，
COMPARABLE；未声明口径恒 UNKNOWN 不冒充 NONE）。
全等只证转载保真，不证独立生产、不升 VERIFIED。
探针数据未入库、未扩大采集；股票谱系入业务库/正式
准入待裁决。

## 4. 测试与门禁

新测试 `test_quant2_c22_exchange_seed_industry_stock.py`
6 节点（目录 26/申万 UNKNOWN、股票探针记录诚实性、
seed 幂等 26+五对及股票/申万对 UNKNOWN、新浪-腾讯
40/40 EXACT PENDING+量舍入保留、新浪-Baostock 40/40
EXACT PENDING+未声明口径门禁、业务 seed 范围严格四所
4 条）。Docker 必测集 378→384，脚本/计数断言全同步；
C17–C21 目录计数断言 25→26 同步。

**VERIFIED 仍 0。** 缺口未齐：①转载全等不证独立生产；
②授权 UNVERIFIED（四所/申万/腾讯/Baostock 条款未核）；
③修订政策 UNKNOWN；④量额单位未声明；⑤DCE 反爬
BLOCKED 无样本；⑥行业第二源 BLOCKED、分类 PIT 历史
UNKNOWN。CROSS_SOURCE_VERIFIED 维持 BLOCKED，
AUTHORITATIVE_CALENDAR=UNKNOWN、正式研究/A03/live
BLOCKED 不变，formal 恒 false、权重 0。

## 5. 待所有者裁决（不自授）

1. **申万行业指数谱系入业务库**（akshare_sw_industry_
   index）：批准则 one-off seed（UNVERIFIED/UNKNOWN
   不变）；行业分类/成份 PIT 需 INDUSTRY 域迁移
   （0033 暂缓中）另行裁决。
2. **股票谱系入业务库**（akshare_sina / akshare_tx /
   baostock 等 STOCK_DAILY）：批准则 one-off seed；
   正式采集准入另裁决（条款未核，批准即接受个人研究
   低频合规风险）。
3. **官方日数据正式准入**（SHFE/CZCE/INE/GFEX 任一，
   C21 §5 遗留）：逐合约日线入库对账；DCE 反爬不绕，
   准入亦无采集路径。
4. 其余旧谱系（目录 26 条中业务库 12 条后余 14 条）、
   中证/国证与东财 ETF 正式准入、Tushare 仍待裁决。
5. 下一域候选：公司行为原件、基金净值第二源扩样、
   行业二级/三级分类探针（同源内部一致性口径）。

## 6. PC Docker 验收

候选 81482e90cbda49ae451819bf31c10ab27ec6663d（首候选
641fd08 Docker 381/384，C18 三节点失败保留，修复范围
后新候选复跑），PC 独立 clone
C:\Users\Public\lianghua-c22-20261227（业务 Compose
目录未 checkout、运行 api 未重启）：W1 entry PASS，
Docker 全量 **384 passed**（JUnit tests=384 failures=0
errors=0 skipped=0），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，exit 0。
manifest_sha256=
867c6ddce2458f658913a20dce3c686688e1ce285395841779a851c5caf0fd49，
junit_sha256=
c00094a5af165ef203abf1b5626f5d66b4b507e12c31e3c6f2170ebee9a48e27，
验收日志在 PC AppData\Local\lianghua-d02bc02\
20261227004637-903989\acceptance.log。
