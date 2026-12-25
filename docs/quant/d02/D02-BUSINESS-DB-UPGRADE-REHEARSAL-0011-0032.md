# 业务库升级隔离演练报告（Alembic 0011 → 0032）

- 日期：2026-12-25
- 分支：`feature/d02-b-c02-authoritative-calendar`（演练前 HEAD `ca61b98`，
  C09 候选 `08b2bb9` Docker 314 PASS；main `a0da1a2` 不动）
- 目的：为所有者待批的业务库升级决策准备证据。**本演练绝不连接、
  不写、不升级真实业务库**；全部在隔离库（SQLite 文件 / Docker PG
  隔离 schema）完成。首次 NAV 同步仍待批准，未执行。
- 门禁不变：正式研究 BLOCKED、权重 0、全部开关默认关。

## 1. 迁移链 0012..0032 对既有 0011 表的影响（逐项核查）

结论先行：**整条链不对任何 0011 既有表加列/改列/删列，也不对其
做 UPDATE/DELETE/INSERT**。41 张既有表（+alembic_version=42，与
B7 实测 42/42 一致）在升级后列集、行数、内容逐项不变（演练以
逐表哈希断言）。全部动作是新建 41 张表（升级后 82 张业务表），
以及对 0012 之后新建表的加列/回填。静态测试
`test_rehearsal_chain_static_no_pre0012_table_mutation` 把这条性质
锁死：后续迁移若触碰存量表，Docker 必测集直接失败。

| rev | 新建表 | 对既有表影响 | 降级 |
|---|---|---|---|
| 0012 日历 | calendar_snapshots, trading_calendar | 无 | 直接 drop |
| 0013 证据完整性 | calendar_announcements(+reviews) | 无；仅对 0012 两表加 authority/verification/observed_at 等列，非空列带 server_default（UNKNOWN/PENDING），THIRD_PARTY 行 fail-closed 回填 THIRD_PARTY_UNVERIFIED | 直接 drop |
| 0014 证据硬化 | — | 无；仅 0012/0013 表加可空列 + predecessor/evidence 回填 | 直接 drop |
| 0015 权威版本身份 | — | 无；仅 trading_calendar 约束调整 | 直接 drop |
| 0016 D02-A 基金底座 | fund_profile_observations/versions, fund_dividends, fund_fee_tiers, fund_nav_versions | 无。**不触碰 quant2_funds/nav/holdings/news/links 存量行**，新版本表与旧表并存、升级后为空；PG 侧含 profile_versions 触发器 | 直接 drop |
| 0017 身份证据 | — | 无；仅 fund_fee_tiers 加可空列 | 非空阻断 |
| 0018 分红采集证据 | fund_dividend_collection_runs | 无；仅 fund_dividends 加可空 collection_run_id | 非空阻断 |
| 0019 B01 指数 | index_* ×5 | 无 | 非空阻断 |
| 0020 B02 ETF | etf_collection_runs/daily_versions/index_mappings | 无（quant2_etfs 存量占位行不动） | 非空阻断 |
| 0021 B02-R1 | etf_nav_identity_links | 无 | 非空阻断 |
| 0022 B03 股票 | stock_daily_versions/adjust_factors/collection_runs | 无 | 非空阻断 |
| 0023 B04 公司行为 | corporate_action_versions, factor_verification_evidence | 无 | 非空阻断 |
| 0024 B05 跨源 | conflict_governance/cross_source_evidence/source_lineage | 无 | 非空阻断 |
| 0025 B06 质量 | quality_rule_versions/runs/adjudications | 无 | 非空阻断 |
| 0026 R5 基金 policy | fund_calendar_policies | 无 | 非空阻断 |
| 0027 C04 观察日志 | observation_log | 无 | 非空阻断 |
| 0028 S09 sim 账本 | sim_accounts, sim_orders | 无（与真实持仓/账本物理隔离） | 非空阻断 |
| 0029 S09 sim owner | — | 无存量影响，见 §2 | 非空阻断 |
| 0030 C07/C08 行业/商品 | industry_classifications/constituents, commodity_contracts/rollovers | 无；PG 侧含区间守卫触发器 | 非空阻断 |
| 0031 C06 公司行为证据 | corp_action_evidence_bindings | 无 | 非空阻断 |
| 0032 C09 覆盖扩容 | coverage_expansion_plans, coverage_sample_members | 无 | 非空阻断 |

全链仅有的 DML 是 0013/0014 对日历新表的回填；无任何一步回填
或改写 funds/nav/holdings/news/links 存量行，也无一步给存量表
加非空约束。唯一指向存量表的新外键是 0029
`sim_accounts.owner_user_id → users.id`（RESTRICT），建在空表上。

## 2. 0029 sim owner 非空的升级拒绝语义

- 真实业务库在 0011 时不存在 sim 表；单次 `upgrade head` 在同一
  运行内于 0028 建空表、0029 加非空 owner 列，**不会触发拒绝**。
- 拒绝只发生在分步升级且应用在 0028 与 0029 之间写入 sim 行时：
  0029 先计数，>0 即 `RuntimeError: refusing upgrade ... never
  fabricate ownership`，不伪造 owner。演练实测：版本停留在
  0028、owner 列不存在、sim 行完好（无半迁移假象）；显式清理
  该行后升级可继续到 head，owner 列非空。PG 事务性 DDL 下同一
  语义更强（整步回滚）。
- 操作含义：正式升级必须停应用后单次 `upgrade head`，禁止
  分步升级期间开 sim 开关/写 sim 行（开关本就默认关）。

## 3. 演练测试与证据

新增 `backend/tests/test_quant2_business_db_upgrade_rehearsal.py`
9 节点，纳入 Docker 必测集（314 → **323**，同步 ps1 节点清单/
计数断言/入口注释与 5 处静态断言；ExpectedHead 不变
`0032_quant2_c09_cov`）：

1. 链静态性质：0012..0032 不触碰存量表（§1 锁死）。
2. 开关默认关：Settings 全部 `*_enabled` 为 False。
3. 脚本节点/head 静态锁。
4. SQLite：隔离库 upgrade 0011 → 写入代表性存量（users/accounts/
   funds 含 A/C 份额类别、holding_entries、quant2_funds 6 行含
   QDII/指数、fund_holdings 5、news_sources/items 4/events 2/
   entity_links 6、etfs 占位 1、sync_runs 2 含失败行；
   **nav=0、impacts=0** 与业务库形态一致）→ 逐表行数+内容
   SHA256 → upgrade head → 41 张存量表列集/行数/哈希逐项保留。
5. 新表 41 张全部为空、alembic 单 head。
6. 0029 拒绝语义（§2 全流程）。
7. 非空降级阻断：head 写入 observation_log 行后 downgrade 0011
   被拒，版本不回退到 0011。
8. 空表降级回滚：无新表数据时 downgrade head→0011 成功，存量
   行双向保留、表集回到 0011。
9. PG（Docker 权威）：隔离 schema 同流程 0011→head 存量保留、
   新表为空；本地无 `D02B06_PG_TEST_URL` 时 skip 并标注
   BLOCKED，Docker 验收中缺 URL 直接失败（无静默回退）。

本地结果：8 passed / 1 skipped（PG）。失败历史保留：首跑
6 failed（反射类型名、holding kind 检查约束、DML 正则误报触发器
ON、obs domain 检查约束），逐项根因修复后全绿，未降标准。
SQLite 与 PG 差异：SQLite 无事务性 DDL 保证、触发器（0016/0030
PG 函数）与 timestamptz 语义以 Docker PG 节点为准；SQLite 结果
只证明逻辑链与存量保留，不替代 PG 证据。

## 4. 正式升级步骤清单（待所有者批准后执行，本轮未执行）

1. 批准与窗口：所有者批准业务库升级 + 选定停机/备份窗口。
2. 备份：停应用写入 → pg_dump 全库备份 + 校验可恢复（隔离恢复
   一次并核表数 42、funds 30,915 等关键计数）→ 记录备份哈希。
3. 升级前只读核查：alembic_version=0011、表 42、关键表计数与
   B7 基线一致（funds 30,915/holdings 268/news 40/links 97/
   nav 0/impacts 0；如有变化先解释再升级）。
4. 单次升级：应用保持停止、全部开关默认关，`alembic upgrade
   head` 一次到 0032（禁止分步+中途开应用，见 §2）。
5. 升级后核查：alembic 单 head=0032、表 82+1、存量表计数与
   升级前逐项一致、新表全空、应用只读冒烟（开关仍全关）。
6. 回滚预案：新表无数据时可 `downgrade 0011`（演练已证）；
   一旦新表写入数据，0017 起多步降级非空阻断，**唯一回滚路径
   是恢复升级前备份**——故备份恢复验证（步骤 2）是硬前置。
7. 升级不等于开功能：各 quant2 开关、首次 NAV 同步、正式研究
   门禁均保持现状，逐项另行批准。

## 5. 未覆盖项（如实标注）

- 真实数据量级：演练存量为代表性小样本，未用 30,915 行真实
  档案量级测时长/锁表；因链上无存量表 DDL/DML，预期影响仅为
  建表元数据操作，但**未实测不宣称**。
- 真实备份恢复：仍待批准后在窗口内做（步骤 2），本轮未碰
  真实业务库任何备份。
- 业务库真实 PG 版本/扩展/权限与 Docker PG 的差异未核。
- 应用在 0032 schema 下的完整业务回归未跑（开关全关下仅迁移
  层演练）；升级窗口内需只读冒烟清单另行准备。

## 6. 仍需所有者决策

1. 是否批准业务库升级 0011→0032 及备份/停机窗口。
2. 首次 NAV 同步范围（与升级相互独立，仍待批准）。

## 7. 实机验收归档（2026-12-25，所有者 PC，SSH 执行）

- 候选：`73c650257f808e1e9562da177a1d9d7b2bdb87e4`
  （演练提交 dfa4e92 + 两次脚本挂载 env 修复 e502880/73c6502；
  独立 clone `C:\Users\Public\lianghua-rehearsal-20261225`，
  未在业务 Compose 目录 checkout；MuMu 运行中未抢占/未关闭）。
- W1 entry：PASS（PS5.1，SelfTest 34/34、静态 52、preflight）。
- Docker PG 验收：**323 passed**（314 prior + 9 演练，含 PG
  隔离 schema 0011→head 存量保留节点），
  `D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`，DOCKER_EXIT=0。
- 失败历史保留：本地首跑 6 failed（§3）；PC 首跑脚本 LF 哈希
  口径错误 FAIL；Docker Desktop 未启动致 preflight FAIL 两轮
  （同会话启动后恢复）；dfa4e92 Docker 322/323（脚本路径未走
  挂载 env）；run4 SSH 中断未完成；run5 pip 下载哈希不匹配
  构建失败（网络瞬时）；e502880 Docker 322/323（误用
  D02B06_ACCEPTANCE_SCRIPT，实为 C01 脚本挂载，正确为
  D02BC02_ACCEPTANCE_SCRIPT）。逐项修复整轮重跑，未删/弱化
  任何检查。
- NYSE 2026 转录证据同轮归档：
  `evidence/nyse-2026-holiday-schedule-transcription.txt`
  SHA256 `561ed1d0277c31c0bd63f5edef06b2e67f5fe734a4a5e05fa8561d3916184c6b`
  （STRUCTURED_TRANSCRIPTION，待准入，门禁不变）。
