# C32 ETF 跨源补完报告（东财隔日重试仍限流，腾讯-新浪 720 格）

日期：2026-12-28。分支 feature/d02-b-c02-authoritative-calendar，
基线 79c5b60（C31 归档，Docker 438，lineage 23，NAV 376 只/
1,095,875 行，今晚 21:10 批次 200 只），main a0da1a2 不合并，
formal_use_allowed=false 全域不变，VERIFIED 仍 0。本轮无新
seed 批准，业务库未写，只备材料；探针上午完成，避让 21:10
批次（东财调用仅首探 1 次限流即停，未扰净值主机）。

## 1. 选域与三次尝试

优先项东财 ETF 跨源隔日重试：2026-12-28T00:50:37Z 首调
510500 仍 Push2RateLimitError（C28 首调+41 分钟冷却补探后
隔日仍限流，PC 出口 push2 延长限流未重置），按协议全停
不重试不换出口，东财对批次维持 UNRESOLVED。

备选一基金持仓披露/费率（fund_portfolio_hold_em /
fund_fee_em，fundf10 主机）：持仓 110011 与费率申购均
SSL EOF BLOCKED，无样本，该域本轮未取得（不绕过）。

备选二腾讯 ETF 日线（stock_zh_a_hist_tx，adjust=""）vs
新浪：同 C28 三主体 510500/511010/513100，6/6 OK。
腾讯 ETF 源无谱系登记、无所有者准入，仅探针证据，
独立性 UNKNOWN 不升级。

## 2. 工程实现：腾讯-新浪批次汇总纯函数

`summarize_etf_tx_sina_multi_subject_sample`
（cross_source_service，纯函数无 DB）：与东财-新浪汇总共用
聚合核心 `_summarize_etf_multi_subject_sample`（东财入口
行为不变，C28 测试回归通过），但源对绑定恰为
akshare_tx_etf vs akshare_sina_etf——东财对结果传入本函数、
腾讯对结果传入东财函数均 ValueError，两批次不可互冒充
补完。任一主体 CONFLICTED→CONFLICTED；任一主体缺对/
UNRESOLVED→UNRESOLVED（显式 missing_subjects+
SUBJECT_PAIR_MISSING）；全主体 PENDING→PENDING 上限。
blockers 恒含 SOURCE_LINEAGE_UNREGISTERED 并聚合对级
ADJUSTMENT_BASIS_UNVERIFIED/INDEPENDENCE_UNKNOWN/量额
单位未核。伪造 VERIFIED/verified_count/formal、意外/重复/
畸形主体、非 ETF_DAILY、未知状态全部 ValueError。
verified_count 恒 0、formal 恒 false，OHLC 格计数汇总。

新测试 `test_quant2_c32_etf_tx_sina.py` 7 节点（全一致
上限 PENDING+站立 blockers、半 tick 差恒 WITHIN_TOLERANCE
非 EXACT、冲突不被掩盖、BLOCKED 主体不丢弃+缺键同义、
缺日 UNRESOLVED、伪造 VERIFIED 与东财对互斥拒绝、输入
契约 fail-closed+零主体 UNRESOLVED+目录 26 不变腾讯 ETF
未登记）。Docker 必测集 438→445，验收脚本/计数断言全
同步（5 处 exactly 445 + rehearsal EXPECTED_NODES 445）。
本地无 pytest 环境，py_compile + stub 冒烟 C32 7/7、C28
回归 7/7 通过，正式证据以 PC Docker 为准（§4）。既存
300750 FAIL 保留不删不弱化。

## 3. 低频探针（720/720 EXACT）

PC 出口 one-off 容器（lianghua-s023-api:latest，无 DB、
运行 api 未动、业务库未写），AKShare 1.20.81，间隔 ≥5s。
新浪三只全史 3348/3335/3259 行（末日 2026-12-25），腾讯
窗口各 78 行（2026-09-01→2026-12-25），共同日期各 78、
单边日期 0；末 60 共同日（2026-09-28→2026-12-25）×4
OHLC ×3 主体 = 720 格全 EXACT，冲突/缺失 0，OHLC
违例 0。量额量级近乎一致（腾讯取整到百）但单位未声明
恒 UNRESOLVED。批次 PENDING_VERIFICATION，verified=0、
formal=false。available_at=观察时间 FIRST_OBSERVED
（2026-12-28T00:53Z），不倒填。证据
docs/quant/d02/evidence/c32/（计数/哈希/分类+三探针脚本）。

附带实测：今晨 PC Docker Desktop 引擎未起（WSL 引导
15173 端口转发失败，残留 backend 占端口）；清理残留进程
后以分离方式启动，引擎恢复、业务栈容器自动拉起、
health 200。今晚 21:10 批次依赖 Docker 在线，已恢复。

## 4. PC 验收（PASS）

候选 622cd4dc89835d80d67c464d8a52be96d60576ec，独立 clone
C:\Users\Public\lianghua-c32-20261228（避业务 Compose
目录，不写业务库）：W1_ENTRY_PASS（w1_rc=0），Docker
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS（docker_rc=0），
JUnit tests=445 failures=0 errors=0 skipped=0（445 passed
in 405.78s），junit_sha256=74498666c6b7a571f67563ea0b31ad
a6e2b986a54bbb19ed1a34b96cdbe24777，manifest_sha256=
7ac0950ef59d3df508887beffa01a4bfa4d0c5bd924a45e1caef1515
c47ea850，隔离容器/卷/网络/镜像清理验证 absent。验收后
业务栈 health 200。注：验收期间另有一组 d02bc02 验收
容器（20261228090603）并行运行，非本轮启动，未干预。

## 5. 门禁与下一步决策

门禁不变：DATA_EVIDENCE/HISTORICAL_PIT/FUND_POLICY=
PARTIAL，AUTHORITATIVE_CALENDAR=UNKNOWN，
CROSS_SOURCE_VERIFIED/FORMAL_RESEARCH/A03_ML/live
BLOCKED；VERIFIED 0、formal false、开关 23 全关。
ETF 域现况：新浪-腾讯 720 格 PENDING（本轮）、新浪-东财
480 格 PENDING（C19 510300/159915）、东财对 C28 三主体
UNRESOLVED（push2 限流）、量额单位/复权口径/独立性
UNKNOWN、腾讯 ETF 谱系未登记。

待所有者决策：①腾讯 ETF 源是否登记谱系（seed 入业务库，
需批准；登记≠准入，formal 仍 false）；②东财 push2/
fundf10 出口延长限流下，持仓/费率域换授权内路径还是
继续等待；③四市场 formalization、0033、CSI/CNI 许可等
既有待决不变。C03–C09 数据补齐继续（剩余 6 大阶段中
进行中），下一轮候选：股票新层三源扩样（科创/北交所，
避东财）或申万 L2 重试或商品 DCE 重试，视出口状态选。
