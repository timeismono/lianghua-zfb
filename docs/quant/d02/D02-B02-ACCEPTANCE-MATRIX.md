# D02-B02 验收矩阵

| 门禁 | 结果 | 证据 |
|---|---|---|
| ENGINEERING_GATE | PASS | 映射/行情版本/折溢价/API 全实现，专项 20 例 |
| IDENTITY_GATE | PASS | market:code 身份、裸码/UNKNOWN 拒绝、跨市场 distinct、DB 身份 CHECK |
| MAPPING_GATE | PASS（工程）/ BLOCKED（数据） | UNKNOWN 不猜、冲突隔离、历史复现；真实跟踪关系证据 0/5 |
| PIT_GATE | PASS | 严格 <cutoff、证据分级、泄漏整批失败、修订不继承、MISSING 不回退 |
| PREMIUM_GATE | PASS（历史净值）/ BLOCKED（IOPV 源） | 同口径同币种同日期、未来净值阻断、累计净值不可比；IOPV 无源 BLOCKED |
| MIGRATION_GATE | PASS | 0020 单 head、往返+check 无差异、非空降级阻断 |
| DATA_COVERAGE_GATE | PARTIAL | 五口径分开；NONE 当前可见仅 510300 14 日，历史 PIT 1 日期 |
| CROSS_SOURCE_GATE | BLOCKED | 东财限流、新浪口径 UNKNOWN 不可比，INSUFFICIENT_SINGLE_SOURCE |
| CALENDAR_GATE | PARTIAL | 权威日历 PARTIAL_UNKNOWN，比率 UNKNOWN 不放宽 |
| DOCKER_POSTGRESQL_GATE | BLOCKED/NOT_RUN | 脚本已备（22 节点），待所有者 PC 实跑；嵌入式 PG 不替代 |
| OWNER_ACCEPTANCE_GATE | BLOCKED | 待负责人本地 Docker 验收，不自行封版 |

保留限制：上游授权 UNVERIFIED；映射关系证据缺失（5/5
UNKNOWN）；IOPV 数据源缺失；新浪复权口径/量单位未验证；
ETF 退市清盘/幸存者偏差未解；legacy 表不升级；未推进
B03–B06/A03/ML/实盘/合并 main/业务库迁移。
