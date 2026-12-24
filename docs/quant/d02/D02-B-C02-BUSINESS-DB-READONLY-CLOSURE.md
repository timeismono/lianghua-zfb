# D02-B-C02 真实业务数据库只读核验与验收闭环

状态：**C02 最终验收未通过（待真实业务库证据）**。
本文件为文档提交，不替换已验收候选身份；业务代码、
迁移、main 均未改动。

## 1. 候选与已有验收证据核对（2026-12-24 开发侧核验）

| 项 | 核对结果 |
|---|---|
| 分支 | `feature/d02-b-c02-authoritative-calendar` |
| 本地 HEAD | `1481539c2ae692a7015e5086f297689dfd76f9e1`，工作区干净 |
| 远程分支 | ls-remote = `1481539c2ae692a7015e5086f297689dfd76f9e1`，与候选一致 |
| main | `a0da1a2d8326a97aeed508658a9fed4c7d2b56e2`，未动 |
| Alembic head（候选） | `0025_quant2_d02b06_quality`（业务库历史版本另行实测，不以此推断） |
| Business-DB-Verify 脚本 LF SHA256 | `9b15fc71869e34907432f3e36d75a352526618d226be00c0462056892e8a6d84`（git blob 与工作区一致） |
| SelfTest LF SHA256 | `73ade4cd7810a98b5f28f6ad3475e5ee87cf714d35afa6aa08031049c0919f39` |
| Docker 验收脚本 LF SHA256 | `43251e0c9580b78efa7eff2349571ce9e56cd4c64083345543c30abe938bf1ab` |
| 入口脚本 LF SHA256 | `0682965191ae7070b68a201ebf8bb272269c9d6f1ac4818ab29203a105576ff9` |

所有者实测回报（Windows PS5.1 + Docker Desktop，开发环境
未直接读取原始文件，哈希为所有者提供、待原始文件归档复核）：

- W1 动态自测 27/27 PASS，静态 51/51 PASS，
  `W1_ENTRY_PASS`，退出码 0；
- Docker PostgreSQL 预检 PASS，
  `D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`，退出码 0；
- JUnit 217 tests / 0 failures / 0 errors / 0 skipped，
  JUnit SHA256
  `a430a0740cbd17b9d384f251d8aeb4befc3cd95373acb785d580321761cf3a2d`；
- Manifest SHA256
  `f3c561bf33f589f2248909ad40a44131b89513833769f05bc41ebf592f6fed72`
  核验一致；隔离容器/卷/网络/镜像/临时凭据/构建上下文
  清理验证通过。

隔离 PostgreSQL 验收通过 ≠ 真实业务数据库验收通过。

## 2. 真实业务库只读核验（待所有者执行，NOT_RUN）

复用现有脚本
`docs/quant/d02/D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1`，
不重开发 W1/Docker 逻辑。脚本合同：

- 容器身份锁定：Compose 标签 project=`lianghua-s023`、
  service=`db`、working_dir 标签与 ProjectDir 精确一致，
  无单容器 fallback，镜像名不作身份依据；多候选/标签
  缺失/目录不符明确失败；
- 数据库身份回读：`current_database()`/`current_user`
  与预期 `private_fund_manager`/`pfm` 比对（历史信息，
  实测确认，不作结论预设）；
- Schema 发现：先查 information_schema 实际表/列，
  再计数 `quant2_funds`/`quant2_fund_nav`/
  `quant2_fund_holdings`/`quant2_news_items`/
  `quant2_news_entity_links`（存在才计数），
  Alembic 实际版本与历史 `0009_quant2_s023` 比对，
  不符输出 VERSION_MISMATCH 与真实值，不迁移不改写；
- 只读保护：三段 SQL 均 `BEGIN TRANSACTION READ ONLY`
  + `SET LOCAL statement_timeout`（30s/30s/60s）
  + `ROLLBACK`，psql `ON_ERROR_STOP=1`，SQL 经 UTF-8
  stdin，凭据不读不打印（不读 .env、不 dump compose）；
- 不启动任何服务（API 启动自动迁移，禁止），不停止/
  重建/清理业务容器与卷；
- 终态唯一输出 `BUSINESS_DB_AUDIT_STATUS=`，退出码
  0 仅 `VERIFIED_READONLY`，其余
  （NOT_ACCESSIBLE / IDENTITY_MISMATCH / VERSION_MISMATCH /
  SCHEMA_MISMATCH / QUERY_FAILED / PARTIAL）退出码 2；
- 日志：`%LOCALAPPDATA%\lianghua-asset-verify\business-db-readonly-<时间>-<GUID>.log`，
  GUID 唯一名，只追加不覆盖旧日志。

脚本未覆盖（如实标记 NOT_RUN，不得以本脚本结果推断）：
`available_at`/PIT 时间字段核验、C02 日历合同在业务库
的实际适用、基金/净值逐行质量。待业务库身份与资产
现状实测后另行设计只读查询，不在本轮扩围。

387,768 条历史净值属 S02.1 VM 隔离库记录，当前存续
`NOT_ACCESSIBLE`，不判 ASSET_LOST，不要求当前业务库
满足该数量；脚本日志含此注记。

### 前置条件

1. Docker Desktop 已运行，业务 db 容器已在运行
   （脚本不启动服务；容器停止将得 NOT_ACCESSIBLE，
   不要为核验而 `docker compose up` 业务栈、尤其不要
   启动 api）；
2. 工作目录 `C:\Users\曹天赐\lianghua-s023-review`
   工作区干净（有未提交修改先停，不要覆盖）；
3. 在已验收候选 `1481539c...` 上运行（下方命令块
   先核 HEAD，不符即停）。

### 可复制执行（PS5.1，整块粘贴，首败停）

```powershell
Set-Location 'C:\Users\曹天赐\lianghua-s023-review'
git status --porcelain
git rev-parse HEAD
```

预期：`git status` 无输出；HEAD =
`1481539c2ae692a7015e5086f297689dfd76f9e1`。
任一不符立即停止并回传输出，不要 checkout 覆盖、
不要 reset。两项都符后执行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\docs\quant\d02\D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1 -ProjectDir 'C:\Users\曹天赐\lianghua-s023-review' -ComposeProject 'lianghua-s023' -ComposeService 'db' -ExpectedDatabase 'private_fund_manager' -ExpectedUser 'pfm' -ExpectedAlembic '0009_quant2_s023'
$LASTEXITCODE
```

### 预期输出与停止条件

- 成功：末尾 `BUSINESS_DB_AUDIT_STATUS=VERIFIED_READONLY`，
  `$LASTEXITCODE` 为 0，日志含 IDENTITY/表列清单/
  ALEMBIC/COUNT 行与 `log=` 路径；
- 任一非 VERIFIED_READONLY 状态、退出码 2：立即停止，
  不要改参数重试制造通过，不要迁移/升级/启动服务，
  原样回传完整控制台输出、退出码与日志文件；
- 任何情况下不要执行 INSERT/UPDATE/DELETE/TRUNCATE/
  DROP/ALTER、迁移、初始化、回填，不要停/重建/清理
  业务容器与卷，不要把密码或 .env 内容贴入聊天/日志。

### 证据归档

回传：完整控制台输出、`$LASTEXITCODE`、日志文件原件
（`log=` 行路径）。归档后与候选 SHA、脚本 SHA256、
Manifest/JUnit 哈希一并登记；原始 Manifest/JUnit 文件
亦待归档复核。在此之前 C02 最终验收不宣布通过。

## 3. C02 验收矩阵（闭环版）

| # | 验收项 | 证据 | 状态 |
|---|---|---|---|
| W1 | PS5.1 动态自测 27/27、静态 51/51、W1_ENTRY_PASS 退出 0 | 所有者实测回报 | PASS（所有者实测） |
| D1 | Docker PG 预检 + 217 节点验收 PASS、JUnit 217/0/0/0 | 所有者实测回报 + Manifest/JUnit 哈希 | PASS（所有者实测）；原始文件归档待办 |
| D2 | 隔离资源清理验证 | 所有者实测回报 | PASS（所有者实测） |
| B1 | 业务容器唯一性与身份（标签+working_dir） | 待业务库核验日志 | **NOT_RUN** |
| B2 | DB 连接与身份回读（private_fund_manager/pfm 实测） | 待日志 IDENTITY 行 | **NOT_RUN** |
| B3 | Alembic 实际版本与 Schema 状态 | 待日志 ALEMBIC/表列行 | **NOT_RUN** |
| B4 | 基金档案/净值/持仓/新闻资产现状计数 | 待日志 COUNT 行 | **NOT_RUN** |
| B5 | available_at/PIT 时间字段核验 | 现脚本未覆盖，待另行设计 | **NOT_RUN / BLOCKED（待设计批准）** |
| B6 | C02 日历合同业务库实际适用 | 待 B1–B4 后评估 | **NOT_RUN** |
| B7 | 387,768 净值证据归属 | S02.1 VM 隔离库，存续 NOT_ACCESSIBLE，不判丢失 | NOT_ACCESSIBLE（保持） |
| G | 门禁 | AUTHORITATIVE_CALENDAR=UNKNOWN，DATA_EVIDENCE/HISTORICAL_PIT/FUND_POLICY=PARTIAL，CROSS_SOURCE_VERIFIED/FORMAL_RESEARCH/LIVE=BLOCKED；Qlib/Chronos 权重 0 | 不变 |

结论：工程验收（W1+隔离 Docker）已由所有者实测通过；
真实业务数据库核验 NOT_RUN，C02 最终验收待 B1–B4
证据回传后判定，不提前宣布通过，不合并 main，
不进入后续阶段。
