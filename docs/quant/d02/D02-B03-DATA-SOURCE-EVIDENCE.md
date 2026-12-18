# D02-B03 数据源证据

探针窗口 2026-12-18 15:56–15:57 Asia/Shanghai，akshare 1.20.81 /
baostock 0.9.4，低频单次无暴力重试，未用价格比反推因子。

## 不复权日线
- 东财 `stock_zh_a_hist_em(adjust='')`：存在，fqt=0 不复权；首调即
  Push2RateLimitError（本 IP 限流），字段/单位未实测，不作断言。
- 新浪 `stock_zh_a_hist_sina(adjust='')`：600519 6066 行
  2001-08-27~2026-12-17；000001 8498 行 1991-04-03~2026-12-17。
  字段 date/open/high/low/close/volume/amount/outstanding_share/
  turnover；与腾讯同日交叉证实 volume=股、amount=元、价格=元。
- 腾讯 `stock_zh_a_hist_tx(adjust='')`：300750/600519 各 475 行
  （2025-01-02~2026-12-17），volume 股、amount 元（源码换算）。
- baostock `query_history_k_data_plus(adjustflag='3')`：接口存在，
  登录连接重置 error_code=10002007，无数据，未证实。

## 独立复权因子
- akshare 无专用命名因子函数；新浪 `stock_zh_a_hist_sina`
  `adjust='hfq-factor'` 为独立上游 hfq.js 变动点表：600519 34 行
  （含 1900-01-01 哨兵）、300750 13 行。源码证实后复权价=
  不复权价×hfq_factor，锚定上市端 1.0 单调递增；因子列为 str。
- `qfq-factor` 锚定最新=1，未来除权整体重标定，不可作 PIT 历史因子，
  本阶段不采集。
- baostock `query_adjust_factor` 存在（除权除息日期参数），本次
  连接失败，方向/基准未实测。
- 未证实：因子行日期与除权除息日对应关系、修订政策、available_at
  语义、北交所/退市覆盖。因子因此登记 CUMULATIVE 约定但
  UNVERIFIED，正式研究 BLOCKED，待公司行动公告交叉核对后另行批准。
- AKShare 库许可与上游授权分别记录，上游授权 UNVERIFIED。
