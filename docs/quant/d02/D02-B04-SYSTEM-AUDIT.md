# D02-B04 系统审计（实施前）

基线 `d02-b03-final`（封版提交 617e3c2，Candidate 387f6e4）。
分支 `feature/d02-b04-corporate-action-foundation`。
注：D02-B-00 计划中 B04 原为商品合约治理，负责人本轮将 B04
重定义为公司行为及复权因子验证基础，商品合约顺延待另行批准。

## 复用（不重复建设）
- B03 `quant2_stock_daily_versions` / `quant2_stock_adjust_factors`
  / `quant2_stock_collection_runs`：因子版本表直接作为验证对象，
  采集运行表复用记录公司行为受控采集（adjustment=UNKNOWN，
  detail.kind=corporate_action）。
- PIT 收益服务 `stock_adjustment_service`（factor_pit/pit_return）：
  未验证因子继续 BLOCKED，B04 不改其正式门禁。
- 证券身份 `parse_stock_identity`（MARKET:CODE）、长度前缀
  source_record_id、内容哈希 `_hash`、证据分级
  ORIGINAL_RULE/BACKFILL_UNVERIFIED/REVISION/D_UNKNOWN 全部复用。
- 数据源注册：B03 SOURCE_INTERFACES/FACTOR_SOURCE_INTERFACES
  模式延续至公司行为 SOURCE_INTERFACES。
- 迁移链单 head 0022 → 新增 0023，不改历史迁移。
- A02 冻结六文件哈希核验 6/6（实施前后）。

## 既有公司行为相关资产
- 基金分红 `Quant2FundDividend` + akshare `get_fund_dividends`：
  基金域，不适用于股票公司行为，不复用、不混用。
- legacy `quant2_stock_daily`：保留不升级。
- 股票公司行为此前无表、无服务、无 API；因子 event_type 仅
  B03 粗分类（DIVIDEND/BONUS/...），无事件证据绑定——B04 补齐。

## 边界
不合并 main、不大规模采集（受控样本白名单 3 证券）、未验证数据
不正式研究、Qlib/Chronos 不消费、实盘禁止、业务库不改、
工程验收≠数据质量。
