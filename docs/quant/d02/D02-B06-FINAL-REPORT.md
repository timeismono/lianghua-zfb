# D02-B06 FINAL — 数据质量门禁与覆盖率治理技术封版

- 日期：2026-12-19。状态：**技术封版**（工程验收 PASS；不等于真实数据质量验收，
  不解除正式研究/模型消费/实盘阻塞）。
- Repository `timeismono/lianghua-zfb`，分支 `feature/d02-b06-data-quality-governance`。
- 实际验收 Candidate `0968e3c37ce0d1961ad076d54dfb91389ed16ed1`
  （封版前远程 ls-remote 核对一致；封版提交为其子提交，仅新增本文档，
  两者 SHA 明确区分，见文末）。
- Alembic head `0025_quant2_d02b06_quality`（单 head）。
- 所有者真实 Windows Docker PostgreSQL：Run `20261219170234-991608`，PASS；
  Owner Acceptance PASS；exit code 0；专项 92/92，唯一节点 92，F/E/S=0/0/0；
  Schema Contract 29/29；Frozen Spec 6/6；Manifest/JUnit Integrity PASS；
  Candidate/Script Integrity PASS；Idle in Transaction 0；隔离资源清理 PASS。
- Backend 全量开发侧 658/658。
- Manifest SHA256 `a360ff5a147c29fc8306f7e6b98cb01b53eee87d8a556d779001d741bdcb9cf9`；
  JUnit SHA256 `4e02b2557bb39d740cb6a3b451efe224423bf5973a7d9c8960aea5ba69ba3c2c`；
  验收脚本 LF SHA256 `ce8bb636fcae114f1f77124ac76be48c6b339a5c96caf954499625c406ec2e9b`。
- 以上验收依据为所有者终端输出；原始日志/Manifest/JUnit 文件未由开发环境
  直接读取，不伪造、不补写。

## 实现范围

- 六类质量检查：缺失、异常、过期、重复、未来数据泄漏、历史回填，
  统一有效性判定（`evaluate_records`）供检查与覆盖率同规则/同配置/
  同 cutoff/同 input_hash 消费；原始/版本/逻辑/PIT 可见/选中/合格
  分离计数，空域与分母不可证不宣称 PASS。
- 版本化质量规则注册/选择/审计、幂等运行、append-only 裁决
  （裁决恒不能授予正式研究资格）、七域覆盖报告、历史时点质量查询；
  问题复用既有 `quant2_data_quality`，不建第二套质量系统。
- PIT 治理：census/pit/section 三模式分离，先严格 `available_at < cutoff`
  选版；未来版本存在不构成泄漏、实际进入截面整批失败；截面审计绑定
  真实记录 ID+版本，FAIL 时 `research_input_eligible=false`、ids 为空。
- 跨源证据复用 B05 封版完整校验（绑定/版本/哈希/等级/PIT/谱系/
  B04 证明/manifest/supersedes/governance 时点），状态字符串不自授有效；
  VERIFIED_CURRENT 与 VERIFIED_HISTORICAL_PIT 分别统计。
- 异常/缺失解释须真实 PIT 有效证据（D01 日历、dividends_pit、
  events_pit、真实失败采集记录等），布尔/自由文本/子串匹配不解除；
  未解释异常按 A02 F.1 隔离待裁决。
- API 双开关默认关，读登录，写操作员白名单+CSRF；无交易能力。
- 永久工程门禁继承：SCHEMA_CONTRACT、SQL_EXECUTION_CONSISTENCY、
  FROZEN_BINARY_INTEGRITY、WINDOWS_PREFLIGHT、EVIDENCE_AND_CLEANUP，
  及 Docker env 挂载路径、缺失硬 FAIL、禁 fallback/skip/xfail。

## 历史问题与整改（R0–R3-P2，全部保留）

- R0 `cbe52bc`：首版六类检查+覆盖治理（597/31）；独立审计 REWORK_REQUIRED，
  禁止进入 Docker 验收。
- R1 `a365218`：脚本 B05 残留文件名、统一有效性口径、PIT/泄漏分离、
  input_hash 全覆盖、案例 H 去重、零价数值安全及 P1 十一项（617/51）。
- R2 `dcf4a5d`：恢复 B05 完整证据校验、PIT 有效性统一、公司行为身份、
  过期不受无效记录影响、规则配置统一消费（631/65）；复审 PARTIAL。
- R3 `753b351`：证据聚合一致性、Census/PIT 分离、截面审计闭环、
  真实异常解释证据、确定性与审计完整性（642/76，单次完整后端零失败）。
- R3-P1 `ad4af3f`：截面门禁 status/batch_failed/eligible 一致性
  （未申报 CURRENT 不阻断合法历史截面）、证据语义及有效版本验证（652/86）。
- R3-P2 `0968e3c`：截面 PIT 历史上下文防缩小申报绕检、NOT_LISTED
  关闭弱推断（无独立上市证据保持 UNKNOWN）、异常验证独立前期基准
  防反推自证（658/92）；所有者 Docker 验收 PASS 后封版。

## 已知限制与保留门禁

- CROSS_SOURCE_VERIFIED_GATE = BLOCKED（真实 VERIFIED 样本仍为 0）。
- FORMAL_RESEARCH_GATE = BLOCKED（未验证数据不进 Qlib/Chronos 正式研究）。
- DATA_COVERAGE = PARTIAL（七域分母多为 UNKNOWN 如实标记；
  商品合约 MISSING、行业指数 BLOCKED、历史成分 PARTIAL，未扩范围）。
- AUTHORITATIVE_CALENDAR_GATE = UNKNOWN。
- LIVE_TRADING = BLOCKED（无实盘/自动交易/投资建议能力）。
- 未合并 main；业务数据库未升级 0025；默认关闭开关未启用；
  未开展大规模数据采集；A02 六份冻结规范未修改。

## 封版结论

负责人已正式验收并批准 D02-B06 技术封版。封版提交仅新增本文档，
父提交等于验收 Candidate；annotated tag `d02-b06-final` 指向封版提交。
暂不启动新阶段工程，等待负责人确认。
