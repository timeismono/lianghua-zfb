# D02-B06 测试报告

- B06 专项 31 passed（六类正负边界、PIT 泄漏/回填/同刻、修订 vs
  重复、裁决越权、配置非法、幂等、事务回滚、API 默认关/登录/CSRF/
  操作员、schema 契约 29 条、冻结 6/6、迁移往返+非空阻断、真实
  嵌入式 PG 约束）。
- Backend 全量 597 passed（566 既有 + 31 新增；B05 92 节点全保留，
  仅既有 head 断言随迁移更新 0024→0025）。分四块运行
  124+140+194+139（/tmp 512M tmpfs，嵌入式 PG 目录块间清理；
  两次整组运行因 /tmp 填满/TMPDIR 权限失败，日志保留证据包）。
- Alembic 单 head 0025，upgrade/downgrade/re-upgrade/check 通过。
- Docker/PowerShell NOT_RUN（开发环境无 Docker），待所有者验收。
