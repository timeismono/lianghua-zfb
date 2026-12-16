# S02.3 数据源矩阵（2026-12-17 真实探针 01:57–02:04 CST + 采集实跑）

每接口 1 次、间隔 ≥2.2s、失败最多重试 1 次；不绕限流/付费墙/反爬。

## 市场数据 Provider

| Provider | 能力 | 实测 | 状态 |
|---|---|---|---|
| AKShare 1.20.81 基金/净值/持仓 | fund_name_em、净值、fund_portfolio_hold_em(110011,2025)=123 行 | PASS（S01–S02.2 + 本阶段档案/持仓） | ACTIVE |
| AKShare 东财 push2 行情 | stock_zh_a_hist_em / fund_etf_hist_em / 板块 / 资金流 stock_fund_flow_individual_hist_em | 首次即 Push2RateLimitError/502，冷却 >5min 仍限流 | BLOCKED（出口 IP 限流，待所有者 PC 复测；接口已用 1.20.46+ 新名） |
| AKShare 新浪/腾讯备源 | stock_zh_a_hist_sina/tx、fund_etf_hist_sina(3538 行)、index_zh_daily_sina(6053 行) | PASS；600519 qfq 33 共同日收盘差 0.0（量为股，东财为手，已标注） | ACTIVE |
| AKShare 宏观/债券 | macro_china_gdp 83 行、macro_china_cpi 227 行、bond_zh_us_yield_em 22 行（尾行 NaN 容忍） | PASS | ACTIVE |
| AKShare 新闻 | stock_news_em(600519)=10 行、stock_news_global_em=200 行 | PASS（顺序非时间序，入库排序去重） | ACTIVE |
| Baostock 0.9.4 | login + query_history_k_data_plus | 两次 10002007 网络接收错误（非 HTTP 服务出口不通） | BLOCKED（待所有者 PC 直连复测） |
| Tushare | — | 未采购无 Token | KEY_REQUIRED |
| Finnhub | 海外行情/新闻 | 无 Key（环境变量 FINNHUB_API_KEY） | KEY_REQUIRED |
| yfinance | — | 条款/延迟/可靠性未评估通过，不包装官方实时 | DISABLED（P2） |
| AKTools | — | 现有 FastAPI 已统一，不加独立服务 | DISABLED |

交叉验证：AKShare vs Baostock BLOCKED（两边无数据）；替代新浪 vs 腾讯 600519 qfq
33 共同日收盘最大差 0.0、量差 ≤0.002%（腾讯百股四舍五入）。冲突标 DATA_SOURCE_CONFLICT 不混合。

## 新闻源

| 源 | 实测 | 状态 | 许可/存储 |
|---|---|---|---|
| Google News RSS | 102 条（探针）；实跑半导体 50 + 贵州茅台 30 入库 | ACTIVE | 标题/摘要/来源/跳转 URL；去重用 guid |
| AKShare 东财个股新闻 | 600519 10 条入库，2 条与 Google 重复被标 duplicate | ACTIVE | 标题/摘要/URL/来源/时间 |
| GDELT DOC 2.0 | 中文「半导体」探针 200 返回 5 条（无 tone 字段、相关性差、旧闻）；英文与 tonechart/timelinetone 多次 429 | DEGRADED/BLOCKED（限流） | 官方 API；Tone 与自有情绪分开存（gdelt_tone 列） |
| RSSHub 公共实例 | rsshub.app 及东财/财联社路由 403 Cloudflare 挑战 | BLOCKED（需自建，未绕限制） | 自建后 RSSHUB_BASE_URL 配置 |
| Finnhub News / NewsAPI / NewsData | 无 Key，未采购 | KEY_REQUIRED | Key 只走环境变量 |

独立数据源真实验证：AKShare + Google News RSS + GDELT（探针）+ 新浪/腾讯行情备源 ≥ 2。
单源失败不崩中心：GDELT/RSSHub/Baostock 失败均记录 BLOCKED，其余源正常采集（实跑证据）。
