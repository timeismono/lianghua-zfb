# D02-B-C09 覆盖扩容样本规划框架实施报告

状态：工程实施完成，待所有者 PC Docker/PS5.1 验收与所有者最终
验收。正式研究继续 BLOCKED、权重 0；覆盖 PARTIAL、分母
UNKNOWN、幸存者偏差未解。main `a0da1a2` 不动，业务库 0011
不连接不写不升级（0032 仅隔离库迁移）。本轮**不采集**：
首次真实净值同步范围仍须所有者批准，计划不构成授权。

## 选型评估（C09 vs ZFB01）

选 C09 实质实施、ZFB01 只做设计衔接
（`docs/quant/zfb01/ZFB01-CHANNEL-POOL-NEXT-STAGE-DESIGN.md`）：

- C09 直接对应 A02/A03 前置「每类 ≥50 主体、ETF ≥20」与
  COVERAGE 门禁，且只读现有档案快照即可落地，不需要新的
  数据源授权、不触碰采集预算，是当前不需重大决策的最高
  价值项。
- ZFB01 下一阶段卡在来源路径批准与原件取得（已确认可购买
  0、分母 UNKNOWN）；此时先建渠道登记表只会复制 C04/C06
  模式并可能被误读为渠道覆盖已建立。C09 的配额/批次/
  证据框架将来可复用于渠道观察批次。

## 设计

新表（Alembic `0032_quant2_c09_cov`，revision id 19 字符）：

- `quant2_coverage_expansion_plans`：append-only 计划版本链
  （revision_of_id，A→B→A 保留，相同参数+相同档案快照对
  最新版幂等）。`collection_authorized`/
  `formal_research_eligible` DB CHECK 锁死 False；
  `denominator_status` CHECK 锁死 UNKNOWN；
  `survivorship_status` CHECK 锁死
  SURVIVORSHIP_BIAS_UNRESOLVED；来源 CHECK 仅 `akshare`
  （唯一已授权个人研究采集源）；批次 ≤20、日额度 ≤200
  主体、间隔 ≥1 秒、min_nav_points ≥252 均为 DB CHECK。
- `quant2_coverage_sample_members`：每行一个候选主体，
  `status` CHECK 锁死 PLANNED_NOT_AUTHORIZED；
  `verified_independent` 为真须 subject_key 带 `subject:`
  前缀（subject_id 证据），DB CHECK 强制。

抽样规则 `c09-stratified-hash-v1`（确定性、业绩盲）：

- 抽样单位 = D02-A 候选主体：有 subject_id 证据才合并
  份额类别，无证据时每代码一个候选主体，**禁止按名称
  推断合并**；类别证据冲突的主体隔离不入选，UNKNOWN
  类别不填目标。候选主体 ≠ 已验证独立主体，gap 报告
  分开记 selected / verified / verified_shortfall。
- 每类目标只能上调不能下调（A02 下限：每类 50、ETF 20，
  上限 500）；档案主体不足记 INSUFFICIENT_UNIVERSE +
  shortfall，禁止用份额类别或其他类别填充。子集计划
  显式 `scope_complete=false`。
- 类别内按生命周期层（ACTIVE/LIQUIDATED/MERGED/UNKNOWN）
  比例分层（最大余数法），非空稀有层保底 1 个（防唯一
  清盘主体被舍入吞掉，属刻意稀有层覆盖并在 gap 显式）；
  层内按 sha256(seed|类别|层|subject_key) 排序。收益、
  评分、规模、费率不参与选择，不能挑赢家/幸存者。
- 费率完整性（四费率齐全/部分/全缺）与 legacy 净值点数
  只记录不筛选，legacy 明确 LEGACY_UNVERIFIED，不计
  正式资格。公司集中度（max_company_share）在 gap 报告。
- 成员按类别轮转交错排序后分批：batch_no/day_offset 由
  批次/日额度算术得出，中断时已排批次仍覆盖全部类别；
  estimated_days 与请求单位估算（每主体 3：净值历史+
  费率档+档案刷新）仅供预算估算，不授权任何请求。
- `first_observed_at` 仅受信服务端时钟；计划是创建时点
  快照，档案快照哈希绑定候选主体集合（不含费率/净值，
  故费率变化不改变选择、幂等成立）；读回时复验成员
  哈希、配额、gap 计数与目标下限，直写 SQL 篡改读回
  integrity_status=INVALID。
- 开关 `quant2_coverage_expansion_enabled` 默认关；API
  读登录，建计划登录+CSRF+operator 白名单（空=无人）；
  `POST .../plans/{id}/execute` 恒 403 BLOCKED——计划
  永不授权采集。服务模块不 import 任何 provider、不
  入队 nav_batch（测试断言 import 清单）。

API（QUANT2 主开关关 404）：
`GET /quant2/coverage/c09/status`（登录，关时仍如实
PARTIAL/BLOCKED）、`GET .../c09/plans/{id}`、
`POST .../c09/plans`、`POST .../c09/plans/{id}/execute`
（恒 BLOCKED）。

## 测试

新增 `test_quant2_c09_coverage_expansion.py` 16 节点：开关
默认关+状态 PARTIAL/BLOCKED、确定性选择达标仅候选、主体
不足 shortfall 不填充、目标下限/类型契约、配额上限与来源
授权、生命周期比例分层、稀有层保底、subject_id 证据才
verified、费率/legacy 净值记录且选择盲、批次/日额度与
类别交错、幂等+A→B→A 版本链、execute 恒阻断且无
provider 接线、DB CHECK 锁死、篡改读回 INVALID、迁移
0032 往返+非空降级阻断、API 门禁（401/开关/operator 空
名单/CSRF/execute BLOCKED）。

Docker 必测集 298 → 314（+16 C09），ExpectedHead 更新为
0032、manifest/存在清单同步新迁移/服务/路由/测试；既有
head/计数断言同步。Docker/PS5.1 待所有者 PC 实机验收。

## 未解决 / 需决策

1. **首次真实净值同步范围批准**（类别/主体数/日额度/
   时间窗）：批准前计划恒 PLANNED_NOT_AUTHORIZED，
   execute 恒 BLOCKED；批准后仍须单独实施执行接线
   （复用 nav_batch + C04 观察登记），本框架不预埋。
2. subject_id 证据覆盖：无证据时 verified 主体数远低于
   目标，正式样本门槛不因计划达标而通过；证据来源
   （份额类别关系官方披露）待立项。
3. 历史清盘/合并全集无来源：分母 UNKNOWN、幸存者偏差
   未解不变；档案中已消失基金无法重构。
4. seed 由 operator 提供并留痕、全部计划版本 append-only
   保留，但离线试 seed 挑样本在技术上不可完全防；执行
   批准时应审查计划版本链与 seed 选择理由（残余风险
   如实保留，不宣称已防）。
5. 业务库升级 0011→0032 须备份+隔离演练+所有者批准
   （未授权）。

## PC 实机验收归档（2026-12-25）

- 候选 `08b2bb9a4146d602be7e6196f0e9c55ffff735f1`，分支
  `feature/d02-b-c02-authoritative-calendar`，main
  `a0da1a2` 未动。
- 独立 clone `C:\Users\Public\lianghua-c09-review`（公开仓
  HTTPS clone，未在业务 Compose 目录 checkout）；业务库
  0011 未连接未写；Docker Desktop 当时未运行，由验收驱动
  启动后等待就绪（29.10.1），MuMu/Lumivance 进程未触碰。
- W1 entry PASS（SelfTest 34/34、静态 52/52）；Docker
  PostgreSQL ACCEPTANCE_PASS，JUnit 314 tests / 0 failures /
  0 errors / 0 skipped，隔离清理 PASS。Run
  `20261225130614-120872`，manifest SHA256
  `3e52c680bf54d2e2b5e759e2a9d79beadad593177a064ea5884f4ede95cfd79f`，
  JUnit SHA256
  `0517ace68ddc2eb112b97795b905775cb8a9bb1782b9418d9fdcd6a93066d687`。
- 门禁不变：覆盖 PARTIAL、分母 UNKNOWN、幸存者未解、
  collection_authorized 恒 False、正式研究 BLOCKED、
  权重 0；工程验收 PASS 不等于覆盖/数据通过。
