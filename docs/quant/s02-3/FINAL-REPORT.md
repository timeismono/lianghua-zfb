# S02.3 金融数据与新闻资讯智能中心 — 最终报告

结论：**CONDITIONAL_PASS**（六引擎真实跑通、八页真实数据；GDELT 限流、RSSHub 公共实例 403、
Baostock 网络不通、东财 push2 限流四项外部 BLOCKED 如实记录，未伪造可用性）。
基线 feature/quant-lab-2-s02-2-factor-diagnostics @ ce117ac96e61b891feb64c238bcfcfd927d0bceb；
分支 feature/quant-lab-2-s02-3-financial-news-center；未合并 main（a0da1a2 不动），不进 S03。
S02.2 结论不变：704 尝试 FDR 无显著、封存 IC -0.189/-0.122、新评分 EXPERIMENTAL、决策权重 0。

## 重点六件

1. **AKShare + ≥2 独立源**：AKShare（基金/持仓/宏观/债券/新闻 PASS，push2 行情限流 BLOCKED，
   新浪/腾讯备源 PASS）+ Google News RSS（80 条入库）+ GDELT（探针 200/5 条，后 429）+
   新浪 vs 腾讯交叉验证 33 日收盘差 0.0。Baostock BLOCKED（网络）、RSSHub BLOCKED（403）、
   Finnhub/Tushare/NewsAPI/NewsData KEY_REQUIRED 未采购。
2. **GDELT + 真实 RSS**：Google RSS 真实入库 80；GDELT 代码+解析完成、探针真实返回，
   实跑窗口 429 限流，Tone 独立列未取到数据。
3. **情绪/事件/置信度**：规则基线 v1，-1..+1+confidence+reasoning+多实体反向；
   20 类事件多标签；实跑情绪快照 144、事件 16。准确率未人工评估，不作信号。
4. **行业公司关联**：17 行业分类法，行业关联 54、公司关联 33（持仓披露名称证据）。
5. **基金持仓依据关联**：110011 持仓披露 123 条 → 基金关联 33 条，证据含权重/披露期，
   ASSUMED_AVAILABLE_AT 标注，不凭基金名推持仓、不回填历史。
6. **八页真实运行**：总览/新闻/行业/公司/情绪/基金关联/金融数据/数据源监控，
   真实 API + 90 条真实新闻，截图 docs/quant/screenshots/s02-3/（9 张含移动端 390 无横溢）。

## 工程交付

- Provider Registry：11 Provider 元数据+健康状态机（ACTIVE/DEGRADED/BLOCKED/KEY_REQUIRED/DISABLED），
  Key 只读环境变量；统一 MarketDataProvider 扩展（股票/板块/资金流/宏观/债券/新闻）。
- DB：Alembic 0009_quant2_s023 新增 8 表（providers/stock_daily/news_sources/fetch_runs/
  items/events/sentiment_snapshots/entity_links），只加表；嵌入式真实 PG 16.2 升/降/升通、
  旧表完好（Docker PG 待所有者 PC 补验，SQLite 不冒充 PG）。
- API：providers 列表/详情/health/capabilities、market stocks/etfs/indices/industries/macro/
  cross-check、news 列表/详情/events/sentiment/market-overview/industry-impact/company/fund、
  intelligence industry/fund、collection status/run/pause/resume；登录+CSRF、QUANT2 关时 404、
  NEWS 关时采集 409、防重复运行、单源失败记 BLOCKED 不崩中心。
- 安全：SSRF 白名单+私网拦截、HTML 清洗、长度限制、新闻不可信输入防注入、Key 不入 Git。
- 开关全默认关：QUANT/QUANT2/QUANT2_SCHEDULER/AKSHARE/TUSHARE/NEWS/NEWS_SCHEDULER/FINNHUB/NEWS_LLM。
- 模型隔离：情绪不入正式评分、无买卖信号、不改公式/权重/持仓、不接交易；S02.4 再验增量。

## 测试（分类统计）

- backend 87 passed（81 回归 + S02.3 新增 6：canonical/hash/情绪/事件/RSS 解析/去重关联/
  未知时间/幂等/API 启用流/KEY_REQUIRED/404 门禁/采集门禁）；quant 22 passed；frontend build PASS。
- 真实 API：AKShare/Google RSS/新浪腾讯实跑（上）；真实 PG：嵌入式 16.2 迁移+采集入库 90 条。
- Mock/合成仅单测 RSS 解析与去重逻辑，不计入真实采集量。

## 未解决 / 生产限制

- 东财 push2（股票/ETF/指数/板块/资金流）出口限流、Baostock 网络、RSSHub 需自建、
  GDELT 429+中文相关性差：待所有者 PC/自建复测。
- ETF 指数成分关联、公司别名库扩充、情绪人工评估、定时调度（默认关，生产独立授权）未做。
- 费率缺失、幸存者偏差、Docker PG 补验为跨阶段遗留。
- 生产未启用任何开关；不合并 main；停等验收，不进 S03。
