# D02-B03 实施报告：股票未复权行情与复权因子版本化

基线：`d02-b02-final`（封版提交 063c708，验收候选 ec37cac）。分支
`feature/d02-b03-stock-adjustment-foundation`。迁移
`0022_quant2_d02b03_stock` 单 head（新增三表，未改历史迁移；
非空降级阻断，正式回滚用迁移前备份）。

## 现有系统审计
- legacy `quant2_stock_daily`：裸 symbol、adjust 自由文本、唯一键
  (symbol,trade_date,source,adjust)、可变物化、无 PIT 治理；消费路径
  仅 news_routes 列表/探针写入。保留不升级、不自动可信。
- provider：akshare `stock_zh_a_hist_em(adjust='')` 不复权（东财限流）；
  `stock_zh_a_hist_sina/tx(adjust='')` 不复权；baostock adjustflag=3
  不复权（本 VM 连接重置）。adjust 字段此前无版本化治理，前/后复权
  序列可被直接下载消费——历史回测泄漏路径，本阶段以口径隔离封堵。

## 实施
- `quant2_stock_daily_versions`：MARKET:CODE 身份、append-only、
  NONE/FORWARD/BACKWARD/UNKNOWN 口径入逻辑身份、证据分级
  ORIGINAL_RULE/BACKFILL_UNVERIFIED/REVISION/D_UNKNOWN、严格
  available_at < cutoff、D 级恒 NULL、跨源冲突隔离、时间泄漏整批拒绝。
- `quant2_stock_adjust_factors`：原始因子独立存储，有效日期、约定
  CUMULATIVE（后复权价=不复权价×因子）、事件类型、验证状态、版本/
  哈希/available_at。缺失因子 MISSING 永不默认 1；UNKNOWN 约定或
  UNVERIFIED 不生成正式研究序列；价格比反推不冒充原始因子。
- `quant2_stock_collection_runs`：采集运行证据。
- PIT 收益：(P2·f2)/(P1·f1)-1，仅当时可得不复权价与当时可见因子；
  未来公司行为/因子修订不改变旧 cutoff；分红除息不产生虚假收益。
  前复权价须参考日因子当时可见，未来参考因子阻断。
- API：`/quant2/stock-adjustment/*` 默认关（QUANT2_ENABLED=false→404），
  读需登录，collect 需登录+CSRF+AKSHARE_ENABLED。无交易能力。

## 真实小样本（隔离库，2026-12-18）
新浪不复权 600519/000001 各最近 30 行 SUCCESS（29 B 级补采+1 A 级）；
新浪 hfq 因子 600519 33 行、000001 32 行（1900 哨兵各跳过 1），
UNVERIFIED，正式研究 BLOCKED_FACTOR_UNVERIFIED。覆盖 PARTIAL，
跨源 BLOCKED，权威日历 UNKNOWN。
