# D02-B05 PIT 验证报告

## 规则

- 源记录、谱系版本、验证证据、治理动作四层均以 available_at
  严格早于查询 cutoff 为可见条件（等于 cutoff 不可见）。
- 未知 available_at（D 级）不进历史正式研究；谱系未 seed 或
  seed 晚于 cutoff 时独立性为 UNKNOWN，不回填。
- 参与比较的源记录须在 verification_cutoff 前可见；证据查询
  另做防御性复核（绑定记录 available_at 须早于 verification_
  cutoff），未来源记录/未来证据/未来治理均阻断。
- A→B→A 修订：每版自有 available_at，中间 cutoff 复现中间
  判断，后续修订不改旧 cutoff 结论（测试覆盖）。
- 当前一致性 ≠ 历史 PIT 一致性：补采 B 级记录两源一致至多
  VERIFIED_CURRENT（且须独立性证据）；VERIFIED_HISTORICAL_PIT
  另需双方 A 级及时可用。当前一致不自动提升历史可信等级。
- 任意历史 cutoff 可复现验证状态（status_at_cutoff），含
  SUPERSEDED 派生与治理历史的时点可见性。

## 真实样本 PIT 状态

探针数据为 2026-12-18 first-observed（补采 B 级为主），历史
时点可知性未证：HISTORICAL_PIT_DATA_GATE=BLOCKED。隔离验证的
5 条证据：CONFLICTED 1、PENDING_VERIFICATION 1、UNRESOLVED 3，
VERIFIED_* 为 0。正式研究资格恒 false（跨源一致只是必要条件
之一，且本样本尚无独立源对达成一致验证）。

## 测试证据

未来源记录阻断、未来验证证据/治理阻断、严格边界（等于
cutoff）、A→B→A 复现、当前 vs 历史隔离、superseded 派生、
谱系未来不可见等均有专项节点（见 TEST-REPORT）。
