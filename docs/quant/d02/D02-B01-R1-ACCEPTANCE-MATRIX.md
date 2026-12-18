# D02-B01-R1 验收矩阵

| 门禁 | 状态 | 证据 |
|---|---|---|
| SCRIPT_SAFETY_GATE | PASS（静态/结构）/ NOT_RUN（PS5.1 实跑） | 反斜杠续行清零、17 节点注释一致、单元素防护、失败不 PASS、候选三锁定；本环境无 PowerShell，Parser 待所有者 PC |
| CANDIDATE_INTEGRITY_GATE | PASS（机制）/ NOT_RUN（Docker 实跑） | 白名单上下文精确集合、镜像 EXTRA/MISSING/HASH 精确对账、测试上下文单文件；Docker 待所有者 PC |
| ENGINEERING_GATE | PASS | backend 全量 340 passed（基线 333 + 新增 7） |
| PIT_SAFETY_GATE | PASS | 严格 cutoff、D 恒 NULL、A→B→A、修订不继承、发布前隔离、泄漏整批失败（既有专项保留） |
| DATA_COVERAGE_GATE | PARTIAL | 五口径：历史 PIT 8/40,604，见 DATA-COVERAGE-REPORT |
| CROSS_SOURCE_GATE | BLOCKED | 东财限流；中证/国证探针仅 2 指数 × 13 日 OHLC，未入库、未升级 |
| AUTHORITATIVE_CALENDAR_GATE | UNKNOWN | 代码已接入 D01.2 authoritative 对账；B01 数据集无同库日历证据 |
| FROZEN_SPEC_GATE | PASS | A02 六文件 SHA256 6/6 与冻结记录一致 |
| MIGRATION_GATE | PASS（机制）/ NOT_RUN（Docker） | 单 head 0019；脚本含 0018→0019 往返与非空降级阻断节点 |
| DOCKER_POSTGRESQL_GATE | BLOCKED / NOT_RUN | 待所有者 PC 真实执行 |
| OWNER_ACCEPTANCE_GATE | BLOCKED | 待所有者验收，不自行封版 |

最终结论：**D02-B01-R1 CANDIDATE READY — OWNER DOCKER
ACCEPTANCE PENDING**。
