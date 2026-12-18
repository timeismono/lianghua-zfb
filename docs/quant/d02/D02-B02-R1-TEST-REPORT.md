# D02-B02-R1 Test Report

- Backend 全量：**389 passed**（371 基线保留 + 18 新增 R1 负向测试，
  EXIT=0，241.35s）。无删除/跳过/弱化；既有测试仅三处加强设置
  （身份关联证据、IOPV 会话证据、境外 bar 改用境外来源）与 head
  断言 0020->0021。
- 专项：B02 20 + R1 18 = 38 passed。
- R1 负向覆盖（12 项要求全覆盖）：未来净值/价格不入 API JSON、
  available==cutoff 阻断并清除、币种缺失与不一致、跨市场同码、
  未验证身份、联接误关联、日收盘冒充盘中、IOPV 未来时间戳、
  未支持市场采集、UNKNOWN 复权非正式研究、映射终止修订防恢复；
  另加 valid_from 更正 supersede、未完结境外 bar、数值/日期/类型
  守卫、0021 非空降级阻断、PG 身份关联约束、脚本节点/head。
- SQLite 迁移：upgrade head -> alembic check 无差异 -> downgrade
  0020 -> upgrade head，单 head 0021_quant2_d02b02_r1。
- PostgreSQL 约束：嵌入式 pgserver 真实执行（非 Docker，如实标注）；
  Docker 验收 40 节点（20 B02 + 18 R1 + 2 B01 保留）本环境 NOT_RUN。
- A02 冻结六文件 SHA256 重算 6/6 与冻结记录全等。
