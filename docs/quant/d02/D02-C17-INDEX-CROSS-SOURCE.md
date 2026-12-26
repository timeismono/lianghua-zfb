# C17 指数域跨源小样本报告

日期：2026-12-26。分支 feature/d02-b-c02-authoritative-calendar，
基线 2147c2f，main a0da1a2 不合并，开关全关，
formal_use_allowed=false 全域不变，业务库未写（谱系 seed
仅隔离库验证；业务库登记须所有者批准，见 §6 决策项）。

背景：C03 基金净值 79/79 EXACT 但 PENDING、VERIFIED=0
（东财生产链/授权/修订政策缺口）。可行性报告推荐指数域
第二源新浪（主）+中证/国证官网，先补单位/授权登记再扩
60 日样本（B01-R1 此前 13 日一致）。本轮只做可行性/独立性
证据+谱系登记 UNKNOWN，不制造 VERIFIED；新源正式准入
须所有者批准。

## 1. 谱系登记（目录 13→16）

`cross_source_service.SOURCE_LINEAGE` 新增 3 条 INDEX_DAILY，
与 `index_foundation_service` 源映射（SOURCE_UPSTREAMS /
SOURCE_INTERFACES）逐项一致（测试锁定）：

| provider_id | upstream | 接口 | 角色 | 授权 | 独立性 | 量/额单位 |
|---|---|---|---|---|---|---|
| akshare_sina_index | sina | index_zh_daily_sina | AGGREGATOR | UNVERIFIED | UNKNOWN | UNKNOWN/UNKNOWN |
| akshare_csindex | csindex | index_hist_csindex | OFFICIAL | UNVERIFIED | UNKNOWN | UNKNOWN/UNKNOWN |
| akshare_cni | cni | index_hist_cni | OFFICIAL | UNVERIFIED | UNKNOWN | UNKNOWN/UNKNOWN |

每条 detail 含缺口：新浪生产链（是否转载发布机构/交易所
行情）未证；中证/国证站点条款与指数许可未取得原文；
三方修订政策 UNKNOWN；量额单位上游未声明。seed 幂等
（隔离库 16 INSERTED→16 DUPLICATE），三对
independence_assessment 全 UNKNOWN、独立源数 NULL；
akshare_sina（股票域）vs akshare_sina_index 同上游
SAME_UPSTREAM（负证据）。既有 13 条未改。

## 2. 低频探针与 60 日样本

VM 出口，AKShare 1.20.81，2026-12-26T07:10:09Z–07:10:36Z
共 6 次调用（新浪 ×3、中证 ×2、国证 ×1，每接口 ≤3 次），
间隔 ≥3.5s，失败即停不重试；6/6 成功，无限流信号，
未改 PC 探针。available_at=观察时间（FIRST_OBSERVED），
不倒填。证据 `evidence/c17/`（JSON+summary，只存差异
分类/计数/哈希，不转载完整上游行情）。

窗口每对近 60 共同交易日 2026-09-28→2026-12-25，
OHLC 容差 0.01，非零差永不 EXACT：

| 对照 | EXACT | WITHIN_TOLERANCE | CONFLICT | MISSING | 最大差 |
|---|---:|---:|---:|---:|---:|
| CSI:000300 新浪 vs 中证 | 30 | 210 | 0 | 0 | 0.005 |
| SZSE:399001 新浪 vs 国证 | 20 | 220 | 0 | 0 | 0.0009 |
| CSI:000905 新浪 vs 中证 | 21 | 219 | 0 | 0 | 0.005 |
| **合计（720 格）** | **71** | **649** | **0** | **0** | — |

扩样结论：13 日一致在 60 日窗口保持，零冲突零缺失。
精度形态为观察（新浪 3 位/中证 2 位/国证 4 位小数），
无 reported-precision 元数据，不记 ROUNDING。

## 3. 单位核实（未核实，如实 UNKNOWN）

上游三方均未声明量额单位，量/额不参与比较，记
UNRESOLVED。量级旁证（不构成单位声明）：

- 中证成交量与新浪数值 60/60 日 ×2 指数逐日全等
  （同数值标度）；中证成交金额 ×1e8/新浪成交量
  ≈15.99–25.26，与「亿元」量级相容。
- 国证成交量与新浪之比 3.4–3.6M 且非常数倍，量本身
  口径 UNRESOLVED；成交额量级与亿元相容。
- 涨跌幅：中证与百分数形态相容；国证经 AKShare 源码
  除以 100（小数形式，库内变换非上游声明）。

单位升级须上游官方声明原文（官网字段说明/许可文件），
量级相容永不自动升级。

## 4. 纯函数比较服务与测试

`compare_index_daily_sample`（cross_source_service，纯函数
无 DB）：逐字段 EXACT/WITHIN_TOLERANCE/CONFLICT/MISSING
分类；量额单位未核实恒 UNRESOLVED（数值全等也不比）；
冲突→CONFLICTED、缺失→UNRESOLVED、一致→
PENDING_VERIFICATION。纯函数不绑谱系版本、不查授权，
即使传入 INDEPENDENT_EVIDENCED 也不升 VERIFIED
（VERIFIED 唯一路径是 DB 绑定的 B05 流程），
verified_count 恒 0、formal 恒 false。

新测试 `test_quant2_c17_index_cross_source.py` 7 节点
（谱系登记/映射一致、seed 幂等+三对 UNKNOWN+同上游负
证据、分类四态、缺失 UNRESOLVED、量额 UNRESOLVED、
一致不升 VERIFIED、输入契约 fail-closed+容差边界）。
Docker 必测集 348→355，脚本/计数断言全同步，节点经
required_nodes.txt 文件机制。

本地回归：C17 7 passed；B05 跨源+B01 指数+rehearsal
脚本节点共 58 passed，1 failed 为既有保留的 300750
B04 FAIL（基线 2147c2f 同节点同环境复跑同样失败，
非本轮引入，不删不弱化）。

## 5. VERIFIED 判定与门禁

**VERIFIED 仍 0。** 缺口任一未齐即不升：①新浪生产链
未证，与发布机构官网可能同源转载，数值一致不能排除；
②三方授权 UNVERIFIED（中证/国证指数许可通常付费，
条款原文未核）；③修订政策 UNKNOWN；④量额单位未声明。
三对记 PENDING_VERIFICATION。CROSS_SOURCE_VERIFIED
维持 BLOCKED，AUTHORITATIVE_CALENDAR=UNKNOWN 不变，
正式研究/A03/live BLOCKED 不变。指数日线业务库仍
0 行，本轮探针数据未入库、未扩大采集。

## 6. 决策简报（待所有者）

1. **csindex/cni 正式准入**：是否批准以中证/国证官网为
   指数域第二源正式采集（登记优先级+入库对账）？批准
   前仅小样本证据，不采集不入库。
2. **授权条款核查**：中证/国证站点条款与指数许可原文
   核查（个人研究低频是否在许可内、是否需付费许可）；
   新浪协议 RESTRICTED 既有记录不变。
3. **业务库谱系登记**：3 条 INDEX_DAILY 谱系 seed 入
   业务库须批准（本轮仅隔离库验证，业务库未写）。
4. **Tushare/Baostock**：仍待决策（Tushare 注册/积分、
   Baostock 连通性未证），本轮未触碰。
5. **单位声明取得**：如批准准入，量额单位须以官网
   字段说明原文登记后才参与比较。

## 7. PC Docker 验收

候选 b91ccb4f4b932026b8244d28e026ba55746103ac，PC 独立
clone C:\Users\Public\lianghua-c17-20261226（业务 Compose
目录未 checkout、运行 api 未动、业务库未写）：
W1 entry PASS（selftest 34/34、static 52/52、preflight
PASS），Docker 全量 **355 passed**（JUnit tests=355
failures=0 errors=0 skipped=0，244.87s），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，exit 0，
首轮通过无失败史。manifest_sha256=
a9f1c5320bf79114ae80c22afb0e14848442e526f809ae946b995a4df6f3b089，
junit_sha256=
75888abc226f6cc2d6286970545d36affe63e1ac58e4af35aa1814fbb329755b，
验收日志在 PC AppData\Local\lianghua-d02bc02\
20261226152129-740317\acceptance.log。

## 证据 SHA256

- evidence/c17/index-cross-source-result.json
  6db9ed1f238b22168868376536ed88eb40b81c131bf247818e79923c796cb404
- evidence/c17/index-cross-source-summary.md
  93789b88878583a17663984b46fcec8808c68344a158e2647af8ca5a7415351d
- 原始响应 CSV SHA256 全量见证据 JSON calls[]。
