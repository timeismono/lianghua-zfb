# ADR-0001：V1 模块化单体与本地优先安全边界

- 状态：Accepted for P01 scaffold; operational validation pending
- 日期：2026-12-13

## 决策

采用 Vue 3 + TypeScript + Vite、FastAPI、SQLAlchemy/Alembic、PostgreSQL、Docker Compose 的模块化单体。V1 首先本地运行，前端经同源 API 访问后端。金额相关领域逻辑后续统一使用 Decimal/Numeric，不使用二进制 float。

## 安全约束

不提供公开注册；不接入未批准数据源；不实现实盘交易提交；不保存第三方账户凭据。所有写 API 必须认证并通过 CSRF 校验。数据库不暴露宿主端口，服务端仅绑定 localhost。

## 后续门禁

真实行情源需独立许可核验和官方样本对照；远程部署需另行批准；备份恢复和安全负例未通过不得发布。
