# C20 ETF 谱系入业务库 + 商品域跨源小样本报告

日期：2026-12-26。分支 feature/d02-b-c02-authoritative-calendar，
基线 678ce7e（C19 归档），main a0da1a2 不合并，开关全关，
formal_use_allowed=false 全域不变，VERIFIED 仍 0。

所有者批准（2026-12-26）：ETF 谱系入业务库并继续下一域。
本轮不做新源正式准入、不扩大采集、不自授 VERIFIED；
商品谱系入业务库/正式采集仍须所有者另行裁决（见 §6）。

21:10 NAV 每日批次先核状态：22:50 只读核验 sync_running=0、
无 one-off 容器运行、NAV 773,175 行/262 只（批次已结束），
运行 api 23 开关全 false、4 名单空、health ok、quant2
status 404、alembic 0032、lineage 3（C18 INDEX_DAILY）。
批次避让满足后才写业务库。

## 1. ETF_DAILY 谱系 seed 入业务库（2 条）

范围：`akshare_em_etf` / `akshare_sina_etf` 两条，不 seed
全目录（目录本轮 18→21，含 §2 商品 3 条；业务库此前仅
C18 的 3 条 INDEX_DAILY）。执行材料
`evidence/c20-etf-lineage-seed/`（脚本/compose/runner/结果
JSON/SHA256SUMS），one-off 容器临时开关仅
QUANT2_ENABLED + QUANT2_CROSS_SOURCE_ENABLED，名单全空，
运行 api 未重启，身份锁定 db=private_fund_manager
user=pfm alembic=0032_quant2_c09_cov，sync_running=0
才写，available_at=登记观察时间（FIRST_OBSERVED/B），
不倒填至 C19 探针日。授权 UNVERIFIED、独立性 UNKNOWN、
量额单位 UNKNOWN 不变；seed 后对独立性复核 UNKNOWN、
独立源数 NULL。

执行结果（2026-12-26 23:15，批次结束后）：dry-run
`DRY_RUN_WOULD_SEED`（3→3）→ seed **`SEEDED`**（两条
INSERTED v1，lineage 3→5，available_at=
2026-12-26T15:15:21.078100+00:00 FIRST_OBSERVED/B）→
seed 再跑 `ALREADY_SEEDED_IDEMPOTENT`（两条 DUPLICATE）
→ status 复核对 UNKNOWN/独立源数 NULL。四步 exit 0，
运行 api 未重启、23 开关全 false、名单空、health ok、
quant2 404；funds 30915/nav 773175（262 只）/holdings
268/news 40/links 97/impacts 0/calendar 1460/
index_daily 0/etf_daily 0 不变。详见
`evidence/c20-etf-lineage-seed/EXECUTION-RECORD.md`。

## 2. 下一域选择：商品（COMMODITY）

选商品的依据：DATA_DOMAINS 已含 COMMODITY（无需迁移，
0033 暂缓不触碰）；C08 商品治理工程已封存但数据 MISSING、
无谱系无对账；新浪主力连续与上期所官方日数据均在
AKShare 个人研究低频授权内可探。股票域已有 B03/B05
深水区、行业域无 lineage 域枚举（需迁移）、持仓披露无
域枚举且单源，故本轮商品优先。

谱系登记（目录 18→21）：

| provider_id | upstream | 接口 | 角色 | 口径 | 授权 | 独立性 |
|---|---|---|---|---|---|---|
| akshare_sina_futures_main | sina | futures_main_sina | AGGREGATOR | MAIN_CONTRACT_SPLICED | UNVERIFIED | UNKNOWN |
| akshare_em_futures | eastmoney | futures_hist_em（fqt=1） | AGGREGATOR | MAIN_CONTRACT_ADJUSTED | UNVERIFIED | UNKNOWN |
| akshare_shfe_daily | shfe | futures_daily_shfe | OFFICIAL | SINGLE_CONTRACT | UNVERIFIED | UNKNOWN |

三条价/量/额/持仓单位全 UNKNOWN（接口无单位声明），
修订政策 UNKNOWN。seed 幂等（隔离库 21 INSERTED→21
DUPLICATE），三对独立性 UNKNOWN、独立源数 NULL；
akshare_sina/akshare_em（股票域）对同上游商品标签为
SAME_UPSTREAM（负证据）。既有 18 条未改。商品谱系
**未入业务库**（不在本轮批准内，见 §6 决策项）。

## 3. 低频探针与逐格对账

AKShare 1.20.81，2026-12-26T14:50:56Z–14:57:40Z VM 出口
+ PC 出口东财补探，间隔 ≥3.5s，失败即停不重试、不绕
限流。available_at=观察时间（FIRST_OBSERVED），不倒填。
证据 `evidence/c20/`（JSON+summary，只存计数/哈希/分类，
不转载完整上游行情）。

- 新浪主力连续：3/3 OK，AU0/RB0/CU0 各 78 行
  （2026-09-01→2026-12-25），无缺失无重复、日期单调；
  OHLC/结算价 936 格全为品种 tick 整数倍（AU 0.02、
  RB 1、CU 10，量级观察非单位声明）。
- 上期所官方日数据：2/2 OK（20261224/20261225，各
  312 合约行）。
- 东财：**BLOCKED 双出口**。VM 先 symbol 格式错误
  （AU0 形式 KeyError 'AU'，接口须中文名如沪金主连），
  改中文名后 futsse-static 主机代理断连；PC 出口 one-off
  容器（无 DB、运行 api 未重启、开关复核 23 false）
  push2 限流。均失败即停、未重试，未取得东财数值对，
  不宣称三源对账。

逐格对账（`compare_commodity_daily_sample` 实跑，新浪主连
vs 上期所最大持仓量合约，容差=品种 tick）：

| 对照 | 合约（两日） | OHLC EXACT | 结算 EXACT | 持仓 EXACT | 量 EXACT |
|---|---|---:|---:|---:|---:|
| AU0 vs 上期所 | AU2702 | 8/8 | 2/2 | 2/2 | 1/2（12-25 差 1） |
| RB0 vs 上期所 | RB2705 | 8/8 | 2/2 | 2/2 | 2/2 |
| CU0 vs 上期所 | CU2702 | 8/8 | 2/2 | 2/2 | 2/2 |
| **合计** | — | **24/24** | **6/6** | **6/6** | **5/6** |

三对均 PENDING_VERIFICATION，blockers=BASIS_MISMATCH /
ROLLOVER_EVIDENCE_MISSING / INDEPENDENCE_UNKNOWN /
VOLUME_UNIT_UNVERIFIED / AMOUNT_UNIT_UNVERIFIED /
OPEN_INTEREST_UNIT_UNVERIFIED。AU 量差 1（新浪 148283 vs
上期所 148284）如实保留，时点/修订未解，不改数不放宽。
全等只证新浪转载保真 + 样本两日主连合约身份（最大持仓
量合约），不证独立生产、不证一般换月规则、不升 VERIFIED。

量纲（未核实，如实 UNKNOWN）：三接口 docstring/源码均无
单位声明。价量级 AU 元/克样、RB/CU 元/吨样；上期所
turnover 与万元样量级相容（量×结算价×合约乘数比 ≈1e4）。
量级永不自动升级：量/额/持仓恒 UNRESOLVED 不参与比较。

## 4. 纯函数比较服务与测试

`compare_commodity_daily_sample`（cross_source_service，
纯函数无 DB，复用 C17 分类核）：逐字段 EXACT/
WITHIN_TOLERANCE/CONFLICT/MISSING（非零差永不 EXACT）；
**price_tolerance 必填无默认**（tick 逐品种：AU 0.02、
RB 1、CU 10，统一容差会制造冲突或一致，缺失/非正
fail-closed）；口径门（SPLICED vs ADJUSTED vs
SINGLE_CONTRACT unlike→BASIS_MISMATCH、UNKNOWN→
BASIS_UNVERIFIED）；拼接/调整序列恒记
ROLLOVER_EVIDENCE_MISSING（C08 换月证据 BLOCKED，拼接
序列永不作单合约历史）；量/额/持仓单位未核实恒
UNRESOLVED。纯函数不绑谱系版本、不查授权，即使传入
INDEPENDENT_EVIDENCED 且口径/单位全证也不升 VERIFIED，
verified_count 恒 0、formal 恒 false。

新测试 `test_quant2_c20_commodity_cross_source.py` 7 节点
（谱系登记三条、seed 幂等+三对 UNKNOWN+同上游负证据、
分类四态 tick 容差、口径门+换月 blocker、量额持仓
UNRESOLVED、缺失 UNRESOLVED、输入契约 fail-closed）。
Docker 必测集 365→372，脚本/计数断言全同步。C17/C18/C19
目录计数断言 18→21 同步。

本地回归：C20+C19+C18+C17+B05 跨源共 81 passed，
1 failed 为既有保留的 300750 B04 FAIL（基线 HEAD 同样
失败，已核；不删不弱化不放宽）。

## 5. VERIFIED 判定与门禁

**VERIFIED 仍 0。** 缺口任一未齐即不升：①新浪为交易所
行情转载，全等不证独立生产；②授权三方 UNVERIFIED
（上期所条款未核、东财/新浪无许可）；③修订政策 UNKNOWN
（AU 量差 1 为实证）；④量额持仓单位未声明；⑤换月规则
未披露（样本日身份≠一般规则）。CROSS_SOURCE_VERIFIED
维持 BLOCKED，AUTHORITATIVE_CALENDAR=UNKNOWN、正式研究/
A03/live BLOCKED 不变，formal 恒 false、权重 0。商品
业务库 0 行未写，探针数据未入库、未扩大采集；商品状态
由 MISSING 升为「样本证据 PENDING」（工程+样本，非准入）。

## 6. 待所有者裁决（不自授）

1. **商品谱系 3 条入业务库**：批准则 one-off 容器 seed
   （UNVERIFIED/UNKNOWN 不变、批次避让），不产生
   VERIFIED；拒绝则仅代码目录。
2. **上期所官方日数据正式准入**：是否批准
   futures_daily_shfe 为商品域正式采集源（逐合约日线
   入库对账，低频、开关默认关）？仍不产生 VERIFIED；
   条款未核，批准即接受个人研究低频合规风险。
3. **其余 13 条旧谱系入业务库**（股票/公司行为/基金
   净值等，C18 §4.2 遗留；目录 21 条中已入业务库 5 条、
   商品 3 条见决策 1）与中证/国证、东财 ETF 正式准入
   仍待裁决。
4. **Tushare/Baostock** 仍待决策，本轮未触碰。
5. DCE/CZCE/INE/GFEX 官方日数据谱系登记（普通开发，
   下轮可自主推进探针+登记，不入业务库）。

## 7. PC Docker 验收

候选 52cb597febb9e75d5102bfa3b03245b972e83729，PC 独立
clone C:\Users\Public\lianghua-c20-20261226（业务 Compose
目录未 checkout、运行 api 未重启）：W1 entry PASS
（selftest 34/34、static 52/52、preflight PASS），
Docker 全量 **372 passed**（260.41s，JUnit tests=372
failures=0 errors=0 skipped=0），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，exit 0，首轮
通过。manifest_sha256=
f19b1e24f05ef929c922343a42933aa4cb67d22f5ce31985f8bc896a087f5c7e，
junit_sha256=
b52a73d7e21f1948e14f7db77a562fd6c22a3b79a0094911e46e4f877d499bed，
验收日志在 PC AppData\Local\lianghua-d02bc02\
20261226230641-750264\acceptance.log。

## 证据 SHA256

- evidence/c20/commodity-cross-source-result.json 与
  commodity-cross-source-summary.md（哈希见 git 历史）；
  原始响应 CSV SHA256 全量见证据 JSON calls[]。
- evidence/c20-etf-lineage-seed/SHA256SUMS（seed 执行材料）。
