# D02-B-C02 原始证据复核归档与 B5/B6 只读核验设计

日期：2026-12-24。候选 `d51fbe940f3798870f83c7d02e184caf4f312341`。
总体状态保持 **CONDITIONAL_PASS**，不扩展为全面通过。

## 1. 证据等级登记（四分）

### (a) 本轮开发环境实际读取并复核

- 仓库 HEAD/远程/工作区、四脚本 LF 哈希与候选 blob（见
  `D02-B-C02-FINAL-ACCEPTANCE-ARCHIVE.md` §1）。
- 迁移源码 0005/0009/0010/0011/0012（本设计字段依据）。

### (b) 引用所有者及独立复核回报（原件不在本环境，未假装已读）

本环境工作区内未找到下列三原件，故哈希与内容结论为引用回报，
不升级为开发侧复核：

| 文件 | SHA256（引用） | 回报结论 |
|---|---|---|
| manifest.txt | `172f58c15d8c98e650f2bfe4a790fe7d375acc6de5695d5cc754979c6cc96e7e` | 四脚本哈希与候选证据包一致 |
| junit.xml | `771457f2cf42db9b435d42a5604160edb3ff7c3480d3fd1614897d0ffc1d082f` | 217 testcase、0/0/0、无重复 classname+name |
| business-db-readonly-…af3de43b….log | `7a10c7eb1e38f51d2a1a6284a930e81709b66f396d4dc8445b32750e9516d04e` | 身份回读、0011 合同、计数、ROLLBACK、VERIFIED_READONLY |

业务库计数（所有者实测）：funds=30915、distinct fund_code=30915、
missing_name=0、nav=0、holdings=268、news=40、entity_links=97、
fund_impacts=0。distinct 指档案 code 去重，不推断其他表字段。

### (c) 尚未取得的原始日志

W1 入口日志、Docker 全量 acceptance.log 原件未提供；其 PASS
标记、退出码 0、清理结果为所有者终端回报，证据等级不升级。
**是否需要**：若要把 W1/Docker 从「所有者终端回报」升为
「原件复核」，需要；维持 CONDITIONAL_PASS 现状则非阻塞，
但全面最终验收前应补齐。

### (d) 尚未运行

B5 available_at/PIT、B6 日历适用性：NOT_RUN（本轮只设计）。

## 2. 状态判定（对照合同）

| 层 | 状态 | 依据 |
|---|---|---|
| C02 工程验收（W1+隔离 Docker 217） | PASS（所有者实测+三原件引用复核） | §1(b)；入口/acceptance 原件缺 |
| 业务库只读核验 B1–B4 | PASS（所有者实测，日志引用复核） | VERIFIED_READONLY 退出 0 |
| B5 / B6 | NOT_RUN | 仅设计，未执行新查询 |
| C02 全面验收 | **未满足** | B5/B6 未覆盖、两原件缺、门禁未解除 |
| 总体 | **CONDITIONAL_PASS** | 不合并 main、不解门禁 |

门禁不变：AUTHORITATIVE_CALENDAR=UNKNOWN；
DATA_EVIDENCE/HISTORICAL_PIT/FUND_POLICY=PARTIAL；
CROSS_SOURCE_VERIFIED/FORMAL_RESEARCH/LIVE=BLOCKED；权重 0。
387,768 保持 NOT_ACCESSIBLE；nav=0 不判丢失/恢复/完整。

## 3. B5 设计：available_at 数据质量及 PIT

### 3.1 适用表/字段（0011 业务库，迁移源码证明）

| 表 | 时间字段 | basis/source |
|---|---|---|
| quant2_fund_nav (0005) | nav_date, available_at, fetched_at | available_at_basis, source |
| quant2_fund_holdings (0005) | report_period, disclosed_on, fetched_at（无 available_at） | source |
| quant2_etf_daily / quant2_index_daily / quant2_stock_daily | trade_date, available_at, fetched_at | source |
| quant2_news_items (0009+0011) | published_at, fetched_at, available_at | published_at_basis, available_at_basis, ingestion_mode, source_id |
| quant2_news_entity_links (0009) | available_at | available_at_basis |
| quant2_news_fund_impacts (0011) | available_at | available_at_basis |

字段存在 ≠ 数据质量/PIT 正确；下表每项只产出分布与违规计数。

### 3.2 指标（目的/前提/解释/不能得出）

1. **行数与空值率**：每表 count、available_at IS NULL 数/率。
   前提：表存在（先 information_schema 发现，缺表=SCHEMA 错误停止）。
   解释：NULL=历史时点不可用（D 级语义），非错误本身。
   不能得出：非空即真实披露时刻。
2. **basis 分布**：available_at_basis GROUP BY 计数；
   UNKNOWN 且 available_at 非空、非 UNKNOWN 且为空 = 不一致计数。
   不能得出：basis 标签真实性（需来源证据）。
3. **时间先后违规**：available_at < published_at（news）、
   available_at > fetched_at、available_at 日期 < nav_date/trade_date、
   disclosed_on 缺失率（holdings）、published_at/fetched_at 倒置。
   解释：违规>0 证明存在 PIT 不可信行；=0 只证明无此类矛盾。
4. **未来时间**：available_at/fetched_at > now() 计数（时钟以 DB 为准）。
5. **nav 空表**：quant2_fund_nav=0 时状态 **NO_DATA**，
   不得判定 PIT 通过；其余表同理（fund_impacts=0 → NO_DATA）。
6. **来源分布**：source/source_id GROUP BY；单一来源不证明独立性。

结果状态枚举：`OBSERVED`（分布已测）/`NO_DATA`/`VIOLATIONS_FOUND`/
`NOT_RUN`/`QUERY_FAILED`；**不设 PIT PASS**——通过判定需另行合同
（阈值、basis 合格集、样本范围）经负责人批准。

### 3.3 SQL 草案（只读、超时、失败停止）

```sql
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
-- 先发现：information_schema.columns 核对目标表/列，缺失即 ROLLBACK 停止
SELECT 'B5_NAV', count(*), count(available_at),
       count(*) FILTER (WHERE available_at IS NULL)
FROM quant2_fund_nav;
SELECT 'B5_NAV_BASIS', available_at_basis, count(*)
FROM quant2_fund_nav GROUP BY 1,2;
SELECT 'B5_NEWS_ORDER', count(*) FILTER (WHERE available_at < published_at),
       count(*) FILTER (WHERE available_at > fetched_at),
       count(*) FILTER (WHERE available_at > now())
FROM quant2_news_items;
-- 其余表同构；holdings 查 disclosed_on IS NULL 率
ROLLBACK;
```

经现有 Verify 同款通道执行：容器身份锁定、SQL 走 UTF-8 stdin、
凭据不读不打印、stderr/退出码保留、GUID 日志。任一查询失败
整体 QUERY_FAILED 停止，不部分采信。

### 3.4 PS5.1 方案与归档

设计审查通过后，另行交付只读脚本（复用身份锁定合同）+ 自测场景；
所有者运行回传完整输出、退出码、日志原件及 SHA256 后登记。
本轮不给执行命令，避免未审查询直达业务库。

### 3.5 风险/局限/执行条件

小样本（news 40、links 97、holdings 268）分布不代表全市场；
basis 为系统自报标签，无外部原件不可证真；nav/impacts 空表
使核心 PIT 面 NO_DATA。执行条件：负责人批准指标与状态枚举、
脚本自测通过、业务容器 running（不启动/重建）。

## 4. B6 设计：业务库日历合同实际适用性

### 4.1 合同与 0011 现状

C02/D01 日历表 `quant2_calendar_snapshots`、
`quant2_trading_calendar`（market/trade_date/is_open/session_type/
source/source_tier/available_at/available_at_basis/basis_level）
由迁移 **0012** 创建；业务库 Alembic=0011，**两表不存在**。
逐基金 policy（R5）未实施、R1–R6 未裁决、谱系迁移未批准、
BSE/NASDAQ/NYSE 未正式准入。故 0011 可检查项仅：
Alembic 版本、两表缺失事实、funds 档案存在性（已测）。
其余全部依赖后续迁移/外部证据。

### 4.2 状态区分（不得伪造通过）

| 项 | 状态 | 理由 |
|---|---|---|
| 日历表存在性 | NOT_APPLICABLE（0011） | 0012 未迁入业务库，缺表非错误 |
| 日历数据覆盖/时区/交易日/特殊日 | BLOCKED | 无表、无权威准入来源 |
| 逐基金开放日 policy | BLOCKED | R5 未实施、R1–R6 未裁决 |
| 本轮实际查询 | NOT_RUN | 只设计未执行 |
| 若未来查到表但无权限/查询报错 | 实际错误 QUERY_FAILED | 与上述严格区分 |

### 4.3 证据需求（未来执行前）

日历来源原件与审核准入（D01 流程）、市场覆盖清单（SSE/SZSE/
BSE/HKEX/US 各自状态）、时区与 cutoff 规则、半日市/临时休市
样本、available_at/basis_level 分布、双源独立性谱系证据。
SQL 草案同 B5 只读框架，先 information_schema 发现两表，
缺失输出 NOT_APPLICABLE 并停止，不报错冒充失败、不判通过。

### 4.4 风险/局限/执行条件

在 0011 上任何「日历适用」结论都无数据基础；强行迁移业务库
超出授权。执行条件：业务库迁移另行批准并完成、权威来源准入、
R1–R6 裁决——在此之前 B6 保持 BLOCKED/NOT_RUN。

## 5. 下一步与停止条件

1. 负责人审查本设计；批准 B5 指标/状态枚举后才交付执行脚本。
2. 补 W1 入口日志 + Docker acceptance.log 原件（升证据等级用）。
3. B6 等迁移/准入/R1–R6 决策，不单独推进。
停止条件：任一原件哈希不符、容器身份不符、查询失败、
出现写操作需求——立即停并回报，不改参数重试制造通过。
