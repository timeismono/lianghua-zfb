# D02-B-00 市场行情底座架构审计

基线：D02-A 封版提交 `b4e8ee8f97195453216715b0603ab7d5f8cf33a0`（tag `d02-a-final`，候选 445b56a）。本轮仅审计、探针、设计，不实施 B1–B7，不大规模采集。

## 已有实现（实查代码）
- `quant2_indices`/`quant2_index_daily`：仅 code/name/source 与 close/change_pct/amount，唯一键 (index_code,trade_date,source)；无 OHLC 全字段、无版本/PIT basis、无档案分类——**不可直接作正式底座，须新增版本化表，旧表只读保留**。
- `quant2_etfs`/`quant2_etf_daily`：ETF 日线 OHLCV 已有，tracking_index 为自由文本无身份关联；占位档案风险（S02.3-B 已修根源，存量待审计）。
- `quant2_stock_daily`：OHLCV+adjust 字段，唯一键含 adjust；无复权因子版本、无 PIT 版本链。
- Provider：AKShare 1.20.81 `index_zh_hist_em`/`fund_etf_hist_em`/`stock_zh_a_hist_em`（东财 push2，VM 曾限流）；证券身份体系 CN_SH/CN_SZ/CN_BJ/HK/US 可复用（B6）。
- 日历：D01.2 封版四市场日历+权威准入可复用（停牌/缺失日判定依据）。
- 质量：quality_service 与 D02-A 冲突隔离/长度前缀身份/append-only 模式可复用。

## 探针（2026-12-18 只读单次，AKShare 1.20.81）
| 接口 | 结果 |
|---|---|
| index_zh_daily_sina sh000300 | OK 6,054 行 2002-01-04→2026-12-17，OHLCV（无 amount） |
| futures_zh_daily_sina CU0 | OK 5,341 行 2005-01-04→2026-12-17，OHLCV+hold+settle（主力连续，换月规则未证） |
| index_stock_cons_csindex 000300 | OK 300 行当前成分（日期 2026-12-17），**仅当前快照，无历史区间** |
| index_hist_sw 801010 | FAIL ProxyError swsresearch.com（VM 不通，与 A02 探针一致） |
| sw_index_first_info | 已更名 index_first_info_sw（1.20.45+），待 PC 验证 |

## B1–B7 审计结论
- B1 指数档案：新增 `quant2_index_profiles`（market:code 身份、分类 broad/industry/theme、provider 标识、版本化）；无真实档案不建占位行情；同名异市以身份键区分。
- B2 宽基：新浪源十年+历史实证（沪深300 2002 起），东财 push2 为备源（限流风险）；OHLCV+amount 缺失须标注字段级完整性；停牌/缺失以 D01 日历判定，缺失不填充。
- B3 行业：申万 VM BLOCKED/MISSING，待所有者 PC 验证或备源；历史成分当前仅快照，成员时间区间无源——**历史行业因子 BLOCKED，禁当前成分倒填**。
- B4 ETF：tracking_index 文本须升级为身份关联+证据等级；场内价与净值分表已满足；折溢价需同日净值 PIT 对齐设计。
- B5 商品：新浪主力连续可用但换月/拼接规则未证，收益序列须标 CONTINUOUS_UNVERIFIED；现货/具体合约/夜盘归属待探针。
- B6 股票：复用身份体系；复权因子须版本化存储，前复权序列随因子修订变化，历史研究只用不复权+当时因子。
- B7 质量门禁：六类检查复用 D02-A 模式；时间泄漏整批失败。

## 已有/复用/新增/阻断
已有：ETF/股票日线表、身份体系、日历、provider 限流重试。复用：append-only 版本、冲突隔离、长度前缀身份、覆盖门禁口径。新增：指数档案、行情版本表、成分区间表、复权因子表、商品合约表。阻断：申万行业源、历史成分区间、商品换月规则、东财 push2 稳定性。
