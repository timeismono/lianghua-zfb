# C27 股票第二样本扩样报告

日期：2026-12-27。分支 feature/d02-b-c02-authoritative-calendar，
基线 87a6584（HKEX 原件补充归档，Docker 403，lineage 23，
NAV 262 只/773175 行，C25 已部署开关全关），main a0da1a2
不合并，formal_use_allowed=false 全域不变，VERIFIED 仍 0。
本轮无新 seed 批准，业务库未写，只备材料。

## 1. 选域

候选四选一：股票第二样本扩样 / 公司行为原件小样 /
申万二级替代 / 净值第二源扩样。选股票：C22 仅
sh600519×10 日两对，扩至深市两只×60 日三对全比；
300750 关联 B04 复权因子偏差 2.34e-5 保留 FAIL，
其未复权日线三源一致性是偏差定位的旁证（不改判）。
公司行为原件须准入路径裁决（C24 §4.2 待裁决）、
申万二/三级空返回 BLOCKED_EMPTY 无替代源证据、
净值第二源 C24 已扩易方达 3 只×60 日，再扩须逐
管理人条款核查。故股票可行价值最高。

## 2. 工程实现：三源汇总纯函数

`summarize_stock_three_source_sample`（cross_source_service，
纯函数无 DB）：聚合一对象三对 pairwise 结果。
任一对 CONFLICTED→CONFLICTED（多数不压冲突）；
缺对（源 BLOCKED）/任一 UNRESOLVED→UNRESOLVED
（缺源不降级为两源结论，missing_pairs 显式 +
SOURCE_PAIR_MISSING blocker）；三对全 PENDING→
PENDING_VERIFICATION 上限。伪造 VERIFIED/verified_count/
formal 的 pair 输入、重复对、意外源、非 STOCK_DAILY、
未知状态、非 3 源、空 subject 全部 ValueError
fail-closed。verified_count 恒 0、formal 恒 false，
blockers 并集透传，OHLC 格计数汇总。

新测试 `test_quant2_c27_stock_three_source.py` 7 节点
（全一致上限 PENDING、冲突不被压、缺源 UNRESOLVED、
缺日 UNRESOLVED、伪造 VERIFIED 拒绝、输入契约
fail-closed+零对 UNRESOLVED、目录 26 不变三源
UNVERIFIED/UNKNOWN）。Docker 必测集 403→410，
验收脚本/计数断言全同步（5 处 exactly 410 +
rehearsal EXPECTED_NODES 410）。

## 3. 低频探针与逐格对账

PC 出口 one-off 容器（lianghua-s023-api:latest，无 DB、
运行 api 未动、业务库未写、避让 21:10 NAV 批次），
AKShare 1.20.81 个人研究授权，2026-12-27T10:18:06Z–
10:18:31Z，间隔 ≥4s，失败停源、限流全停、不重试
不绕限流。available_at=观察时间 FIRST_OBSERVED，
不倒填。证据 `evidence/c27/`（JSON+summary+probe+
SHA256SUMS，只存计数/哈希/分类，不转载完整行情）。

sz000001 + sz300750，未复权（新浪/腾讯 adjust=""、
Baostock adjustflag=3），2026-09-01→2026-12-26
各源 78 行；对账近 60 共同交易日
2026-09-28→2026-12-25，容差 0.01，非零差永不 EXACT：

| 对象 | 三对 OHLC EXACT | CONFLICT | MISSING | 汇总 |
|---|---:|---:|---:|---|
| CN_SZ:000001 | 720/720 | 0 | 0 | PENDING_VERIFICATION |
| CN_SZ:300750 | 720/720 | 0 | 0 | PENDING_VERIFICATION |
| 合计 6 对 | 1440/1440 | 0 | 0 | PENDING |

量/额单位未声明恒 UNRESOLVED 不参与比较；观察差
仅描述：腾讯量/额百位舍入（差 ≤50），新浪-Baostock
量 60/60 全等、额亚元差 ≤0.50。舍入形态不构成
单位声明，量级相容永不自动升级。

保留失败：VM 出口先行尝试新浪 2/2 OK、腾讯
ReadTimeout 停源（300750 未探）、Baostock 登录
10002007 连接重置，未在 VM 重试，改 PC 出口完成；
VM 记录保留在证据 JSON。PC 探针文件传输首试
命令行过长失败保留，改 stdin 传输哈希一致后执行。

300750 未复权 OHLC 三源全等不触碰 B04 因子偏差
2.34e-5：该偏差在复权因子/公司行为口径，未复权
价格一致不能解释或消除，FAIL 保留不删不弱化。

## 4. VERIFIED 判定与门禁

**VERIFIED 仍 0。** 缺口未齐：①三聚合/转载链未证，
全等不证独立生产；②授权 UNVERIFIED（新浪/腾讯/
Baostock 条款未核）；③修订政策 UNKNOWN；④腾讯/
Baostock 量额单位未声明。CROSS_SOURCE_VERIFIED
维持 BLOCKED，AUTHORITATIVE_CALENDAR=UNKNOWN、
正式研究/A03/live BLOCKED 不变，formal 恒 false、
权重 0。股票日线业务库仍 0 行，探针数据未入库、
未扩大采集；谱系目录 26 不变、业务库 23 不变。

## 5. 待所有者裁决（不自授）

1. 股票日线正式采集准入（新浪/腾讯/Baostock 任一，
   条款未核，批准即接受个人研究低频合规风险）。
2. 公司行为公告原件准入路径（C24 遗留）。
3. 南方净值重试/seed、东财股票、Tushare、0033
   仍待裁决。
4. 下一域候选：公司行为原件小样（待 2）、申万
   二级替代路径、净值第二源逐管理人扩样。

## 6. PC Docker 验收

候选 92d6ec4331518e050d3b0fbc1c1b82d87dc71d1e，PC 独立
clone C:\Users\Public\lianghua-c27-20261227（业务 Compose
目录未 checkout、运行 api 未重启、业务库未写）：
W1 entry PASS（w1_rc=0），Docker 全量 **410 passed**
（445.65s，JUnit tests=410 failures=0 errors=0 skipped=0，
expected 410 seen 410 problems []），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，exit 0。
manifest_sha256=
d2326b430bfcb7771c93bdbcc3298c4e79235073a71bead9d5467238da441afd，
junit_sha256=
98ef53e8641337b8f0f24f7f05b3e788abf05fd7d826d94efb5d85bef0dc061f，
验收日志在 PC AppData\Local\lianghua-d02bc02\
20261227182828-510097\acceptance.log。验收后只读核验：
运行 api health 200、容器未重启（Up 2 hours），
21:10 NAV 批次未并发。保留失败：VM 探针腾讯超时/
Baostock 登录重置、PC 探针文件首传命令行过长、
SSH 两次 Connection closed（PC 恢复后继续）。
