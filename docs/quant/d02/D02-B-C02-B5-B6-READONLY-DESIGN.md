# D02-B-C02 B5/B6 只读核验设计（修订版）

日期：2026-12-24 修订。工程候选 `d51fbe940f3798870f83c7d02e184caf4f312341`。
总体 **CONDITIONAL_PASS**；B5/B6 **NOT_RUN**，本轮不执行真实业务库新查询。

修订说明：本版修正上一版三处过度判断——(1) 时间比较不再统一称
「违规」，逐项按合同依据分三类；(2) NULL/basis 逐表逐来源定规则；
(3) B6 不再以「0011 无日历表」推出总体 NOT_APPLICABLE。
本文件与归档文档均为文档提交，**不构成新代码候选**；d51fbe9 的
W1/Docker/业务库实测结果不自动归属于后续任何代码提交。

## 1. 证据等级（与归档一致，无矛盾表述）

- 三原件 manifest.txt（`172f58c1…`）、junit.xml（`771457f2…`）、
  业务库日志（`7a10c7eb…`）：**已由所有者提供、独立审核读取复核**，
  SHA256 与登记一致。开发环境未实际取得原件，故本环境登记为
  「引用独立复核回报」，不假装已读；不得再声称三原件未提供。
- W1 入口日志、Docker acceptance.log 原件：仍待获取，相关 PASS
  保持所有者终端回报等级。
- B5/B6：未运行。计数 funds=30915、nav=0、holdings=268、news=40、
  entity_links=97、fund_impacts=0 为所有者实测（B4）。

## 2. B5 合同依据总表

依据文件：`docs/quant/s02-4/A02-PIT-DATA-SPEC.md` §2（basis 枚举/
分级/取值规则，冻结规范）、`backend/app/models.py`（0011 时点字段
类型）、`backend/app/quant2/services/time_engine.py`（新闻五时间）、
`news_impact.py`（派生 available 继承）、`sync_service.py`（净值
存量写入）。所有时刻字段为 `timestamptz`；日期字段为 `date`，
与时刻比较必须先声明时区口径（Asia/Shanghai 日界），禁止裸比。

basis 取值与 available_at 合同（A02 §2）：DISCLOSED_AT=disclosed_at
本身（A）；DISCLOSED_DATE_ONLY=disclosed_on 当日 23:59:59 上海（A-）；
FIRST_OBSERVED=fetched_at（A）；BACKFILL_FIRST_OBSERVED=fetched_at
（B）；FIRST_OBSERVED_PUBLISHED_UNKNOWN=fetched_at（B）；
MARKET_CLOSE=trade_date 16:00 上海（A-，净值不适用）；
ASSUMED_T_PLUS_N=event+N 交易日 09:00 上海（C，假设）；
UNKNOWN_DISCLOSED_ON / UNKNOWN=NULL（D）；DERIVED=max(实际使用
输入)（继承最低级）。新闻 holding link 另有小写 `disclosed_on`
basis（time_engine.BASIS_DISCLOSED_ON，available=max(新闻 available,
disclosed_on 当日 00:00 上海)——注意与 A02 日期级 23:59:59 口径
不同，属既存实现差异，只登记不判定，待合同裁决）。

### 2.1 时间比较三分类（逐项）

**甲类：合同明确禁止，出现即合同不一致行（仍只计数，不自动修复）**

| 比较 | 适用范围 | 依据 |
|---|---|---|
| basis∈{UNKNOWN,UNKNOWN_DISCLOSED_ON,unknown} 且 available_at 非空 | 全部有 basis 表 | A02 §2 D 级恒 NULL |
| basis 为 A/B/C 枚举且 available_at 为空 | 同上 | A02 §2 取值表；同生同灭 |
| basis∈{FIRST_OBSERVED,BACKFILL_FIRST_OBSERVED,FIRST_OBSERVED_PUBLISHED_UNKNOWN} 且 available_at ≠ fetched_at | news_items（及同 basis 的 links/impacts 须与来源新闻 fetched_at 比，跨表） | time_engine classify_availability 定义 |
| basis=MARKET_CLOSE 且 available_at ≠ trade_date 16:00 上海 | 行情表（若出现该 basis） | A02 §2.2 |
| available_at < nav_date 当日 00:00 上海 | fund_nav | 净值在净值日开始前不存在（事件语义） |
| signal_created_at < available_at（两者非空） | fund_impacts | A02 §4 信号不早于输入 available |
| valid_from > valid_to（两者非空） | entity_links | 区间逻辑 |

**乙类：仅分布/异常候选，须人工解释，不得标 PIT 违规**

| 比较 | 合法场景说明 |
|---|---|
| available_at > fetched_at（非甲类 basis） | **可合法**：DISCLOSED_DATE_ONLY 取披露日 23:59:59 可晚于抓取；holding link available=max(新闻,披露) 可晚于新闻抓取与 link 创建；impacts 继承 link；ASSUMED_T_PLUS_N 为假设未来时刻可晚于抓取；MARKET_CLOSE 16:00 可晚于盘中抓取。仅当 basis 声称 FIRST_OBSERVED 类时才落甲类 |
| available_at < published_at（news） | 源站时钟超前/未来日期稿：time_engine 对 lag<0 明确按 fetched_at 定 available 并降可信度，属已处理异常，非违规 |
| fetched_at < published_at | 同上，源时钟问题分布 |
| available_at 落在 nav_date 当日内 | 披露时刻未知时无法判定盘中前视，只报分布 |
| disclosed_on 日期 > fetched_at 日期（holdings） | 无合同禁止；可能预告/口径差，人工解释 |
| available_at > now() | 假设/日期级规则可产生未来 available（尚未可用≠错误）；仅报分布。fetched_at > now() 为时钟异常候选 |
| published_at 为空但 basis 非 UNKNOWN 等标签不一致 | 标签质量问题，不直接等于 PIT 违规 |

**丙类：无合同依据，不作判断（不查或只报原始分布）**

- event_time 与 available_at/fetched_at 的先后（0011 legacy 表
  event_time 语义未在合同中定义到可判定程度）。
- report_period 与 disclosed_on 的间隔长短（无合同时限）。
- execution_date/confirm_date 与 available_at 的自然日差
  （须经交易日历判定，B6 未通前不判）。
- 跨来源同一业务键 available_at 谁先谁后（无预声明优先级证据时）。

### 2.2 NULL 与 basis 逐表逐来源规则

| 表（0011） | available_at NULL 含义 | basis 允许值/空值规则 | 非空能证明什么 |
|---|---|---|---|
| quant2_fund_nav | 存量预期状态：AKShare 无真实披露时刻，恒 NULL（models 注释、sync 写 basis=`unknown` 小写） | `unknown`（小写，存量）；A02 枚举为治理目标，出现大写枚举须核来源。NULL+unknown=合规 D 级，不计缺陷 | 非空只证明有值；basis=unknown 时反属甲类不一致 |
| quant2_etf/index/stock_daily | legacy 表**无 basis 列**；NULL=可用时刻未知 | 无 basis 可核；非空 available 无依据标签，等级不可判（不得默认 A/B） | 仅分布 |
| quant2_fund_holdings | 无 available_at 列；disclosed_on NULL=披露日未知（D 级语义，268 行待测分布） | source 分组报 disclosed_on 空值率；不得用 fetched_at/report_period 替代 | disclosed_on 非空只证明有日期，无时刻精度 |
| quant2_news_items | legacy 未修复行可为 NULL（basis=UNKNOWN）；新摄入应非空 | FIRST_OBSERVED/BACKFILL_FIRST_OBSERVED/FIRST_OBSERVED_PUBLISHED_UNKNOWN/UNKNOWN；published_at_basis∈{source,UNKNOWN}；ingestion_mode∈{realtime,backfill,published_unknown,unknown(legacy)}。逐 source_id 分组 | 非空+basis 只证明系统自报规则被声称执行，不证明源站时间真实 |
| quant2_news_entity_links | UNKNOWN_DISCLOSED_ON 时必须 NULL（合规）；UNKNOWN 时 NULL 为 legacy 待修复 | 上列三类 + `disclosed_on`（小写）+ UNKNOWN_DISCLOSED_ON + UNKNOWN；逐 entity_type/relation_type 分组 | 同上；holding 类非空不证明披露真实 |
| quant2_news_fund_impacts | 继承 link：link 不可用时 NULL 合规 | 继承 link basis 全集；当前 0 行 | 同上 |

通则：NULL 分三等——合规 D 级（basis 说明原因）、legacy 待治理、
合同不一致（A/B/C basis 却为空）；不得一律计缺陷，也不得把
「非空率=100%」当 PIT 通过。

### 2.3 状态枚举（精确定义）

每表每指标独立记录三层：行数分布、异常候选计数、结论状态；
部分失败不抹去已观测层，也不产生全局 PASS。**不设 B5 PASS**。

| 状态 | 定义 |
|---|---|
| NO_DATA | 表存在且行数=0（nav、fund_impacts 当前预期）；不通过、不判质量 |
| INSUFFICIENT_SAMPLE | 行数>0 但低于审查批准的最小样本（阈值待批准，未批准前只报行数并标此状态候选） |
| OBSERVED | 指标已测且无甲类不一致（不等于 PIT 正确） |
| CONTRACT_INCONSISTENCY_FOUND | 甲类计数>0 |
| ANOMALY_CANDIDATES | 仅乙类计数>0，待人工解释 |
| SCHEMA_MISSING | 发现阶段表/列/类型与 0011 合同不符，该表停止 |
| PERMISSION_DENIED | 权限不足（与表缺失区分，靠发现查询+错误码） |
| DISCOVERY_FAILED | 发现查询本身失败，后续全部不执行 |
| QUERY_TIMEOUT | 单查询超时，该指标记此状态，其余已完成指标保留 |
| QUERY_FAILED | 单查询其他失败，同上保留已观测 |
| PARTIAL | 汇总层：部分指标失败/超时/缺失时的总状态，附逐项清单 |
| NOT_RUN | 未执行（当前 B5 全体） |

### 2.4 fail-closed 执行流程设计（审查后才实施）

1. 身份：复用 Verify 合同——Compose 标签 project/service/
   working_dir 精确匹配、容器唯一且 running、DB/user 回读；
   任一不符退出 2 停止，不启动/重建容器，不读不打印凭据。
2. 发现：只读事务内查 information_schema 表/列/类型与
   has_table_privilege；与 0011 合同清单比对，缺失/类型不符
   记 SCHEMA_MISSING 并停止该表；发现失败整体 DISCOVERY_FAILED。
3. 白名单查询：仅设计批准的 SELECT（逐指标编号），SQL 走
   UTF-8 stdin，`BEGIN TRANSACTION READ ONLY` +
   `SET LOCAL statement_timeout='30s'` + ROLLBACK；禁止任何
   写语句、禁止 SELECT * 拉明细（只回聚合计数/分布）。
4. 逐项日志：指标编号、状态、计数、耗时、错误码（脱敏）；
   GUID 日志文件，退出码：0=全部指标 OBSERVED/NO_DATA 等
   已定义终态且无失败项；2=任一失败/不一致/部分；不设
   「B5 PASS」终态字样。
5. 归档：日志原件+SHA256+候选 SHA+脚本 LF SHA256 一并回传；
   脚本须先经自测（模拟垫片场景含缺表/权限/超时/部分失败）
   与设计审查，才可对业务库运行。

## 3. B6 三分（不得合并推断）

| 层 | 内容 | 当前状态 |
|---|---|---|
| (i) 0011 表结构发现 | 业务库 Alembic=0011（已实测 B3）；日历两表由 0012 创建，预期不存在——**发现结果须以未来只读发现查询实测为准并记录时间**，当前为迁移源码推断 | 发现查询 NOT_RUN |
| (ii) schema 预期适用性 | 「日历表应存在」这一预期不适用于 0011（迁移未批准入业务库），缺表本身不是错误、不是失败 | NOT_APPLICABLE 仅限此单项预期 |
| (iii) 日历功能/数据验证 | 覆盖、时区、交易日、半日市、policy、双源独立性：无表、无权威准入、R5 未实施、R1–R6 未裁决 | **BLOCKED / NOT_RUN**，不得因 (ii) 记总体 NOT_APPLICABLE 或通过 |

证据需求（不变）：权威来源原件与 D01 准入、市场覆盖清单、
时区/cutoff、特殊交易日样本、available_at/basis_level 分布、
谱系独立性。执行条件：业务库迁移另行批准+准入+R1–R6 裁决；
在此之前仅允许 (i) 的只读发现查询（经审查脚本），结果只登记
发现事实，不产生 B6 结论。

## 4. 逐指标「规则—依据—状态」矩阵（摘要）

| 编号 | 指标 | 规则类 | 依据 | 终态取值 |
|---|---|---|---|---|
| B5-01 | 每表行数/available 空值率（逐 source） | 分布 | models/A02 §2 | NO_DATA/OBSERVED |
| B5-02 | basis×available 空/非空交叉 | 甲 | A02 §2 D 级恒 NULL | CONTRACT_INCONSISTENCY_FOUND/OBSERVED |
| B5-03 | FIRST_OBSERVED 类 available≠fetched | 甲 | time_engine 定义 | 同上 |
| B5-04 | available>fetched（其余 basis） | 乙 | §2.1 合法场景 | ANOMALY_CANDIDATES/OBSERVED |
| B5-05 | available<published、fetched<published | 乙 | time_engine lag<0 处理 | 同上 |
| B5-06 | available<nav_date 日界 | 甲 | 事件语义 | CONTRACT_INCONSISTENCY_FOUND/OBSERVED |
| B5-07 | disclosed_on 空值率（逐 source） | 分布 | holdings 合同 | OBSERVED/NO_DATA |
| B5-08 | signal_created<available | 甲 | A02 §4 | CONTRACT_INCONSISTENCY_FOUND/OBSERVED |
| B5-09 | 未来时间分布 | 乙 | §2.1 | ANOMALY_CANDIDATES/OBSERVED |
| B6-01 | 日历表发现（表/列/类型/权限） | 发现 | 0012 迁移源码 | OBSERVED(发现事实)/SCHEMA_MISSING/PERMISSION_DENIED |
| B6-02 | 日历覆盖/policy/独立性 | — | 无数据无准入 | BLOCKED |

## 5. 已解决 / 未解决

已解决（本修订）：时间比较三分类、available>fetched 合法场景、
NULL/basis 逐表规则、状态枚举与部分失败语义、B6 三分、
归档三原件表述矛盾、fail-closed 流程设计。
未解决（待批准/待证据）：最小样本阈值、holding link 日期口径
（00:00 vs 23:59:59）合同裁决、B5 执行脚本实施与自测、
W1 入口/Docker acceptance 原件、B6 迁移与准入决策。
停止条件：身份不符、发现失败、任一写需求、凭据暴露风险——
立即停，不改参数重试。
