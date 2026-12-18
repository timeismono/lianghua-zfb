# D02-B04 FINAL 验收报告（正式技术封版）

## 封版基线

- 已验收 R3 Candidate: `e8d6c341fed68d046ce6237d4d4ed19566968b71`
  （封版前经远程 `fetch` + `ls-remote` 核对，远程分支
  `feature/d02-b04-corporate-action-foundation` HEAD 与 Candidate
  逐字一致；封版前远程/本地均无 `d02-b04-final` tag、无
  `feature/d02-b05-cross-source-governance` 分支）
- 分支: `feature/d02-b04-corporate-action-foundation`
- Alembic Head: `0023_quant2_d02b04_corp_action`（单 head，
  封版不新增、不修改既有迁移）
- Backend: 474 passed（开发侧证据，见
  D02-B04-R3-TEST-REPORT.md；LOCAL_EVIDENCE = PASS）
- A02 冻结六文件: Git blob 原始字节 SHA256 6/6（封版时以
  `git cat-file blob <candidate>:docs/quant/s02-4/<file>` 重算，
  与 docs/quant/s02-4/A02-FREEZE-RECORD.md 逐一全等；工作树
  CRLF 副本不作原始字节判据，见 R3 机制）
- 验收脚本 LF SHA256（开发侧自候选 blob 重算，与所有者报告
  一致）:
  `9d7eb005ff903544d05f4bf0ae5b4e40fdf7136d743e6641cb69fcebb636cc6d`

## 所有者真实 Docker PostgreSQL 验收（所有者终端报告固化）

- 环境: Windows PowerShell + Docker PostgreSQL（隔离）
- Owner Run: `20261218231637-306633`
- Docker PostgreSQL 专项: 48/48 通过
- 数据库结构契约: 37/37 通过
- 冻结规范 Git blob 原始 SHA256: 6/6
- JUnit failures/errors/skips: 0/0/0
- Manifest/JUnit Integrity: PASS
- Manifest SHA256:
  `87b9c45461c5d9ae9cb3eca8b6e7830fd20223d901c2ce542b46cc3b3d301981`
- 验收脚本 LF SHA256:
  `9d7eb005ff903544d05f4bf0ae5b4e40fdf7136d743e6641cb69fcebb636cc6d`
- PostgreSQL `idle in transaction` 连接数: 0
- 隔离资源及 frozen-ctx 清理: 通过（清理后验证不存在）
- 退出码: 0
- 最终标记: `D02-B04-R3 EVIDENCE VERIFICATION: PASS`
- DOCKER_POSTGRESQL = PASS；OWNER_ACCEPTANCE = PASS
  （负责人 2026-12-18 正式批准 D02-B04 技术封版）

证据来源说明：上列 Docker/Owner 结果为**所有者终端报告**固化；
所有者原始日志/Manifest/JUnit 文件尚未归档至本仓库（状态：
**所有者终端报告，未归档原始文件**），本报告仅固化其 Run ID、
计数与哈希，不伪造、不补写原始日志内容。开发侧原始证据
（Backend 474、冻结 blob 哈希 6/6、脚本哈希、远程 SHA 核对）
来自开发环境实测，与所有者证据分开标注，不互相替代；开发侧
嵌入式 PostgreSQL 结果不冒充 Docker 验收。

## 保留的三次失败记录（不删除、不掩盖、不篡改）

1. **B04 初版验收脚本错误引用索引**（候选 `ea642a7`，Owner
   Run `20261218180223-734325`）：脚本断言不存在的索引
   `ix_q2_factor_verify_identity`（实为 CHECK 约束
   `ck_q2_factor_verify_identity`；ORM 与迁移 0023 一致、无
   缺失索引），验收 FAIL、退出码 1。详见
   D02-B04-R1-ROOT-CAUSE-REPORT.md。
2. **R1 PowerShell 实际 SQL 的 GROUP BY 聚合错误**（R1 候选
   `e98739d`，Owner Run `20261218214323-412607`）：索引契约
   查询将整行拼接为单列后用位置 `group by 1,2,3,5,6`，位置 1
   含 `string_agg` 聚合，PostgreSQL 报
   `aggregate functions are not allowed in GROUP BY`。详见
   D02-B04-R2-IMPLEMENTATION-REPORT.md。
3. **R2 Windows CRLF 转换致冻结规范原始字节哈希不一致**
   （R2 候选 `3d6f0b2`，Owner Run `20261218222059-221296`）：
   所有者 `core.autocrlf=true`，六冻结文件 i/lf w/crlf，脚本
   挂载工作树目录，原始字节哈希 0/6（LF 规范化 6/6、
   CRLF_ONLY_DIFFERENCE 6/6、CONTENT_MISMATCH 0/6），
   `test_b04_frozen_spec_unchanged` 失败。详见
   D02-B04-R3-IMPLEMENTATION-REPORT.md 与
   D02-B04-R3-FROZEN-INTEGRITY-REPORT.md。

## R1/R2/R3 根因、修复机制与回归测试（固化）

### R1：模式契约一致性
- 根因: 验收脚本对象清单手工维护、按对称性臆增，未与 ORM/
  迁移对账；无任何测试解析脚本的数据库对象断言，错误只在
  所有者 Docker 运行中暴露。
- 修复机制: 删除错误索引断言（不建无设计依据的冗余索引）；
  脚本内嵌统一 `$script:SchemaContract` 37 条（2 TABLE、
  2 PK、17 INDEX 含列序/唯一性/btree、12 CHECK、
  2 FKCOUNT=0、2 UNIQUECOUNT=0），逐条对真实 PostgreSQL
  系统目录核验 schema/表/名/类型/列序，CHECK 永不能冒充
  INDEX；`ck_q2_factor_verify_identity` 以 CHECK 保留核验。
- 回归测试: `test_quant2_d02b04_r1_schema_contract.py`
  （9 节点）解析脚本契约并与 ORM 元数据、迁移 0023（AST）、
  真实 PostgreSQL 目录对账，含复现所有者失败形态的负向测试。

### R2：验收 SQL 逐字执行
- 根因: 开发侧验证的是功能相似但文本不同的 SQL（分列选择时
  位置 GROUP BY 合法），从未执行所有者实际运行的拼接单列
  SQL，文本分歧导致失败，与所有者 Docker 环境无关。
- 修复机制: `index_exact` 改显式列名 GROUP BY；脚本全部
  PostgreSQL SQL 收敛为单一 `$script:SqlTemplates` 表
  （9 模板），调用点仅以 `Get-Sql` 替换 `__TOKEN__`，
  未知模板/未替换 token 抛错，无内联 SQL 残留。
- 回归测试: `test_quant2_d02b04_r2_sql_contract.py`（4 节点，
  必需节点 37→41）：模板为唯一来源、无位置 GROUP BY、无模板
  外内联 SQL；所有者原始错误 SQL 在真实 PostgreSQL 上仍复现
  同一错误；每个模板自脚本提取、按 `Get-Sql` 方式填充后在
  真实 PostgreSQL 逐字执行并与 PowerShell 期望值比对（含
  37 条结构契约）。

### R3：跨平台冻结规范完整性
- 根因: 验收脚本将工作树 `docs/quant/s02-4` 挂载入测试容器，
  原始字节冻结测试哈希到 CRLF 工作树字节；冻结内容本身未变
  （blob 原始哈希 6/6、内容不一致 0/6）。
- 修复机制: `$script:FrozenSpec` 契约（六文件/仓库路径/冻结
  记录原始 SHA256）；六文件入候选 Manifest 白名单与必含清单
  且 Manifest 哈希须等于冻结原始哈希；`New-FrozenContext`
  以二进制安全 `git cat-file blob <ExpectedGitSha>:<path>`
  （stdout BaseStream.CopyTo，无 PS 5.1 文本重定向）将锁定
  提交 blob 提取至工作树外的 frozen-ctx 受控目录；三方一致
  （冻结记录原始哈希 == Manifest 哈希 == 受控副本原始哈希，
  6/6，受控目录恰六文件）；工作树副本单独核验 LF 规范化
  哈希等于冻结哈希（仅已证 CRLF 转换可不同，内容差异阻断）；
  仅受控目录只读挂载（`:/accept-frozen:ro`），工作树永不
  挂载，Manifest 只读挂载；frozen-ctx 入清理清单并验证
  不存在，清理失败阻断 PASS；预检阶段（建任何 Docker 资源
  前）即执行提取/核验。冻结文件、期望哈希与原冻结测试未改，
  无哈希放宽、无跳过、无断言弱化。
- 回归测试: `test_quant2_d02b04_r3_frozen_integrity.py`
  （7 节点，必需节点 41→48）：契约/机制、blob 提取原始 6/6、
  LF/CRLF 工作树接受、内容篡改（追加/CRLF+篡改/字节翻转）
  阻断、blob/哈希不一致与文件/blob 缺失阻断、Manifest 与
  受控副本一致性（含篡改 Manifest 检出）、清理失败阻断 PASS。

三轮修复均未改业务实现、ORM、迁移、PIT 逻辑与任何数据门禁
（R1/R2/R3 仅验收脚本+测试+文档）；封版提交进一步仅含文档/
验收证据，业务源码、迁移与测试与已验收 Candidate 完全一致
（diff 逐文件核对见封版提交）。

## 保留限制（不因封版升级或解除）

- DATA_COVERAGE = PARTIAL（3 样本证券 600519/000001/300750
  探针级，非全市场、非全历史治理采集；官方公告原件未绑定；
  配股/拆股/缩股样本未证实；北交所/退市覆盖未证实）
- CROSS_SOURCE_VERIFIED = BLOCKED（巨潮/新浪差异实证：
  舍入、特别分红单列、时滞；BaoStock 连接重置、东财未接）
- AUTHORITATIVE_CALENDAR = UNKNOWN（除权日是否交易日未以
  权威日历核验）
- CORPORATE_ACTION = PARTIAL（八类事件模型+三样本；二级
  聚合、无官方原件）
- FACTOR_CONVENTION / FACTOR_EVENT_MAPPING /
  FACTOR_NUMERIC = PARTIAL（600519/000001 当前语义数值精确
  PASS；300750 相对偏差 2.34e-5 未决，不降标、不调容差掩盖）
- FACTOR_HISTORICAL_PIT = BLOCKED（补采 first-observed，
  历史可知/修订完整性未证；source_authenticity /
  historical_availability / revision_completeness = UNKNOWN；
  formal_research_eligible=false）
- FORMAL_RESEARCH = BLOCKED（未验证数据不得进入正式研究，
  Qlib/Chronos 不得消费未验证数据）
- 不批准合并 main、不批准大规模采集、不批准业务库升级、
  不批准实盘/自动下单。

## 封版决定

负责人正式批准 D02-B04 技术封版。**工程验收通过 ≠ 真实数据
质量验收通过**；技术封版仅确认工程与验收基线，不等于公司
行为/因子语义、覆盖、跨源或预测能力通过，不扩大研究许可。
创建 annotated tag `d02-b04-final` 指向封版文档提交并推送
（不覆盖、不强推）；自封版提交创建分支
`feature/d02-b05-cross-source-governance` 并推送，D02-B05
实施在该分支独立进行。不合并 main、不动业务库、不改既有
迁移。
