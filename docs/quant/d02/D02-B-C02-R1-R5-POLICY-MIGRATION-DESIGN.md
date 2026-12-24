# R5 逐基金日历政策迁移设计（已实施：迁移 0026 + ORM + 服务层读表选版）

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
是否加 DB 触发器（当前服务层 append-only + UNIQUE）、
首批政策录入范围（与 R6 抽样联动）、业务库迁移时点。

## 实施记录（2026-12-24）
迁移 `0026_quant2_c02_r5_fund_policy` 建表（CHECK/UNIQUE/FK
按上文，downgrade 非空拒绝）；ORM
`Quant2FundCalendarPolicy`；服务层 `append_fund_policy` /
`select_fund_policy_from_db`（严格 available_at<cutoff、NULL
永不可见、effective 区间、policy_problems 复验、
evidence_announcement_id 有值须 VERIFIED）；
update/delete 服务层拒绝。未回填、未动业务库、未合并 main。
