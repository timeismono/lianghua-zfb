# R5 逐基金日历政策迁移设计（仅设计，未实施，待负责人批准）

## 目标
将 FundCalendarPolicy 版本化记录落库，复用 D01 公告/快照/版本模式，
不另建平行权威体系；政策判定继续走 policy_problems + PIT 选版。

## 拟新增表 quant2_fund_calendar_policies（append-only）
- id, fund_code, version, category
- exchanges_required JSON（非空 CHECK，元素须为已注册场所）
- effective_from, effective_to（CHECK effective_to >= effective_from）
- published_at, available_at（NULL = D 级，永不 PIT 可见）
- contract_clause_ref（非空 CHECK：正式证据必需）
- disclosure_cycle（可空，禁止由 category 推断）
- source CHECK IN (fund_contract, manager_announcement, custodian_notice)
- pause_events JSON（每项含 announced_available_at）
- evidence_announcement_id FK -> quant2_calendar_announcements（可空，
  有值时须 VERIFIED 才可参与判定）
- raw_payload_hash, created_at
- UNIQUE(fund_code, version)；禁止 UPDATE/DELETE（服务层 + 触发器可选）

## 迁移与兼容
- 单一 Alembic 增量迁移（0026 起编号待批准时定），不改既有迁移。
- upgrade 只建表，不回填、不升级旧数据可信等级；legacy 语义不变。
- downgrade：非空表拒绝降级（与既有非空降级保护一致）。
- 服务层：select_fund_policy 改为读表后同一 policy_problems 校验；
  fund_open_decision 强制复验不变。

## 待批准事项
表结构、是否加 DB 触发器、首批政策录入范围（与 R6 抽样联动）。
