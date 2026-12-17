# S02.3-C 金融新闻实体关联与真实数据验收补强 — 报告

阶段：S02.3-C（2026-12-17 所有者任务书）
分支：`feature/quant-lab-2-s02-3-financial-news-center`，基线 `5e50a4005a570919ab5daa75c6d49dc77f76ced4`
前置报告：[ENTITY-LINKING-REPORT.md](ENTITY-LINKING-REPORT.md)（S02.3-B）
结论：**CONDITIONAL GO**（见文末；所有者 Docker 库内复跑与 561980 占位修复为条件项）

所有者本地真实验证（所有者提供，本 VM 无其库）：/health ok、/ready ready、Alembic 0009、基金档案 30915、012650 持仓 183 条、重复采集 inserted=0/skipped=183、新闻样本 10 条已有行业级关联；title/summary 与 security_name 直接匹配 0 行。

## 一、审计结论（任务一）

### 表结构（实际 Schema，models.py Quant2NewsEntityLink）
`quant2_news_entity_links`：id / news_id(FK) / entity_type / entity_id(String80) / entity_name / relation_type / confidence / evidence_source / evidence / exposure_type / exposure_weight / data_as_of / valid_from / valid_to / available_at / available_at_basis / created_at，唯一约束 (news_id, entity_type, entity_id, relation_type)。entity_type 取值 industry/company/fund/etf（无 stock 类型，上市公司即 company）。**本阶段无 DB 结构变更、无新 migration**（复用现有表，entity_id 改存合格证券身份 `market:code`，String80 足够；旧裸码链接查询兼容，见下）。

### 发现的问题（非"引擎故障"，是身份与口径问题）
1. **裸六位码作唯一标识**：company 链接 entity_id=security_code 裸码，无市场区分；港股代码根本无法被六位正则识别。
2. **港股代码被污染**：`AkshareProvider.get_fund_holdings` 对股票代码 `zfill(6)`，港股 00700 会变成 000700（形似深市 A 股）——真实身份 bug。
3. **别名未归组**：同一证券不同报告期名称（603501 韦尔股份/豪威集团）按名称分别匹配，基金证据只引用命中名称的那几期，且同基金多期持仓取任意一期权重（唯一约束先到先得）。
4. **行业关联未被误当公司关联**：审计确认行业关键词只建 industry 链接，不推导基金/股票——此项原逻辑正确，本阶段加测试锁定。
5. **正文缺失未标记**：Google News RSS description 是重复标题+来源的 HTML 锚点，系统未标注 metadata-only，标题级分析可能被误读为全文分析。
6. **持仓时效未判断**：2025 年报告期持仓在 2026 年新闻上仍以同等置信度关联，未标过期。
7. 所有者样本 0 行的解释：10 条样本若未提及 012650 持仓公司名称/代码（仅行业词），0 行是**正确结果**而非故障；本 VM 真实采集验证（下）证明提及即关联。所有者库内 10 条样本本 VM 不可见，须按文末方法复跑确认。

## 二、修复与增强（任务二/三/四）

### 证券身份层 `backend/app/quant2/security_identity.py`（新增）
- 身份 = (market, code)：A 股 6 位按前缀定市场（6/9/5→SH、0/2/3/1→SZ、4/8→BJ）；港股 1–5 位规范化为 5 位补零（00700）；显式形式优先（688041.SH / SH688041 / HK:00700 / 00700.HK / 港股00700）。
- company 链接 entity_id 改为合格身份如 `SH:688041`、`SZ:002371`、`HK:00700`；公司实体≠证券实体，A+H 同公司两证券不合并（工商银行 SH:601398 与 HK:01398 分别关联，有测试）。
- 裸 ≤5 位数字在新闻文本中不提取（日期/金额歧义）；港股须合格形式或名称命中。
- Provider 持仓代码改 `canonical_storage_code`，港股不再 zfill(6) 污染。注：历史已被污染的行（000700 型）与深市真代码不可区分，不静默 reinterpret，需所有者库核查后重采。
- 公司 API `/quant2/news/company/{symbol}` 接受 688041 / SH:688041 / 688041.SH / 00700 / HK:00700，非法 422；查询同时匹配新合格 ID 与旧裸码链接（向后兼容）。

### 别名/历史名称
持仓按合格身份归组，全部报告期名称为别名集合；任一别名命中关联同一实体，entity_name 取最新报告期名称，evidence 列全别名并注明历史名称。基金证据引用**最新时间有效报告期**的权重/报告期。别名只来自持仓披露证据，不猜测；库中只有旧名时新名新闻不关联（如实，非故障）。

### ETF 561980（任务二 D）
真实标题「MATCH落地又受阻？…半导体设备ETF招商(561980)逆势走强！」：
- ETF 档案有效（名称真实）时：mentions_code + mentions_name 双关联，真实采集验证通过。
- 档案仍为占位（name=561980/UNKNOWN，所有者库当前状态）时：**不关联是正确行为**（占位不计入有效档案的既定规则）；所有者同步 ETF 列表修复档案后重跑关联即产生。报告与测试均双向锁定。

### 正文与数据质量（任务四）
- `content_basis(title, summary)`：summary 为空/重复标题 → `metadata_only`；有标题外文本 → `summary`。入库写 raw.content_basis + has_full_text=false；情绪 reasoning、关联 evidence、新闻 API 输出均带 content_basis/has_full_text。当前无任何 Provider 获取正文（Google RSS/GDELT 均无正文；全文抓取涉及授权与 SSRF 审查，后续方案：优先 RSSHub 自建路由的 description、授权新闻 API 的 summary 字段，抓原文页须先过授权矩阵与 SSRF 白名单，不在本阶段擅自实施）。
- 三时间保留：published_at（源时间，缺失 UNKNOWN）/ fetched_at / available_at 不互相冒充（原逻辑已如此，测试锁定）。
- 持仓时效 `holding_freshness`：报告期结束距新闻日 ≤135 天 recent、136–270 stale、>270 expired；expired 证据明示"非当前持仓"且置信度封顶 0.5。disclosed_on 为空继续 WARNING、不虚构（不变）。

## 三、测试（任务五，全部验证 DB 实际写入）
新增 `backend/tests/test_quant2_s023c.py` **13 项全过**：身份市场/港股补零/A+H 不合并、股票代码精确、名称精确、历史名称别名单实体、ETF 真实标题（有效/占位双向）、基金代码、行业关键词只建行业、错误实体排除（7 位数/未知码/无持仓公司/裸港股码）、多市场区分、重复新闻幂等、无正文降级、持仓过期降级、公司 API 合格符号。S02.3-B 10 项回归全过（仅 company entity_id 期望值更新为合格身份 SH:600519，功能不变）。
全回归：backend **110 passed**（97+13；T+1 规则层 8 项另计，见 T1 文档）、quant **22 passed**、frontend build **PASS**。单测不依赖真实外部接口。

## 四、真实采集数据验证（本 VM，2026-12-17）
Google News RSS 三查询各 5 条真实新闻（半导体设备ETF招商 561980 / 海光信息 688041 / 半导体芯片行业），隔离库种子=所有者列明的 012650 真实持仓名称/代码（权重/报告期为 fixture）：
- 有效 ETF 档案：links company 9 / etf 8 / fund 7 / industry 12；真实标题 561980 mentions_code 命中；海光信息代码/名称/688041.SH 三种形式均关联 SH:688041 并链 012650；行业查询 5 条仅 industry 关联（汉威科技等无持仓公司不误关联）。
- 占位 ETF 档案（所有者库状态复刻）：etf 0，其余相同——证明占位是 561980 不关联的唯一原因。
- 15/15 条 content_basis=metadata_only（summary 全为标题重复锚点，实证）。
- 种子报告期 2025Q4 对 2026-12 新闻 freshness=expired、基金置信度封顶 0.5——时效判断按设计工作；所有者库若持仓只采到 2025 年，当前新闻的基金关联同理降级，采 2026 年持仓后恢复。

## 五、数据质量报告要点
- 新闻：metadata-only 为当前常态，分析结论只能称标题/摘要级；published_at 来自 RSS pubDate，fetched_at 为采集时刻，二者不混。
- 持仓：disclosed_on 全空（WARNING），关联为研究线索不可回测；报告期可解析、时效可判断；港股代码污染已止血，历史污染行需核查。
- 实体：合格身份后跨市场误合并消除；别名证据化；无档案/占位不关联。

## 六、修改文件
- 新增 `backend/app/quant2/security_identity.py`、`backend/tests/test_quant2_s023c.py`、本报告
- 改 `news_service.py`（身份归组/别名/时效/content_basis）、`akshare_provider.py`（港股代码规范化）、`news_routes.py`（公司 API 合格符号+content_basis 输出）、`test_quant2_s023b.py`（entity_id 期望更新）
- DB 结构变更：**无**，无新 migration（Alembic 仍 0009_quant2_s023）

## 七、所有者复跑方法（lianghua-s023）
1. 拉取本分支最新 HEAD 后重建 api；同步 ETF 列表修复 561980 档案（或按 B 报告清理方案核查依赖）。
2. 对已有新闻重跑关联（analyze_and_link 幂等）或新采一轮 Google News RSS；查 `SELECT entity_type, count(*) FROM quant2_news_entity_links GROUP BY 1;`
3. 核查港股污染行：`SELECT security_code, security_name FROM quant2_fund_holdings WHERE security_code LIKE '000%' AND length(security_code)=6;` 与名称人工对照，确认无港股被 zfill 后再决定重采。
4. 012650 补采 2026 年持仓使时效恢复 recent（单基金，勿批量）。

## 结论
**CONDITIONAL GO**：引擎身份/别名/时效/正文标记问题已修复并经 Mock+真实采集双验证；条件项为所有者库复跑（561980 占位修复后 ETF 关联、10 条样本 0 行复核、港股污染行核查），在此之前不宣称所有者环境 PASS。未改 main、未部署生产、未实盘、未伪造数据。

## 八、收尾状态（2026-12-17 VM 侧补做）
回归重跑 backend 118 passed（含 T+1 8 项）/ quant 22 passed / frontend build PASS；
T+1 日历 basis=weekday_only_holidays_not_configured，未接权威日历保留 CONDITIONAL。
AKShare 单次探针：561980 ETF 列表东财 502 BLOCKED（未反复请求）；012650/2026
持仓 85 条（Q1-Q3，披露已知 0/85 WARNING）。港股逻辑隔离验证通过（00700→HK:00700，
历史 000700 不静默重释）。所有者五项（561980 修复/港股污染清单/012650 2026 入库/
新闻复验/Docker PG）PENDING_OWNER，验收单见 OWNER-ACCEPTANCE.md；Docker PG BLOCKED
待所有者 PC。总体维持 **CONDITIONAL GO**，停等所有者批准下一阶段。
