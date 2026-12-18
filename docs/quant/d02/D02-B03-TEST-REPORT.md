# D02-B03 测试报告

- 专项：23 passed（含嵌入式真实 PG 约束，非 Docker）。
- Backend 全量：426 passed, 1 warning, EXIT=0（403 基线保留 + 23
  新增，0 删除/跳过/弱化；2 处既有 head 断言更新至 0022）。
- 首跑全量因 /tmp 填满（探针 venv 占 319M）致 6 PG 测试失败+
  4 errors，清理后以 TMPDIR 重定向整组重跑，失败记录保留于证据包。
- Alembic 单 head 0022_quant2_d02b03_stock，升/降/升+check 通过，
  非空降级阻断且记录未丢。
- A02 冻结六文件 6/6。
- Docker 固定节点 23，JUnit expected=seen 脚本强制；本环境 NOT_RUN。
