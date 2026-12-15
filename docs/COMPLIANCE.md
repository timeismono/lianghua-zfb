# 合规与安全边界（P01）

## 已落实于代码 / CI 验证

- 无公开注册端点；首次用户只能通过容器内 CLI 一次性创建。
- 密码使用 Argon2id；会话令牌仅以 SHA-256 摘要存储，退出后服务端撤销。
- 会话 Cookie HttpOnly、SameSite=Strict；CSRF Cookie + `X-CSRF-Token` 双提交验证。
- API 写请求要求有效会话及 CSRF；账户查询始终按当前用户过滤。
- 自动测试覆盖登录成功/失败、会话撤销、CSRF 缺失拒绝、跨账户访问拒绝。
- 外部数据适配器和真实交易执行客户端不存在。
- 数据库容器不发布宿主端口；API/前端只绑定本机回环地址。
- GitHub runner 已验证 PostgreSQL 16 migration/drift、Vue/Vite build、Docker Compose build/up 与 health/readiness。
- `npm audit --audit-level=high` 已通过；Vue / server-renderer 3.5.47、Vite 7.3.8 已锁定。

## 仍须验证 / 限制

- 当前登录限流仅在单 API 进程内存生效，运行限制为单 worker；远程/多 worker 前必须替换为共享限流。
- Windows 11 + Docker Desktop 本机启动、账号初始化、浏览器登录/退出、数据库重启持久化尚未由本人验收。
- 备份恢复、RPO/RTO、完整秘密扫描和独立安全审查尚未完成。当前仓库路径审查只确认没有提交 `.env`、私钥、数据库文件、虚拟环境或 node_modules，不等于完整秘密扫描。
- npm 高危审计通过只表示当前锁文件无 high/critical 级别发现，不代表不存在 moderate/low 告警或未来新漏洞。
- 具体行情源许可、API 文档、限频、字段、缓存和官方样本均未核实；不得启用未经批准的数据源。
- 不采集/保存支付宝或蚂蚁财富密码、Cookie、验证码，不自动点击官方 App，不绕过访问控制。
- 不提供申购、赎回、转换、撤单、扣款、交易提交或任何实盘操作。
- 不开放公网，不配置 DNS/Tunnel/VPS，除非用户另行明确批准并通过独立安全验收。

## 发布门禁

P01 CI 通过不等于 P01 最终签收。必须完成本人 Windows 本地验收、备份恢复演练和项目负责人签收；任何未验证项保持 NOT RUN / 待验收。所有外部数据源保持 OFF，实盘交易能力不实现。
