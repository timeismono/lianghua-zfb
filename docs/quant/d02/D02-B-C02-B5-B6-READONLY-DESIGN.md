# D02-B-C02 B5/B6 只读核验：最终合同核对与隔离实现

日期：2026-12-24（最后一轮合同核对）。工程验收候选
`d51fbe940f3798870f83c7d02e184caf4f312341`，上一文档提交
`3a1d2a31d131832a35d8ca5d8562f349d2f2588f`。总体保持
**CONDITIONAL_PASS**；B5/B6 真实业务库 **NOT_RUN**，本轮未对
真实业务库执行任何新查询、迁移、写入或回填，未合并 main。
d51fbe9 的 W1/Docker/业务库实测证据不转移到本轮新代码提交；
新候选须经独立复审 + 所有者 PS5.1 自测后，才可讨论真实
业务库运行。

本轮交付实现（隔离可测）：
`D02-B-C02-B5-B6-ReadOnly-Audit.ps1`（只读审计脚本）、
`D02-B-C02-B5-B6-ReadOnly-Audit-SelfTest.ps1`（docker 垫片
13 场景自测）、`backend/tests/test_quant2_d02bc02_b5b6_readonly.py`
（抽取脚本 SQL 原文在嵌入式真实 PostgreSQL 执行）。

## 1. 证据等级（不变）

- manifest/junit/业务库日志三原件：所有者提供、独立审核
  读取复核，SHA256 与登记一致；开发环境引用独立复核回报。
- W1 入口日志、Docker acceptance.log 原件：仍待获取。
- B5/B6：未运行。计数 funds=30915、nav=0、holdings=268、
  news=40、entity_links=97、fund_impacts=0 为所有者实测（B4）。

## 2. 逐表字段类型核对（模型 + 迁移，0011 时点）

全部时刻字段为 `timestamptz`、全部日字段为 `date`，但这是
逐字段核对的结果而非假设；审计脚本在发现阶段逐列核对目录
`data_type`，`timestamp without time zone` 等任何偏差记
SCHEMA_MISSING 并停止该表指标。

| 表 | 时刻字段（timestamptz） | 日字段（date） | 来源 |
|---|---|---|---|
| quant2_fund_nav | event_time, available_at, fetched_at | nav_date | 0005；models Quant2FundNav |
| quant2_etf_daily / index_daily / stock_daily | event_time, available_at, fetched_at | trade_date | 0005 / 0005 / 0009 |
| quant2_fund_holdings | fetched_at（无 available_at 列） | disclosed_on | 0005 + 0010 身份列 |
| quant2_news_items | published_at, fetched_at, available_at | — | 0009 + 0011 basis/mode 列 |
| quant2_news_entity_links | valid_from, valid_to, available_at, created_at | data_as_of | 0009 |
| quant2_news_fund_impacts | signal_created_at, available_at, created_at | execution_date, confirm_date | 0011 建表 |
| quant2_calendar_snapshots / trading_calendar | published_at, fetched_at, available_at, created_at | coverage_start/end, trade_date | 0012（业务库 0011 不存在） |

比较语义：
- timestamptz 之间是绝对时刻比较，源市场 DST 不影响结果
  （例：2026-03-08 America/New_York 春跳 01:30-05:00 与
  14:30+08:00 为同一时刻，相等不产生异常；已在嵌入式 PG
  测试实证）。
- date 与 timestamptz 比较一律显式
  `date::timestamp AT TIME ZONE 'Asia/Shanghai'` 转换
  （nav/trade/disclosed 日均为中国业务日；现代日期上海无
  DST）。禁止裸比（PG 会按会话时区隐式转换，结果随会话变）。
- NULL 不满足任何比较，单独计分布；空值含义逐表逐 basis
  见 §3 矩阵与上一版 §2.2（不变）。
- 临界：available 恰为 nav_date 上海零点不算「净值日前」
  （硬计数用严格 `<`）；恰为 trade_date 16:00 上海不算
  16:00 前。两临界均有种子测试。

## 3. 逐指标「规则—源码依据—适用条件—合法反例—状态」矩阵

分类原则：只有源码能证明「写入路径必然如此」的关系才记
`hard_*`（CONTRACT_INCONSISTENCY_FOUND）；存在合法写入
路径或历史写入者不可证的关系降为 `anomaly_*` 异常候选；
无合同依据的关系不查或只报分布（NOT_EVALUATED）。
派生表绝不与新闻 fetched_at 做无条件相等检查。

| 编号 | 规则 | 源码依据 | 适用条件 | 合法反例（为何不硬判） | 状态 |
|---|---|---|---|---|---|
| B5-01 | basis∈{unknown,UNKNOWN,UNKNOWN_DISCLOSED_ON} 且 available 非空 = hard；A02 非 D basis 且 available 空 = hard；available < nav_date 上海零点 = hard | A02 PIT §2 D 级恒 NULL/同生同灭；sync_service.py:155-156 存量写 NULL+小写 unknown；净值事件语义 | nav 表 0011 合同列齐全 | available>fetched 可合法（ASSUMED_T_PLUS_N 假设时刻晚于采集）只报分布；available 落 nav_date 当日只报分布（披露时刻未知） | NO_DATA（当前 0 行预期）/ OBSERVED / CONTRACT_INCONSISTENCY_FOUND |
| B5-02/03/04 | legacy 行情表无 basis 列：available 非空、available<trade 日、available<当日 16:00 上海均为 anomaly | sync_service.py:227-253 etf/index 写 available=NULL（默认）；news_routes stock 同理；A02 §2.2 MARKET_CLOSE=16:00 是治理目标非存量合同 | etf/index/stock daily | 15:30 上海实时收盘价 available 可合法早于 16:00；美股指数 trade_date 的 available 在次日上海清晨；无 basis 不可判级 | NO_DATA / OBSERVED / ANOMALY_CANDIDATES（无 hard） |
| B5-05 | disclosed_on 空值率逐 source 分布；disclosed_on 晚于 fetched 上海日期 = anomaly | models holdings disclosed_on NULL=披露未知；holding_quality_status（sync_service） | holdings | 预告/口径差可使 disclosed_on 晚于抓取日期，无合同禁止 | OBSERVED / ANOMALY_CANDIDATES |
| B5-06 | D basis 非空 / 已知 basis 空 = hard；FIRST_OBSERVED 类 available≠fetched = **anomaly（本轮降级）**；available<published、fetched<published = anomaly；published 标签、mode/basis 不一致 = anomaly | time_engine.classify_availability（73-97）新摄入 available=fetched；news_service.py:205-214；0011 迁移回填 `available=COALESCE(available,fetched)` 且覆盖 basis | news_items | **0011 回填保留 0011 前已存在的 available 并改标 FIRST 类 basis，存量行 available≠fetched 可合法存在**，故不能硬判；源时钟超前（lag<0）time_engine 已处理降可信度 | OBSERVED / ANOMALY_CANDIDATES / CONTRACT_INCONSISTENCY_FOUND |
| B5-07 | D basis 非空 / 已知 basis 空 / 孤儿 news_id = hard；FIRST 类 link available≠item.fetched、非持仓 link available≠COALESCE(item.available,item.fetched)、holding link available<disclosed 日零点或 <item.available、valid_from>valid_to = anomaly；holding available>item.fetched 只报分布 | news_service._link（293-318）非持仓继承 item；holding_link_availability（time_engine 151-161）max(新闻,disclosed 上海零点)；_holding_time_validity（340-365）；backfill_legacy_link_availability（195-226）；0009 FK | links join items | link 修复（backfill）后 available=fetched 而 item.available 可能不同；既存 link 重跑不更新（_link exists 返回）；ASSUMED_AVAILABLE_AT 为 E 阶段前 holding link 旧 basis（行业映射报告），语义不可证只计数；valid_from/to 0011 代码从不写，无合同 | OBSERVED / ANOMALY_CANDIDATES / CONTRACT_INCONSISTENCY_FOUND |
| B5-08 | D basis 非空 / 已知 basis 空 / 孤儿 = hard；eligible 且（signal 空或 ≠available 或 execution/confirm 空）= hard；ineligible 且 signal/execution/confirm 任一非空 = hard；无匹配 fund link、execution 早于 available 上海日期、confirm<execution = anomaly；available>item.fetched 只报分布 | news_impact.compute_fund_impacts（86-157）：eligible 才写 signal=available+execution/confirm，ineligible 全 NULL；available/basis 继承 link；signal_timing（time_engine 117-148） | impacts（0011 新表，唯一写入者为 compute_fund_impacts） | impacts 无 link_id，link 后续被修复而 impact 不更新（existing 直接返回）→ 无匹配 link 可合法；execution 经 weekday-only 日历，日期关系只作 anomaly | NO_DATA（当前 0 行预期）/ OBSERVED / ANOMALY_CANDIDATES / CONTRACT_INCONSISTENCY_FOUND |
| B6-01 | 日历两表发现事实（存在/缺失、权限） | 0012 迁移建表；2026-12-24 业务库只读日志 public 表清单未显示两表 | 发现查询实测并记录时间 | 当次未发现 ≠ 当前保证；表存在 ≠ 覆盖/权威证明 | OBSERVED（发现事实）/ DISCOVERY_FAILED |
| B6-02 | 日历覆盖/policy/独立性/特殊交易日 | 无表、无权威准入、R5 未实施、R1–R6 未裁决 | — | — | **BLOCKED**（不因 0011 无表记总体 NOT_APPLICABLE） |

未评估项（NOT_EVALUATED，明确不查）：event_time 先后语义、
report_period 与 disclosed_on 间隔、execution/confirm 自然日差
的业务正确性（须权威日历）、跨源同键 available 先后、
最小样本阈值（未批准，行数只报分布不设 INSUFFICIENT_SAMPLE
判定）、holding link 日期口径 00:00 vs A02 23:59:59 裁决。

状态枚举（不变）：NO_DATA / OBSERVED / ANOMALY_CANDIDATES /
CONTRACT_INCONSISTENCY_FOUND / SCHEMA_MISSING /
PERMISSION_DENIED / DISCOVERY_FAILED / QUERY_TIMEOUT /
QUERY_FAILED / PARTIAL（汇总）/ NOT_RUN / BLOCKED。
单项失败保留已完成观测；汇总 PARTIAL；脚本绝不输出全局
通过字样；退出 0 仅表示审计干净跑完（无不一致/异常/
schema/权限/查询失败），NO_DATA 与 BLOCKED 是已定义终态，
退出 0 不是 B5/B6 通过。

## 4. B6 证据更新（三分不变）

- (i) 当次观察：2026-12-24 业务库只读日志
  （`business-db-readonly-20261224154744-…log`，SHA256
  `7a10c7eb…`，独立复核）列出当次 public 表清单，未显示
  `quant2_calendar_snapshots` / `quant2_trading_calendar`。
  这是「当次未发现」的证据，不是当前状态保证；新发现查询
  仍 NOT_RUN，脚本 B6-01 将在运行时实测并记录时间。
- (ii) 0011 合同预期：日历表由 0012 创建，「应存在」预期
  不适用于 0011，缺表不是错误（仅此单项 NOT_APPLICABLE）。
- (iii) 日历功能/数据能力：无表、无权威准入、R5/R1–R6
  未决 → **BLOCKED / NOT_RUN**，不合并推断。

## 5. 实现与隔离测试记录

实现要点：容器标签+working_dir+DB/user+Alembic 精确校验
（仅 0011）；先发现表/列/类型/权限（权限优先于列缺失
判定，因 information_schema 隐藏无权列）；白名单聚合 SQL
只读事务+30s 超时+ROLLBACK，UTF-8 stdin 安全 argv；
逐指标状态与 GUID 日志；不读密码、不启停容器。

真实执行（开发环境）：
- Python 合同/SQL 测试 8 项：静态合同、白名单只读、
  设计矩阵、SelfTest 场景声明 + 嵌入式真实 PostgreSQL
  （pgserver，非 Docker、非业务库）种子验证——空表
  NO_DATA 前提、合法 available>fetched（holding link/
  impact）、派生 link、UNKNOWN/NULL、上海零点临界、
  DST 同一时刻、孤儿、eligible/ineligible signal 合同、
  行情表 anomaly-only。结果见证据包。
- 未运行（环境限制，如实标记）：Windows PS5.1 SelfTest
  13 场景（无 PowerShell）、Docker 验收（无 Docker）、
  真实业务库 B5/B6（未授权运行）。SelfTest 覆盖合法
  晚于 fetched、硬不一致、异常候选、缺表、缺列、类型
  不符、权限不足、发现失败、单指标超时、部分失败保留
  已观测、容器身份不符、Alembic 不符、空表 NO_DATA +
  B6 BLOCKED 汇总 PARTIAL。

## 6. 所有者 PS5.1 自测方案与真实运行前审查条件

自测（不连业务库，垫片模拟；逐条等提示符）：
```powershell
Set-Location 'C:\Users\曹天赐\lianghua-s023-review'
git fetch origin feature/d02-b-c02-authoritative-calendar
git checkout <新候选SHA>
powershell -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\曹天赐\lianghua-s023-review\docs\quant\d02\D02-B-C02-B5-B6-ReadOnly-Audit-SelfTest.ps1'
$LASTEXITCODE
```
期望 `SELFTEST_RESULT=PASS scenarios=13 passed=13 failed=0`
且 static_failed=0、退出码 0；任一不符即停，回传完整输出，
不要改参数重试、不要接着跑业务库。

真实业务库运行前审查条件（全部满足才可运行）：
1. 新候选经独立复审（合同矩阵、SQL 白名单、身份锁定）；
2. 所有者 PS5.1 SelfTest 13/13 + 静态全过并回传输出；
3. 所有者明确批准对业务库执行 B5/B6 只读查询（本轮
   未批准、未执行）；
4. 运行命令锁定候选 SHA 与脚本 LF SHA256（证据包给出），
   -ProjectDir 填容器 working_dir 标签实测值；
5. 日志原件+SHA256 回传归档；结果只登记观测与状态，
   不解除正式研究/模型权重/实盘门禁。

停止条件：身份不符、Alembic 非 0011、发现失败、任一写
需求、凭据暴露风险、SelfTest 未过——立即停，不改参数
重试，不迁移/回填/启停容器。

## 7. 未解决

最小样本阈值、holding link 日期口径裁决、W1 入口/Docker
acceptance 原件、B6 迁移与权威准入决策、R1–R6 裁决、
PS5.1 SelfTest 实测、真实业务库 B5/B6 执行批准。
总体 CONDITIONAL_PASS，B5/B6 NOT_RUN，门禁不变。
