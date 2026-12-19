# C02 逐基金政策矩阵
基线 d02-b-c01-final (5d3cfc8)，分支 feature/d02-b-c02-authoritative-calendar，head 0025，无新迁移，冻结 6/6。

FundCalendarPolicy 版本化记录：基金身份/类别/必需市场/生效区间/发布时间/available_at/合同条款出处/披露周期（不由类别推断）/暂停事件。select_fund_policy 严格 PIT+合同证据；fund_open_decision 分离基金开放日、底层市场日、暂停，缺政策 UNKNOWN。覆盖境内/ETF/QDII/多市场/特殊/暂停清盘以类别+暂停事件表达；无合同证据保持 UNKNOWN。持久化表需新迁移，按任务书等待批准，本轮不建表。
