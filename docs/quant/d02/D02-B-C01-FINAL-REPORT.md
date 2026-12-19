# D02-B-C01 FINAL 报告 — 研究链门禁强制执行与 Legacy 消费链收口

## 封存身份

- 仓库：`timeismono/lianghua-zfb`
- 分支：`feature/d02-b-c01-research-gate-enforcement`
- 已验收 Candidate：`a36065aa7c516b76bd3b0017ed03e5ef3382934a`
- Alembic head：`0025_quant2_d02b06_quality`（单 head，C01 无新迁移）
- 封存标签：`d02-b-c01-final`（annotated，指向仅文档的封存提交；封存提交 SHA 以标签解析为准，与 Candidate 区分）
- 基线：收口审计 `c97f62662f9ae0db70281aaadab0f57f92a9afcc`，封版 `d02-b06-final` → `016619e4a37c3da14bc3bec53e6578d841aaa5e1`

## 所有者验收证据（终端输出与哈希核验）

证据来源为所有者真实 Windows Docker PostgreSQL 终端输出与所有者哈希核验；原始日志、Manifest、JUnit 文件未入仓，开发环境未直接读取，不虚构原始日志已入仓。

- Owner Run ID：`20261219205442-935797`
- Acceptance Script LF SHA256：`0ca682a354a47d7d8b67a015c547f9ba232f2434875c04dbb20cfe34815722a8`
- Manifest SHA256：`1b0a1288b24e4fc376a2fd9cf79aa5d4d249f703f16ed7ac0cabd2923fb83469`
- JUnit SHA256：`ca31e45a90a672778e5bf36f574a77b61500a8b814f5eb96e1763d841a15462d`
- Backend Full：700/700 PASS；Specialized：42/42 PASS；Docker PostgreSQL：134/134 PASS
- Failures / Errors / Skipped：0/0/0
- Frozen Spec：6/6 PASS；Schema Contract：29/29 PASS
- Cleanup：PASS；Evidence Verification：PASS
- RESEARCH_CHAIN_ENFORCEMENT：PASS（所有者正式批准）

## 问题与整改历史

### C01（审计 G1：legacy 绕行，正式研究 BLOCKED 非代码强制）

- 统一服务层研究门禁 `research_gate_service`（规则版本 `d02-b-c01-v1`）：浏览/诊断/档案/正式分类，统一 gate payload（gate_status/eligible/reason_codes/cutoff/证据身份/规则版本）；客户端参数、布尔声明、管理员、开关、缓存均不可绕过，核心限制在服务层。
- screener/validation/factor 全部正式入口读取/建行前硬阻断；Legacy 净值表条件（nav_date≤as_of、假设 T+N、最新净值、历史排名/评分、单一 quality_status）不再构成正式资格。
- Quant/Qlib/Chronos snapshot/job/claim/process 硬阻断，后台 run_once no-op，严格 PIT（available_at 等于 cutoff 排除）。
- 历史评分/排名/置信/IC/实验/回测只返元数据+gate，标 `LEGACY_UNVERIFIED / ARCHIVED_CONDITIONAL`，旧 run_id/latest/缓存/排队/直接调用不绕行，历史行未删除。
- B06 局部截面 PASS 仅 `research_input_eligible=true`，`formal_research_eligible` 恒 false，不解除全局 BLOCKED。
- 研究写与 B01–B04 治理写统一 operator 白名单（登录+CSRF+授权+开关+门禁，白名单空 fail-closed）；普通只读浏览、持仓账务保留；前端 BLOCKED 横幅。

### R1（独立审计 REWORK：残余消费链）

- `_job_out` 只返归档元数据，evaluation/result 不再供当前模型评价消费。
- 前端 `gate.ts` 实际消费服务端门禁（未知/禁用 fail-closed），七视图 BLOCKED 时预测行/曲线/指标为空状态，旧 MAE/趋势/回撤与演示数据不再填充真实页，历史标 LEGACY_UNVERIFIED，原始净值/档案浏览保留；前端运行时测试（非仅 build）。
- `quant_validation` 仅归档元数据，成熟净值存在时评分函数实际执行次数=0。
- `_call_worker` 构造/网络/执行前门禁（直接调用 HTTP=0）；worker `/infer` 默认拒绝，compose 钉 `QUANT_FORMAL_RESEARCH_ENABLED=false`。
- GET screener configs 只读不隐式写入；`latest_experiment` 元数据投影，原始记录保留。
- PG 节点独立受控 schema + URL 白名单；脚本阶段命名/受控目录改 C01，B06 兼容与 92 回归节点保留。

### R1-P1（复审缺陷）

- Manifest 白名单双脚本（B06+C01）同纳，必含清单不删，一致性回归。
- Docker 三 env 受控证据上下文（前端/Worker/Compose）只读挂载、哈希校验、清理验证，缺失硬失败，禁止宿主机默认路径。
- 前端 `forecastNums` 未明确允许全空：中位/上下界/置信/坐标全阻断，旧 ALLOWED 不沿用，历史净值保留。
- PG 隔离实例身份全核验（主机/库/用户/实际连接/system_identifier），禁业务库与全库破坏。
- 成熟历史预测前置成立且评分/预测函数调用计数 0。

### R1-P2（最终门禁边界）

- 前端 `ForecastGateSession`：请求开始/基金/模型切换同步未知 BLOCKED 并清旧预测，AbortController+版本号+fund/model 绑定拒绝过期响应；仅当前响应 `gate_status=ALLOWED` 且 `formal_research_eligible=true` 才消费，UNKNOWN/PENDING/缺失/矛盾一律 BLOCKED；异步回归 A→B→A 延迟 ALLOWED 最终仍 BLOCKED。
- PG 失败路径：同连接先验身份再 CREATE，未验证零 DDL；CREATE 提交后才可清理，清理前复验，仅清本轮 Schema，全路径释放连接；外部 PG 须完整隔离凭据，名称模式不通过；计数模拟身份错 CREATE=0/DROP=0。

## 封存校验

封存提交仅包含本文档与收口门禁矩阵更新（RESEARCH_CHAIN_ENFORCEMENT → PASS）；未改变已验收业务源码、测试、迁移与 A02 六份冻结规范。未合并 main，未升级业务数据库，未启用默认关闭开关，未训练模型，未额外采集。

## 最终门禁

| 门禁 | 状态 |
|---|---|
| RESEARCH_CHAIN_ENFORCEMENT | PASS |
| FORMAL_RESEARCH | BLOCKED |
| CROSS_SOURCE_VERIFIED | BLOCKED |
| FACTOR_HISTORICAL_PIT | BLOCKED |
| A03_ML | BLOCKED |
| LIVE_TRADING | BLOCKED |
| AUTHORITATIVE_CALENDAR | UNKNOWN |
| DATA_COVERAGE | PARTIAL |

封存后停止，等待 C02 开发指令；不自行启动下一工作包。
