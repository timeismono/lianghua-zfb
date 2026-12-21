# D02-B-C02-R1-P1 测试报告

- 基线：723 后端 / 157 Docker 必测节点。
- 新增：9 个 R1-P1 节点（test_quant2_d02bc02_r1p1_calendar.py）。
- 精确必测清单：166 = 134 prior + 13 C02 + 10 R1 + 9 R1-P1
  （脚本 RequiredNodes 与节点合同测试逐项核对，无重复）。
- 专项：C02+R1+R1-P1 共 32 passed。
- 单轮全量：**732 passed / 0 failed / 0 errors / 0 skipped**
  （950.91s，新 JUnit，未复用旧 JUnit）。
- 环境失败轮次保留：前两轮全量因嵌入式 pgserver 的
  XDG_RUNTIME_DIR 目录权限被改写（700→755）导致
  PermissionError，17 failed + 12 errors / 703 passed；
  失败 29 节点在修正环境后 29 passed，最终以全新 700
  runtime 目录单轮整组重跑 732/732，未以累计补跑冒充单轮。
- 语义纠正（节点保留、理由入测试）：双源独立性 BLOCKED、
  evidence 自填不 verified、fund_open 只认权威准入行。
- 冻结规范 6/6；Alembic head 0025_quant2_d02b06_quality；
  无新迁移。
- DOCKER_ACCEPTANCE=NOT_RUN：独立复审通过前不执行 PC Docker。
- 脚本 LF SHA256：
  54f0e729d36fb9a43f76a4c6053dbfa2489705c9bd387563474225de8ebb23fb

门禁保持：AUTHORITATIVE_CALENDAR=UNKNOWN、DATA_EVIDENCE=PARTIAL、
FORMAL_RESEARCH=BLOCKED、LIVE=BLOCKED。
