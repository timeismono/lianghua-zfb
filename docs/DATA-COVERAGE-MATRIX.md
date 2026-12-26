# 数据覆盖矩阵（2026-12-26）

口径：工程建成 ≠ 数据取得 ≠ 数据准入 ≠ 可正式研究。分母
未知处恒 UNKNOWN，不以已取得样本冒充覆盖率；转录证据恒
PENDING_ADMISSION，未经 D01 注册来源+异人审核不准入；
`formal_use_allowed=false` 全域不变。

## 1. 2026 交易所日历覆盖

| 市场 | 状态 | 证据 | 条目 | formal |
|---|---|---|---|---|
| BSE | VERIFIED_INGESTED（转录一致性审核，所有者为审核人） | 北证公告〔2025〕58号转录 | trading_calendar 365 行（开 242/闭 123） | false |
| SZSE | VERIFIED_INGESTED（转录一致性审核，所有者为审核人） | 深证会〔2025〕481号转录+官方页核对（C12） | trading_calendar 365 行（开 242/闭 123） | false |
| HKEX | VERIFIED_INGESTED（转录一致性审核，所有者为审核人，C14） | CT/075/25 转录；官方 PDF ACCESS_DENIED，原件未取得 | trading_calendar 365 行（开 247 含半日市 3/闭 118） | false |
| SSE | VERIFIED_INGESTED（原件审核，所有者为审核人，C16；method MANUAL_ORIGINAL_DOCUMENT_REVIEW） | 上证公告〔2025〕45号原件 HTML（sha256 8adf4e5e…3959d，www.sse.com.cn） | trading_calendar 365 行（开 242/闭 123） | false |
| NASDAQ | BLOCKED_SCHEMA | 转录已归档（休市 10+提前收市 2）；D01 schema 白名单不含美市，0033 所有者暂缓 | 未入库 | false |
| NYSE | BLOCKED_SCHEMA | 转录已归档（休市 10+提前收市 2）；同上 | 未入库 | false |

AUTHORITATIVE_CALENDAR=**UNKNOWN**（SSE/SZSE/BSE/HKEX
2026 已齐、各 365 行 VERIFIED_INGESTED，但四市场
snapshot 均 UNKNOWN/PENDING/WARNING、formal 全 false，
源未注册 formal 化；美市 BLOCKED_SCHEMA、0033 暂缓。
四市场齐 ≠ 权威 formal，任一未解不升级）。

## 2. 数据资产（业务库实测口径）

| 资产 | 覆盖 | 状态/说明 |
|---|---|---|
| 基金档案 | 30,915 只 | 已入库；幸存者偏差未解 |
| 基金净值 NAV | **308,260 行 / 98 只**（首批，约全市场 0.32%） | available_at NULL/unknown 永不倒填，非 PIT 合格；稳态 200 只/日批次推进中；货币基金/后端收费份额无净值页路径未决 |
| 历史净值（旧） | **387,768 行 NOT_ACCESSIBLE** | 既不宣称丢失也不宣称可恢复；2026-12-26 PC Public 只读盘点无候选（C16 §4，未扫全盘） |
| 持仓 | 268 行（单基金） | 披露日期缺失恒 WARNING |
| 新闻 | 40 条 / 链接 97 / impacts 0 | 人工标签 0/260，情绪隔离 |
| 指数/ETF/股票日线 | 0（ETF 占位档案 1） | 工程封存、真实数据未采集 |
| 公司行为 | 三样本原件 PENDING | 300750 偏差 2.34e-5 FAIL 保留 |
| 行业/商品 | UNKNOWN / MISSING | 无证据不回填历史 |
| IOPV | BLOCKED | 无受治理盘中源 |
| 跨源 VERIFIED | 0 | 独立第二源未证；基金净值 79 格 PENDING；C17 指数 60 日×3 对 OHLC 720 格零冲突 PENDING；C19 ETF 60 日×2 只 OHLC 480 格全 EXACT PENDING（东财手样/新浪份样量比≈100、量额单位未声明 UNRESOLVED、新浪复权 UNKNOWN；谱系 18 条中 INDEX_DAILY 3 条已入业务库（C18），ETF_DAILY 2 条登记待批、其余 13 条未登记） |
| 支付宝渠道池 | 可购买 0 / 分母 UNKNOWN | 与全市场池解耦，未采集 |

## 3. 完成度（四分，不合并、不虚报百分比）

- **工程**：D01.2/D02-A/B01–B06/C01 技术封存；C02–C13、
  S03–S10 工程层实施（开关默认关）；Docker 必测集 365
  节点（PC PASS @3bdcf0f，含 C19 ETF 跨源 7 节点）。工程链基本闭环。
- **数据**：未闭环。NAV 覆盖 98/30,915 只、日历 SSE+SZSE+BSE+HKEX
  准入齐（formal false）、跨源 VERIFIED=0、多域
  0 行/UNKNOWN/MISSING。
- **研究**：正式研究 BLOCKED；S02.2 否定结论（无因子
  FDR 显著，权重 0）；A03/ML 前置未满足未批准；模型
  有效性未证。
- **产品**：页面/API 工程层建成但开关全关、未公开、
  未经所有者最终验收；决策助手目标未达成。
