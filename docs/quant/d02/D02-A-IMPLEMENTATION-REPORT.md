# D02-A 实施报告（档案与净值 PIT 基础）

- 基线：tag `d01.2-final`（d99740b），分支
  `feature/d02-a-fund-profile-nav-pit-foundation`，迁移 0016 单 head。
- 开关默认关（QUANT2/AKSHARE 等未改）；真实业务库未升级、未批量写入；
  采集只写隔离库。A02 冻结六文件 SHA256 6/6 全等。
- 未进入 D02-B/C、A03、因子、ML。

## 八项落实

- A1 `quant2_fund_profile_versions` SCD2：身份/规范类别/名称属性/
  经理（JSON 名单）/规模+scale_as_of/基准/状态/费率四项、
  valid_from/to/basis（DISCLOSED/OBSERVED，ASSUMED 禁）、
  available 三字段、来源/source_record_id/载荷哈希。PG exclusion
  （btree_gist 可用时）或触发器+advisory lock 兜底（嵌入式 PG 无
  contrib 实测）、当前版 partial unique、区间 CHECK。关旧开新同事务；
  同日重复=UNCHANGED、同日变化=SAME_DAY_CONFLICT 隔离观察不覆盖不伪造
  时间（`quant2_fund_profile_observations` 全量留痕）；并发 PG 双连接
  实测至多一当前版；OBSERVED 倒填拒绝；失败回滚无残留。
- A2 生命周期：status/status_event_on 版本化（清盘/合并/转型/暂停），
  清盘不删档案，历史 as_of 按当时状态；无清盘全集源，
  `SURVIVORSHIP_BIAS_UNRESOLVED` 保留。无证据状态=UNKNOWN 不默认 ACTIVE。
- A3 enrich 标准服务：接入探针验证 `fund_overview_em`（1×18，
  规模+截止日/经理/基准/费率），可重复幂等、观察留痕、冲突隔离；
  规模/经理真实观察积累，8 季度前 `eligible=false` 禁历史因子。
- A4 `quant2_fund_nav_versions` append-only：修订新行不覆盖；
  真实披露（DISCLOSED_AT/DATE_ONLY）/首次观察/补采（BACKFILL）/C 假设/
  D 不可用严格分离；ASSUMED_T_PLUS_N 仅 assumed_* 研究字段存 N+日历
  依据（weekday_only 标注）可敏感性重算；修订 assumed 不早于其观察
  时刻，不复用早期假设；生产 PIT 只取 A/B，严格 `< cutoff`。
  sync_nav 同步写版本（仅有效行），旧表仅当前物化。
- A5 `quant2_fund_dividends`：登记/除息/发放、每10份→每份转换保留
  原单位原值原文；单位/累计/验证总收益区分，累计净值不标
  TOTAL_RETURN；再投资总收益仅事件完整证明时计算，向量含除息、
  连续分红、份额折算、缺失事件（→UNIT_NAV）。
- A6 `quant2_fund_fee_tiers`：金额区间/持有期限/比例/固定/原/优惠，
  OBSERVED 版本化不倒填；解析失败隔离维持 `COST_DATA_INCOMPLETE`；
  申购费率 indicator 兜底「申购费率（前端）」（000001 实测）。
- A7 覆盖：nav_batch 队列复用（限流/退避/幂等/断点既有机制）+
  coverage_report 区分档案/完成采集/合格序列/真实观察 PIT/假设 PIT，
  份额类别去重不虚增。真实小样本隔离采集见 DATA-COVERAGE 报告；
  目标每类≥50、ETF≥20 未达，DATA_COVERAGE_GATE=PARTIAL。
- A8 类型规范化 d02a-v1：原始文本保留+规范类别+分类版本，
  普通/ETF/联接/QDII 等；日历产品关联标来源/可信度，
  formal=false，R1/R2 未裁决不产正式逐基金开放日结论。

## API

`/api/v1/quant2/foundation/*`：profile as_of、nav-pit（production/
assumed_research）、dividends、fee-tiers、coverage（登录读）；
sync/enrich、sync/dividends-fees（登录+CSRF、AKSHARE 关 409）；
QUANT2 关全 404。

## 限制

- Docker PG 验收脚本已交付，VM NOT_RUN，待所有者 PC 实跑。
- 覆盖目标未达（PARTIAL）；清盘全集、历史经理/规模、正式开放日
  仍受数据源与 R1/R2 门禁。
