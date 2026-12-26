# C22 行业/股票域探针证据摘要

观察：2026-12-26T16:21:11Z–16:21:36Z（PC 出口，one-off
容器 `lianghua-c21-api:49aef51`，无 DB、运行 api 未重启），
AKShare 1.20.81，间隔 ≥4s、失败即停不重试、不绕反爬/限流。
available_at=观察时间（FIRST_OBSERVED），不倒填。本目录只存
计数/哈希/分类 + 小样本（股票 10 日、申万尾 10 日、一级
分类 31 行），不转载完整上游行情，探针数据未入库。

## 行业域（申万）

- `index_first_info_sw`：OK，一级行业 31 行（801010.SI
  农林牧渔 … 801980.SI 美容护理），成份个数合计 5,225。
- `index_hist_sw(801030 基础化工, day)`：OK，6,515 行全
  历史日线；尾 10 日（2026-12-14→25）OHLC 自洽
  （low≤open/close≤high）10/10，2026-12-25 收 3445.55。
- `index_component_sw(801030)`：OK，413 行，与一级表
  成份个数 413 逐格一致（同源内部一致性，非独立第二源）。
- 东财行业板块 `stock_board_industry_name_em`：**BLOCKED**
  push2 限流（Push2RateLimitError），未重试。行业第二源
  样本仍无，不作对账宣称。
- 缺口：授权 UNVERIFIED（申万条款未核）、分类版本与成份
  PIT 历史 UNKNOWN（现成份表永不倒填为历史成员）、量额
  单位未声明（801030 量 41.21646403/额 484.08904527 与
  亿级量级相容仅为观察）、AKShare 抓取对
  www.swsresearch.com 发出未验证 HTTPS 警告（上游传输
  验证缺口，如实记录）。谱系目录登记 1 条
  `akshare_sw_industry_index`（INDEX_DAILY；INDUSTRY 域
  枚举需迁移、0033 暂缓不触碰），**未入业务库**。

## 股票域第二源（sh600519，未复权，2026-12-14→25，10 日）

- 新浪 `stock_zh_a_hist_sina(adjust="")`：OK 10 行。
- 腾讯 `stock_zh_a_hist_tx(adjust="")`：OK 10 行（此前
  2026-12-18 超时 BLOCKED，本轮 PC 出口通）。
- Baostock `query_history_k_data_plus(adjustflag=3)`：OK
  10 行（此前登录连接重置 BLOCKED，本轮通）。
- 逐格对账（`compare_stock_daily_sample` 实跑口径）：
  新浪 vs 腾讯 OHLC **40/40 EXACT**，新浪 vs Baostock
  OHLC **40/40 EXACT**；两对均 PENDING_VERIFICATION，
  blockers=INDEPENDENCE_UNKNOWN /
  VOLUME_UNIT_UNVERIFIED / AMOUNT_UNIT_UNVERIFIED
  （复权口径同为 NONE 明确请求，COMPARABLE）。
- 量额保留差异：腾讯量四舍五入至百位（与新浪差 ≤45、
  10/10 非零）、额至百位（差 ≤46）；Baostock 量与新浪
  10/10 全等、额亚元差（最大 0.50，新浪为整数元）。
  单位均未声明，量额恒 UNRESOLVED 不参与判定；全等只证
  转载保真，不证独立生产、不升 VERIFIED。

判定：授权三方 UNVERIFIED、独立性 UNKNOWN、修订政策
UNKNOWN，VERIFIED=0，formal_use_allowed=false。股票谱系
（sina/tx/baostock）仅目录更新探针记录，未入业务库、
未正式准入，待所有者裁决。
