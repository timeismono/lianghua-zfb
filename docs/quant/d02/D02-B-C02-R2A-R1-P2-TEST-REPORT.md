# D02-B-C02-R2a-R1-P2 测试报告

- 基线：`e8aec25ed26740aa270a11e5c993833617171a40`，763 项，
  Docker 必测 197。
- 新增：8 节点（`test_quant2_d02bc02_r2ar1p2_calendar.py`），
  Docker 必测 197→205，旧节点零删除零跳过零弱化；旧断言
  同步仅限计数 197→205、verify 六状态、EVIDENCE_FILES
  四→六、自测场景名与新脚本对齐（均为扩大/对齐）。
- 单轮全量：**769 passed / 2 failed / 0 errors / 0 skipped**
  （771 项，开发环境整组单轮，含嵌入式真实 PG 节点，非
  Docker 验收；完整 JUnit 与日志在证据包）。2 项失败为
  B05 300750 保留节点（test_b05_factor_300750_b04_fail_
  retained、test_b05r2_b04_300750_fail_and_tolerance_
  retained）：其 verified_at 取服务端当前时间、cutoff
  写死 2026-12-21，日期滚动至 12-22 后证据在 cutoff
  不可见。已在基线 e8aec25 同环境复跑同 2 项同失败，
  与本轮六 P1 改动无关，属既存日期敏感缺陷；本轮不扩
  范围修复，停复审时如实上报，不拼接、不弱化断言。
- 环境失败轮保留：首轮 XDG_RUNTIME_DIR 权限（setgid
  2700 非 0700）致嵌入式 PG 19 failed+12 errors，修正
  环境后整组单轮重跑，未累计拼接。
- Docker PostgreSQL：**NOT_RUN**（205 节点清单在证据包
  required-nodes.txt，待独立复审后所有者 PC 验收）。
- PowerShell 5.1：开发环境无 Windows PS，**NOT_RUN**。
  所有者 PC 自测（假 docker 垫片，不触真实容器/数据库）
  预期末行 `SELFTEST_RESULT=PASS scenarios=13 passed=13
  failed=0 ...`（计数由脚本实际执行汇总）。
- 业务库只读核验：**NOT_RUN**，待复审后所有者 PC 单独
  执行并回传 BUSINESS_DB_AUDIT_STATUS 行与日志。
- 三份 PS 脚本 LF SHA256（git blob 口径，证据包
  SHA256SUMS 复核）：Docker 验收 / 业务库核验 / 自测
  脚本各一份，见证据包与最终报告。
