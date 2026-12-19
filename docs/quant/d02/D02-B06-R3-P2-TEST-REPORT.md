# D02-B06-R3-P2 测试报告

- 先专项后完整：专项 92 节点（86 保留 + 6 新增）全过后，
  执行一次完整后端测试。
- 专项：92 passed, 1 warning（starlette BlockingPortal 弃用
  警告，无业务影响）。首轮失败日志保留在证据包
  （specialized-first-failed.log：夹具精度/quality/累计隔离
  与 XDG_RUNTIME_DIR 环境权限，非产品断言放宽）。
- 完整后端：658 passed, 1 warning（994.19s，单次完整运行，
  652 保留 + 6 新增）。首轮完整运行因 /tmp tmpfs 填满
  9 节点环境失败（full-first-tmp-full.log 保留），清理旧
  pgserver 目录后整组重跑通过，无产品断言失败。
- Docker / PowerShell 本环境 NOT_RUN，嵌入式 PG 不冒充
  Docker 验收；待独立审查后所有者 Windows Docker 验收。
