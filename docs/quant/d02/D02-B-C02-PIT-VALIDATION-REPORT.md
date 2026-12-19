# C02 PIT 验证
基线 d02-b-c01-final (5d3cfc8)，分支 feature/d02-b-c02-authoritative-calendar，head 0025，无新迁移，冻结 6/6。

严格 available_at<cutoff（等于排除，专项验证）；历史补采 B 级不升 A、formal 不放行；classify_day 缺失恒 UNKNOWN（周末/补班不推断）；半日/临时休市分类；venue_local_cutoff 真实 DST（NYSE EST/EDT 边界验证）；闰年 366。
