# C24 公司行为/净值/复权因子谱系入业务库 + 净值第二源扩样报告

日期：2026-12-27。分支 feature/d02-b-c02-authoritative-calendar，
基线 1fd8b3c（C23 归档，Docker 390，业务库 lineage=16），
main a0da1a2 不合并，开关全关，formal_use_allowed=false
全域不变，VERIFIED 仍 0。

所有者批准（2026-12-27，C24 一轮）：公司行为等谱系入业务库
并继续下一域。本轮不做新源正式准入、不扩大采集、不自授
VERIFIED。

## 1. Seed 范围（7 条，16→23）

证据已备者 seed：`akshare_cninfo_dividend` /
`akshare_sina_dividend` / `akshare_em_fhps`
（CORPORATE_ACTION，B04 探针 29-32 行 + C23 巨潮 31 行/
新浪 32 行）、`eastmoney_fund_nav` / `efunds_official_nav` /
`foresightfund_official_nav`（FUND_NAV，C03 探针 + C24 扩样）、
`akshare_sina_factor`（ADJUST_FACTOR，B04/B05 采集）。
跳过并记录：`nffund_official_nav`（C03 BLOCKED、无成功观察，
证据未备，不因批准冒充证据）、`akshare_em`（push2 限流无样本）、
`tushare`（BLOCKED，无注册/token 裁决）。目录 26 条不变，seed 后
业务库 23 条、目录仅登记余 3 条。执行材料
`evidence/c24-corp-nav-factor-lineage-seed/`，one-off 容器临时
开关仅 QUANT2_ENABLED + QUANT2_CROSS_SOURCE_ENABLED，名单全空，
运行 api 不重启，身份锁定 db=private_fund_manager user=pfm
alembic=0032_quant2_c09_cov，sync_running=0 才写（21:10 NAV
批次避让），available_at=登记观察时间（FIRST_OBSERVED/B），
不倒填。授权 UNVERIFIED、独立性 UNKNOWN、修订政策 UNKNOWN
不变；巨潮为二级视图非公告原件、新浪分红公告阶段未声明、
东财净值为转载（生产链未证）、复权因子与 akshare_sina 同上游
永不独立。seed 后六对独立性复核（公司行为三对 + 净值三对）
UNKNOWN、独立源数 NULL。

执行结果（2026-12-27 02:14 Asia/Shanghai）：dry-run
`DRY_RUN_WOULD_SEED`（16→16）→ seed **`SEEDED`**（七条
INSERTED v1，lineage 16→23，available_at=
2026-12-26T18:14:19.812568+00:00 FIRST_OBSERVED/B）→
seed 再跑 `ALREADY_SEEDED_IDEMPOTENT`（七条 DUPLICATE）→
status 复核六对 UNKNOWN/独立源数 NULL。四步 exit 0，
运行 api 未重启（StartedAt 全程不变）、23 开关全 false、
health ok、quant2 404；funds 30915/nav 773175（262 只）/
holdings 268/news 40/links 97/impacts 0/calendar 1460/
index_daily 0/etf_daily 0 不变。详见
`evidence/c24-corp-nav-factor-lineage-seed/EXECUTION-RECORD.md`。

## 2. 下一域：净值第二源扩样（易方达官网 vs 东财）

已知 C03 接口低频探针（PC 出口 one-off、间隔 ≥4s、无重试、
429 即全停未触发，6/6 HTTP 200）：东财 pingzhongdata vs
易方达官网 CDN，110011 连续性 + 005827/110022 扩样（身份以
东财 payload fS_name 核实）。共同 nav_date 最近 60 日
（2026-09-28..2026-12-25）逐格对账：单位净值 179 EXACT +
1 WITHIN_PRECISION（110011 2026-11-26 东财浮点表示
3.9878999999999998 vs 官网 3.9879，diff 2E-16）+ 0 CONFLICT；
累计净值 180/180 EXACT。证据 `evidence/c24/`。

保留失败：初版解析以 UTC 转换东财 epoch-ms 使 nav_date 早
一日，假冲突 179/180；根因为东财时间戳为 Asia/Shanghai
午夜，修正 CST 后以已保存 body 离线重对账（未重新请求），
假冲突不删除、不冒充真实冲突。

诚实边界：业务库净值 262 只不含 110011，本轮为两外部源
对账，未与业务库逐格对账；数值一致仅
PENDING_VERIFICATION，东财转载生产链未证、授权 UNVERIFIED、
修订 UNKNOWN、独立性 UNKNOWN，不构成新源正式准入。
探针数据未入库、未扩大采集；目录 payload 未改。

## 3. 测试与门禁

新测试 `test_quant2_c24_corp_nav_factor_seed.py` 6 节点（目录
26 不变/23+3 划分、seed 七条 UNKNOWN 与单位原样、南方/东财
股票/Tushare 排除理由、seed 幂等 26+六对 UNKNOWN、探针
诚实性、业务 seed 范围 23）。Docker 必测集 390→396，脚本/
计数断言全同步。既存 300750 FAIL 保留不删不弱化。

**VERIFIED 仍 0。** 缺口未齐：①转载全等不证独立生产；
②授权 UNVERIFIED（巨潮/新浪/东财/易方达/前海开源条款未核）；
③修订政策 UNKNOWN；④公司行为原件（公告 PDF）仍缺；
⑤南方净值无成功观察、东财股票限流、Tushare 未注册；
⑥申万二级空返回、行业 PIT 历史 UNKNOWN。
CROSS_SOURCE_VERIFIED 维持 BLOCKED，
AUTHORITATIVE_CALENDAR=UNKNOWN、正式研究/A03/live BLOCKED
不变，formal 恒 false、权重 0。谱系入业务库仅使 PIT 证据
可绑定，不产生采集准入或研究许可。

## 4. 待所有者裁决（不自授）

1. 南方基金净值（nffund）重试探针/条款核查后 seed 与否；
   东财股票、Tushare 注册、0033 仍待裁决。
2. 公司行为公告原件准入路径（原件下载/哈希/评审）。
3. 净值第二源正式准入（逐管理人条款核查后）与扩至业务库
   已同步基金逐格对账（待 110011 等入批次或选已同步易方达
   基金）。
4. 下一域候选：股票第二样本扩样（000001/300750 三源对账）、
   公司行为原件小样、申万二级替代路径。

## 5. PC Docker 验收

候选 3b9f415f41e3c2f37358022570a4aac9ff55cb3f，PC 独立
clone C:\Users\Public\lianghua-c24-20261227（业务 Compose
目录未 checkout、运行 api 未重启）：W1 entry PASS，
Docker 全量 **396 passed**（JUnit tests=396 failures=0
errors=0 skipped=0），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，exit 0。
manifest_sha256=
d5d50e10f9a0ff81e4194f9b97394522b891d45ad65698a0f2ac3458ab9d8760，
junit_sha256=
c9960c11e41bea2922b954b5bdbcadb4ca47df4b555aa00c09d638b7b1c379d6，
验收日志在 PC AppData\Local\lianghua-d02bc02\
20261227020102-916421\acceptance.log。保留失败：首轮 W1
以 CRLF 工作区哈希作期望值被 LF 哈希门禁拒绝（exit 1，
修正期望值后复跑 PASS）；净值探针初版 UTC 日期错位假冲突
179/180（见 §2）。
