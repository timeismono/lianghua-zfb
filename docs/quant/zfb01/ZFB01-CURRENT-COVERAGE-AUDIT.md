# ZFB01 当前覆盖审计（只读，2026-12-21）

状态：AUDIT_ONLY。基线 992c5f5。未改 DB、未采集、未影响 C02-R2a。

## 结论
当前系统是**全市场基金档案库**，不是支付宝渠道基金池。支付宝在售/可购买集合 = **UNKNOWN**（已确认 0 只，未知 = 全部）。

## 逐项
| # | 问题 | 结论 | 证据 |
|---|---|---|---|
|1|30915 来源|所有者本地业务库档案数（终端报告，本 VM 无其库）；上游为 AKShare `fund_name_em()` 东财全市场清单（S01 实测 30838，业务库后增至 30915）|`akshare_provider.py:4,73`；`ENTITY-LINKING-REPORT.md:8`|
|2|支付宝在售标识|无。代码/模型/文档全仓检索「支付宝/蚂蚁」仅合规禁令与账户档案示例，无渠道字段|grep 全仓 2 处|
|3|支付宝代码映射|无 channel_product_id；仅 fund_code（六位）|`Quant2Fund.code`|
|4|产品 vs A/C/E 份额|部分：每份额代码一行，`share_class` 字段存在（档案+版本表），但无 product_id 归组同一产品多份额，份额识别依赖上游填充完整性未审计|`models.py:211,980`|
|5|渠道申赎状态|无。仅基金级 status（ACTIVE/LIQUIDATED/MERGED/SUSPENDED_SUBSCRIPTION 等，版本表），非渠道级|
|6|渠道费率/限购/起购|无。仅基金级 management/custody/subscription/redemption_fee_pct（合同口径，非支付宝折扣/限额），且费率覆盖 COST_DATA_INCOMPLETE|
|7|渠道截止时间|无。trading_rules 15:00 为通用规则，非渠道配置|
|8|暂停/恢复/清盘/终止代销历史|基金级 status_event_on 有字段；渠道终止代销历史无；暂停申购为基金级非渠道级|
|9|实际可购买集合|不能识别。无任何渠道证据|
|10|历史可售性/幸存者|历史渠道可售性完全缺失；基金级幸存者 SURVIVORSHIP_BIAS_UNRESOLVED；用今天名单倒推历史被禁止（见 PIT 设计）|

## 覆盖口径现状
全市场档案 30915（业务库）；支付宝已确认在售 0、已确认可购买 0、渠道未知 30915；业务净值 0 行；PIT 合格 6 只（隔离样本）；正式模型可用 0（FORMAL_RESEARCH=BLOCKED）。分母（支付宝在售总数）UNKNOWN，不得输出覆盖率百分比。
