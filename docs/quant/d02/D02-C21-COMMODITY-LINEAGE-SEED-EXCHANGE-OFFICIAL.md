# C21 商品谱系入业务库 + 四所官方日数据探针报告

日期：2026-12-26。分支 feature/d02-b-c02-authoritative-calendar，
基线 220cf0a（C20 归档），main a0da1a2 不合并，开关全关，
formal_use_allowed=false 全域不变，VERIFIED 仍 0。

所有者批准（2026-12-26）：3 条商品 COMMODITY 谱系 seed 入
业务库并继续下一域。本轮不做新源正式准入、不扩大采集、
不自授 VERIFIED；四所官方谱系入业务库/正式采集仍须所有者
另行裁决（见 §5）。

## 1. COMMODITY 谱系 seed 入业务库（3 条）

范围：`akshare_sina_futures_main` / `akshare_em_futures` /
`akshare_shfe_daily` 三条，不 seed 全目录（目录本轮
21→25，含 §2 四所官方 4 条仅登记；业务库此前 5 条 =
INDEX_DAILY 3 + ETF_DAILY 2）。执行材料
`evidence/c21-commodity-lineage-seed/`（脚本/compose/
runner/结果 JSON/SHA256SUMS），one-off 容器临时开关仅
QUANT2_ENABLED + QUANT2_CROSS_SOURCE_ENABLED，名单全空，
运行 api 未重启，身份锁定 db=private_fund_manager
user=pfm alembic=0032_quant2_c09_cov，sync_running=0
才写（21:10 NAV 批次避让），available_at=登记观察时间
（FIRST_OBSERVED/B），不倒填至 C20 探针日。授权
UNVERIFIED、独立性 UNKNOWN、价/量/额/持仓单位 UNKNOWN
不变；seed 后三对独立性复核 UNKNOWN、独立源数 NULL。

执行结果（2026-12-27 00:09 Asia/Shanghai，批次结束后）：
dry-run `DRY_RUN_WOULD_SEED`（5→5）→ seed **`SEEDED`**
（三条 INSERTED v1，lineage 5→8，available_at=
2026-12-26T16:09:19.454235+00:00 FIRST_OBSERVED/B）→
seed 再跑 `ALREADY_SEEDED_IDEMPOTENT`（三条 DUPLICATE）
→ status 复核三对 UNKNOWN/独立源数 NULL。四步 exit 0，
运行 api 未重启、23 开关全 false、health ok、quant2
404；funds 30915/nav 773175（262 只）/holdings 268/
news 40/links 97/impacts 0/calendar 1460/index_daily 0/
etf_daily 0 不变。首跑 dry-run 预检 version 类型 FAILED
（零写入）保留，修复后新候选全量复跑。详见
`evidence/c21-commodity-lineage-seed/EXECUTION-RECORD.md`。

## 2. 下一域：DCE/CZCE/INE/GFEX 官方日数据

C20 §6 决策 5 的普通开发项：四所官方逐合约日线谱系登记
+ 低频探针 + 对账样本。目录 21→25，新增 4 条均为
COMMODITY / OFFICIAL / SINGLE_CONTRACT / UNVERIFIED /
UNKNOWN，价/量/额/持仓单位 UNKNOWN，修订政策 UNKNOWN：

| provider_id | upstream | 接口 | 市场 | 探针 |
|---|---|---|---|---|
| akshare_dce_daily | dce | futures_daily_dce | CN_DCE | BLOCKED 双出口 |
| akshare_czce_daily | czce | futures_daily_czce | CN_CZCE | OK 247 行/日 |
| akshare_ine_daily | ine | futures_daily_ine | CN_INE | OK 66 行/日 |
| akshare_gfex_daily | gfex | futures_daily_gfex | CN_GFEX | PC 出口 OK 55 行/日 |

四条仅目录登记，**未入业务库**（seed 脚本硬校验目录
25 条、COMMODITY 7 条，seed 范围严格 C20 三条；业务库
出现四所任一即 unexpected 失败）。既有 21 条中仅
akshare_shfe_daily 的 gaps 文案更新（四所已登记），其余
未改；SHFE 本轮首次入业务库即登记新文案，无版本冲突。

## 3. 低频探针与逐格对账

AKShare 1.20.81，2026-12-26T15:21:05Z–15:26:49Z VM 出口
+ PC 出口补探 DCE/GFEX，间隔 ≥3.5s，失败即停不重试、
不绕反爬。available_at=观察时间（FIRST_OBSERVED），不
倒填。证据 `evidence/c21/`（JSON+summary，只存计数/
哈希/分类，不转载完整上游行情）。

- CZCE：2/2 OK（20261224/25，各 247 合约行）。
- INE：2/2 OK（各 66 行）。
- GFEX：VM 超时（12-24）/空（12-25），PC 出口 one-off
  容器（无 DB、运行 api 未重启、23 开关复核全 false）
  2/2 OK（各 55 行）；出口敏感未解，如实记录。
- DCE：**BLOCKED 双出口**。VM 读超时；PC 出口
  dce.com.cn 反爬 HTTP 412。未绕过、未重试，无数值
  样本，不宣称对账。
- 新浪主连 M0/SR0/SC0/SI0：4/4 OK，各 78 行
  （2026-09-01→2026-12-25），价/结算 390 格/品种全为
  tick 整数倍（M/SR 1、SC 0.1、SI 5，量级观察非单位
  声明）。

逐格对账（`compare_commodity_daily_sample` 实跑，新浪
主连 vs 官方最大持仓量合约，容差=品种 tick）：

| 对照 | 合约（两日） | OHLC | 结算 | 持仓 | 量 |
|---|---|---:|---:|---:|---:|
| SR0 vs CZCE | SR705 | 8/8 | 2/2 | 2/2 | 2/2 |
| SC0 vs INE | SC2702 | 8/8 | 2/2 | 2/2 | 0/2（差 +2/+5） |
| SI0 vs GFEX | SI2702 | 8/8 | 2/2 | 2/2 | 2/2 |
| M0 vs DCE | — | BLOCKED | — | — | — |
| **合计** | — | **24/24** | **6/6** | **6/6** | **4/6** |

三对均 PENDING_VERIFICATION，blockers=BASIS_MISMATCH /
ROLLOVER_EVIDENCE_MISSING / INDEPENDENCE_UNKNOWN /
VOLUME_UNIT_UNVERIFIED / AMOUNT_UNIT_UNVERIFIED /
OPEN_INTEREST_UNIT_UNVERIFIED。SC 量差（官方−新浪
+2/+5）如实保留，时点/修订未解，不改数不放宽。全等只
证新浪转载保真 + 样本两日主连合约身份，不证独立生产、
不证一般换月规则、不升 VERIFIED。量纲恒 UNKNOWN：
turnover 与万元样量级相容仅为观察，量/额/持仓恒
UNRESOLVED 不参与比较。

## 4. 测试与门禁

新测试 `test_quant2_c21_exchange_official.py` 6 节点
（目录 25/四所 UNKNOWN、DCE BLOCKED 记录诚实性、seed
幂等 25+四对及官方对官方 UNKNOWN、SR 精确样本
PENDING、SC 量差保留 UNRESOLVED、业务 seed 范围严格
C20 三条）。Docker 必测集 372→378，脚本/计数断言全
同步；C17–C20 目录计数断言 21→25 同步。本地回归
C17–C21 共 30 passed。

**VERIFIED 仍 0。** 缺口未齐：①新浪转载全等不证独立
生产；②授权 UNVERIFIED（四所条款未核）；③修订政策
UNKNOWN（SC 量差为实证）；④量额持仓单位未声明；⑤换月
规则未披露；⑥DCE 反爬 BLOCKED 无样本。
CROSS_SOURCE_VERIFIED 维持 BLOCKED，
AUTHORITATIVE_CALENDAR=UNKNOWN、正式研究/A03/live
BLOCKED 不变，formal 恒 false、权重 0。探针数据未
入库、未扩大采集。

## 5. 待所有者裁决（不自授）

1. **四所官方谱系 4 条入业务库**（dce/czce/ine/gfex）：
   批准则 one-off seed（UNVERIFIED/UNKNOWN 不变、批次
   避让），不产生 VERIFIED；DCE 无样本是否一并登记
   请明示。
2. **官方日数据正式准入**（SHFE/CZCE/INE/GFEX 任一）：
   逐合约日线入库对账，低频、开关默认关；条款未核，
   批准即接受个人研究低频合规风险。DCE 反爬不绕，
   准入亦无采集路径。
3. 其余 13 条旧谱系入业务库、中证/国证与东财 ETF
   正式准入、Tushare/Baostock 仍待裁决（C20 §6 遗留）。
4. 下一域候选：行业域（无 lineage 域枚举，需迁移，
   0033 暂缓不触碰）、股票域第二源、公司行为原件。

## 6. PC Docker 验收

候选 49aef51708cdde624aaf13394590b47bbd059778（首候选
f0d991a Docker 378 PASS 后 seed 预检 FAILED 零写入，
修复 version `v1` 后新候选复跑），PC 独立 clone
C:\Users\Public\lianghua-c21-20261226（业务 Compose
目录未 checkout、运行 api 未重启）：W1 entry PASS，
Docker 全量 **378 passed**（JUnit tests=378 failures=0
errors=0 skipped=0），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，exit 0。
manifest_sha256=
7e8e8ecaf2fc5b2f1ff91522af35180e556a4abbacbf6ba5c7afc37d9d40b501，
junit_sha256=
a82ecff3bae38806a34278dd6f95c18b09f85654eed6c2b909dfa3e4a0d01dd6，
验收日志在 PC AppData\Local\lianghua-d02bc02\
20261226235918-182865\acceptance.log。
