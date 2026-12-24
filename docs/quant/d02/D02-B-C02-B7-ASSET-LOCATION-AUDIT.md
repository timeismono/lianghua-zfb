# D02-B-C02 B7 资产定位只读审计（设计与 VM 盘点）

日期：2026-12-24
状态：**PARTIAL / B7 真实业务库 NOT_RUN**
基线：B5/B6 审计候选 `01ac4befc75a38853bb019cc19a19e3a532c153c`，
归档提交 `1cbdc7295b390c4b87e58b7010e17fd33dc1c1c7`。
本文件不替代 B5/B6 归档，不解除任何门禁。

## 1. 为什么需要 B7

B5/B6 真实业务库审计已确认：基金档案 30,915 行、持仓
268 行、新闻 40 行、实体链接 97 行；基金净值、ETF
日线、指数日线、股票日线与新闻基金影响均为 0 行；
0011 无日历表，B6-02 为 BLOCKED。空表本身不能区分
“从未尝试同步”“尝试过但全部失败/回滚”“成功写入
过但后来被删/写到了别的库”“条件从未成立所以没有
生成 impact”。B7 只读审计用业务库内已有的运行记录
与聚合分布回答这些机制问题，不采集新数据、不回填、
不迁移、不启停容器。

## 2. VM 历史资产盘点（387,768 条净值）

S02.1 报告记录：2026-12-16 在 VM 嵌入式 PostgreSQL
16.2 隔离库中，档案 30,927 只、净值 387,768 条、
有净值基金 144 只（2004-08-11 至 2026-12-16），
`available_at` 全 NULL/unknown。2026-12-24 对当前 VM
做了只读盘点（未启动任何旧数据库、未改动候选文件）：

- 搜索根：`~/workspace`、`~` 其余目录与 `/tmp`；
  排除 `.cache`、`.local`、`node_modules`、`.git` 与
  工具/其他项目目录（ORBIT、Lumivance、Blender 等）。
- PostgreSQL 数据目录（`PG_VERSION`）共 317 个，
  最早的修改时间是 2026-12-18；2026-12-18 之前
  为 0 个。最大候选约 42.5 MiB，均为后续 D02 测试
  实例（含 16 MiB WAL 与模板库），没有可识别为
  2026-12-16 S02.1 隔离库的候选。
- 大于 1 MiB 的数据文件（dump/backup/sql/sqlite/db/
  csv/parquet 等）中，与基金相关的最大文件是
  2026-12-18 的 D02-A 采集 SQLite（约 15.4 MB），
  不是 S02.1 的 387,768 条；其余大 SQL 文件是 ORBIT
  生产备份，与基金资产无关，不得打包或外传。
- 仓库全部 Git 历史中没有 dump、数据库文件或
  pgdata 路径；S02.1 提交只包含代码、报告与截图，
  没有原始响应包、行级哈希或备份清单。

结论：387,768 条在当前 VM 与仓库内**未找到**，状态
继续记 **NOT_ACCESSIBLE**。这不证明资产已丢失（可能
在已清理的临时目录、旧 VM 快照或所有者 PC 上），
也不证明可恢复。即使将来找到，因 `available_at`
全 NULL 且为 legacy 口径，仍须先做 PIT 治理才能
进入研究；D02-A 的 20,709 行是另一隔离实例、另一
版本表、6 只基金重采，与 387,768 无行级对账，
重叠 UNKNOWN，不得互相替代。

## 3. B7 指标与判读矩阵

入口：既有审计脚本加 `-IncludeAssetLocation` 开关。
不带开关时 B7 表不进入发现范围、B7 指标不运行；
带开关时身份锁定、0011 版本、发现、只读事务、
30 秒 statement_timeout、白名单 SQL、日志防伪与
fail-closed 合同全部沿用 B5/B6。B7 只输出聚合与
存在性计数：不输出 error/failure_reason 原文、
params JSON、数据源 detail、新闻标题/URL/raw，
不输出任何凭据。历史 failed sync 与空表记分布/
NO_DATA，不是质量判定；未知表、缺失预期表、负
计数、finished 早于 started 记 anomaly，退出码 2，
已完成观测保留。

| 指标 | 内容 | 能区分什么 |
|---|---|---|
| B7-01 | `quant2_sync_runs` 按 job/provider/status 聚合（fetched/inserted/updated/skipped/invalid 求和、error 存在计数、起止时间范围）+ `quant2_data_sources` 状态 | 无 sync_nav/nav_batch 记录 = 本库无尝试记录（不证明从未在别处尝试）；failed/partial 且 inserted=0 支持“尝试失败”；succeeded 且 inserted>0 但净值仍 0，则指向删除/异库/代码版本不一致，须另行调查 |
| B7-02 | 基金档案总数、占位名、来源/状态/质量分布、fetched 范围、`code_set_md5` | 档案机制与代码集合指纹；`code_set_md5` 定义为代码升序、以 LF 连接、无尾随换行后 MD5，可与隔离侧集合对账（隔离侧集合证据当前缺失，差 12 只仍 UNKNOWN） |
| B7-03 | ETF/指数档案数与占位档案、净值/ETF/指数/股票日线行数、实体数、日期与 fetched 范围 | 档案有而日线空 = 元数据成功、日线未落库；档案也空 = 元数据阶段即未成功；与 B7-01 的 sync_market 记录交叉判读 |
| B7-04 | 持仓按基金/报告期/来源分布、disclosed_on 空/非空、fetched 范围 | 268 行的构成与披露日期完整性；不把 report_period/fetched_at 当披露日 |
| B7-05 | 新闻源/抓取运行聚合、新闻时间范围、holds 链接、非重复候选对、disclosed_on basis、AMBIGUOUS/UNKNOWN 市场证据、eligible 候选、impacts 总数 | impacts=0 的机制：无 holds 链接 / basis 非 disclosed_on / 身份不确定 / eligible 候选存在但未触发计算（新闻早于 0011 或链接后未重算），四者可分 |
| B7-06 | public 表清单（估计行数、总字节）与 0011 迁移 42 张预期表对照 | 未知表/缺失预期表/版本表与日历表存在性；估计行数是 `reltuples`，不是精确计数，不得当资产计数 |

B7 汇总 `B7_ASSET_LOCATION_SUMMARY=OBSERVED` 只表示
六项指标都取得观测，不表示数据质量通过；任一项
NO_DATA/SCHEMA_MISSING/PERMISSION_DENIED/QUERY_FAILED/
anomaly 时为 PARTIAL。B5B6 汇总仍为 PARTIAL
（B6-02 BLOCKED），退出码 0 仍不是通过判定。

## 4. 验证状态

- 嵌入式 PostgreSQL（pgserver，非 Docker、非业务库）
  执行脚本中逐字提取的 B7 SQL：空表 NO_DATA、种子
  sync 历史/档案哈希/市场持仓新闻机制/表清单对照，
  且种子 error 原文不出现在输出行中。结果见本轮
  测试日志（证据包）。
- PowerShell SelfTest 新增 3 个场景（asset_location_clean、
  asset_location_missing_sync_table、
  asset_location_partial_failure），共 21 场景、静态
  检查 33 项；默认场景断言不出现 B7 行。Windows
  PS5.1 执行在本环境 **NOT_RUN**（无 PowerShell/
  Docker），旧 18/18、29/29 证据不转移到新脚本。
- 真实业务库 B7：**NOT_RUN**。运行前须独立复审、
  所有者在新候选上重跑 PS5.1 SelfTest 21/21 +
  静态 33/33，并明确批准只读查询；命令与隔离合同
  见 `D02-B-C02-B5-B6-READONLY-DESIGN.md` §6.1 与
  §8，审计命令末尾追加 `-IncludeAssetLocation`，
  其余参数不变。日志原件与 SHA256 回传归档后，
  才登记机制结论。

## 5. 停止条件与门禁

身份/版本/发现不符、自测不符、脚本哈希不符、Docker
路径非 genuine exe、发现未知表或写需求、凭据暴露
风险——立即停，不改参数重试，不迁移/回填/启停
容器，不在业务 Compose 目录 checkout/reset。
DATA_EVIDENCE / HISTORICAL_PIT / FUND_POLICY 仍
PARTIAL，AUTHORITATIVE_CALENDAR 仍 UNKNOWN，
CROSS_SOURCE_VERIFIED / FORMAL_RESEARCH / A03_ML /
实盘仍 BLOCKED；Qlib/Chronos 权重 0。总体
CONDITIONAL_PASS，B7 观测不扩大研究许可。
