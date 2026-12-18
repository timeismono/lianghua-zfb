# D02-B05-R3 测试报告（开发侧证据）

实现候选 `6f66005ad628e056cc103b2b41f4a33ef9720a28`。
开发环境不能执行真实 Docker/PowerShell：
`WINDOWS_PREFLIGHT=NOT_RUN`、`DOCKER=NOT_RUN`、
`OWNER_ACCEPTANCE=BLOCKED`。嵌入式 PostgreSQL（pgserver）
结果不冒充 Docker 验收。

## 全量后端

- R2 原 560 节点全部保留（collect 清单 diff：删除 0，
  新增 6 个 R3 节点，清单在证据包），全量
  **566 passed / 0 failed / 0 errors / 0 skipped**
  （单次完整运行，原始日志与 JUnit XML 在证据包；
  JUnit tests=566 failures=0 errors=0 skipped=0）。
- 说明：一次全量运行因开发环境 TMPDIR/XDG_RUNTIME_DIR
  指向组可写目录，platformdirs 拒绝 runtime 目录，
  嵌入式 PG 节点 14 failed / 12 errors；该运行为环境
  问题，原始日志与 JUnit 以 `*-env-failure.*` 保留在
  证据包，不计入结论。修正为 0700 私有目录后单次
  完整运行 566 全绿。

## B05 专项

- 原 86 节点保留（cross_source 34 + contracts 11 +
  R1 24 + R2 17）+ R3 新增 6 节点 = **92 passed**
  （原始日志与 JUnit 在证据包）。
- Schema contract **60 项**原样保留，ORM == migration
  0024 == 真实 PostgreSQL catalog（嵌入式 PG 开发侧）
  一致；全部 SQL 模板真实 PG 执行，包括 CREATE
  DATABASE 建库/查验/删库（contracts 专项节点覆盖）。
- 六份 A02 冻结规范从锁定 Git blob
  （`c7f2353d4ef435a2643aef64a2531d5a0067b6e5`）提取
  原始字节 SHA256 **6/6** 与冻结记录一致（证据包
  `frozen-blob-sha256.txt`）。
- Alembic：heads 单一 `0024_quant2_d02b05_xsrc`；
  upgrade → current → check → downgrade 0023 →
  re-upgrade → current → check 隔离 SQLite 复核通过
  （证据包日志）；非空降级保护由专项节点覆盖；
  Docker PG 往返待所有者验收。
- 验收脚本 LF SHA256：
  `d1d13a8e03beed3f49c6b29f3b49de9c822d9a74f9a11dbc4b27db25da539741`
  （LF 行尾，0 CRLF）；必需节点 92，manifest 与
  preflight 清单含 R3 测试文件。

## R3 新增覆盖（6 节点）

- 不同明确事件 ID、相同公告日期与子类型、不同除息
  日期：两个事件均存续，各除息日独立 VERIFIED，
  聚合不失真。
- 不同明确事件 ID、相同公告日期、子类型及除息日期
  （派生 `source_record_id` 亦相同）：不遗漏任何事件，
  聚合求和，两侧事件与绑定角色齐全。
- 无明确身份事件不能成为连接两个不同明确事件身份的
  桥梁：三组独立，未标识行标记
  `UNIDENTIFIED_BRIDGE_BETWEEN_EXPLICIT_IDS`，结果不可
  VERIFIED，证据绑定校验通过。
- 明确同一事件 A→B→A 修订：各历史 cutoff 可见性与
  聚合正确复现，旧日期修订生效后不再参与，
  `DATE_CHANGED` 状态保留。
- 缺少可靠身份且存在弱键歧义：记录保持独立并标记
  `WEAK_IDENTITY_AMBIGUITY`，金额一致仍禁止 VERIFIED
  （`UNRESOLVED`），歧义证明绑定进 manifest。
- 无效 `logical_event_id`（空/空白/非字符串/None）
  入库拒绝，不静默降级弱匹配。

R2 的 A→B、 B→A、取消修订与历史 cutoff 测试保留，
修订事件补明确身份 `evt-600519-2025-annual`。
