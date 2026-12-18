# D02-B05-R2 PIT 完整性报告

实现候选 `64147dbf0815aedb26be5cf3690db32a48c05cc3`；
迁移 head `0024_quant2_d02b05_xsrc`（未变）。

## 统一谓词与完整绑定

- 严格 PIT：`available_at < cutoff`（等于不可见），
  basis 仅 A/B、quality 仅有效状态参与；D/NULL/隔离
  永不入选。证据自身 available_at=observed_at 且
  verification_cutoff<observed_at，查询 cutoff 须严格
  晚于三者。
- 全部参与记录绑定入 manifest 并逐字段校验（见实现
  报告 §1）：主记录、四条因子记录、公司行为每个聚合
  事件、谱系版本与冲突版本、B04 历史/当前证明。
  次级记录晚于 cutoff、绑定缺失、版本/哈希/basis/
  quality 错配、证明条目删除、字段删除隐藏 FAIL，
  全部 fail-closed。
- timing 分级隔离：历史证明严格早于 verification
  cutoff；当前安全证明仅 CURRENT 范围；source-lag
  证明仅 CURRENT 范围且不冒充 cutoff 时可知。历史
  范围证据不含当前安全门，历史结论可由自身 cutoff
  单独复现。

## supersedes / 治理 / 统计

- supersedes 写入与读取均要求新旧证据完整绑定校验
  通过且关系身份/领域/逻辑键/来源组合/范围/严格
  时间序一致；绑定不完整的伪造替代不改变旧证据
  状态（回归覆盖）。
- 治理动作对绑定无效证据拒绝；候选只能选绑定主
  记录；多事件聚合拒绝单记录候选；严格时间序与
  prev 链保留，无时间偏移容忍。
- 状态/冲突/覆盖共享完整校验：无效证据排除并单列
  `invalid_evidence_excluded`；有效当前状态与审计
  存储状态分开统计；已替代/无效证据不充数 VERIFIED
  覆盖。

## 公司行为修订时点

- 先按逻辑身份选最新版本再筛 ex_date；A→B、B→A、
  取消、同刻冲突在每个历史 cutoff 分别复现（回归
  覆盖）。旧日期版本保留为修订证明，不再参与当前
  聚合；未来修订不改变过去 cutoff 判断。
- 入库 A→B→A 相同 payload 修订保留为新版本，
  append-only，历史版本不覆盖。

## B04 历史/当前隔离

- 历史结论只用同一 verification_cutoff 的 B04 历史
  状态；当前 FAIL 仅 current safety gate。回归覆盖：
  cutoff 前无 B04、cutoff 后 FAIL 时历史 VERIFIED_
  HISTORICAL_PIT 不变且读取时安全门单独 BLOCKED；
  历史 FAIL 阻断；CURRENT 范围当前 FAIL 阻断
  VERIFIED_CURRENT；B04 同刻冲突 fail-closed；
  300750 FAIL 与 1e-6 容差保留。

## 旧证据兼容

- `cross-source-v2` 证据重建 manifest 校验；列绑定
  完整的旧日线证据可验证；把 cutoff 后 B04 证明混入
  历史结论的旧因子证据 fail-closed。重建不发明绑定，
  未绑定的次级记录不被补造。

## 门禁

`WINDOWS_PREFLIGHT=NOT_RUN`，`DOCKER=NOT_RUN`，
`OWNER_ACCEPTANCE=BLOCKED`，
`CROSS_SOURCE_VERIFIED_GATE=BLOCKED`，
`FORMAL_RESEARCH_GATE=BLOCKED`。真实 VERIFIED 样本 0。
不宣称所有者本地 Windows Docker 验收通过。
