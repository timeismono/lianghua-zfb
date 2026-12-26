# C23 申万+股票谱系入业务库 + 二级/公司行为探针报告

日期：2026-12-27。分支 feature/d02-b-c02-authoritative-calendar，
基线 adb04cf（C22 归档，Docker 384，业务库 lineage=12），
main a0da1a2 不合并，开关全关，formal_use_allowed=false
全域不变，VERIFIED 仍 0。

所有者批准（2026-12-27，C23 一轮）：申万+股票相关谱系
seed 入业务库，并继续下一域可行者探针。本轮不做新源正式
准入、不扩大采集、不自授 VERIFIED。

## 1. Seed 范围（4 条，12→16）

`akshare_sw_industry_index`（INDEX_DAILY）+ `akshare_sina` /
`akshare_tx` / `baostock`（STOCK_DAILY，C22 探针 OK 三源）。
不入：`akshare_em`（push2 限流无样本）、`tushare`
（BLOCKED，无注册/token 裁决）、复权因子/公司行为/基金
净值 8 条（异域，仍目录登记）。目录 26 条不变，seed 后
业务库 16 条、目录仅登记余 10 条。执行材料
`evidence/c23-sw-stock-lineage-seed/`（脚本/compose/runner），
one-off 容器临时开关仅 QUANT2_ENABLED +
QUANT2_CROSS_SOURCE_ENABLED，名单全空，运行 api 不重启，
身份锁定 db=private_fund_manager user=pfm
alembic=0032_quant2_c09_cov，sync_running=0 才写（21:10
NAV 批次避让），available_at=登记观察时间
（FIRST_OBSERVED/B），不倒填至 C22 探针日。授权
UNVERIFIED、独立性 UNKNOWN、修订政策 UNKNOWN 不变；
单位如目录原样（新浪 SHARES/CNY 已声明，腾讯/Baostock/
申万量额 UNKNOWN）。seed 后五对独立性复核（股票三对 +
申万 vs 中证/新浪指数）UNKNOWN、独立源数 NULL。

执行结果（2026-12-27 01:20 Asia/Shanghai，批次结束后）：
dry-run `DRY_RUN_WOULD_SEED`（12→12）→ seed **`SEEDED`**
（四条 INSERTED v1，lineage 12→16，available_at=
2026-12-26T17:20:06.115625+00:00 FIRST_OBSERVED/B）→
seed 再跑 `ALREADY_SEEDED_IDEMPOTENT`（四条 DUPLICATE）
→ status 复核五对 UNKNOWN/独立源数 NULL。四步 exit 0，
运行 api 未重启、23 开关全 false、health ok、quant2
404；funds 30915/nav 773175（262 只）/holdings 268/
news 40/links 97/impacts 0/calendar 1460/index_daily 0/
etf_daily 0 不变。详见
`evidence/c23-sw-stock-lineage-seed/EXECUTION-RECORD.md`。

## 2. 下一域探针：申万二级不可行 + 分红二级视图

选型：申万二级（同源内部一致性、无新源准入）与公司行为
分红视图（目录已登记两源）并行低频探针；净值第二源扩样
需逐管理人站点核条款，本轮不扩。证据 `evidence/c23/`，
PC 出口 one-off、间隔 ≥4s、失败即停不重试。

- `index_second_info_sw` / `index_third_info_sw`：**均 0 行
  空返回** BLOCKED_EMPTY，未重试。二级/三级分类经此接口
  当前不可得，二级成份/指数探针无从执行；不以空返回
  冒充「无二级行业」，分类层级/PIT 历史继续 UNKNOWN
  （INDUSTRY 域迁移 0033 暂缓不触碰）。
- `stock_dividend_cninfo(600519)` OK 31 行：最新实施公告
  2026-06-22、除权 2026-06-26、10派280.2423（含税）。
- `stock_history_dividend_detail(600519)` OK 32 行（降序）。
  两视图行数/口径差异未逐格对账（新浪公告阶段未声明、
  巨潮为二级视图非公告原件），不升 VERIFIED；公司行为
  原件（公告 PDF 原件准入）仍缺，待裁决。

探针数据未入库、未扩大采集；目录 payload 未改（已 seed
16 条 payload 冻结不变，避免版本冲突）。

## 3. 测试与门禁

新测试 `test_quant2_c23_sw_stock_seed.py` 6 节点（目录 26
不变/16+10 划分、seed 四条 UNKNOWN 与单位原样、东财/
Tushare 排除理由、seed 幂等 26+五对 UNKNOWN、探针诚实性、
业务 seed 范围 16）。Docker 必测集 384→390，脚本/计数
断言全同步。

**VERIFIED 仍 0。** 缺口未齐：①转载全等不证独立生产；
②授权 UNVERIFIED（申万/新浪/腾讯/Baostock 条款未核）；
③修订政策 UNKNOWN；④腾讯/Baostock/申万量额单位未声明；
⑤申万二级空返回、行业第二源东财限流 BLOCKED、分类 PIT
历史 UNKNOWN；⑥公司行为原件缺失。CROSS_SOURCE_VERIFIED
维持 BLOCKED，AUTHORITATIVE_CALENDAR=UNKNOWN、正式研究/
A03/live BLOCKED 不变，formal 恒 false、权重 0。谱系入
业务库仅使 PIT 证据可绑定，不产生采集准入或研究许可。

## 4. 待所有者裁决（不自授）

1. **公司行为谱系入业务库**（cninfo/sina/em_fhps 分红
   3 条）与公告原件准入路径（原件下载/哈希/评审）。
2. **基金净值谱系入业务库**（4 条）与净值第二源扩样
   （逐管理人条款核查后）。
3. **复权因子谱系**（akshare_sina_factor）入业务库。
4. 东财股票/行业（限流）、Tushare 注册、官方日数据正式
   准入、0033（INDUSTRY 域/NASDAQ/NYSE）仍待裁决。
5. 下一域候选：净值第二源扩样、公司行为原件小样、
   股票第二样本扩样（如 000001/300750 三源对账）。

## 5. PC Docker 验收

候选 764b1a9380d0331d3e706d1aacb529f220682c77，PC 独立
clone C:\Users\Public\lianghua-c23-20261227（业务 Compose
目录未 checkout、运行 api 未重启）：W1 entry PASS，
Docker 全量 **390 passed**（JUnit tests=390 failures=0
errors=0 skipped=0），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，exit 0。
manifest_sha256=
c21ed7b30f1d9c13b332ac14bed59f9fbfa0211d62aca0b6a27bbbd4c0315ac2，
junit_sha256=
7d9c6fe7094732bdcb5598cf7e972b4b736d610e8cac99cf220f70a1f196732a，
验收日志在 PC AppData\Local\lianghua-d02bc02\
20261227010636-717179\acceptance.log。
