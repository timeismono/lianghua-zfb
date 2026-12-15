# V1 工程基线

- 项目：私人基金管理系统
- 版本：P01 bootstrap 0.1.3-dev
- 更新日期：2026-12-14
- 仓库：私有仓库 `TomijiRou/private-fund-manager`
- 审查分支：`feature/p01-bootstrap`
- A06 代码提交：`450fe1e71a6e42439f8736d028d7ab93cb6c7405`；加密备份/隔离恢复工程已提交至同一审查分支。
- 文档同步提交：README `f82e6d4aef984cd0403d7924326d660b17c8f6cd`；V1 基线 `ef49fd1f35a11a6f7b3ee41cdec2bec1d0ee55ec`；P01 报告 `b8229741248f79e7d21e5c31312d61def8acea84`。
- Pull Request：Draft PR #1 → `main`；尚未合并。
- GitHub Actions：P01 CI run #20 / #22 / #26 / #32 与备份专用 CI run #34 / #35 / #36 / #37 均 PASS；源码恢复 run #26 / #28 / #32 PASS。run #35 包含 Restic 加密备份、隔离恢复及失败 pg_dump 不生成残缺快照的负例；run #36 验证 PostgreSQL/API 容器重启后 named volume 记录保留。
- CI 证据：后端 14 passed（1 个 Starlette/AnyIO 弃用警告）；PostgreSQL 16 Alembic upgrade/drift check PASS；PowerShell 脚本语法解析 PASS；前端 `npm ci`、`npm audit --audit-level=high`、`vue-tsc -b`、Vite build PASS；Docker Compose 三服务 build/up、API `/health`、`/ready`、前端 HTTP smoke PASS。CI 使用临时环境和合成数据。
- 用户环境：Windows 11 + Docker Desktop 本机基础设施 smoke PASS；管理员 CLI 初始化/首次登录 PASS；账户和基金档案创建/列表回读 PASS；账户刷新后回读 PASS，基金刷新后回读由用户确认 PASS。基金编辑/删除浏览器人工操作尚待本人验证。
- 鉴权人工验收：错误密码、退出/重新登录及注销后会话失效的人工验收仍待完成；自动化登录失败、注销撤销、CSRF 负例测试已通过。
- 持久化/备份：浏览器刷新级回读已完成；Restic 加密备份、流式 pg_dump、隔离数据库恢复验证及 Windows 任务计划脚本已实现；备份专用 CI #34/#35/#36 PASS；用户本机首次备份/恢复、容器重启持久化、异地副本及 RPO/RTO 实测尚未完成。
- 数据源授权：未核实；无外部行情适配器，默认 OFF。
- 实盘交易：无交易提交 API/适配器；V1–V4 禁止真实交易提交。
- 个人真实数据：尚未导入；CI 测试仅用合成数据。

## 当前交付

- FastAPI 应用、Argon2id 密码、一次性 CLI 首用户引导、服务端会话摘要、CSRF 双提交、登录限流（单进程）。
- 用户隔离账户 API：创建、列表、编辑、删除（基础字段）。
- 基金档案 API：创建、列表、更新、删除；市场+代码+份额类别唯一；A/C 份额类别独立；写操作要求登录和 CSRF 校验。
- 基金档案自动化回归：更新持久化、删除目标与保留另一份额类别、重复身份更新返回 409 并回滚、缺失记录返回 404、缺失 CSRF 返回 403、未登录返回 401。
- Alembic 初始迁移；SQLite 合成数据 API 测试；PostgreSQL 16 migration/drift CI。
- Vue 3 + TypeScript + Vite 登录、账户和基金档案工作台；基金支持新增、编辑、二次确认删除、错误提示与列表回读。
- Docker Compose 本地开发栈；API/前端绑定 localhost，PostgreSQL 不映射宿主端口。
- 锁文件：`backend/uv.lock`、`frontend/package-lock.json`。
- GitHub Actions：后端/前端 CI、npm high severity audit、Docker Compose 全栈 smoke test、Windows PowerShell 脚本语法解析。
- Windows 本机预检脚本：`scripts/p01-local-check.ps1`；用户已实跑通过基础设施 smoke；脚本会在启动前解析所有 P01 PowerShell 脚本，不打印密码、不创建账号、不删除数据库卷。
- Restic 备份服务：`backup/Dockerfile`、`backup/entrypoint.sh`；独立 Compose profile，不随默认应用栈启动，不暴露端口。
- PostgreSQL 备份：`pg_dump --format=custom` 经 Restic `--stdin-from-command` 流式写入本地加密仓库，避免普通明文 dump 文件。
- 隔离恢复：从加密快照流式交给 `pg_restore`，创建独立验证数据库；快照 tags 保存 Alembic revision 与 users/accounts/funds 计数，恢复时逐项核对；校验 Restic 数据完整性和核心表，默认清理临时库，`-KeepDatabase` 可保留排查。备份前的计数清单与 pg_dump 之间若有并发写入，恢复核对会安全失败，因此应在应用空闲时执行备份。
- Windows 自动化：`scripts/p01-backup-init.ps1`、`p01-backup.ps1`、`p01-restore-verify.ps1`、`p01-install-backup-schedule.ps1`；预设每日 02:00 备份、每周日 03:00 恢复检查，必须由用户初始化密钥并安装任务。
- 密钥文件 `.secrets/restic-password` 是受 NTFS ACL 保护的本机明文口令文件；启用 BitLocker 并另存离线恢复副本。密钥、仓库、日志均不提交 Git。
- 当前未配置异地副本和快照保留策略；RPO≤24h/RTO≤4h 未实测。任务计划仅在交互用户会话和 Docker Desktop 可用时运行。


## CI 验证证据（历史 P01 CI run #20 / #22 / #26 / #32）

- 后端：locked dependency install；`uv run python -m pytest -q` → **14 passed, 1 warning**。
- PostgreSQL：Alembic `upgrade head`、`alembic check` 均通过。
- PowerShell：`scripts/p01-local-check.ps1` 语法解析通过（注意：这是 CI 语法检查，不替代本人机器的实际脚本运行）。
- 前端：`npm ci`、`npm audit --audit-level=high`（0 vulnerabilities）、`vue-tsc -b`、`vite build` 均通过。
- Compose：历史 run #32 验证了当前 backup service profile 加入后的默认 Compose config、API 镜像构建、PostgreSQL/API/前端启动、`/health`、`/ready` 和前端 HTTP smoke；未构建或执行 backup profile。
- 备份专用 CI #34/#35/#36 PASS；run #35 使用合成数据完成 Restic 加密备份、隔离数据库恢复与计数断言，并验证失败 pg_dump 不会留下残缺快照；run #36 验证 db/api 容器重启后 named volume 记录仍存在。后续 run #37 PASS：backup shell `sh -n` 检查通过，Restic snapshot manifest 的 schema 与 users/accounts/funds 计数比对通过，恢复输出明确标记 `manifest=verified`。
- 源码归档/验证：Actions run #26（A06 代码）与 #28（文档同步）均 PASS。
- 依赖安全：Vue / `@vue/server-renderer` 3.5.47，Vite 7.3.8；本次 high/critical 审计阈值通过。持续关注新公告。

## 尚未验收 / 已知限制

- 基金档案编辑、删除的 Windows 浏览器人工验收（自动化 API 和前端构建已通过）。
- 错误密码拒绝、退出/重新登录、注销后旧会话失效的人工操作验收。
- Docker 容器重启后用户、账户、基金记录保留。
- 备份专用 CI #34/#35/#36/#37 已通过；Windows 本机密钥初始化、首次加密备份、隔离恢复、容器重启和任务计划尚待实测。
- 异地加密副本、快照保留/清理策略及 RPO≤24h、RTO≤4h 尚未配置/实测。
- 登录限流为单进程内存实现；任何多 worker 或远程部署前必须替换为共享限流并重新测试。
- 当前无密码重置/MFA/会话管理界面；远程访问未授权。
- 无净值同步、交易账本、持仓、收益核算、定投跟踪功能。
- 数据源许可、API 条款、限频和官方样本尚未核实；不得启用未经批准的数据源。
- PR #1 仍为 Draft，未合并、未部署生产环境。P01 仍需完成本机基金编辑/删除、鉴权人工负例、容器重启持久化和隔离库备份恢复，并由项目负责人签收后，才可决定是否进入 P02。
