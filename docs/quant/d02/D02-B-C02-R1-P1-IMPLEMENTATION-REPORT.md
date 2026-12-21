# D02-B-C02-R1-P1 阻断修复报告

基线 7ecfb1ec573b35e20de8aad3323f2acbbd69d4f6，分支
feature/d02-b-c02-authoritative-calendar，Alembic head
0025_quant2_d02b06_quality（无新迁移）。独立复审 REJECT 后
定向修复；未进入 C03、未合并 main、未运行正式研究、未训练模型。
复审通过前不执行 PC Docker 验收（DOCKER_ACCEPTANCE=NOT_RUN）。

## P0-01 Docker 真实证据上下文

验收脚本新增 New-C02EvidenceContext：四份文档证据
（D02-B-C02-R1-EVIDENCE-INDEX.md 与 evidence/ 下 BSE/NASDAQ/NYSE
三份 txt）只能以二进制 blob 形式从锁定候选提交收集到 Git
工作树外的受控目录 c02-evidence-ctx，逐文件与 candidate
manifest SHA256 核对，文件集合精确等于四文件，只读挂载
:/accept-c02-evidence:ro 进入 pytest 容器，并纳入清理与
反向不存在验证。四文件同时进入 manifest 必含清单。
测试经显式环境变量 D02BC02_EVIDENCE_DIR 定位；Docker 模式下
变量或挂载缺失直接 fail closed，禁止回退宿主项目目录
（_evidence_dir 守卫 + 负向反例）。脚本合同测试证明四文件
均被收集、校验与挂载。

## P0-02 日期范围

- coverage_denominator：start > end（或缺失）返回
  denominator_status=UNKNOWN、expected_open_days=None、
  reason=invalid_date_range、global_quality_pass=False、
  formal_research_gate=BLOCKED，不再把反向区间算成 PROVEN/0。
- coverage_report：反向范围透传 invalid_date_range UNKNOWN，
  不解释为空分母；calendar scope 残缺（market/start/end 只给
  一部分）返回 incomplete_calendar_scope UNKNOWN，不静默忽略。
- HTTP coverage 路由：反向或残缺 calendar scope 返回 422。
- 反例覆盖服务直调、coverage_report、HTTP 路由三层。

## P1 同轮处理

1. evidence_verdict：调用方自填官方域名、字节与哈希永不
   verified。VERIFIED 必须绑定 D01 已注册 VERIFIED_OFFICIAL
   来源与数据库中已审核 VERIFIED 公告行，且市场、精确官方
   URL、公告编号、服务端 source_document_sha256 与证据一致；
   PENDING 公告、未注册来源、篡改字节均拒绝。
2. fund_open_decision：底层市场状态只取 authority_admitted
   PIT 行（authoritative_only + formal_use_allowed）；未权威
   准入行（第三方/未复核）不得判定 OPEN（亦不判定关闭），
   保持 UNKNOWN。
3. 政策字段强化：fund_code 六位绑定（判定点可传 fund_code
   核对 mismatch）、contract clause 非空白、category 合法
   枚举、version 为正整数、published_at/available_at 必须
   带时区且 published 不晚于 available、effective 区间合法。
4. register_calendar_lineage：无正式 TRADING_CALENDAR 领域
   迁移，登记一律 BLOCKED 且零写入，不再以 evidenced=True
   制造 INDEPENDENT_EVIDENCED，不污染 UNKNOWN 领域；
   dual_source_reconciliation 不再 honoured UNKNOWN 领域
   谱系的独立性（语义纠正，旧双源正向期望已改为 BLOCKED
   并在测试中记录理由，节点保留）。
5. 表述降级：R1 报告「系统接入」改为「coverage endpoint
   局部接入」，无正式研究/评分消费者真实调用链不称系统接入。

## 门禁（保持）

| 门禁 | 状态 |
|---|---|
| AUTHORITATIVE_CALENDAR | UNKNOWN |
| DATA_EVIDENCE | PARTIAL |
| HISTORICAL_PIT | PARTIAL |
| FUND_POLICY | PARTIAL |
| DOCKER_ACCEPTANCE | NOT_RUN（复审前不跑 PC Docker） |
| FORMAL_RESEARCH / CROSS_SOURCE_VERIFIED / LIVE | BLOCKED |
