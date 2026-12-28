# C34 股票新层扩样报告（科创三源 720 格 + 北交所 Baostock 空覆盖）

日期：2026-12-28。分支 feature/d02-b-c02-authoritative-calendar，
基线 cc25961（C33 归档，Docker 452，lineage 23，NAV 376 只/
1,095,875 行，今晚 21:10 新序批次首跑），main a0da1a2 不
合并，formal_use_allowed=false 全域不变，VERIFIED 仍 0。
本轮无新 seed 批准，业务库未写，只备材料；探针上午完成，
避让 21:10 批次，未调用东财（push2/fundf10 延长限流
未扰）。

## 1. 选域

C32 下一轮候选首项「股票新层三源扩样（科创/北交所，避
东财）」：C22/C27 已覆盖主板 sh600519、sz000001 与创业板
sz300750，新层（科创板/北交所）三源覆盖未知，且股票域
是唯一缺多主体批次汇总的域（指数 C30/ETF C28·C32/商品
C31/净值 C29 均已有）。本轮补齐该工程缺口并实测新层。

## 2. 工程实现：股票多主体批次汇总纯函数

`summarize_stock_multi_subject_sample`（cross_source_service，
纯函数无 DB）：输入期望主体（CN_SH:/CN_SZ:/CN_BJ: 6 位）
→ 各主体 C27 三源汇总或 None/缺失，源集恰为期望三源。
任一主体 CONFLICTED→CONFLICTED；任一主体缺失/UNRESOLVED
→UNRESOLVED（显式 missing_subjects+SUBJECT_SUMMARY_MISSING，
源不覆盖的板块不丢弃冒充批次一致）；全主体 PENDING→
PENDING 上限。汇总主体名与键不符、源集不符、PENDING 却
有 missing_pairs/pairs_compared≠3、伪造 VERIFIED/verified_
count/formal、重复/畸形/意外主体、非 STOCK_DAILY、未知
状态全部 ValueError。verified_count 恒 0、formal 恒 false，
OHLC 格计数汇总。

新测试 `test_quant2_c34_stock_multi_subject.py` 7 节点
（全一致上限 PENDING、冲突不被掩盖、BLOCKED 主体不丢弃
+缺键同义、UNRESOLVED 传播、伪造/错主体/错源集/不一致
PENDING 拒绝、输入契约 fail-closed+零主体、目录 26 不变
股票三源未升级）。Docker 必测集 452→459，验收脚本/计数
断言全同步（5 处 exactly 459 + rehearsal EXPECTED_NODES
459）。本地无 pytest 环境，py_compile + stub 冒烟 C34 7/7、
C27 回归 7/7 通过，正式证据以 PC Docker 为准（§4）。
既存 300750 FAIL 保留不删不弱化。

## 3. 低频探针（960/960 EXACT，批次 UNRESOLVED）

PC 出口 one-off 容器（lianghua-s023-api:latest，无 DB、
运行 api 未动、业务库未写），AKShare 1.20.81，间隔 ≥4s，
2026-12-28T01:43:49Z–01:44:13Z。对象 sh688981（科创板）
+ bj920819（北交所），未复权，窗口 2026-09-01→2026-12-25
（排除 12-28 盘中未完成日线）：新浪/腾讯两主体各 78 行
OK，Baostock 登录 OK、sh688981 78 行 OK、bj920819
error_code=0 但 0 行——北交所不在 Baostock 覆盖内，空
返回如实保留。近 60 共同日 ×4 OHLC：688981 三对 720/720
EXACT 主体 PENDING；920819 新浪-腾讯 240/240 EXACT，
Baostock 两对缺失主体 UNRESOLVED；批次 960/960 EXACT
但 UNRESOLVED（缺口不丢弃）。量额单位未声明恒
UNRESOLVED。available_at=观察时间 FIRST_OBSERVED，不
倒填。证据 docs/quant/d02/evidence/c34/（计数/哈希/分类
+探针/分析脚本，原始行留 PC 不转载）。

股票域现况：主板/创业板三源 1440+80 格 PENDING、科创板
三源 720 格 PENDING、北交所新浪-腾讯 240 格（主体
UNRESOLVED，第三源缺口已定位 Baostock 空覆盖）、量额
单位/独立性 UNKNOWN、formal false。

## 4. PC 验收（2026-12-28 上午完成）

候选 39814fcd181c37ba24dd2c9fc5c2cffb24bf3660，PC 独立
clone C:\Users\Public\lianghua-c34-20261228（业务 Compose
目录未 checkout、业务库未写）。W1 entry PASS（10:18–10:23
HKT，selftest 34/34、static 52、preflight manifest
6bf27215…），Docker 全量 **459 passed**（843.03s，JUnit
459/0/0/0，junit_sha256 d9a603c3…，manifest 同
6bf27215…，run dir 20261228102303-486519），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，cleanup 已核。
验收后运行 api 23 开关全 false、4 白名单空、health 200、
quant2 404；业务计数不变 funds 30915 / NAV 376 只
1,095,875 行 / holdings 268 / calendar 1460 / lineage 23，
alembic 0032_quant2_c09_cov。未部署（纯扩样+纯函数，
运行代码无需同步），未手动跑 21:10 批次。

## 5. 门禁与下一步决策

门禁不变：DATA_EVIDENCE/HISTORICAL_PIT/FUND_POLICY=
PARTIAL，AUTHORITATIVE_CALENDAR=UNKNOWN，
CROSS_SOURCE_VERIFIED/FORMAL_RESEARCH/A03_ML/live
BLOCKED；VERIFIED 0、formal false、开关 23 全关。

待所有者决策：①腾讯 ETF 源谱系 seed（C32 遗留，需批准，
登记≠准入）；②北交所第三源路径（Baostock 空覆盖已实测，
换授权内源或接受双源 UNRESOLVED）；③东财 push2/fundf10
延长限流下持仓/费率换路径或等待；④四市场 formalization、
0033、CSI/CNI 许可等既有待决不变。C03–C09 数据补齐继续
（剩余 6 大阶段中进行中），下一轮候选：申万 L2 重试或
商品 DCE 重试或净值第二源管理人扩样，视出口状态选。
