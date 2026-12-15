# P01 工程启动包报告

- 日期：2026-12-14
- 代码包版本：0.1.3-dev
- 状态：**PARTIAL / A06 基金档案 CRUD 已实现并通过 CI；Windows 本机基础设施、管理员初始化/登录、账户/基金创建与刷新回读已验收；加密备份/隔离恢复工具已实现并通过备份专用 CI；用户本机首轮备份/恢复、容器重启实机验证待完成；A06 浏览器编辑/删除、鉴权人工负例待完成**
- 仓库：私有仓库 `TomijiRou/private-fund-manager`
- 分支：`feature/p01-bootstrap`
- 当前审查分支：`feature/p01-bootstrap`；最新代码/文档变更以 PR #1 当前 HEAD 为准。
- A06 代码提交：`450fe1e71a6e42439f8736d028d7ab93cb6c7405`
- Draft PR：#1 → `main`；未合并、未部署。

## 一、源码与交付状态

P01 源码树已恢复并提交。Python / npm 锁文件已提交：`backend/uv.lock`、`frontend/package-lock.json`。Vue / server-renderer 已升级至 3.5.47，Vite 至 7.3.8。当前仓库写入通道已验证可用；A06 代码及 README、基线文档、工程报告均已提交到功能分支。

### A06 基金档案 CRUD

代码提交：`450fe1e71a6e42439f8736d028d7ab93cb6c7405`

- 后端：新增 `PUT /api/v1/funds/{fund_id}` 和 `DELETE /api/v1/funds/{fund_id}`。
- 安全：写操作需要已登录用户及 CSRF 校验；不存在记录返回 404；唯一身份冲突返回 409 并回滚；删除遇到未来外键引用时返回 409，不级联删除账本。
- 前端：基金新增、编辑回填、保存修改、取消编辑、删除二次确认、列表回读与错误反馈。
- 自动化回归：编辑后读取、删除目标并保留另一份额类别、重复身份更新 409/回滚、缺失记录 404、CSRF 缺失 403、未登录 401、A/C 份额独立。
- 当前边界：自动化和构建通过；用户 Windows 浏览器中的编辑/删除交互尚未人工验收。

## 二、GitHub Actions 验证

| 工作流 | 结果 |
| --- | --- |
| P01 CI run #20（A06 代码 HEAD） | PASS |
| 源码归档/验证 run #26 | PASS |
| P01 CI run #22（文档同步 HEAD） | PASS |
| P01 CI run #34/#35（Restic backup profile） | PASS |
| P01 CI run #37（snapshot manifest validation） | PASS |
| P01 CI run #36（DB/API restart persistence） | PASS |
| 源码归档/验证 run #28（文档同步 HEAD） | PASS |

P01 CI run #20 / #22 / #34 / #35 / #36：

| 验证项 | 实际结果 |
| --- | --- |
| 锁定 Python 依赖 | PASS：`uv sync --locked --extra dev` |
| 后端 API 测试 | PASS：14 passed，1 个 Starlette/AnyIO 弃用警告 |
| PostgreSQL 16 | PASS：Alembic upgrade 与 drift check |
| Windows PowerShell | PASS：本机预检脚本语法解析 |
| npm 锁定安装 | PASS：`npm ci` |
| npm 高危安全审计 | PASS：0 vulnerabilities（high/critical 阈值） |
| Vue TypeScript / Vite | PASS：`vue-tsc -b` 与 `vite build` |
| Docker Compose | PASS：API 镜像构建，PostgreSQL/API/前端启动 |
| API health/readiness | PASS：`/health`、`/ready` |
| 前端 HTTP | PASS：5173 HTTP smoke |
| CI 临时环境清理 | PASS：CI 清理测试容器、网络和临时卷 |

以上均为 GitHub runner 合成数据验证，不代表用户本机备份恢复已通过。

## 三、加密备份与隔离恢复工程

已新增以下工程文件：

- `backup/Dockerfile`、`backup/entrypoint.sh`：独立 Compose `backup` profile，使用 PostgreSQL 16 客户端、Restic 与 jq。
- `docker-compose.yml`：备份服务不随默认应用栈启动；不开放端口，依赖健康的 db 服务。
- `scripts/p01-backup-init.ps1`：首次交互式建立强口令、设置 NTFS ACL、初始化本机 Restic 仓库；支持 `-UseExistingKey` 安全重试，不覆盖现有密钥。
- `scripts/p01-backup.ps1`：执行每日加密数据库备份并写入本机日志。
- `scripts/p01-restore-verify.ps1`：恢复指定快照到新建隔离数据库，验证 Restic 数据、Alembic revision、核心表及用户/账户/基金记录计数；默认清理隔离库，可选 `-KeepDatabase`。
- `scripts/p01-install-backup-schedule.ps1`：安装每日 02:00 备份、每周日 03:00 隔离恢复验证任务。
- `.secrets/`、`backups/`、`logs/` 均从 Git 排除；仅提交无密钥的 `.secrets/.gitkeep`。

数据路径：`pg_dump --format=custom` 通过 Restic `--stdin-from-command` 直接流式进入本地加密仓库，避免把明文 dump 写入普通主机目录。每个快照 tags 记录 Alembic revision 与 users/accounts/funds 行数。恢复过程从加密仓库流式输出给 `pg_restore`，不会覆盖当前活动数据库；恢复后逐项比对 schema revision 和三张核心表计数与快照 manifest，不一致即失败。计数在 pg_dump 前采集，因此应在应用空闲时备份；并发写入可能导致安全失败。

**密钥边界：** `.secrets/restic-password` 是本机明文口令文件，不是加密文件；初始化脚本将 NTFS ACL 限制为当前用户和 SYSTEM。必须启用 BitLocker，并把恢复口令另存于安全的离线位置。丢失口令将无法解密备份。

**验证状态：**

| 核查项 | 结果 |
| --- | --- |
| Shell 脚本静态语法 | PASS：P01 CI #37 执行 `sh -n backup/entrypoint.sh` |
| 默认 Compose 配置/启动 | PASS：GitHub Actions P01 CI run #32（head `b138e20f854dbbff6fedbec8b41546393ace0a23`）通过 Compose config 和默认 db/api/frontend smoke；该 run 未构建 backup profile |
| 新增备份专用 GitHub Actions 集成步骤 | PASS：P01 CI run #34/#35（验证 PR #2，目标为 `feature/p01-bootstrap`）执行完整备份工作流 |
| Restic 镜像构建、仓库初始化、加密备份、隔离恢复 | PASS：Restic `0.20.0-r0`；run #35 合成数据备份/恢复成功，schema `0001_initial`，users=1/accounts=1/funds=1，恢复用时 1 秒；失败 pg_dump 不生成快照的负例通过。run #37 增加快照 manifest schema/计数比对，输出 `manifest=verified` |
| DB/API 容器重启持久化（CI） | PASS：run #36 重启 PostgreSQL 与 API 容器后，合成 users/accounts/funds 记录仍存在；API health/readiness 恢复正常 |
| Windows 11 本机密钥初始化、首次备份、恢复验证、任务计划 | 待用户实测；CI 不替代本机验证 |
| 异地加密副本、快照保留策略、RPO≤24h/RTO≤4h | 未配置/未实测 |

尚未配置异地存储和自动快照清理策略；本机任务只在当前交互用户会话且 Docker Desktop 可用时执行。每日/每周任务计划是可安装脚本，不代表用户机器已创建任务。

## 四、Windows 本机人工验收证据

| 核查项 | 实际结果 |
| --- | --- |
| Windows 11 + Docker Desktop 基础设施 | PASS：用户实跑 `scripts/p01-local-check.ps1`；Compose、API 镜像、PostgreSQL Healthy、API/前端服务、health/readiness、前端 HTTP 均通过 |
| 管理员初始化 | PASS：用户执行 `docker compose exec api python -m app.bootstrap_admin`，创建首个管理员 |
| 浏览器首次登录 | PASS：用户以 `TomijiRo` 登录并进入工作台 |
| 账户档案 | PASS：创建 `Ali` / 来源「蚂蚁金融」/ CNY，列表回读及浏览器刷新后仍显示 |
| 基金档案 | PASS：创建「天虹中证A500ETF联接A」/ CN / `022428` / A 类，列表回读 |
| 基金刷新后回读 | PASS（用户确认）：用户于 2026-12-13 14:19 确认完成刷新验收；未附刷新后截图，按用户确认记录 |
| 基金编辑/删除浏览器操作 | NOT RUN：A06 前端已实现、CI build 通过，仍需用户在 Windows 浏览器人工验证 |
| 错误密码/退出/旧会话失效 | 自动化相关测试 PASS；人工验收 NOT RUN |
| 容器重启持久化 | CI #36 合成数据验证 PASS；用户 Windows 本机 db/api 重启与页面回读尚未执行 |
| 加密备份与隔离库恢复 | CI #35 合成数据加密备份/隔离恢复 PASS；Windows 本机首次备份/恢复尚未执行 |

## 五、剩余安全与运维门禁

1. **A06 浏览器人工验收：** 使用临时合成基金记录测试编辑回填、修改保存、取消编辑、删除二次确认和列表回读；不要删除现有基金记录。
2. **A05 鉴权人工负例：** 验证错误密码拒绝、正确密码重新登录、注销后刷新仍回到登录页；自动化已覆盖无效登录、注销撤销会话、CSRF。
3. **A04 容器重启持久化：** CI #36 已验证合成数据在 db/api 容器 restart 后保留；仍需用户在 Windows 本机先确认备份，再重启 db/api 容器并检查 users/accounts/funds 记录数量与页面回读；禁止执行 `docker compose down -v`。
4. **备份/恢复：** 专用 CI #34/#35/#36/#37 已通过，包含 Restic 镜像构建、仓库初始化、合成数据备份/隔离恢复、完整性检查、失败 pg_dump 不生成残缺快照的负例及快照 manifest 比对。仍待用户本机首次加密备份、恢复验证和任务计划实测。原方案还要求异地保存加密副本；异地存储、快照保留/清理、RPO≤24h/RTO≤4h 尚未配置或验收。
5. **登录限流：** 当前为单进程内存实现，仅适合本地单 worker；远程或多 worker 部署前必须改为共享限流并重新测试。
6. **合规：** 数据源授权、API 条款、限频和代表性样本未核实；外部行情适配器保持 OFF。
7. **交易：** V1–V4 不实现真实交易提交；不保存第三方密码、Cookie 或验证码。
8. **发布：** 不进行公网部署、域名或远程访问配置；PR #1 保持 Draft。

## 六、结论

A06 基金档案 CRUD 已实现，自动化测试、前端构建、安全审计、PostgreSQL migration/drift 和 Compose smoke 均通过。用户本机基础设施、管理员初始化/登录、账户/基金创建回读和浏览器刷新级回读已有验收证据。

**P01 仍为 PARTIAL，尚未最终签收。** 基金编辑/删除浏览器人工验收、鉴权人工负例和 Windows 本机容器重启实测仍需完成；加密备份/隔离恢复代码已提交，但 Windows 本机首轮备份/恢复、任务计划实测、异地副本与 RPO/RTO 仍待完成。完成这些门禁并由项目负责人签收后，才决定是否进入 P02。数据源未授权前不启用行情适配器，实盘交易提交继续禁用。
