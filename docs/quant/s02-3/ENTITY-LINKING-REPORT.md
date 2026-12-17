# S02.3-B 基金持仓同步与新闻实体关联 — 交付报告

阶段：S02.3-B（2026-12-17 所有者启动，四阶段顺序执行）
分支：`feature/quant-lab-2-s02-3-financial-news-center`
基线：`11c36b0d2f4e8d3e9495fac43bb0bd9eecb20b1a`
状态：**CONDITIONAL_PASS**（工程与真实单基金接口验证通过；所有者 Docker 环境 lianghua-s023 内的实际入库与占位清理待所有者执行，见遗留风险）

所有者本地基线（所有者提供，本 VM 无法直接访问）：基金档案 30915/唯一代码 30915/缺失名称 0；Google News RSS 真实采集正常；ETF 561980 占位（name=561980, quality_status=UNKNOWN）；基金持仓 0 条。

## 第一阶段：代码审计结果

| 项 | 审计结论 |
|---|---|
| Git | 分支正确，HEAD=11c36b0，工作区干净 |
| ETF 同步事务 | `sync_market` 在拉取行情**之前**先 `db.add(Quant2Etf(name=code, UNKNOWN)); flush()`，单代码异常只记 error 不 rollback，后续 commit 把占位档案落库 —— 561980 占位即由此产生。同类问题：指数占位、`sync_nav` 基金占位（name=code） |
| 持仓同步服务 | `sync_service.sync_holdings()` 与 `AkshareProvider.get_fund_holdings()` 存在；**无公开 API 路由** |
| 披露质量 | Provider 从不填 `disclosed_on`（`fund_portfolio_hold_em` 无披露日期列），同步服务却无条件 `quality_status="PASS"` —— 数据质量缺陷属实 |
| 新闻实体 | 已有 industry 关键词 + 公司名匹配持仓 + 基金关联，但：只关联每家公司**第一只**基金；无基金/ETF 代码与名称识别；`available_at` 从不填；无历史时间有效性检查（docstring 声称有，代码没有）；重复 analyze 会撞唯一约束 |

## 第二阶段：基础功能修复

### ETF/指数/基金同步事务（`sync_service.py`）
- 元数据与行情明确事务边界：ETF 档案（`get_etf_list`）独立事务，只接受真实名称（name≠code）创建/修复档案，此时才标 PASS；元数据失败不创建任何档案。
- 行情先拉取后写入、逐代码独立事务；拉取失败 rollback 该代码，不留占位档案，错误记录在 sync run。
- 无有效档案时不存行情（行情表 FK 指向档案），跳过并记录原因，**不发明占位档案**。指数无元数据来源，同样处理（后果见遗留风险）。
- 重试幂等：档案按 code 主键、行情按唯一约束，重复同步不产生重复档案/行情。
- 已有占位可被真实元数据原地修复（561980 下次 ETF 列表同步成功即修复为真实名称+PASS）。
- `sync_nav` 同类修复：档案缺失且元数据失败时不建占位基金、不存该基金净值，逐代码事务。
- Provider `get_fund_info` 无真实名称时抛 `ProviderUnavailable`，不再用代码冒充名称。

### 占位记录清理方案（不直接删除）
新增只读 `sync_service.audit_placeholder_profiles(db)`：列出 ETF/指数/基金占位及依赖行数（行情/净值/持仓），不删任何数据。所有者环境执行顺序：
1. 先同步一次 ETF 列表（元数据成功则 561980 自动修复，无需删除）；
2. 若仍为占位，查依赖：`SELECT count(*) FROM quant2_etf_daily WHERE etf_code='561980';` 及新闻关联表 `quant2_news_entity_links WHERE entity_id='561980'`；
3. 依赖为 0 才可由所有者手动删除该行；有依赖先保留并上报，不得级联删除。

### 基金持仓同步 API（新增）
`POST /api/v1/quant2/data/sync/holdings`，body `{code, year}`：
- 登录+CSRF（`require_csrf`，无 CSRF 403）；`QUANT2_ENABLED=false` 时 404；`AKSHARE_ENABLED=false` 时 409；
- 代码六位校验（422）；基金档案不存在 404（不自动建档）；
- 复用 `sync_service.sync_holdings`，幂等写入，同步任务记入 `quant2_sync_runs`；
- 上游超时/限流以 failed sync run 返回，不 500、不重试轰炸；
- 仅单基金同步，无全市场遍历入口。

### 持仓披露时间质量
- `disclosed_on` 仅当上游真实返回披露/公告日期列时填写；`fund_portfolio_hold_em` 无此列，保持 NULL。绝不用 `report_period`/`fetched_at` 冒充。
- 质量状态：有真实披露日期才 PASS，未知为 **WARNING**；后续同步获得真实披露日期时原地升级。
- 披露未知记录只作当前研究线索，新闻关联层明确标记不可用于历史回测。

## 第三阶段：新闻实体关联（`news_service.py`）

实体类型 industry/company/fund/etf，全部以数据库真实档案验证：
- 六位代码识别：基金代码→fund、ETF 代码→etf、持仓证券代码→company；代码同时命中公司与基金/ETF 时双链并标注 ambiguous、降置信度；无真实档案代码（如 999999）不建关联；占位档案（name=code）不建关联。
- 基金/ETF 名称精确识别（全名出现在文本中，长度≥5）。
- 公司名匹配真实持仓；新闻→公司→**全部**持有基金（修复原只链第一只）。
- 关联证据保留：基金代码、公司代码/名称、权重、报告期、披露日期、来源、质量、依据文本。
- 历史时间有效性：披露日期已知且新闻早于披露→不建基金关联（防泄漏），`available_at=披露日期`；披露未知且新闻早于报告期结束→不建（防回填）；披露未知且新闻在报告期后→建线索关联，`available_at=NULL, basis=UNKNOWN_DISCLOSED_ON`，证据注明 NOT backtest-usable。
- 禁止项落实：不以关键词推测持仓、不以基金公司名推断旗下基金、不以行业名关联基金。
- `analyze_and_link` 幂等：重复执行不重复插入情绪/事件/关联。

## 第四阶段：测试验收

### Mock 自动化测试（明确为 Mock，非真实 API）
新增 `backend/tests/test_quant2_s023b.py` 10 项：ETF 元数据失败无占位、行情失败回滚无占位、占位修复+重试幂等、占位审计不删数据、净值同步无占位基金、披露未知 WARNING/幂等/升级 PASS、持仓 API 门禁（404/409/422/404/403）、代码/名称/公司/持仓关联、重复关联不重复、时间有效性（回填/泄漏/线索）、报告期解析。**10 passed**。

### 隔离 PostgreSQL（嵌入式真实 PG 16.2，非 Docker）
基金档案查询、单基金持仓入库（Mock Provider+真实 PG）、幂等（insert=1, repeat=0, skip=1, quality=WARNING, disclosed=None）、ETF 失败无占位、新闻实体关联（company/fund mentions_code/holds_mentioned_company，basis=UNKNOWN_DISCLOSED_ON）全部通过。Docker 环境验证仍待所有者 lianghua-s023 执行，不以嵌入式冒充。

### 真实 AKShare（单基金单年度，仅一次尝试，retries=1）
- `012650 / 2025`：**成功，183 条**持仓（2025 年 1–4 季度股票投资明细），样本：海光信息 688041 权重 7.25%、韦尔股份 603501 6.47%、寒武纪 688256 6.28%。
- 有效披露时间 **0/183**，未知 **183/183**（上游无披露日期列，符合审计结论；入库后质量状态将为 WARNING）。
- 未批量请求，未反复重试。备用基金 019632 未请求（无必要）。

### 全回归
- backend：**97 passed**（87 基线 + 10 新增）。注：`test_pause_resume_and_daily_limit` 原硬编码日期 2026-12-17 为"次日"，当日即成时间炸弹失败，与本次改动无关；已改为相对日期并注明。
- quant：**22 passed**。frontend build：**PASS**。

## 数量汇总

| 项 | 数量 | 说明 |
|---|---|---|
| 持仓同步（真实接口验证） | 183 条 | 012650/2025，Provider 层验证；所有者库实际入库待其经 API 执行 |
| 有效披露时间 | 0 | 上游无披露日期 |
| 未知披露时间 | 183 | 入库标 WARNING，线索级 |
| 新闻公司关联 | 测试验证 | Mock+PG 均验证；所有者库真实新闻重跑关联后产生，未在本 VM 统计 |
| 新闻基金关联 | 测试验证 | 含 holds_mentioned_company/mentions_code/mentions_name |
| 新闻 ETF 关联 | 测试验证 | 含 mentions_code/mentions_name，占位 ETF 不关联 |

## 修改文件
- `backend/app/quant2/services/sync_service.py`（事务边界、占位审计、披露质量）
- `backend/app/quant2/services/news_service.py`（实体识别、时间有效性、幂等）
- `backend/app/quant2/providers/akshare_provider.py`（真实名称校验、披露日期列探测）
- `backend/app/quant2/api/data_routes.py`（新增 holdings 同步 API）
- `backend/tests/test_quant2_s023b.py`（新增 10 项 Mock 测试）
- `backend/tests/test_quant2_nav_batch.py`（硬编码日期时间炸弹修复）
- 本报告

## 遗留风险
1. 所有者 Docker 环境（lianghua-s023）尚未实际执行：561980 占位修复/清理、012650 经 API 入库 183 条、真实新闻实体关联重跑，均待所有者操作后回报；在此之前状态为 CONDITIONAL_PASS。
2. 指数无元数据来源：无有效指数档案时指数行情不再落库（原占位行为已移除）；需后续补指数档案来源（如 AKShare 指数列表接口实测）才能恢复指数行情同步。
3. 基金/ETF 名称精确匹配每条新闻扫描全部档案（3 万级），当前量级可接受；新闻量大增时需索引优化。
4. 持仓披露日期上游长期缺失：持仓关联只能线索级使用，历史回测不可用，直至找到带披露日期的来源。
5. AKShare 限流状态随时变化；本次单次成功不代表持续可用。

未修改 main、未部署生产、未合并、未删除现有数据、未开启定时任务、未升级核心依赖。等待项目所有者验收。

> S02.3-C 补强见 [ENTITY-LINKING-C-REPORT.md](ENTITY-LINKING-C-REPORT.md)（证券身份/别名/时效/metadata-only）。
