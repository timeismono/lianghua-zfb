# 数据覆盖矩阵（2026-12-27）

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
| 基金净值 NAV | **773,175 行 / 262 只**（2026-12-26 22:50 实测，21:10 批次后；约全市场 0.85%） | available_at NULL/unknown 永不倒填，非 PIT 合格；稳态 200 只/日批次推进中；货币基金/后端收费份额无净值页路径未决 |
| 历史净值（旧） | **387,768 行 NOT_ACCESSIBLE** | 既不宣称丢失也不宣称可恢复；2026-12-26 PC Public 只读盘点无候选（C16 §4，未扫全盘） |
| 持仓 | 268 行（单基金） | 披露日期缺失恒 WARNING |
| 新闻 | 40 条 / 链接 97 / impacts 0 | 人工标签 0/260，情绪隔离 |
| 指数/ETF/股票日线 | 0（ETF 占位档案 1） | 工程封存、真实数据未采集 |
| 公司行为 | 三样本原件 PENDING | 300750 偏差 2.34e-5 FAIL 保留 |
| 行业/商品 | 样本证据 PENDING（C20–C22） | 行业：申万一级 31/801030 历史 6515 行/成份 413 行探针 OK（C22，PC 出口），东财行业板块 push2 限流 BLOCKED 无第二源样本，分类版本/成份 PIT 历史 UNKNOWN 不回填，申万谱系已入业务库（C23，lineage 共 16；C24 后共 23），申万二/三级探针 0 行空返回 BLOCKED_EMPTY（C23）；商品新浪主连 vs 上期所（C20）及 CZCE/INE/GFEX（C21）官方最大持仓量合约各 2 日 OHLC 24/24+24/24 EXACT（AU 量差 1、SC 量差 2/5 保留），DCE 反爬 412 双出口 BLOCKED、东财 BLOCKED，商品业务库 0 行，formal false |
| IOPV | BLOCKED | 无受治理盘中源 |
| 跨源 VERIFIED | 0 | 独立第二源未证；基金净值 79 格 PENDING；C17 指数 60 日×3 对 OHLC 720 格零冲突 PENDING；C19 ETF 60 日×2 只 OHLC 480 格全 EXACT PENDING（量额单位未声明 UNRESOLVED、新浪复权 UNKNOWN）；C20 商品新浪主连 vs 上期所官方最大持仓量合约 2 日×3 品种 OHLC 24/24 EXACT PENDING（AU 量差 1、换月规则未披露、东财 BLOCKED）；C21 四所官方（CZCE/INE/GFEX 对账 OHLC 24/24 EXACT、DCE BLOCKED 无样本）；C22 股票新浪 vs 腾讯/新浪 vs Baostock 10 日 OHLC 各 40/40 EXACT PENDING（量额单位未声明 UNRESOLVED）；C27 股票扩样 sz000001/sz300750×60 日三源六对 OHLC 1440/1440 EXACT PENDING（量额 UNRESOLVED、业务库未写）；C28 ETF 扩样 510500/511010/513100 新浪 3/3 OK（窗口各 78 行）、东财 push2 首调+41 分钟冷却补探均限流 BLOCKED 无对账、批次 UNRESOLVED（业务库未写）；谱系 26 条中 INDEX_DAILY 3（C18）+ETF_DAILY 2（C20）+商品 3（C21）+四所官方 4（C22，含 DCE 无样本）+申万行业指数 1/股票 3（C23）+公司行为 3/净值 3/复权因子 1（C24）已入业务库（lineage 共 23，见 C24 执行记录）、其余 3 条未登记（东财股票限流无样本/Tushare BLOCKED/南方净值无成功观察）；C24 净值扩样易方达官网 vs 东财 3 只×60 日单位 179 EXACT+1 WITHIN_PRECISION、累计 180 EXACT 仍 PENDING；C29 净值扩样易方达新 3 只 110005/110009/110013×60 日 360 格 0 冲突 PENDING、睿远官网来源校验 BLOCKED、南方重试仍 4096 截断 BLOCKED、批次 UNRESOLVED（业务库未写）；C30 指数扩样新族 000016/000688/399006×60 日 720 格 0 冲突 PENDING、批次汇总 PENDING（业务库未写、未调用东财）；C31 商品扩样新品种 AG/MA/NR/LC×3 日 OHLC 48/48 EXACT、结算 12/12、量差 AG +34~+38 等保留、批次汇总 PENDING（业务库未写、未调用东财/DCE）；C32 东财 ETF 隔日重试首调仍 push2 限流、fundf10 持仓/费率 SSL EOF BLOCKED，腾讯 ETF vs 新浪 510500/511010/513100×60 日 OHLC 720/720 EXACT PENDING、批次 PENDING、腾讯源谱系未登记、东财对批次仍 UNRESOLVED（业务库未写）；C34 股票新层 sh688981 科创板三源 720/720 EXACT PENDING、bj920819 北交所新浪-腾讯 240/240 EXACT 但 Baostock 0 行空覆盖，主体/批次 UNRESOLVED（960 格全等不升级，业务库未写）；C35 分红双视图 000001/300750/600519 2015+ 现金 43 格 38 EXACT/2 WITHIN/2 CONFLICT（300750 特别分红聚合粒度差）/1 MISSING（600519 巨潮滞后），批次 CONFLICTED，公告原件仍缺（业务库未写）；C36 并行扩样指数新主体 000010/000903/399673×60 日 720 格 87 EXACT/633 WITHIN/0 冲突 PENDING（VM 出口），商品 AL/TA/BC/PS 与股票 601318/002594/300124 探针 PC SSH 断开 BLOCKED 无格数 UNRESOLVED 待续跑（业务库未写） |
| 支付宝渠道池 | 可购买 0 / 分母 UNKNOWN | 与全市场池解耦，未采集 |

## 3. 完成度（四分，不合并、不虚报百分比）

- **工程**：D01.2/D02-A/B01–B06/C01 技术封存；C02–C13、
  S03–S10 工程层实施（开关默认关）；Docker 必测集 396
  节点（PC PASS @3b9f415，含 C24 公司行为/净值/因子 seed
  6 节点；C22 首候选 381/384 失败保留）；C25 净值无净值页
  1 次耗尽+停闩 403 节点 @d6e7482，PC W1+Docker 403 PASS
  （首候选 400/403 失败保留），开关全关已部署、runner 已同步
  （见 D02-C25 与 evidence/c25-deploy）；C27 股票三源汇总
  410 节点 @92d6ec4，PC W1+Docker 410 PASS（见 D02-C27）；C28 ETF 多主体汇总 417 节点 @aa48167，PC W1+Docker 417 PASS（见 D02-C28）。
  工程链基本闭环。
- **数据**：未闭环。NAV 覆盖 262/30,915 只、日历 SSE+SZSE+BSE+HKEX
  准入齐（formal false）、跨源 VERIFIED=0、多域
  0 行/UNKNOWN/MISSING。
- **研究**：正式研究 BLOCKED；S02.2 否定结论（无因子
  FDR 显著，权重 0）；A03/ML 前置未满足未批准；模型
  有效性未证。
- **产品**：页面/API 工程层建成但开关全关、未公开、
  未经所有者最终验收；决策助手目标未达成。
