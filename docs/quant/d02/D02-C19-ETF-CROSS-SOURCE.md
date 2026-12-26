# C19 ETF 域跨源小样本报告

日期：2026-12-26。分支 feature/d02-b-c02-authoritative-calendar，
基线 8d8b78c（C18 归档），main a0da1a2 不合并，开关全关，
formal_use_allowed=false 全域不变，业务库未写（谱系 seed
仅隔离库验证；业务库登记须所有者批准，见 §6 决策项）。
21:10 NAV 每日批次运行期间只读核容器状态避让，未并发写
业务库、未重启运行 api。

背景：C17 指数 720 格零冲突 PENDING、C18 条款核查后
INDEX_DAILY 谱系 3 条入业务库，VERIFIED 仍 0。ETF 域此前
只有 B02 基础（东财/新浪接口登记、量纲 UNKNOWN、新浪复权
UNKNOWN、IOPV BLOCKED），无跨源谱系与对账。本轮补 ETF_DAILY
谱系 + 纯函数对账 + 低频探针，不制造 VERIFIED；新源正式
准入须所有者批准。

## 1. 谱系登记（目录 16→18）

`cross_source_service.SOURCE_LINEAGE` 新增 2 条 ETF_DAILY，
与 `etf_foundation_service.SOURCE_INTERFACES` 别名条目逐项
一致（测试锁定，别名与 B02 源键 akshare_em/akshare_sina
声明全等；collect_etf 分支改为按 provider 判定，别名
akshare_sina_etf 不再误入东财路径）：

| provider_id | upstream | 接口 | 角色 | 授权 | 独立性 | 量/额单位 | 复权 |
|---|---|---|---|---|---|---|---|
| akshare_em_etf | eastmoney | fund_etf_hist_em | AGGREGATOR | UNVERIFIED | UNKNOWN | UNKNOWN/UNKNOWN | NONE（adjust=""） |
| akshare_sina_etf | sina | fund_etf_hist_sina | AGGREGATOR | UNVERIFIED | UNKNOWN | UNKNOWN/UNKNOWN | UNKNOWN |

seed 幂等（隔离库 18 INSERTED→18 DUPLICATE），
em_etf vs sina_etf 独立性 UNKNOWN、独立源数 NULL；
akshare_sina/akshare_em（股票域）对同上游 ETF 标签为
SAME_UPSTREAM（负证据）。既有 16 条未改。

## 2. 低频探针（VM 出口）

AKShare 1.20.81，2026-12-26T13:14:42Z–13:15:09Z：东财
1 次（510300，2026-09-01→2026-12-26，adjust=""）+
新浪 3 次（sh510300/sz159915/sh510500），间隔 ≥3.5s，
失败即停不重试。available_at=观察时间（FIRST_OBSERVED），
不倒填。证据 `evidence/c19/`（JSON+summary，只存计数/
哈希/分类，不转载完整上游行情）。

- 东财：**BLOCKED（VM 出口 push2 限流）**，
  Push2RateLimitError，与既有 push2 限流史一致，未重试、
  未绕限流。PC 出口补探结果见 §3。
- 新浪：3/3 OK，510300 3545 行、159915 3653 行、510500
  3348 行，末日均 2026-12-25。

## 3. PC 出口东财补探与逐格对账

21:10 NAV 批次 21:43 结束（one-off 容器退出，day_count
200/200）后，经 PC 出口 one-off 容器（既有 api 镜像、
无 DB 连接、未动运行 api）补探东财 3 次，间隔 ≥3.5s：
510300/159915 OK（各 78 行，2026-09-01→2026-12-25），
510500 push2 限流失败即停未重试。东财 push2 限流为
双出口既有约束（VM 全限、PC 两次后限），正式采集须
接受限流中断口径。

逐格对账（`compare_etf_daily_sample` 实跑，近 60 共同
交易日 2026-09-28→2026-12-25，容差 0.01）：

| 对照 | EXACT | WITHIN_TOLERANCE | CONFLICT | MISSING | 最大差 |
|---|---:|---:|---:|---:|---:|
| CN_SH:510300 东财 vs 新浪 | 240 | 0 | 0 | 0 | 0.000 |
| CN_SZ:159915 东财 vs 新浪 | 240 | 0 | 0 | 0 | 0.000 |
| **合计（480 格）** | **480** | **0** | **0** | **0** | — |

两对均 PENDING_VERIFICATION，blockers=
ADJUSTMENT_BASIS_UNVERIFIED / INDEPENDENCE_UNKNOWN /
VOLUME_UNIT_UNVERIFIED / AMOUNT_UNIT_UNVERIFIED。
OHLC 全等只证转载保真（且窗口内无分红拆分事件区分
复权口径），不证独立生产、不升 VERIFIED。

## 4. 量纲核实（未核实，如实 UNKNOWN）

AKShare 1.20.81 两接口 docstring 与源码均无量/额单位
声明。新浪/东财量比 60 日×2 只恒 99.99999–100.00001（东财
手样、新浪份样，1 手=100 份量级）；东财成交额/
（新浪量×收盘价）0.95–1.03（元量级，VWAP 与收盘价差
相容）。量级相容永不自动升级：两源
volume/amount 恒 UNKNOWN，量额不参与比较，记
UNRESOLVED。单位升级须上游官方声明原文。

复权口径：东财 NONE（接口参数声明）vs 新浪 UNKNOWN，
unlike 口径对账记 blocker ADJUSTMENT_BASIS_UNVERIFIED，
agreement 上限 PENDING_VERIFICATION。

## 5. 纯函数比较服务与测试

`compare_etf_daily_sample`（cross_source_service，纯函数
无 DB，复用 C17 分类核）：逐字段 EXACT/WITHIN_TOLERANCE/
CONFLICT/MISSING（容差 0.01，非零差永不 EXACT）；量额
单位未核实恒 UNRESOLVED（数值全等也不比）；复权口径门
（UNKNOWN→ADJUSTMENT_BASIS_UNVERIFIED、已知 unlike→
_MISMATCH、同口径→COMPARABLE）；blockers 含独立性/量额
单位未证。纯函数不绑谱系版本、不查授权，即使传入
INDEPENDENT_EVIDENCED 且口径/单位全证也不升 VERIFIED，
verified_count 恒 0、formal 恒 false。

新测试 `test_quant2_c19_etf_cross_source.py` 7 节点（谱系
登记/映射一致、seed 幂等+对 UNKNOWN+同上游负证据、分类
四态、复权口径门、量额 UNRESOLVED、缺失 UNRESOLVED、
输入契约 fail-closed+容差边界）。Docker 必测集 358→365，
脚本/计数断言全同步。C17/C18 目录计数断言 16→18 同步。

本地回归：C19+C17+C18+B02 ETF+B05 跨源共 70 passed，
1 failed 为既有保留的 300750 B04 FAIL（不删不弱化）；
C04/C05 ETF 相关 13 passed。

## 6. VERIFIED 判定、门禁与决策简报

**VERIFIED 仍 0。** 缺口任一未齐即不升：①双聚合转载链
未证，数值一致不能排除同源；②授权双 UNVERIFIED（新浪
条款 RESTRICTED 既有记录）；③修订政策 UNKNOWN；④量额
单位未声明；⑤新浪复权口径 UNKNOWN。CROSS_SOURCE_VERIFIED
维持 BLOCKED，AUTHORITATIVE_CALENDAR=UNKNOWN、正式研究/
A03/live BLOCKED 不变，formal 恒 false、权重 0。ETF 日线
业务库未写，本轮探针数据未入库、未扩大采集。

待所有者裁决（可分项批准/拒绝，本轮不自授）：

1. **ETF_DAILY 谱系 2 条入业务库**：批准则 one-off 容器
   seed（UNVERIFIED/UNKNOWN 不变、available_at 首观时间、
   批次避让），不产生 VERIFIED；拒绝则仅代码目录。
2. **东财 ETF 正式准入**：是否批准 fund_etf_hist_em 为
   ETF 域正式采集源（登记优先级+入库对账，低频、开关
   默认关）？VM 出口 push2 限流为既有约束，正式采集须
   PC 出口或接受限流中断。仍不产生 VERIFIED。
3. **其余 13 条谱系入业务库**（C18 §4.2 遗留）与
   中证/国证正式准入（C18 §4.1）仍待裁决。
4. **Tushare/Baostock** 仍待决策，本轮未触碰。

## 7. PC Docker 验收

候选 3bdcf0fe87b1575f2ed1cd42bed8e56b06d0314e，PC 独立
clone C:\Users\Public\lianghua-c19-20261226（业务 Compose
目录未 checkout、运行 api 未重启、业务库未写）：W1 entry
PASS（selftest 34/34、static 52/52、preflight PASS），
Docker 全量 **365 passed**（JUnit tests=365 failures=0
errors=0 skipped=0），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，exit 0，首轮
通过。manifest_sha256=
0a49960c8faf7cfcaa85005e9f23e931a8c403c8ffb7cd51e60e50e076a6395e，
验收日志在 PC AppData\Local\lianghua-d02bc02\
20261226214939-447897\acceptance.log。验收后只读核验：
运行 api 23 开关全 false、health 200、批次 one-off
容器已退出（day_count 200/200）。

## 证据 SHA256

- evidence/c19/etf-cross-source-result.json 与
  etf-cross-source-summary.md（哈希见 git 历史）；
  原始响应 CSV SHA256 全量见证据 JSON calls[]。
