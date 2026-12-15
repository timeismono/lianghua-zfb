# lianghua-zfb
量化基金ai预测模型

[量化引擎开发交接](docs/quant/HANDOFF.md) · Q00–Q03 条件通过（默认关闭；Docker 联调与授权真实数据验收待用户电脑完成）。

# 私人基金管理系统（V1）

> 私人基金管理系统支持本机使用和受保护的 [Cloudflare 入口](docs/CLOUDFLARE.md)。可[导入每日价格](docs/LOCAL-QUOTES.md)，在[持仓看板](docs/PORTFOLIO.md)查看手工记录与浮动收益。

## 技术架构

- 前端：Vue 3 + TypeScript + Vite；浏览器经同源代理访问 `/api/v1`。
- 后端：FastAPI + SQLAlchemy 2 + Alembic。
- 数据库：PostgreSQL 16；单元测试可使用 SQLite。
- 本地编排：Docker Compose；前端/API 仅绑定 `127.0.0.1`，数据库不映射宿主端口。
- 认证：一次性 CLI 创建首个用户；Argon2id 密码哈希；随机不透明会话令牌只存 SHA-256 摘要；HttpOnly 会话 Cookie、CSRF 双提交校验、注销撤销。

## 当前实现范围

- 健康检查与数据库 readiness。
- 单用户登录、会话查询、注销、CSRF 双提交校验和登录失败限流（单进程）。
- 用户隔离的账户档案 CRUD（基础字段）。
- 基金档案 CRUD：创建、列表、编辑、删除；市场+代码+份额类别唯一；A/C 份额独立；写操作要求登录和 CSRF 校验。
- 基金编辑/删除覆盖不存在记录、重复身份、CSRF 缺失和未登录的 API 回归测试。
- Alembic 初始迁移、SQLite API 合成数据测试、GitHub Actions CI。
- Vue 前端登录、账户档案和基金档案工作台；基金支持新增、编辑、二次确认删除及列表回读。

## 明确未实现

- 第三方联网行情采集、交易流水、已实现收益、现金与在途资金核算、定投自动扣款。
- 支付宝/蚂蚁财富连接、抓取、Cookie/密码存储。
- 申购、赎回、转换、撤单、扣款及任何实盘交易路由。
- PostgreSQL 云端托管。

## 本地启动（Windows 11 + Docker Desktop）

1. 安装 Docker Desktop 和 Git。
2. 复制环境模板：

   PowerShell：
   ```powershell
   Copy-Item .env.example .env
   ```

   将 `.env` 中的本地数据库密码改为 32 位以上 URL-safe 随机字符串，避免 `@:/?#` 等 URL 特殊字符。不要提交 `.env`。
3. 执行 Windows 本机预检与启动脚本：

   ```powershell
   powershell -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\p01-local-check.ps1
   ```

   脚本会检查 Docker Desktop、`.env` 密码格式和 Git 忽略状态，验证 Compose 配置，构建并启动服务，等待 API health/readiness 与前端 HTTP 检查通过。脚本不会输出密码、创建账号或删除数据库卷。也可以手动执行 `docker compose up --build -d`。
4. 初始化唯一用户（在终端交互输入用户名和至少 12 位密码）：

   ```powershell
   docker compose exec api python -m app.bootstrap_admin
   ```

   初始化命令仅在 users 表为空时工作；无公开注册 API。
5. 打开 `http://127.0.0.1:5173`。API 健康检查：`http://127.0.0.1:8000/health`；就绪检查：`http://127.0.0.1:8000/ready`。

## 加密备份与恢复（P01）

备份服务使用 PostgreSQL 16 的 `pg_dump` 将数据库以 custom archive 格式直接流式交给 Restic；Restic 仓库内容加密后写入本机 `backups/restic/`。备份服务位于 Compose 的 `backup` profile，不会随默认应用栈自动启动。

首次初始化（会交互提示输入两次至少 32 位的强口令）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\p01-backup-init.ps1
```

初始化会将口令写入 `.secrets/restic-password`，并限制 NTFS ACL 为当前用户与 SYSTEM。该口令文件本身是本机明文密钥文件，不是加密文件；请启用 BitLocker，并将恢复口令另存于安全的离线位置。丢失口令将无法解密备份。若首次初始化因 Docker 构建/启动失败，可在确认原密钥仍在后使用 `-UseExistingKey` 重试；不要覆盖已有密钥。

执行一次加密备份：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\p01-backup.ps1
```

执行隔离恢复验证（默认 latest；创建临时验证数据库，检查 Restic 数据完整性、PostgreSQL restore、Alembic 版本及核心表，成功后删除临时库，不改动活动数据库）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\p01-restore-verify.ps1
```

需要保留隔离库排查时可追加 `-KeepDatabase`。验证日志写入 `logs/backup/`。

完成首个备份后，可安装 Windows 任务计划：每日 02:00 加密备份、每周日 03:00 完整恢复验证：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\\scripts\\p01-install-backup-schedule.ps1
```

任务使用当前交互用户运行；Docker Desktop 必须可用，用户注销时任务不会在后台运行。可通过参数调整时间。当前不自动清理历史快照、不配置异地存储，也未实测 RPO 24 小时 / RTO 4 小时；这些不能标记为已验收。异地副本目标需另行选择并批准存储位置。**不要使用 `docker compose down -v`**，以免删除应用数据库卷。

## 依赖安装与本地测试

后端（在 `backend/` 目录）：

```bash
uv sync --locked --extra dev
uv run python -m pytest -q
uv run python -m alembic upgrade head
uv run python -m alembic check
```

前端（在 `frontend/` 目录）：

```bash
npm ci
npm audit --audit-level=high
npm run build
```

Python 和 npm 完整锁文件已提交：`backend/uv.lock` 与 `frontend/package-lock.json`。CI 使用锁文件安装，禁止通过无锁安装掩盖依赖漂移。

## GitHub 协作状态

- 私有仓库：`TomijiRou/private-fund-manager`
- 当前审查分支：`feature/p01-bootstrap`
- Draft PR #1 指向 `main`；P01 未签收前不合并。

## 安全边界

- 不要将真实账单、真实令牌、密码、Cookie、身份证明或账户截图上传给模型或测试环境。
- `.env`、数据库卷、备份、导入文件不进入 Git。
- 本机端口仅回环监听。经授权的远程入口使用独立设备验证和 Cloudflare Tunnel，见部署说明。
- 数据源适配器当前不存在；新增前必须核验来源许可、API 条款、限频、字段和代表样本。
- 任何真实交易能力均不在 V1 范围。禁止抓包复用 Cookie、自动点击官方 App、绕验证码、保存支付密码或模拟交易成功。

## 历史记录（早期 P01 基线）

P01-A06 基金档案 CRUD 已提交至审查分支。已新增 Restic 加密备份容器、流式 PostgreSQL dump、隔离数据库恢复验证及 Windows 任务计划脚本；备份专用 CI run #34/#35/#36 PASS。新增快照元数据清单：每个加密快照记录 Alembic revision 与 users/accounts/funds 计数，隔离恢复时逐项比对；CI run #37 PASS，包含 shell 语法检查和 manifest=verified 的恢复断言。用户本机首轮备份/恢复仍待完成。用户已在 Windows 11 + Docker Desktop 实际完成基础设施 smoke、管理员初始化/登录、账户与基金档案创建/读取；账户刷新后回读通过，基金刷新后回读由用户确认通过。A06 编辑/删除的浏览器人工操作尚待本人验证；错误密码/退出/会话失效的人工验收、容器重启持久化、Windows 本机首次加密备份/隔离恢复和任务计划实测仍待完成。A06 代码提交：`450fe1e71a6e42439f8736d028d7ab93cb6c7405`。备份 CI #34/#35/#36/#37 均 PASS；快照清单验证已纳入代码和 CI。仍待用户 Windows 本机实测、异地副本与保留策略、RPO/RTO 验收。PR #1 仍为 Draft，不合并、不部署生产。外部行情源保持 OFF；实盘交易提交功能不存在且继续禁用。
