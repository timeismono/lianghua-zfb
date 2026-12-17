# S02.3-E 第一阶段：新闻可靠性与 T+1 时间引擎报告

基线：`f8c586899f6c083c1524878f37301a5760dbcd03`（S02.3-D，Alembic 0010）
分支：`feature/quant-lab-2-s02-3-financial-news-center`（不合并 main）
结论：**CONDITIONAL**（工程与 VM 验证完成；所有者库迁移/97 条回填结果/Docker PG 待回报；权威交易日历未接入，calendar_basis 保留 weekday-only 标注）

研究层隔离不变：新闻情绪/事件/影响评分不入正式评分、不产生买卖信号；UNKNOWN/AMBIGUOUS 不得高置信信号。

## 审计发现（97 条 available_at 全 NULL 根源）

- mentions/industry/company/fund/etf 链接创建时 `_link()` 默认 `available_at=None, basis=UNKNOWN`，只有持仓派生链接传了披露依据——这是 97 条 NULL 的主要来源，非数据丢失。
- 新闻条目本身 `available_at` 旧逻辑为「有 published_at 才填 fetched 时刻」，且无 basis/mode 字段，实时与历史补采不分。
- 采集无队列/并发限制/冷却/重试：连续请求 Google News RSS 直接打上游，429 只记 FAILED，无 Retry-After、无退避、无恢复状态。
- 事件只有类型+置信度，无方向/强度；关联以 mentions 为主，无传导评分。

## E01 新闻采集稳定性

新模块 `backend/app/quant2/services/news_fetch_queue.py`（全局队列单例 `GLOBAL_QUEUE`）：

- 全局队列 + 每 Provider 独立状态（信号量并发默认 1、最小请求间隔默认 5s 可配置 `NEWS_PROVIDER_MIN_INTERVAL_SECONDS`/`NEWS_PROVIDER_CONCURRENCY`）。
- HTTP 429：`news_providers._get` 保留 `status_code` 与 `Retry-After`（秒/HTTP-date 均解析）；429 立即进入冷却（默认 900s，`NEWS_429_COOLDOWN_SECONDS`，Retry-After 优先），本轮停止不重试；冷却期内请求快速失败且不接触上游；冷却状态持久化到 `quant2_news_sources.detail.cooldown_until`，重启后 seed 恢复；运行状态记 `FAILED_RECOVERABLE`，冷却后可恢复重跑。
- 非 429 瞬时失败：指数退避+抖动，有界重试（默认最多 3 次，`NEWS_MAX_RETRIES`/`NEWS_RETRY_BASE_SECONDS`/`NEWS_RETRY_MAX_SECONDS`）；`UnsupportedCapability`（KEY_REQUIRED 等）不重试。禁止无限重试。
- 单源失败不影响其他源（状态严格 per-provider，测试覆盖）。
- 每次采集失败原因与重试次数落 `quant2_news_fetch_runs.retry_count/failure_reason`（新列）；collection status API 暴露各源队列/冷却状态。
- 去重幂等沿用四级去重 + (source, canonical_url) 唯一约束，重复入库 inserted=0（测试覆盖）。

## E02 T+1 时间可信度引擎

新模块 `backend/app/quant2/services/time_engine.py`，五时间严格分离：

| 时间 | 语义 | 规则 |
|---|---|---|
| published_at | 来源声称发布时间 | 可 NULL（basis UNKNOWN），不伪造 |
| fetched_at | 本系统首次可验证观察 | 入库时刻 |
| available_at | 策略可用时间 | = fetched_at（保守），basis 标注 |
| disclosed_on | 持仓实际披露日期 | 上游无则 NULL+WARNING，永不用 fetched_at/报告期冒充 |
| execution_date | 允许执行交易日 | 统一 trading_rules：15:00 Asia/Shanghai 截止、交易日历顺延、T+1 确认 |

- 实时（published→fetched ≤72h 可配置）：`available_at=fetched_at, basis=FIRST_OBSERVED`。不声称 published 时刻可用——系统当时没有。
- 历史补采（>72h）：`available_at=fetched_at, basis=BACKFILL_FIRST_OBSERVED, ingestion_mode=backfill`。绝不伪造历史首次可用；回测在补采日之前不可用（`usable_at` 守卫+测试）。
- published 未知：`basis=FIRST_OBSERVED_PUBLISHED_UNKNOWN`，时间可信度降级（0.6）。
- 持仓派生链接：`available_at=max(新闻 available, disclosed_on 上海零点)`，basis=disclosed_on；disclosed_on 未知 → NULL + UNKNOWN_DISCLOSED_ON，研究线索 only。
- execution 经 `trading_rules.execution_for_signal`（信号不早于 available_at；盘后信号次一交易日净值；周末/注入节假日顺延，非自然日+1）。日历仍 weekday-only，`calendar_basis=weekday_only_holidays_not_configured` 全程标注，权威日历未接入前保留 CONDITIONAL。
- 存量 97 条回填规则（迁移 0011 内置 + `POST /quant2/news/time-quality/backfill-legacy-links` 幂等接口）：mentions 类（basis UNKNOWN）→ `available_at=item.fetched_at` + 对应 basis（可验证观察时间，非历史可用声称）；UNKNOWN_DISCLOSED_ON → 保持 NULL。`GET /quant2/news/time-quality` 输出数据质量统计。

### T+1 时间计算案例（测试实证）

- 周四 2026-12-17 14:00 上海（06:00 UTC）可用 → execution 2026-12-17（当日净值），confirm 2026-12-18。
- 同日 15:30 上海（07:30 UTC，截止后）→ execution 2026-12-18。
- 周五 2026-12-18 16:00 上海 → execution 周一 2026-12-21（周末顺延）。
- 注入节假日 2026-12-21 → execution 2026-12-22，calendar_basis=injected_holidays。
- 2025-02-01 发布、2026-12-17 补采 → available=2026-12-17，2025 年回测不可见。

## E03 新闻事件识别

复用既有规则基线（不造第二分类器）：事件规则新增 `company_announcement`（公告/披露）、`earnings_change`（预增/预减/扭亏等），已有业绩/订单合同/技术突破/政策监管/产业链等 20 类保留。每事件落 `direction`（利好 positive/利空 negative/中性 neutral，由情绪规则分方向）与 `intensity`（|score| 与证据置信合成 0..1）。同名跨市场不自动合并、AMBIGUOUS 降置信（D 已实现，本阶段传播到基金链接证据与影响层）；重复新闻事件去重（duplicate_of 非空不产生新影响，簇内只计源头）。

## E04 基金持仓影响传导

新表 `quant2_news_fund_impacts` + `news_impact.compute_fund_impacts`（入库时自动、幂等）：

```
impact = weight/100 × direction_score × event_intensity
         × news_credibility × identity_confidence × disclosure_factor
```

- 考虑持仓权重、事件方向/强度、新闻可信度（metadata_only 0.7/summary 0.85、published 未知×0.8、重复×0.5）、证券身份置信度、披露时间（已知 1.0/未知 0.5、过期持仓再×0.6）、数据可用时间；全部 components 落库可解释；行业暴露记录 industries。
- 提及次数不等于收益影响（公式与 disclaimer 明示 research_only）。
- UNKNOWN 市场/AMBIGUOUS：置信度封顶 0.4、`signal_eligible=false`、无 execution 宣称；disclosed_on 未知：available_at NULL、ineligible。
- eligible 行记录 signal_created_at（=available_at）、execution_date、confirm_date、calendar_basis。
- API：`GET /quant2/news/fund-impact/{fund_code}`（研究层标注）。

## 数据库迁移 0011_quant2_s023e

加列：fetch_runs.retry_count/failure_reason；news_items.available_at_basis/ingestion_mode；news_events.direction/intensity；新表 quant2_news_fund_impacts。存量回填见 E02（保守、可审计）。SQLite 与嵌入式真实 PostgreSQL（pgserver，非 Docker）升/降/升 + `alembic check` 无漂移；Docker PG 仍 BLOCKED 待所有者 PC。回滚：`alembic downgrade 0010_quant2_s023d`（仅删加列/新表；回填的保守观察时间保留不删——删之是毁证据非恢复真相）；不删历史新闻/基金/持仓。

## 测试与实际采集

- 新增 `test_quant2_s023e.py` 12 项全过，覆盖任务书 12 类：429 限流冷却/快速失败/恢复、Retry-After 解析、有界指数退避重试、Provider 节流隔离、采集幂等、新闻重复事件去重、历史补采无泄漏、T+1 正常日、周末/节假日、15:00 前后、未知披露、未来泄漏守卫、A/H 同名不合并、UNKNOWN 拦截、存量回填规则。DB 断言查实际写入。
- 既有测试 1 处期望更新（test_quant2_s023）：published 未知新闻 available_at 由 NULL 改为首次观察时间+标注 basis（E02 语义，非降标准）。
- 全回归：backend **159 passed / 0 failed**、quant **22 passed**、frontend build PASS。
- 实际采集（VM 隔离库，单次经队列，未轰炸）：Google News RSS「半导体」1 次尝试成功，fetched=10/inserted=10/duplicates=0，10/10 realtime+FIRST_OBSERVED，12 条行业链接 available_at 全非 NULL。所有者本地 429 场景下新队列行为由单测实证（冷却/快速失败/恢复），其库真实复验待回报。

## 修改文件

新增：services/news_fetch_queue.py、services/time_engine.py、services/news_impact.py、alembic 0011、tests/test_quant2_s023e.py、本报告。
修改：config.py（E01/E02 配置）、models.py、providers/base.py（429 证据字段）、providers/news_providers.py（HTTPError/Retry-After）、services/news_service.py（可用时间/事件方向强度/影响传导/歧义传播）、api/news_routes.py（队列接入/冷却持久化/time-quality/fund-impact API）、tests/test_quant2_s023.py（期望更新）、HANDOFF。

## 未解决 / 待所有者

1. 所有者库：迁移 0011 后核对 97 条链接回填结果（mentions 应修复、UNKNOWN_DISCLOSED_ON 应仍 NULL）并回报 time-quality 统计。
2. Google RSS 429 冷却在所有者环境的真实触发/恢复回报（collection status 含 queue 状态）。
3. Docker PostgreSQL 验收仍 BLOCKED（嵌入式 PG 不替代）。
4. 权威交易日历未接入：execution_date 的节假日正确性 CONDITIONAL。
5. 情绪人工标签 0/260、S02.3 正式封版仍未完成；新闻仍 metadata-only 无正文。

## 更正（2026-12-17 晚，验收前复查）

`GET /quant2/news/time-quality` 原定义在 `GET /quant2/news/{news_id}` 之后，
FastAPI 将 `time-quality` 捕获为 news_id，该接口恒返回 404 `news not found`
（TestClient 实测复现）。已将静态路由前移至详情路由之前，并新增回归测试
`test_time_quality_route_not_shadowed_by_news_detail`；同类排查其余路由无此
问题（fund-impact/collection 等均为两段路径，不被单段参数路由捕获）。
后端全量回归 160 passed。所有者验收请拉取含此修复的最新 HEAD 后再跑
time-quality 核对，勿以 `0c0c56a` 为预期 HEAD。
