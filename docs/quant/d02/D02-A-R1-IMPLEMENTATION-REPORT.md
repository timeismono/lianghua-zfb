# D02-A-R1 针对性修复实施报告

基线 `14c90b445f7a81bf2f2d817e24ad82582328a610`，分支
`feature/d02-a-fund-profile-nav-pit-foundation`。审核结论 PARTIAL 的
P0-01..P0-06、P1-01 逐项修复；A1-A8 保留，无大规模重构，A02 冻结
六文件未改（哈希重算 6/6 与冻结记录全等）。未迁移所有者业务数据库，
未批准 A03 / D02-B / D02-C / ML。迁移新增
`0017_quant2_d02a_r1`（单 head），仅加费率身份/详情列、放宽费率
UNKNOWN 隔离类型、删除分红哈希唯一约束。

## P0-01 数据身份与版本体系

- `source_record_id` 全域改用 D01 已验证长度前缀编码
  （`encode_source_record_id`，冻结补充案例 I）：档案
  `fund_profile|code`、净值 `fund_nav|code|nav_date`、分红
  `fund_dividend|code|ex_date`、费率 `fund_fee_tiers|code|fee_type`，
  不再拼接 payload 哈希，修订不能伪装为新业务记录。
- `version` 独立表示修订序列（v1/v2/v3…，按同一来源逻辑身份递增）。
- `raw_payload_hash` 完整 SHA256，规范化：排序键、紧凑分隔符、UTF-8、
  Decimal/日期/时间归一（1.0 与 1.000 同哈希）。
- 往返、碰撞对（`a:b|c` vs `a|b:c`）、同逻辑记录多版本逐域测试。

## P0-02 修订与多版本防泄漏

- 净值/分红去重仅对同一来源身份的**最新版本**：A→B→A 三次真实修订
  完整保留（旧 `any(hash)` 全历史去重已删除，分红哈希唯一约束同步
  删除）；同载荷重采集与真实修订区别处理（deduped vs revisions）。
- PIT 聚合每 nav_date/ex_date 只选一版，同载荷多版本不重复计数；
  修订 available_at 来自自身证据/首次观察，假设时间以观察时刻为下限，
  不继承早期版本。
- 历史截面逐 cutoff 版本选择回归；档案后来披露的 valid_from 变更
  不改变先前知识状态（关旧版本仅在后继版本 available 后对 PIT 生效）。

## P0-03 PIT 查询与冲突隔离

- profile/nav/分红/费率查询统一：生产与假设模式均排除
  INVALID/QUARANTINED/D 级，available 严格小于 cutoff，生产仅 A/B。
- 假设级返回实际生效 C 级依据（ASSUMED_T_PLUS_N、N、假设可用时间、
  日历依据），API 不再以 A/B 标记误导；分红无已批准假设规则，
  假设模式返回缺失不伪造。
- 跨源超容差（净值容差 1e-6）冲突：无登记优先级时隔离返回缺失并
  报告 DATA_SOURCE_CONFLICT，禁止以 fetched_at/available_at 定胜负；
  同源同时刻异载荷同样隔离；同载荷跨源确定性去重。
- 旧 `quant2_fund_nav` 消费路径审计：sync_service（当前物化写入）、
  screener/validation/factor_research（既有研究层，EXPERIMENTAL，
  评分权重与正式信号隔离状态不变）、data_routes（展示计数）。
  新增 `assert_not_legacy_nav_for_formal` 守卫：正式因子/预测路径
  引用旧表直接报错，必须经 nav_pit/nav_pit_detailed。
- 案例 C（修订选择）/D（D 级不可用）/H（同载荷多版本去重）/
  I（长度前缀身份）在档案、净值、分红、费率域均有针对性测试。

## P0-04 数据覆盖门禁

`coverage_report` 重做：可注入可信 `as_of` 评陈旧（不再用库内
global_latest 自证新鲜）；固定目标类别清单（EQUITY/MIXED/BOND/INDEX/
ETF/ETF_LINK/QDII/MONEY_MARKET/FOF/COMMODITY/OTHER，缺失计零，
ETF 目标 20、其余 50 不降）；UNKNOWN-only 与空库禁止 PASS
（空集合 all() 误判消除）；合格主体须质量合格、PIT 条件满足的
独立日期 ≥252、最新日期陈旧 ≤14 天且最近 252 点连续（间隔 ≤31 天、
跨度 ≤550 天，旧块+单条新数据不算合格序列）；真实 PIT 与假设 PIT
主体同以合格序列计数，单条 A/B 记录仅算已采集证据；份额去重仅凭
档案版本中可审计 subject_id 证据，无证据每代码独立主体，禁止按
名称推断。真实小样本重采集重生成覆盖结果见 TEST-REPORT：
六只基金 20,709 条版本记录仅为已采集证据，
`DATA_COVERAGE_GATE=PARTIAL`，不宣称覆盖达标。

## P0-05 PostgreSQL SCD 约束

btree_gist exclusion 正式设计保留。独立 PG 测试：两条已关闭重叠区间
（避开 partial unique 干扰）被数据库拒绝且错误含约束名
`ex_q2_profile_no_overlap`；两条当前记录触发唯一约束；相邻合法区间
通过；并发变更单当前版本；失败事务回滚无残留。嵌入式 PG 无
btree_gist 时 trigger/advisory lock 替代**不等于**正式 exclusion
路径通过，Docker 验收脚本强制断言 contype='x' 且 trigger 不存在。

## P0-06 Docker 验收脚本重做

以所有者 PC 已通过的 D01.2-R4.1.2-P1 脚本机制为基础重做
（913 行）：PS5.1 纯 ASCII、参数化、-PreflightOnly；候选源码+测试
manifest SHA256 四方对账；最小构建上下文（禁全项目、禁 .env）；
独立测试镜像装 pytest/httpx/pandas 且故意不装 pgserver；真实 tests
只读挂载；PG 专项经 `D02A_PG_TEST_URL` 明确连本轮隔离 Docker PG
（独立容器+网络、随机密码 ACL env-file 不入 argv、业务库不连接
不迁移不删除不停止）；JUnit 导出受控宿主机目录，固定 17 节点
（foundation 13 + R1 PG 4）缺失/跳过/失败均不 PASS；exclusion
约束真实类型断言；迁移 0015→head→0015→head + alembic check；
异步 stdout/stderr 分流捕获+脱敏+超时；清理逐项验退出码与资源
不存在；PASS 标记仅全成功后。VM 无 Docker/PS：NOT_RUN，
等待所有者 PC 执行。

## P1-01 分红与费率证据完整性

- 分红全字段哈希（登记/除息/发放/每份/原值/原单位/原文/折算因子），
  修订与转换事件版本历史完整保留。
- TOTAL_RETURN 必须有可追溯完整性证据（来源、覆盖窗、事件数、
  全字段哈希链，由 `dividend_completeness_evidence` 从存储事件生成
  并校验），调用方布尔值单独传入一律 UNIT_NAV。
- 费率解析失败落库 QUARANTINED 行保留原文与失败原因（raw_rows
  透传）；部分成功后重新查询仍 `COST_DATA_INCOMPLETE`，
  一条已解析费率不宣称成本完整。
