# D02-B-C02-R2a-R1-P1 测试报告

- 基线：`bda207a86d3e3177c5e03656a9669335761d81f3`，753 项，
  Docker 必测 187。
- 新增：10 节点（`test_quant2_d02bc02_r2ar1p1_calendar.py`），
  Docker 必测 187→197，旧节点零删除、断言未弱化
  （r1p1 证据上下文合同 four→six 为集合扩大同步更新）。
- 单轮全量：**763 passed / 0 failed / 0 errors / 0 skipped**
  （开发环境，含嵌入式真实 PG 节点，非 Docker 验收）。
- 环境失败轮次保留：① tmpfs 512M 填满致 JUnit 写失败；
  ② TMPDIR 指向工作区致 platformdirs/PG 权限失败
  17 failed+12 errors；③ /tmp 再次填满 9 failed。
  修正环境（XDG_RUNTIME_DIR+工作区 TMPDIR）后整组单轮
  重跑全过，未累计拼接。
- Docker PostgreSQL：**NOT_RUN**（197 节点清单在证据包
  required-nodes.txt）。
- PowerShell 5.1：开发环境无 PS5.1，**NOT_RUN**。所有者 PC
  预检（假 docker 垫片，不触真实容器/数据库）：
  `powershell -NoProfile -ExecutionPolicy Bypass -File .\docs\quant\d02\D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1`
  预期 `SELFTEST_RESULT=PASS scenarios=9`。
- 业务库只读核验：**NOT_RUN**，待所有者 PC 单独执行，
  回传 `BUSINESS_DB_AUDIT_STATUS=` 行与日志。
