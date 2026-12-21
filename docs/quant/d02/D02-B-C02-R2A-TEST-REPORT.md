# D02-B-C02-R2a 测试报告
- C02 专项（C02+R1+R1-P1+R2a）：41 passed。
- 单轮全量后端：741 passed / 0 failed / 0 errors / 0 skipped（732+9，947.17s，新 JUnit 入证据包）。
- 环境失败轮次保留：runtime 目录权限（16F+12E）、/tmp tmpfs 填满（12F）、home TMPDIR pgserver chmod（4E）；修正 TMPDIR=workspace + XDG_RUNTIME_DIR=/tmp/xdg-r2a 后整组单轮重跑，未累计冒充。
- Docker 必测节点 175（166+9），DOCKER_ACCEPTANCE=NOT_RUN，待独立复审后所有者 PC 执行。
- 对抗自审计：证据自证（转录/动态/第三方不 admissible、自填不 verified）、PIT 穿越（available 派生不早于首观/审核）、权限（未改 C01 门禁）、Docker 挂载（沿用受控上下文+新节点入清单）、空集合假通过（双源未执行语义）、版本冲突（同刻同版拒绝）、未知升级（谱系/独立恒 UNKNOWN/BLOCKED）逐项核对。
