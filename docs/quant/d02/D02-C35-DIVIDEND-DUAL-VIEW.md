# C35 公司行为分红双视图扩样报告（巨潮 vs 新浪逐格对账）

日期：2026-12-28。分支 feature/d02-b-c02-authoritative-calendar，
基线 3b1faa0（C34 归档，Docker 459 PASS，lineage 23，NAV
376 只/1,095,875 行），main a0da1a2 不合并，
formal_use_allowed=false 全域不变，VERIFIED 仍 0。本轮无新
seed 批准，业务库未写，只备材料；探针上午完成，避让 21:10
批次，未调用东财。

## 1. 选域

C34 下一轮候选（申万 L2/DCE/净值管理人）之外选公司行为：
C23 分红双视图只有行数（600519 巨潮 31 vs 新浪 32）从未
逐格对账，且公司行为域缺纯样本对账函数（DB 绑定比较
compare_corporate_actions 已有，探针口径无工程形）。本轮
补齐该缺口并扩主体 000001/300750（C23 仅 600519）。

## 2. 工程实现：分红对账纯函数

`compare_dividend_sample` + `summarize_dividend_multi_
subject_sample`（cross_source_service，纯函数无 DB）：
注册对锁定 akshare_cninfo_dividend（巨潮二级视图，非公告
原件）vs akshare_sina_dividend，东财 fhps 不入对。键
ex_date，每10股现金/送股/转增 + 股权登记日逐格
EXACT（diff=0 唯一）/WITHIN_TOLERANCE（现金 ≤0.001/10股，
dividend-cash-per-share-v2 舍入界；比例 ≤0.0001）/CONFLICT/
MISSING。巨潮空白 vs 新浪显式 0 记 MISSING 不推断零
（空白语义未声明）；重复 ex_date/负值/缺键 fail-closed
（同日多事件须先按 ex_date 聚合，探针层显式计数）。
任一冲突→CONFLICTED，任一缺失/空→UNRESOLVED，否则上限
PENDING；批次缺主体不丢弃、伪造 VERIFIED 拒绝；
verified_count 恒 0、formal 恒 false，blockers 恒含
ANNOUNCEMENT_ORIGINAL_MISSING。

新测试 `test_quant2_c35_dividend_dual_view.py` 7 节点
（全一致上限 PENDING+声称独立不升、舍入非 EXACT、现金/
登记日冲突、空白 vs 零+缺事件 UNRESOLVED、批次缺主体不
丢弃+冲突不掩盖、输入契约 fail-closed、目录 26 不变）。
Docker 必测集 459→466，验收脚本/计数断言全同步（5 处
exactly 466 + rehearsal EXPECTED_NODES 466）。本地无
pytest 环境，py_compile + stub 冒烟 6/6，正式证据以 PC
Docker 为准（§4）。既存 300750 因子 FAIL 保留不弱化。

## 3. 低频探针（2015+ 现金 43 格，批次 CONFLICTED）

PC 出口 one-off 容器，AKShare 1.20.81，间隔 ≥4s、无重试，
2026-12-28T02:49:23Z–02:49:43Z。证据 evidence/c35/
（计数/哈希/分类+探针脚本，原始行留 PC）。探针修正史：
02:46 列结构探索、02:48 未聚合首探同除权日静默覆盖缺陷
发现后修正聚合重跑，未聚合版不作证据（600519 2006 假
冲突即源于此，聚合后消除）。

- 000001：2015+ 15 事件全共同，现金 15/15 EXACT、登记日
  15/15 EXACT；送转巨潮空白 MISSING 为主 → UNRESOLVED。
  全历史早期双向缺失 5 事件（1991–2007）。
- 300750：11 事件全共同，现金 8 EXACT+1 WITHIN+**2
  CONFLICT**（2024-04-30 巨潮聚合 50.28 vs 新浪 20.11；
  2026-04-22 69.57 vs 21.78，每10股）→ CONFLICTED。
  巨潮同除权日含特别分红额外行（2 行），新浪未单列——
  聚合粒度差实测定位，冲突保留不调和。
- 600519：17 并集/16 共同，现金 15 EXACT+1 WITHIN+1
  MISSING（巨潮缺 2026-12-18 特别分红，视图滞后；C23
  行数差原因定位）→ UNRESOLVED。

现金格合计 43（38 EXACT/2 WITHIN/2 CONFLICT/1 MISSING），
登记日 42 EXACT/1 MISSING。批次 CONFLICTED 不升级；
available_at=FIRST_OBSERVED 不倒填。公司行为现况：双视图
现金/登记日高一致但 300750 聚合粒度冲突 + 600519 巨潮
滞后 + 送转空白语义未声明 + 公告原件缺失，formal false。

## 4. PC 验收（2026-12-28 上午完成）

候选 b9d29de0d56924f8a59d80217eb0d85cddc486cb，PC 独立
clone C:\Users\Public\lianghua-c35-20261228（业务 Compose
目录未 checkout、业务库未写）。W1 entry PASS（preflight
manifest 66abc91f…），Docker 全量 **466 passed**
（448.59s，JUnit 466/0/0/0，junit_sha256 3501c96b…，
manifest 同 66abc91f…，run dir 20261228105801-901494），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS。验收后运行
api 23 开关全 false、4 白名单空、health 200、quant2 404；
业务计数不变 funds 30915 / NAV 376 只 1,095,875 行 /
holdings 268 / calendar 1460 / lineage 23。未部署（纯
扩样+纯函数），未手动跑 21:10 批次。

## 5. 门禁与下一步决策

门禁不变：DATA_EVIDENCE/HISTORICAL_PIT/FUND_POLICY=
PARTIAL，AUTHORITATIVE_CALENDAR=UNKNOWN，
CROSS_SOURCE_VERIFIED/FORMAL_RESEARCH/A03_ML/live
BLOCKED；VERIFIED 0、formal false、开关 23 全关。

待所有者决策：①公司行为公告原件准入路径（C24/C29 遗留，
原件下载/哈希/异人评审）；②腾讯 ETF 源谱系 seed（C32
遗留）；③北交所第三源路径（C34）；④四市场 formalization、
0033、CSI/CNI 许可等既有待决不变。C03–C09 数据补齐继续
（剩余 6 大阶段中进行中），下一轮候选：申万 L2 重试或
商品 DCE 重试或净值第二源管理人扩样，视出口状态选。
