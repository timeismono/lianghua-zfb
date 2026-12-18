# D02-B01 测试报告

- 专项：`tests/test_quant2_d02b01_index.py` **17 passed**（SQLite
  服务/API + 嵌入式真实 PG 约束，非 Docker）。
- 全量 backend：**333 passed** EXIT=0（基线 316 + 新增 17，0 删除；
  一处旧 head 预期夹具更新至 0019）。
- 首跑失败记录：revision ID 初版 36 字符超 alembic_version
  varchar(32)，PG 迁移失败——已缩短为 `0019_quant2_d02b01_index`
  并整组重跑；另一次全量因 /tmp 临时 PG 目录占满失败，清理后
  整组重跑全绿。失败未删除、未改预期掩盖。
- 迁移：0019 单 head；SQLite 0018→0019→0018→0019 往返 +
  `alembic check` 无差异；非空库降级阻断实测（记录未丢）。
- 冻结六文件 SHA256 重算 6/6 与冻结记录一致。
- Docker PG：脚本 `D02-B01-Docker-PG-Acceptance.ps1`（纯 ASCII，
  17 必需节点，JUnit expected=seen 校验），VM 无 Docker/PS，
  **NOT_RUN**，待所有者 PC 实跑，不以嵌入式 PG 替代。
