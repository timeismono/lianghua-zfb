# C02 系统审计
基线 d02-b-c01-final (5d3cfc8)，分支 feature/d02-b-c02-authoritative-calendar，head 0025，无新迁移，冻结 6/6。

## 现有能力
D01: SSE/SZSE/HKEX 2026 官方公告已验证（隔离库记录），BSE 2026 未验证 WARNING 权威隔离，SSE 新浪 1990-2026 第三方 B 级，US 无源 BLOCKED。pit_query 严格 available_at<cutoff、版本选择、冲突隔离、authority_admission 默认拒绝、quality_report/compare_markets、PRODUCT_EXCHANGES 交集。
## 缺口
BSE 官方原件未绑定；SSE/SZSE/HKEX 历史年份官方缺口；NYSE/NASDAQ 未注册；R1-R6 未裁决；逐基金 policy 无表（迁移待批准）；分母依赖权威日历。
## 本轮
新增 calendar_governance_service 复用 D01 表/PIT，不建平行系统、不重定义 R1-R6。
