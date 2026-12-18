# D02-B04 公司行为事件模型报告

新表 `quant2_corporate_action_versions`（迁移 0023，additive）。
八类事件：CASH_DIVIDEND/STOCK_DIVIDEND/CAPITALIZATION/
STOCK_SPLIT/REVERSE_SPLIT/RIGHTS_ISSUE/COMBINED/UNKNOWN，
由已知分量分类，未知分量不计入、不填零。

字段：证券身份 MARKET:CODE、类型/subtype/状态
（PLANNED/ANNOUNCED/IMPLEMENTED/CANCELLED/UNKNOWN）、
公告日期+时刻、登记日、除权除息日、实施日、派息日、
现金金额+单位（CNY_PER_10_SHARES/CNY_PER_SHARE/UNKNOWN）+币种、
送股/转增/拆股/配股比例+比例单位、配股价格、来源、
公告证据引用+证据等级、source_published_at/observed_at/
available_at、时间精度（DATETIME/DATE/UNKNOWN）、版本、
内容哈希、验证状态、证据分级。

PIT 规则：
- append-only；同源同逻辑事件（证券+除权日+subtype）版本链，
  A→B→A 全保留，相同重采幂等（仅对最新版）。
- available_at=本版首次观察时点；公告≠实施≠供应商公开，
  除权日≠available；历史补采 B 级 first-observed，永不回填
  公告/除权日期；及时观察（公告后 2 日内）A 级。
- 修订自带 available_at 不继承；未知 available=D/NULL 永不选中；
  严格 available_at < cutoff；任意 cutoff 可复现。
- 跨源分量不一致 → DATA_SOURCE_CONFLICT 隔离、值清空；
  同除权日不同 subtype（年度+特别）为不同事件可聚合验证。
- 有效与可获得分治：ex_date 决定因子生效，available_at 决定
  历史可知，两者独立判定。

API `/quant2/corporate-action/*`：pit/versions/verification/
coverage 读（登录），collect/verify 写（登录+CSRF，collect
另需 AKSHARE_ENABLED 且白名单 3 样本、限行）。默认关
（QUANT2_ENABLED=false→404）。无交易、不改生产库。
