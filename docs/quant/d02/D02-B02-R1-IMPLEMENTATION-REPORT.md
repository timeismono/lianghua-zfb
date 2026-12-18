# D02-B02-R1 Implementation Report

基线 eb28eca（PARTIAL 未封版）；本轮仅修 B02 数据安全，不启动 B03/ML，
不合并 main，不迁移真实业务数据库。Alembic 新 head
`0021_quant2_d02b02_r1`（单 head，后续迁移，未改写历史迁移）。

## P0 未来净值/价格泄漏消除
- `compute_premium`：available_at >= cutoff 或可用时间未知的值从结果
  数值字段清除（price/comparable_nav=None），不只是阻断计算；严格
  available_at < cutoff 不变。
- `premium_for`：未来 NAV/价格只查存在性（布尔），永不读出数值；
  删除 `future[0].unit_nav` 赋值。诊断 blocker 不是研究特征。
- 全 API JSON 回归：秘密净值/价格字符串不出现在响应任何位置。

## P0 ETF-净值身份一致性
- 新表 `quant2_etf_nav_identity_links`（迁移 0021）：版本化证据关联
  qualified security_id -> fund_code + 独立币种证据，append-only，
  valid_from 不得早于证据日（不倒填历史）。
- 裸代码/名称近似不再确定净值身份；无关联 IDENTITY_UNVERIFIED 阻断
  且不查询不暴露净值；跨源冲突 IDENTITY_CONFLICT 隔离无胜者。
- 联接（ETF_LINK）基金注册拒绝；未登记基金拒绝；档案类别非 ETF 类
  拒绝。关联选择遵守 PIT（available_at < cutoff、区间覆盖）。

## P0 币种与口径
- 删除 nav_currency=price_currency 制造一致：净值币种只来自身份关联
  的独立证据（nav_currency + nav_currency_source，DB 约束强制）。
- 币种未知/缺失/格式无效 CURRENCY_UNKNOWN；不一致
  CURRENCY_MISMATCH；不猜汇率、不默认 CNY。
- 同日期必须真实存在（PRICE/NAV_DATE_MISSING）；HISTORICAL_NAV 仅
  不复权收盘 + 同日单位净值；未知净值类型、累计净值、复权价格、
  NaN/Infinity/非正数值全部阻断；Decimal 计算。

## P0 IOPV 安全隔离
- 正式 IOPV 查询恒 BLOCKED（IOPV_NOT_GOVERNED + IOPV_SOURCE_MISSING）；
  外部字典不能给日收盘价附加盘中时间戳，参数不再被采信。
- 纯函数验证观测/可用时间、交易日期、会话、币种、容差：两观测
  严格早于 cutoff、可用不早于观测、会话证据必填且一致。
- 不以单位净值替代 IOPV；本轮未接入真实 IOPV 源（限制保留）。

## P0 采集市场隔离与映射版本
- provider 注册表声明已验证市场/币种（akshare_em/sina: CN_SH/CN_SZ，
  CNY）；未验证境外采集在 fetch 前拒绝；境内接口数据写入境外身份
  在 ingest 层拒绝；币种与 provider 不符拒绝。
- 未来交易日行排除/整批拒绝；未完结境外 bar QUARANTINED 不入正式
  PIT；UNKNOWN 复权仅诊断/原始覆盖，research_eligible=False。
- 映射逻辑槽位=(source, valid_from)：同源区间修订（终止/缩短）替换
  旧槽位版本，旧区间不再复活；valid_from 更正显式 supersedes 旧槽位；
  修订前历史信念可复现；合法不同时段映射保留；append-only、冲突
  隔离、UNKNOWN/D 级约束不变。身份关联复用同一选择机制。

## 限制（不隐瞒）
- 数据源授权仍 UNVERIFIED；映射数据仍以 UNKNOWN 为主；覆盖 PARTIAL；
  跨源验证 BLOCKED；权威日历 UNKNOWN；真实 IOPV 源未接入；
  Docker PG 本环境 NOT_RUN，等待所有者 PC 验收。不自行封版。
