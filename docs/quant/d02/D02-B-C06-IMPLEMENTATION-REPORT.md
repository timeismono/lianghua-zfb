# D02-B-C06 公司行为官方原件登记/准入框架实施报告

状态：工程实施完成，待所有者 PC Docker/PS5.1 验收（本轮 NOT_RUN，
由父级统一安排）与所有者最终验收。正式研究继续 BLOCKED、权重 0；
不自审、不自授 VERIFIED、不自授 admissible。main `a0da1a2` 不动，
业务库 0011 不写不升级（0031 仅隔离库迁移）。

## 设计

复用而非重造：`OriginalEvidenceStore` 为日历域文件存储（场所市场、
覆盖区间），C06 复用其原语——四类证据类型
（ORIGINAL_DOCUMENT / STRUCTURED_TRANSCRIPTION /
DYNAMIC_PAGE_SNAPSHOT / THIRD_PARTY_REFERENCE）、
`AuthenticatedPrincipal`、主体规范化、受信服务端时钟——并在 DB
新建绑定表与 B04 事件版本相邻持久化。原件字节不入 DB，只存
服务端计算 SHA256 与长度。

新表 `quant2_corp_action_evidence_bindings`（Alembic
`0031_quant2_c06_corp_ev`，revision id 23 字符 ≤32）：

- 绑定：`corp_action_version_id` FK（RESTRICT）+ 事件
  `source_record_id`/`raw_payload_hash` 快照，事件修订漂移可检；
  security/market/code 由事件派生，不接受调用方自报。
- 公告编号：ORIGINAL_DOCUMENT 必填；来源机构注册表
  SSE/SZSE/BSE/CNINFO（巨潮）按市场限定，机构名须与注册表一致；
  URL 仅 HTTPS + 精确域名白名单（sse.com.cn / szse.cn / bse.cn /
  cninfo.com.cn 及 www），拒绝仿冒子域、userinfo、http。
- 哈希：带字节登记由服务端计算 SHA256，声明哈希不一致 =
  篡改拒绝；仅哈希登记保持 PENDING 且
  `UNVERIFIED_HASH_STRING_ONLY`，审核 VERIFIED 必须复呈字节且
  哈希/长度匹配。哈希字符串本身不证明原件真实性。
- 时刻：`first_observed_at`/`reviewed_at` 仅受信服务端时钟；
  调用方声明观察时刻存 `claimed_first_observed_at` 审计用，
  永不倒填；`published_at` 须带证据、不得未来、不得晚于首观，
  动态页快照发布时间恒 UNKNOWN（NULL）。
- 审核状态机：PENDING → VERIFIED/REJECTED，审核人须
  AuthenticatedPrincipal + reviewer 角色且规范化后 ≠ 提交人
  （大小写/空格变体不能自审）；同人同决定重复幂等，异决定冲突；
  REJECTED 终态。`available_at` 未审核恒 NULL，VERIFIED 后
  = max(first_observed_at, reviewed_at)；PIT 严格
  available_at < cutoff 且每绑定链只取可见最高版本。
- 转录/第三方：`official_source_bound` 恒 False，借用官方机构
  代码/名称登记直接拒绝，审核通过也不升级官方。
- 准入：`admissible`/`formal_research_eligible` DB CHECK 锁死
  False；VERIFIED 仅记录异人审核，AUTHORITY_ADMITTED 恒 False，
  准入须未来 D01 式正式流程（本轮不存在，不自授）。
- 版本链：payload 不可变，相同重登记幂等（created=False）；
  变更须 `revision_of_id` 指向当前最新版，A→B→A 保留 3 行，
  分叉拒绝；并发冲突转义为可重试错误。读出时复验元数据，
  直写 SQL 伪造行不读回为 official-bound。
- 开关 `quant2_corp_action_evidence_enabled` 默认关；API 读登录，
  写登录+CSRF+operator 白名单（空=无人 fail-closed），审核另须
  `corp_action_reviewer_usernames` 白名单（空=无人）。

API（QUANT2 主开关关 404）：
`GET /quant2/corporate-action/c06/status`（登录，关时 BLOCKED）、
`GET .../c06/bindings/{security_id}?cutoff=`、
`POST .../c06/bindings`、`POST .../c06/bindings/{id}/review`
（字节以 base64 传输，服务端哈希）。

## 三样本（只登记框架与已知状态）

官方原件本轮未取得（B04 为二级聚合），不伪造公告编号/哈希，
不 seed 任何行：

| 样本 | 事件（B04 已知） | 数值 | 官方原件 | 准入 |
|---|---|---|---|---|
| CN_SH:600519 | 2026-06-26 除息 10派280.2423，公告 2026-06-22 | PASS 3.9e-12 | PENDING（编号/哈希 None） | BLOCKED |
| CN_SZ:000001 | 2026-09-24 除息 10派2.49，公告 2026-09-17 | PASS 2.7e-13 | PENDING（编号/哈希 None） | BLOCKED |
| CN_SZ:300750 | 2026-08-10 除息 10派14.11，公告 2026-08-04 | FAIL 2.34e-5 保留，容差不放宽 | PENDING（编号/哈希 None） | BLOCKED |

300750 归因仍未决（隐含 D≈1.402 vs 公告 1.411）；原件绑定框架
就绪后，取得巨潮/深交所原件并异人审核才能推进归因，本轮不下结论。

## 测试

新增 `test_quant2_c06_corp_action_evidence.py` 14 节点：开关默认关
+三样本 PENDING/BLOCKED、官方绑定登记、篡改哈希（登记/审核）、
域名白名单精确、自审/角色分离、未审核 available None +
VERIFIED max + 严格 PIT、转录不升级、幂等 + A→B→A、仅哈希待审、
REJECTED 终态/冲突、时刻与类型契约、DB CHECK 锁死、迁移
0031 往返 + 非空降级阻断、API 门禁（401/开关/operator 空名单/
CSRF/reviewer 空名单/自审 422）。

Docker 必测集 284 → 298（+14 C06），脚本 ExpectedHead 更新为
0031、manifest 必含清单同步新迁移/服务/测试；既有 head/计数断言
同步更新。Docker/PS5.1 本轮 NOT_RUN，待父级在所有者 PC 执行。

本地真实结果（VM venv，SQLite）：C06 专项 14 passed；相关集
（C06+B04+S10+C07/C08）59 passed；`alembic check` 无漂移。
全量 backend 首跑 894 passed / 16 failed / 7 errors，其中 3 个
失败为本轮 head 变更的计数断言遗漏（b05/b06/r5
`heads.count(...)`），已同步 0031 并逐个复跑通过；其余 13 failed
+ 7 errors 为既存/环境项，与本轮无关：300750 既存 2 失败保留
（numeric FAIL 本身正确，断言取 `dimensions` KeyError）、
pgserver initdb 在 VM 失败的 PG 目录/约束类、test_p01 与 S09
sim 路由的既存冲突、b5b6 B7 文档 NOT_RUN 字面断言过期。
其后两次全量复跑因 /tmp tmpfs 写满与 TMPDIR 权限导致 PG 类
失败增多（885/20/12），属环境退化非代码回归，如实保留不掩盖。

## 未解决 / 需决策

1. 三样本官方原件实际取得（巨潮/交易所下载授权与限流口径）与
   异人审核人选——取得前样本恒 PENDING，300750 归因不推进。
2. D01 式准入流程（AUTHORITY_ADMITTED）对公司行为域的定义与
   批准——批准前 admissible 恒 False，正式研究 BLOCKED 不变。
3. 原件字节长期存储位置（本轮不入 DB、不落文件存储）与
   独立锚定/签名（完整性仍 PARTIAL，与 OriginalEvidenceStore
   同级诚实口径）。
4. 业务库升级 0011→0031 须备份+隔离演练+所有者批准（未授权）。

## PC 实机验收归档（2026-12-25）

- 候选 `29bad892081e51439db4bda6c5e7036c76ac5a63`（c42abe6 + W1 entry ExpectedHead 同步 0031 修复，入口脚本此前仍锁 0030，验收前自查发现并修复，未改参数凑过）。
- 独立 clone `C:\Users\Public\lianghua-c06-review`（bundle 传输），未在业务 Compose 目录 checkout；业务库 0011 未连接未写；Docker Desktop 当时未运行，由验收脚本启动后等待就绪（29.10.1），MuMu/Lumivance 进程未触碰。
- W1 entry PASS（SelfTest 34/34、静态 52/52）；Docker PostgreSQL ACCEPTANCE_PASS，JUnit 298 tests / 0 failures / 0 errors / 0 skipped，隔离清理 PASS。Run `20261225123428-266635`，manifest SHA256 `3b1a990317d042f1c90ad1322621785a7cff43d2c5a400b47aced6129b2dd7d8`。
- 门禁不变：三样本原件 PENDING、admissible 恒 False、正式研究 BLOCKED、权重 0；工程验收 PASS 不等于数据/准入通过。
