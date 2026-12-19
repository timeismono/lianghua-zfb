# D02-B06-R3-P2 实施报告

基线：`ad4af3f51ab5c4c0da216ff25e96251380e3f4d8`
分支：`feature/d02-b06-data-quality-governance`
Alembic Head：`0025_quant2_d02b06_quality`（无新迁移）

## 1. 研究截面 PIT 历史上下文

- `evaluate_records` section 模式：申报记录的异常校验范围 =
  申报记录 + 必要 PIT 历史上下文（已选中、严格
  `available_at < cutoff`、未申报、同主体记录）。
- 价格/净值规模跳变序列按同主体+同来源（价格口径一致）、
  PIT 可见记录构建；市场域用 `close`，基金域用 `unit_nav`。
  只申报跳变当日、缩小申报范围不能再绕过与前一日的跳变检查。
- 上下文记录仅作验证上下文：自身问题 scope=`unclaimed`，
  不进入 qualified / `research_input_record_ids`，上下文自身
  异常不阻断合法截面；summary 新增 `context_versions`。
- 反例：只申报股票跳变日（100→10）与基金净值跳变日
  （2.0→0.4）均 FAIL 且研究输入为空；正常上下文下合法截面
  PASS 且 ids 仅含申报记录。

## 2. NOT_LISTED 自动验证关闭

- 系统内无独立成立日/上市日的 PIT 版本化证据：档案
  `valid_from` 是 SCD 生效日期，`quant2_funds.established_on`
  无 PIT 身份/版本/哈希。禁止以普通档案 `valid_from` 推断
  未上市。
- DB 入口删除 NOT_LISTED 档案推断分支；纯字典入口
  `_missing_evidence_valid` 对 NOT_LISTED 直接返回 False。
  该原因保持 UNKNOWN（missing_unknown），不推测。
- 既有 R3-P1 节点断言按新语义修正（节点保留）：DISCLOSED
  档案亦不可解释；新增反例含 `established_on` 仍不可解释。

## 3. 异常解释独立前期基准

- 删除反推：`prev = current / (1 + change_pct)` 与
  `prev = unit / (1 + growth)` 自证路径全部移除。
- 新增 `_prior_price_baseline`：同主体、同来源、未复权
  （adjustment NONE）、业务日期严格早于异常日、basis A/B、
  quality PASS/WARNING、严格 `available_at < cutoff` 的
  PIT 有效前期净值/收盘价；同刻价格冲突无基准。
- 解释对象绑定前期记录身份/版本/哈希/时点/价格口径
  （`price_basis` 明示净值/收盘口径与百分比口径）；
  `_explanation_valid` 独立复算理论涨跌并核对观测价格收益
  与申报百分比对应，不信任自报 theoretical 值。
- 缺可靠基准（无前期、异源、未来可见、同刻冲突、价格与
  百分比不一致）一律保持待裁决/隔离。基金、股票、ETF
  三域均有反例；ETF 有独立前期收盘时可解释。

## 约束遵守

- 未修改 A02 六份冻结规范（6/6）、未新增迁移、未合并 main、
  未启动 B07、未扩大功能。
- CROSS_SOURCE_VERIFIED_GATE / FORMAL_RESEARCH_GATE 继续 BLOCKED。
- 既有 652 后端节点与 86 专项节点全部保留，新增 6 个
  R3-P2 反例节点（专项 92）；仅修正与新语义冲突的夹具/
  断言（前期基准记录、累计计数、NOT_LISTED 预期），理由
  已记入测试注释。
