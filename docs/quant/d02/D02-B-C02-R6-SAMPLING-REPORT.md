# R6 合同抽样与首批政策录入报告

执行：2026-12-24，所有者批准 R6 16 只抽样+首批政策录入。
观察时间统一 2026-12-24T12:21Z（实际抓取时刻，不倒填）。
证据目录：`evidence/r6/<code>.md`，每份含来源 URL、观察时间、
证据等级、开放日/暂停申赎/净值披露条款摘录与 SHA256（见下表）。

## 16 只清单与状态

| # | 代码 | 基金 | 槽位 | 证据等级 | 录入 |
|---|---|---|---|---|---|
| 1 | 110011 | 易方达优质精选混合(QDII)A | 基线（原标普通股票，实为 QDII 混合，已更正） | OFFICIAL_ORIGINAL（官网招募说明书） | 是 |
| 2 | 019632 | 国泰半导体设备ETF联接A | ETF 联接 | OFFICIAL_ORIGINAL（官网招募说明书） | 是 |
| 3 | 561980 | 半导体设备ETF招商 | ETF 场内 | OFFICIAL_ORIGINAL（官网招募说明书） | 是 |
| 4 | 270042 | 广发纳指100ETF联接人民币(QDII)A | QDII 美股 | OFFICIAL_ORIGINAL（官网招募说明书） | 是 |
| 5 | 110031 | 易方达恒生国企ETF联接A | QDII 港股 | OFFICIAL_ORIGINAL（官网招募说明书） | 是 |
| 6 | 118001 | 易方达亚洲精选股票(QDII)A | QDII 多市场 | OFFICIAL_ORIGINAL（官网招募说明书） | 是 |
| 7 | 110020 | 易方达沪深300ETF联接A | 沪深300指数 | OFFICIAL_ORIGINAL（官网招募说明书） | 是 |
| 8 | 160119 | 南方中证500ETF联接(LOF)A | 中证500指数 | OFFICIAL_ORIGINAL（官网招募说明书） | 是 |
| 9 | 110017 | 易方达增强回报债券A | 债券型 | STRUCTURED_TRANSCRIPTION | 否 BLOCKED |
| 10 | 000198 | 天弘余额宝货币 | 货币型 | STRUCTURED_TRANSCRIPTION | 否 BLOCKED |
| 11 | 005215 | 南方全天候策略(FOF)A | FOF | STRUCTURED_TRANSCRIPTION | 否 BLOCKED |
| 12 | 180301 | 红土创新盐田港REIT | REITs | OFFICIAL_ORIGINAL（巨潮招募说明书） | 否（封闭式无开放日政策） |
| 13 | 014278 | 万家北交所慧选两年定开混合C | 北交所主题 | STRUCTURED_TRANSCRIPTION | 否 BLOCKED |
| 14 | 000948 | 华夏沪港通恒生ETF联接A | 港股通主题 | STRUCTURED_TRANSCRIPTION | 否 BLOCKED |
| 15 | 000201 | 诺安泰鑫一年定期开放债券A | 定期开放 | STRUCTURED_TRANSCRIPTION | 否 BLOCKED |
| 16 | 008969 | 睿远均衡价值三年持有混合A | 持有期型 | OFFICIAL_ORIGINAL（官网合同更新 PDF） | 是 |

代码存在性经 AKShare 基金名单核实（2026-12-24，30,975 只）。

## 录入（9 只，隔离 PostgreSQL）

嵌入式 pgserver，alembic upgrade head 至
`0026_quant2_c02_r5_fund_policy`，`append_fund_policy` 逐只录入
version=1，available_at=2026-12-24T12:21Z，
effective_from=2026-12-24，published_at=招募说明书截止日，
raw_payload_hash=证据文件 SHA256。业务库 0011 未动。

PIT 验证：9 只 `select_fund_policy_from_db(on=2026-12-24,
cutoff=available_at+1h)` 全部选出 version 1；
cutoff=available_at 时全部不可见（严格 <）。PASS。

口径声明：8 只录入依据为管理人官网**招募说明书**原文，
contract_clause_ref 标注招募说明书对应章节、合同章节号未核；
仅 008969 为官网基金合同 PDF 原文。正式引用合同章节编号前
须复核合同本体。160119 开放日措辞未明写两所同时开放，
exchanges_required 按条款交易时间口径登记并在 ref 中注明。

## BLOCKED（7 只）

- 110017：官网合同 PDF 抓取 HTTP 502，仅第三方转录。
- 000198/005215/014278：官网未定位合同/招募说明书 PDF，
  仅镜像转录（005215 抓取中途遇 429，未绕限流）。
- 000948/000201：合同全文为第三方转录/镜像，官网未命中。
- 180301：官方原文已取得，但封闭式不开放申赎，
  无开放日政策可录入（净值半年度/年度披露）。

转录级证据不录入、不生成 contract_clause_ref，
待取得官网/证监会原文后补录。

## 关键条款差异（抽样发现）

- QDII 净值披露：270042/118001 为开放日后 2 个工作日，
  境内及港股联接为次日——披露周期不可按类别推断，
  须逐基金登记（与 A02 规则一致）。
- 开放日交集口径各异：110011 沪深+港交所+港股通日，
  110031 上交所+港交所，118001 沪深+港/纽/纳，
  270042 沪深+纳斯达克。
- 定开/持有期/封闭式结构（014278 两年定开、000201 一年定开、
  008969 份额锁定 3 年、180301 封闭至 2057）不能用
  普通开放日政策表达，后续需 pause_events/特殊结构建模。

## 证据文件 SHA256

```
36737d904514fe6558477d4d8dc87bbb2155ca962c8660a5af75ebf1e9677c75  000198.md
69f7b8526e46eb8214a499cb974f82287e9002b0fd8bda666fec8279d2d1995b  000201.md
a667c225337dc25015f722e5a74f6120f2259f2a51ef0dbab8f09c21a192c150  000948.md
35ee7b32d6f445944fecbc6266054c916dcc729f452602568b967a95b638e27c  005215.md
acdd18a7bd754a785f35f2881fae54c25b03319c746e8909ec38200eb816482b  008969.md
95b47021238e0c29057e256fbbbde78bb4fe3f6e2c6c6fbda851c8dde78804b1  014278.md
d77ee50e55cadb0223932501e345936e779bedd01e99b068894b001ad4fee796  019632.md
5f584b2ff15709ddc073b9bd5e7fb7d65182d9b1284c327383d699b3392fa12b  110011.md
76934506564c31473384167f7a28288e95027c5c36e9cef2a139d004b0d3f10e  110017.md
2b044a402a28e20a4d674411bab86685df2288ea9f4e9f030b925b114641b1a6  110020.md
772bbcd6e90d44e8ab5b5ce3094147935f6684c0869a96d9540572cced89b23a  110031.md
20a48a10058958db7b38ea2f0f2e4c9c74398221568aece51be1d280b7a8db2e  118001.md
20966fbec0c50811f0439dee5c224c7adc9f3d8ddf71dc9346511aa6584e9004  160119.md
12f5552319680f7d748dd5673d5ec95e37c73cb0e23f217f4c85f773052c1e22  180301.md
58c441a4e8f7a57cc851c161df6425f734e49d9fc11db98350cf66200b989fa4  270042.md
63d27810f43050ef5097cf12a0a547bd64607b48cec6c4234a5c69d067e17a66  561980.md
```

## 结论

抽样证明逐基金政策可从官方披露取得正式证据（10/16 官方原文），
但合同本体 PDF 可得性差（仅 1/16），招募说明书为主要官方载体；
7 只未录入如实 BLOCKED。FUND_POLICY 仍 PARTIAL，
门禁不变；业务库政策表仍为空（隔离验证），
业务库录入待业务库升级批准。

## 重试补录（2026-12-24）

110017 官网招募说明书原文取得（SHA256 788ce232…267b），
隔离库补录 version=1，PIT 选版通过；录入 9→10 只。
005215 官网仍无原文、160119 南方净值接口仍故障，
保持 BLOCKED。详见 C03 小样本报告 §6 与各证据文件
重试记录。证据文件新 SHA256：110017.md 1ff84ded…e833、
005215.md ea90f2f9…104、160119.md c6e0e4e5…814。
