# D02-B06-R1 实施报告

## P0-1 脚本一致性
- 清理全部 B05 复制残留文件名（Preflight/Manifest/PG_TEST_URL/
  RequiredNodes/注释/迁移标识）；真实 B05 回归依赖保留原名
  （cross_source、r1、r2、r3、0024 迁移文件）。
- RequiredNodes 31 + R1 新增 20 = 51，计数断言同步。
- 永久测试解析脚本全部必需路径，与锁定 Git tree（Docker 模式
  与 Manifest 挂载）逐项对账；不存在文件负向必失败。

## P0-2 统一有效性与覆盖率
- `evaluate_records` 为唯一判定机制，check 与 coverage 同消费：
  同规则版本、同配置、同 cutoff、同 input_hash。
- 不计有效：必需字段缺失、非法数值、INVALID/QUARANTINED、
  PIT 不合格（NULL/>=cutoff、basis 非 A/B、D 级证据）、弱身份、
  重复载荷参与、同刻冲突、过期主体、未验证因子/公司行为、
  非 VERIFIED 跨源证据。
- 计数分离：raw/version/logical/PIT-visible/selected/qualified
  （versions 与 logical 双口径）；空域未知分母 = BLOCKED，
  未知分母至多 WARNING，永不 PASS。原始行不改、版本不覆盖。

## P0-3 三模式分离
- census 全库普查（未来版本存在不构成泄漏）；pit 先严格
  available_at<cutoff 选版，未来行不影响缺失/过期/异常/去重/
  覆盖；section 截面审计，任一不合格行被 claim 整批 FAIL。
- DB 适配传递 record_id、logical_key、source/版本/载荷哈希、
  available/basis/quality、绑定证据（left/right available、
  verification_cutoff、独立性/可比性）与谱系/治理可见时间。

## P0-4 input_hash
- 覆盖规则版本、规范化配置、cutoff、域、模式、全部记录身份/
  版本/载荷哈希/available/basis/quality/绑定证据、应有集合
  与缺失原因证据；确定性排序 + 冻结规范化序列化（Decimal
  规范字符串、UTC 微秒）。同输入同哈希，任一决策输入变更
  新哈希；DB 幂等以新哈希区分，不复用旧结果。

## P0-5 案例 H
- 同业务键同载荷不同版本：原始行保留，有效只计一次；
  同记录重复输入同理；不同业务身份同载荷不合并；A->B->A
  为两次修订、旧版 superseded；同刻异载荷冲突全部不计有效；
  弱身份不合并、不计有效。复用 B05 强身份策略。

## P0-6 数值安全
- 安全 Decimal 解析：NaN/Infinity/bool/不可解析/负/零/缺失
  均产生质量问题，不崩溃；比例计算仅在双侧已证正有限时执行。

## P1
- missing_ratio_limit 实际门禁（未知缺失率超限 FAIL）。
- 基金 daily_growth_pct 真实 ORM 适配，>20% 冻结规则查
  公司行为/分红拆分。
- CONFLICTED/UNRESOLVED/PENDING_VERIFICATION/SUPERSEDED 永不
  计有效验证；绑定记录与 verification_cutoff 须 PIT 可见。
- 时效分域：价格/净值按业务日期，事件/因子/证据按自身
  available/observed 时间。
- 配置严格类型/有限/范围校验，规范化后哈希。
- 规则显式注册/选择/审计：同名异配置拒绝，调用配置与已
  注册不一致拒绝，未注册选择失败。
- 历史查询返回 run（规则/哈希）+ issue + 裁决链详情；
  裁决绑定真实 issue/run/依据，越权放行恒拒绝。
- ORM/迁移/PG 目录契约 29 条；PS SQL 模板提取原文在真实
  PG 逐字执行对期望；Docker 布局缺挂载硬 FAIL 负向。
