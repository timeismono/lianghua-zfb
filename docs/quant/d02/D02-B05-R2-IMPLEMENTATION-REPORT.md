# D02-B05-R2 实现报告

实现候选 `64147dbf0815aedb26be5cf3690db32a48c05cc3`
（分支 `feature/d02-b05-cross-source-governance`，基于 R1
验收锁定 HEAD `87bb2aaa5adb95e3f4d84f8a60966613dc8516e2`）。
规则版本升 `cross-source-v3`；容差 profile 与数值容差未变
（价格 0.01 CNY、现金 0.00005/股、舍入界上限 0.0001/股、
份额比例 1e-8、因子相对 1e-6 沿用 B04，300750 因子 FAIL
保留）。迁移 head `0024_quant2_d02b05_xsrc` 不变，无新
migration，未重写既有 migration，60 项 schema contract
不变。真实小样本 VERIFIED 仍为 0，未制造 VERIFIED 样本，
未扩大采集，未操作业务库，未进入 B06，未合并 main。

本轮仅执行任务书三项剩余整改，不开发新功能。

## 1. 完整绑定记录 PIT 校验

- 每条新证据在 `detail.bound_record_manifest` 中显式绑定
  全部参与记录：日线主记录/同刻冲突版本/CURRENT 范围
  source-lag 证明；因子四条记录（LEFT/RIGHT ×
  CURRENT/PREV，缺失与未请求均显式 absent）/同刻冲突/
  中间阶跃；公司行为每个聚合事件/同刻冲突/修订先前与
  当前证明/lag 与 absence 证明；左右谱系版本、同源负
  证据、谱系同刻冲突全部版本；B04 历史证明与 CURRENT
  范围当前安全证明。缺失一律显式 absent 条目加原因，
  不再省略绑定。
- 每条绑定记录含 role/kind/source/record_id/
  security_id/source_record_id/version/raw_payload_hash/
  available_at/basis/quality 及领域口径字段（交易日/复权/
  币种/单位、生效日/约定/base、除息/公告/登记/实施/支付
  日期/事件类型/子类型/状态/币种/单位），manifest 自带
  SHA256，证据哈希覆盖 manifest。
- `_evidence_binding_problems` 为共享完整校验机制：
  `_persist_evidence` 写入前校验候选、flush 后带哈希
  复验，任一问题回滚拒绝；`_evidence_row_visible`、
  `_supersedes_valid_at`、状态/冲突/覆盖统计、治理动作
  全部走同一校验。不再只看两条主记录 available_at。
- 校验内容：ID/版本/原始哈希/available_at/basis/quality
  与数据库逐字段 canonical 对比且字段不得缺失；timing
  分级（VERIFICATION_CUTOFF 严格早于 cutoff；
  CURRENT_SAFETY 仅 CURRENT 范围且早于 observed；
  CURRENT_SOURCE_LAG_PROOF 仅 CURRENT 且
  cutoff<=available<observed）；逻辑日期一致性；主列与
  manifest 主条目一致；evidence_refs 恰等于绑定源记录；
  独立性声明与谱系证明一致；结果/差异类/comparability/
  B04 FAIL 一致性（伪造 VERIFIED 拒绝）；历史 VERIFIED
  要求全部参与记录 A 级；候选选择必须是绑定主记录；
  supersedes 目标递归完整绑定且无环。
- 无效证据在状态/冲突/覆盖中排除并单列
  `invalid_evidence_excluded`，不影响旧证据状态、冲突
  计数与 VERIFIED 覆盖；治理对无效证据拒绝；多事件
  聚合不得用单个记录冒充候选。
- 旧 `cross-source-v2` 证据按列/detail 重建 manifest
  校验：重建不发明绑定；历史范围旧证据若 B04 证明在
  cutoff 之后才可用（当前安全混入历史结论）fail-closed。
- 回归：主记录合法但因子 prev 次级记录晚于 cutoff、
  公司行为聚合第二事件晚于 cutoff、绑定缺失、版本/
  哈希/basis/quality 错配、manifest 缺失、谱系证明缺失/
  错配、伪造替代绑定不完整——全部 fail-closed，旧冲突
  状态不变。

## 2. 公司行为历史修订

- `_events_visible` 改为先在共享 PIT cutoff 内按逻辑
  事件身份分组选最新版本，再按 ex_date 过滤。逻辑身份
  以 union-find 连接：相同 source_record_id、相同显式
  `detail.logical_event_id`、或相同
  announcement_date+event_subtype（连接 legacy ex-date
  修订 A→B 时 source_record_id 内嵌旧日期的版本；年度/
  特别子类型保持 distinct；子类型单独永不连接）。
- 历史版本保留不覆盖；区分普通修订、取消
  （CANCELLED）、日期变更（DATE_CHANGED）、同刻版本
  冲突（VERSION_CONFLICT，冲突组排除聚合且全部版本
  绑定）。旧日期事件在修订生效后不再作为当前有效
  事件参与聚合；修订先前/当前记录绑定为证明，
  MISSING_DATA+TEMPORAL_MISMATCH，不误报 SOURCE_LAG。
- 入库判重同步按逻辑身份：A→B→A 时回到与原始 A 相同
  payload 的修订不再被旧 A 身份去重吞掉，而是作为新
  修订版本保留（append-only）。
- 口径检查：现金币种须 CNY（dividend profile 口径，
  双侧 HKD 亦 NOT_COMPARABLE）；cash/ratio 单位已知；
  事件状态全 IMPLEMENTED；同粒度已知子类型不一致
  SEMANTIC_MISMATCH/NOT_COMPARABLE（一侧子类型未知
  记录不阻断，保留 cninfo/sina 真实舍入用例）；事件
  类型由组成推导，差异由组分数值判定（配股差异仍为
  NUMERIC_CONFLICT）；公告语义取显式 detail 或来源
  接口登记，语义不同则公告日期不可比且不阻断除息
  现金比较，语义相同而公告日期不同判 TEMPORAL。
- 回归：ex-date A→B 与后续 B→A 在每个历史 cutoff 的
  可见性与聚合、取消修订、同刻冲突排除并绑定、子
  类型/币种/公告语义口径。

## 3. B04/B05 历史时点隔离

- 因子历史比较以同一 verification_cutoff 查询 B04
  历史验证状态（verified_at 与 B04 verification_cutoff
  均严格早于 cutoff），存 `detail.historical_b04`
  （含 query_verification_cutoff）并绑定 HISTORICAL_B04
  证明；历史 B04 FAIL 阻断 VERIFIED（任一范围）。
- 当前最新 B04 状态仅作 current safety gate：CURRENT
  范围存入证据并绑定 CURRENT_SAFETY_B04，当前 FAIL
  阻断 VERIFIED_CURRENT；HISTORICAL_PIT 范围不写入
  历史证据、不改变历史结论，仅在比较输出与读取时
  `current_safety_gate_at_query_cutoff` 单独报告。
  无 FAIL 证据只报 NOT_BLOCKED_BY_EVIDENCED_FAIL，
  不报 PASS/CLEAR。
- `factor_b04_status` 同刻不同版本冲突
  （B04_EVIDENCE_CONFLICT，全部证据 ID 绑定）与关联
  因子/事件证明无效（B04_EVIDENCE_INVALID）均
  fail-closed 阻断 VERIFIED。
- 300750 因子数值 FAIL（相对差 2.34e-5）保留，容差
  1e-6 未放宽，不绕过 B04 七维验证；formal 恒 False。

## 门禁（工程与真实数据分开）

- 工程：全量 560、专项 86、schema contract 60、冻结
  6/6 开发侧通过（嵌入式 PG 非 Docker）。
- 真实数据：VERIFIED 样本 0，300750 因子 FAIL 保留，
  `CROSS_SOURCE_VERIFIED_GATE=BLOCKED`，
  `FORMAL_RESEARCH_GATE=BLOCKED`，实盘交易能力阻断。
- `WINDOWS_PREFLIGHT=NOT_RUN`，`DOCKER=NOT_RUN`，
  `OWNER_ACCEPTANCE=BLOCKED`（待独立审查与所有者本地
  Windows Docker PostgreSQL 验收）。
- 不封存 B05、不进入 B06、不合并 main。
