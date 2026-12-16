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

## S02.3 收尾封版（2026-12-17，FINAL ACCEPTANCE & ENGINEERING CLOSEOUT）

### Git 交付凭证
- Branch: feature/quant-lab-2-s02-3-financial-news-center
- Base Commit SHA: ce117ac96e61b891feb64c238bcfcfd927d0bceb（S02.2）
- S02.3 首版 Commit: ecfc6074307c69d054a4525c3a48eb121c29e1fa（30 文件 +2135/-2，远程核对一致）
- Final Commit SHA: 本收尾提交（见 HANDOFF 与远程 HEAD 核对记录）
- Remote HEAD: 推送后 ls-remote 核对（main 仍 a0da1a2，未合并、未强推、历史分支保留）
- Working Tree: 收尾开始时干净，无未提交用户修改被覆盖
- 敏感扫描: 无 .env/API Key/真实密码入 Git（仅 .env.example 与 .secrets/.gitkeep）

### 任务二 Docker PostgreSQL：BLOCKED（待所有者 PC）
开发 VM 无 Docker，无法访问所有者 Windows Docker；嵌入式 PG 16.2 升/降/升不替代。
可执行 PowerShell 验收步骤（A 环境检查 B 隔离启动 C 迁移 D 测试 E 输出，含 compose
未透传 QUANT2/NEWS/AKSHARE 开关的 override 补丁、独立 Project/独立卷/回滚仅隔离库）
见 DOCKER-PG-ACCEPTANCE.md。所有者回报真实结果前不得标 PASS。

### 任务三 授权矩阵
DATA-SOURCE-LICENSE-MATRIX.md（11 源，查询日期 2026-12-17）：GDELT ALLOWED（附署名）；
AKShare/RSSHub CONDITIONAL；新浪/腾讯/Google News RSS RESTRICTED（非开放 API/个人非商业
阅读器条款，落库+情绪+展示超出授权，个人研究须自担风险、不得商业/分发）；
Finnhub/Tushare/NewsAPI/NewsData KEY_REQUIRED（未采购，付费档亦多为个人许可）；
Baostock UNKNOWN。开源许可证不等于数据商业授权。

### 任务四 新浪腾讯交叉复核
CROSS-CHECK-REVIEW.md：扩至 30 证券（股票18/ETF6/指数6）×60 交易日=1800 证券日，
日期匹配 100%、价格 MAE≈0.0005（指数/ETF 精度差）、原始响应留存 cross-check-raw/。
结论 INSUFFICIENT_EVIDENCE（独立性）：一致性强但无法排除共同上游/交易所行情再分发，
不得把两源当两份独立证据。此前 33 日收盘差 0.0 仅证明单样本一致性。

### 任务五 情绪人工评估：样本就绪，准确率 NOT_TESTED
NEWS-ANNOTATION-SAMPLE.csv 260 条真实新闻分层抽样（真实池 747 去重后抽样，
google_news_rss 171/akshare_news 89，标注列全空、无 AI 分数列）+ GUIDE（盲标、
≥20% 双人复核、仲裁）+ EVALUATION（指标定义）+ backend/scripts/eval_news_sentiment.py
（自测 PASS，空标注退出码 2 报 NOT_TESTED）。人工标签 0/260，未虚构；等所有者标注。

### 任务六 基金关联质量
33 条全查口径：总量 33、证据完整 33（holds 贵州茅台 600519 weight=8.78%
period=2025年1季度股票投资明细）、证据缺失 0、时间假设 33（全部
ASSUMED_AVAILABLE_AT，真实披露时间未知）、关联错误 0（代码/名称/权重/披露期与
110011 持仓披露 123 条一致）、置信度分布单一值 0.75。无当前持仓回填历史、
无基金名推测。仅单基金验证，全市场基金关联能力未完成验证。

### 任务七 安全门禁复核
九开关代码默认全 False（config.py 核对）；QUANT2 关时 API 404、NEWS 关时采集 409；
Key 仅环境变量不入 Git/日志；SSRF 白名单+私网拦截、HTML 清洗、新闻不可信输入
防注入、登录+CSRF 由 backend 87 测试覆盖。情绪不入评分、无信号、不改持仓账本、
不接交易、不启生产调度。

### 回归（2026-12-17 收尾重跑）
backend 87 passed、quant 22 passed、frontend build PASS（真实命令与环境见上；
PG 集成/Alembic 升降为嵌入式真实 PG 证据，Docker 项 BLOCKED 单列）。

### 三维度判定
- A 工程交付: CONDITIONAL_PASS（Git/迁移/安全/回归/文档齐；Docker PG BLOCKED 待所有者）
- B 数据质量: CONDITIONAL_PASS（授权矩阵/交叉复核/基金关联/时间字段/去重/降级完成；
  新浪腾讯独立性 INSUFFICIENT_EVIDENCE、Google News 等源授权 RESTRICTED）
- C 研究质量: PARTIAL（260 样本与评估体系就绪；人工标签 0，准确率 NOT_TESTED，不 PASS）
- 总体维持 CONDITIONAL_PASS，不美化；停等所有者正式验收，不进 S02.4/S03、不合并 main。
