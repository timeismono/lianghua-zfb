# D02-B-C02-R2a-R1 实施报告（RETURN_FOR_FIX 定向整改）

基线 992c5f5（741 backend / 175 Docker 节点）。本轮无新迁移，
Alembic head 0025 不变；禁 C03 正式/A03/A04/合并 main/业务库/训练。

## P0-01 fund_identity_status PIT（as_of_cutoff 必传）
- 签名改为 `fund_identity_status(db, *, fund_code, on, as_of_cutoff)`，
  省略 cutoff 直接 TypeError；`fund_open_decision` 透传**相同**
  cutoff 判定身份，历史日不得被未来补采穿越。
- 复用 D02-A 档案 PIT 选版 `fund_foundation_service.profile_as_of`：
  仅质量合格（PASS/WARNING）A/B 级、available_at **严格 < cutoff**
  的版本可见；NULL/未知/D 级无历史资格；选中版本还须覆盖 `on`
  的业务区间 [valid_from, valid_to)。当前 Quant2Fund 行存在不
  证明历史（fund_row_exists_current 仅作诊断字段）。
- 非 EVIDENCED 全部 fail-closed 带 reason：未来补采不可见、
  available==cutoff、为空/无版本、D 级、质量不合格、未生效、
  已失效、同刻冲突 CONFLICT_UNRESOLVED。naive cutoff 抛错。
- 既有 seed_fund 夹具按严格语义改为 PIT 合格档案（B 级、
  available_at=T0、PASS），节点保留。

## P0-02 候选锁定
- 全部代码/测试/脚本/文档入 Git，唯一 40 位候选 SHA；干净工作树
  （git status --porcelain 为空）跑最终单轮全量；证据包放
  ~/workspace/your_files/，不为证据包再提交改 HEAD；远端可达后
  才交付。candidate.txt / required-nodes.txt / 脚本 LF SHA256 /
  完整 diff / 新 JUnit 入证据包。

## P1-01 OriginalEvidenceStore 持久化元数据索引
- 内存 dict 改为 append-only 文件索引 `index.jsonl`（规范 JSON
  事件 + record_hash），原件先写+fsync 后追加索引+fsync；
  新实例重放索引恢复记录、修订链、审核绑定（重启重新实例化
  回归测试）。
- 异常中断恢复：撕裂的末行忽略并记 recovery_report；非末行
  损坏/篡改（record_hash 不符）拒绝加载；无索引的孤儿原件
  不可采信、复 put 同字节同身份经哈希核验后收养；原件缺失/
  篡改 verify 与 review 均拒绝。
- 重复幂等：同字节同身份去重（含重启后）；同字节异身份
  （任一身份字段不同）拒绝；复 put 声称更早 first_observed_at
  拒绝（禁倒填）；revision_of 前驱必须存在。
- 审核身份时间绑定：新增 review() 持久化 decision/reviewed_by/
  reviewed_at，available_at=max(first_observed, reviewed_at)；
  同决定重复幂等、异决定冲突拒绝、审核缺失/篡改原件拒绝。
  正式准入仍走 D01 authority_admission/注册升级批准，不自审。
- DB 迁移仅设计不执行：见
  D02-B-C02-R2A-R1-EVIDENCE-STORE-MIGRATION-DESIGN.md。

## P1-02 fund_code 统一 + 目标代码必传
- 单一规则：六位 ASCII 数字 fullmatch（is_valid_fund_code）；
  空白/尾换行/全角/非字符串一律无效，禁止 strip 规范化。
  providers.base.valid_fund_code、security_identity 5/6 位
  分类同步改为 [0-9]（\\d 会匹配全角数字）。
- fund_open_decision 的 fund_code 改为必传关键字，不再由
  policy 推断；policy_problems 增加 target_fund_code_invalid，
  select_fund_policy 对非法目标代码返回 None。反例：空白/
  尾换行/全角/不存在基金/错误政策绑定。

## 资产与 ZFB01 / Bayesian
- 387,768 属 S02.1 VM 隔离库，当前 NOT_ACCESSIBLE，不判
  ASSET_LOST。交付独立 PS5.1 业务库只读核验脚本（适配
  lianghua-s023 / lianghua-s023-review / compose.s023.local.yml /
  Alembic 0009；先发现容器与表结构再只读统计，不假定表名；
  禁启动 API/迁移/改数据/删卷/输出凭据）+ 长期数据资产管理
  设计文档。
- ZFB01 补充来源证据索引（docs/quant/zfb01/ 本分支新增）：
  官方链接/发布/核验/适用/授权/未确认逐项，支付宝开放
  UNVERIFIED，全市场与渠道池解耦，不渠道迁移、不批量采集。
- Bayesian 维持 RESEARCH_BACKLOG、权重 0（文档在
  feature/research-backlog-bayesian 分支，本轮仅报告确认，
  未开发未训练）。

## 对抗自审计（交付前）
- PIT 穿越：identity/policy/calendar 同 cutoff；available 等于
  cutoff 排除；未来补采、D 级、质量不合格、冲突、失效均有
  反例节点。
- 证据自证：索引篡改拒绝加载、孤儿原件不可采信、审核绑定
  持久化、转录/动态/第三方仍不 admissible、自填不 verified。
- 权限/门禁：未改 C01 门禁与开关；无新迁移、无业务库连接。
- Docker 挂载：新测试文件入 required nodes 与 manifest
  must-contain；脚本节点数 187 与合同测试一致。
- 空集合假通过：无版本/无基金/分母未知仍 UNKNOWN/BLOCKED。

门禁：DOCKER_ACCEPTANCE=NOT_RUN AUTHORITATIVE_CALENDAR=UNKNOWN
DATA_EVIDENCE=PARTIAL HISTORICAL_PIT=PARTIAL FUND_POLICY=PARTIAL
CROSS_SOURCE_VERIFIED=BLOCKED FORMAL_RESEARCH=BLOCKED
LIVE=BLOCKED。Docker 待独立复审后所有者 PC 执行。
