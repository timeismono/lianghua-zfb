# S02.3-01 现有金融数据源盘点（2026-12-17）

基线：feature/quant-lab-2-s02-2-factor-diagnostics @ ce117ac。审查 S01–S02.2 代码后结论：优先复用，不重复开发采集，不重设数据库。

## 已有数据源与接口

| 数据源 | 接口（代码位置） | 数据类型 | 状态 |
|---|---|---|---|
| AKShare 1.20.81 | fund_name_em / fund_open_fund_info_em（单位+累计净值）/ fund_individual_basic_info_xq / fund_portfolio_hold_em / fund_etf_spot_em / fund_etf_hist_em / index_zh_hist_em（providers/akshare_provider.py） | 基金档案 30,927、历史净值 387,768 条/144 只、持仓披露、ETF/指数日线 | 已验证；东财 push2 接口间歇限流（ETF 现货 502、指数限流，S01.1 记录） |
| Tushare | providers/tushare_provider.py 占位 | — | 未采购、无 Token，KEY_REQUIRED |
| Official | providers/official_provider.py 占位 | 所有者导入 | 保留 |

## 已有数据表（quant2）

quant2_funds / fund_nav / etfs / etf_daily / indices / index_daily / fund_holdings /
data_sources / sync_runs / data_quality（0005）+ screener 4 表（0006）+
confidence/stability/validation（0007）+ factor 5 表（0008）。
时间字段：event_time / available_at（NULL=未知，available_at_basis 标注）/ fetched_at 全表贯穿；净值 available_at 不伪造。

## 已有能力（复用）

- 限频+退避重试：AkshareProvider._call（interval + 指数退避）
- 断点续传/任务锁/日额度：services/nav_batch_service.py（P0–P3 队列）
- 同步记录/幂等：sync_service + quant2_sync_runs，唯一约束防重复
- 数据质量：quality_service（PASS/WARNING/INVALID/STALE/UNKNOWN）
- 开关体系：QUANT2/AKSHARE/TUSHARE 独立默认关，关时 API 404

## 当前缺失（S02.3 新增）

1. 股票日线、行业/概念板块、资金流、宏观、债券利率（AKShare 扩展方法）
2. 独立交叉验证源（Baostock）
3. 新闻采集/去重/情绪/事件/行业-公司-基金关联（全新）
4. Provider 注册表与健康监控（统一状态机）
5. 新闻三时间（published/fetched/available）与事件聚类

## 已知上游限制

- 东财 push2（ETF 现货/指数/股票历史/板块）间歇限流/502，不绕过、不代理池
- AKShare 无真实披露时间，available_at 保持 NULL/假设标注
- 费率全量缺失（COST_DATA_INCOMPLETE，S02.1）；基准指数数据缺失
- 幸存者偏差未解决（清盘基金档案不可得）

## 可复用代码

providers/base.py（DataProvider/记录类型/UNSUPPORTED 语义）、akshare_provider 限频重试、
sync/nav_batch/quality 服务、quant2 API 守卫与 CSRF 模式、前端 QuantLab 页签模式。

## 需新增（本阶段实现）

providers/registry.py、baostock_provider.py、news_providers.py（GDELT/Google RSS/RSSHub/Finnhub）、
services/news_service.py、api/news_routes.py、0009 迁移 8 表、前端 NewsCenterView 八页。
AKTools 不采纳：现有 FastAPI 已统一接口面，增加独立服务无收益。
