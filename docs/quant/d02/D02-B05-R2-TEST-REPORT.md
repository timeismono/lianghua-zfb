# D02-B05-R2 测试报告（开发侧证据）

实现候选 `64147dbf0815aedb26be5cf3690db32a48c05cc3`。
开发环境不能执行真实 Docker/PowerShell：
`WINDOWS_PREFLIGHT=NOT_RUN`、`DOCKER=NOT_RUN`、
`OWNER_ACCEPTANCE=BLOCKED`。嵌入式 PostgreSQL（pgserver）
结果不冒充 Docker 验收。

## 全量后端

- 原 543 节点全部保留（collect 清单 diff：删除 0，
  新增 17 个 R2 节点，清单在证据包），全量
  **560 passed / 0 failed / 0 errors / 0 skipped**
  （单次完整运行，原始日志与 JUnit XML 在证据包；
  JUnit tests=560 failures=0 errors=0 skipped=0）。
- 说明：一次全量运行因开发环境 /tmp tmpfs 被嵌入式
  PG 数据目录填满而失败，另一次因 TMPDIR 指向
  workspace 触发 platformdirs runtime 目录权限错误；
  两次均为环境问题，修正 TMPDIR/XDG_RUNTIME_DIR 后
  单次完整运行 560 全绿。失败运行不计入证据结论，
  此处如实记录。

## B05 专项

- 原 69 节点保留（cross_source 34 + contracts 11 +
  R1 24）+ R2 新增 17 节点 = **86 passed**
  （原始日志与 JUnit 在证据包）。
- Schema contract **60 项**原样保留，ORM == migration
  0024 == 真实 PostgreSQL catalog（嵌入式 PG 开发侧）
  一致；全部 SQL 模板真实 PG 执行，包括 CREATE
  DATABASE 建库/查验/删库（contracts 专项节点覆盖）。
- 六份 A02 冻结规范从锁定 Git blob 提取原始字节
  SHA256 **6/6** 与冻结记录一致（证据包
  `frozen-blob-sha256.txt`）。
- Alembic：heads 单一 `0024_quant2_d02b05_xsrc`；
  upgrade → current → check → downgrade 0023 →
  re-upgrade → current → check 隔离 SQLite 复核通过
  （证据包日志）；非空降级保护由专项节点覆盖；
  Docker PG 往返待所有者验收。
- 验收脚本 LF SHA256：
  `2f9a57b06a03a17edce17c9841447e16063664202149ce3fde63e23eee2e3ce7`
  （LF 行尾，0 CRLF）；必需节点 86，manifest 与
  preflight 清单含 R2 测试文件。

## R2 新增覆盖（17 节点）

因子次级 prev 记录晚于 cutoff/绑定缺失/版本哈希错配
fail-closed；公司行为聚合每事件绑定与第二事件篡改；
manifest 缺失/版本/basis/quality 错配；伪造替代绑定
不完整不改变旧状态；谱系证明绑定与同刻冲突全部
版本；治理/覆盖排除无效证据；旧 v2 重建与历史混入
当前 B04 fail-closed；公司行为 ex-date A→B、B→A、
取消、同刻冲突、子类型/币种/公告语义口径；B04 当前
FAIL 不改写历史、历史/当前 FAIL 分别阻断、300750
FAIL 与容差保留、B04 同刻冲突 fail-closed；脚本
节点/contract/manifest 引用。
