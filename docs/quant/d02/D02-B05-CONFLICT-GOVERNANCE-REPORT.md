# D02-B05 冲突治理报告

## 状态与隔离

结果状态：PENDING_VERIFICATION / VERIFIED_CURRENT /
VERIFIED_HISTORICAL_PIT / CONFLICTED / UNRESOLVED / SUPERSEDED
（SUPERSEDED 为派生状态：后续证据 supersedes 旧证据时，旧行
stored_result_status 不改写，历史 cutoff 仍见原状态）。
冲突详情含双方记录版本/哈希、标准化值、字段差异、差异分类、
独立性与可比性详情、容差 profile、证据引用与治理历史。

## 治理动作（append-only）

OPEN / ACKNOWLEDGED / SELECTED_CANDIDATE / RESOLVED_WITH_BASIS /
UNRESOLVED_CONFIRMED / SUPERSEDED / REOPENED。每条动作含 actor、
basis、scope、observed_at/available_at、prev_action_id 链与哈希；
旧 cutoff 不见未来处理。候选选择必须记录依据与适用范围
（如 CURRENT_DISPLAY_ONLY），且：

- 不改变证据 result_status（冲突仍 CONFLICTED）；
- 不删除/覆盖任一源原始记录；
- 不授予 formal_research_eligible（DB 锁恒 false）；
- 不构成真实性裁决，禁止以多数投票/最新时间/最高数值/默认
  主数据源替代真实性判断（系统无此类自动路径）。

## 真实冲突清单（小样本）

1. 300750 2026-04-22 分红粒度+数值冲突（CONFLICTED）：待官方
   公告原件或独立源证据，未自动择优。
2. 600519 巨潮滞后（UNRESOLVED/SOURCE_LAG）：待巨潮视图更新或
   官方证据，不以新浪单方放行。
3. 腾讯/东财/BaoStock 不可用（UNRESOLVED/MISSING_DATA）：待低频
   受控复探授权，不暴力重试。
4. 300750 因子数值异常（B04 FAIL）：B05 不解除，待新证据。

跨源冲突不错误放行由测试覆盖：冲突证据在候选选择后仍
CONFLICTED、formal 恒 false、原始记录保留。
