# D02-B-C02 W1 验收矩阵

基线 `2b9c6e29fefde4ff64d071521182a351b2fcc411`，
head `0025_quant2_d02b06_quality`，217 节点不变。

| # | 验收项 | 证据 | 状态 |
|---|---|---|---|
| R | 根因：PS5.1 legacy 引号 + cmd 管道二次解析劈开 `-U`，exe 路径同类损坏 | 根因报告 + 引号模型 + 所有者真实错误 | 开发已证 |
| T1 | 传输消除歧义：安全 argv 白名单、无 shell、无原生管道、SQL UTF-8 stdin | 主脚本 + 静态审计 + 合同节点 | 开发 PASS |
| T2 | 容器 env user/db 经 printenv 校验使用、密码不读不打印、回读身份不变 | 主脚本 + env 两场景（待 Win） | 开发 PASS / Win NOT_RUN |
| T3 | 只读/ROLLBACK/timeout/ON_ERROR 保留，stderr 不吞、退出码决定、异常唯一状态 | 主脚本 + stderr/超时场景（待 Win） | 开发 PASS / Win NOT_RUN |
| S | SelfTest 27 场景：中文/空格/组合/profile、多/停/标签/身份/版本/schema/env/SQL 完整/失败非零唯一错误 | SelfTest 脚本 + 静态场景清单 | **Win NOT_RUN** |
| G | 垫片同子进程解析→比类型/完整路径→一致才调用已验证路径；缺失/无效/错位/类型不调用任何 Docker（替代命令调用次数=0） | Assert-ShimHit + 四守卫场景（待 Win） | 开发 PASS / Win NOT_RUN |
| F1 | 字面量单引号：`$false` 不展开，展开形负对照不命中，四脚本无双引号 `$` 检查参数 | SelfTest 静态执行检查 + Python 合同同扫 | 源码静态 PASS / Win NOT_RUN |
| F2 | 业务日志 GUID 唯一名，快速连续+并发路径互异、各含自身状态、旧日志不变 | 主脚本 + log_unique_rapid_concurrent（待 Win） | 开发 PASS / Win NOT_RUN |
| E | 一键入口：候选/status/三脚本 SHA/自测退出码+SELFTEST/preflight 日志全过才 PASS，首败停 | 入口脚本 + 门禁顺序断言 | 开发 PASS / Win NOT_RUN |
| D | Docker 验收同风险审计：无同故障，Quote-Arg 最小硬化，入口入 manifest/证据 7 文件 | 实施报告 + 合同节点 | 开发 PASS |
| N | 217 节点零删零增、manifest/证据哈希不弱、head 0025、main 不变 | 节点差集 + git 核验 | PASS |
| B | C02 专项回归 83 passed，JUnit 留证 | 测试报告 + 证据包 | 开发 PASS |
| W | 所有者 PS5.1 入口实测（W1_ENTRY_PASS + 日志） | 待回传 | **NOT_RUN** |
| F | Docker 217 全量 + 业务库只读核验 | 后续独立步骤 | **NOT_RUN** |

结论：开发侧 CONDITIONAL_PASS，停独立复审；所有者
Windows/Docker 验收 NOT_RUN，不以开发 PASS 替代。

## 实机失败修复轮（入口 6de923e）

| # | 验收项 | 证据 | 状态 |
|---|---|---|---|
| R2 | 根因：探针片段数组逗号优先于 `+`，分号插入表达式内部，子进程解析失败 | 根因报告续节 + 等价重构与实机日志逐字吻合 | 开发已证；实机失败已证 |
| P1 | 探针单一 here-string + EncodedCommand（UTF-16LE Base64），解析→比对→调用顺序/退出码不变 | SelfTest + 静态审计 + Python 往返 | 开发 PASS / Win NOT_RUN |
| P2 | 同类陷阱四脚本清零；`-Command` 清零、其余 `-File` | 静态审计扫描+盘点 | 开发 PASS |
| P3 | 守卫 wrong/type 期望退出码 exit=4/5，解析错误不误判；替代调用计数 0 保留 | SelfTest 守卫场景（待 Win） | 开发 PASS / Win NOT_RUN |
| P4 | 静态检查 40→44（传输/连续/往返实执行/单字面量），27 场景不变 | 静态审计计数 | 开发 PASS / Win NOT_RUN |
| P5 | child_count=0、log_paths_not_unique=0 为首错下游，非独立根因 | 场景逻辑推理 | 待 Win 复测确认 |
| W2 | 所有者 PS5.1 入口复测（期望 static_checks=44） | 待回传 | **NOT_RUN** |

结论不变：开发侧 CONDITIONAL_PASS，停独立复审；
Windows/Docker 验收 NOT_RUN。

## 探针修复轮（入口 6bfe8b2）

| # | 验收项 | 证据 | 状态 |
|---|---|---|---|
| P6 | 探针首设 UTF-8 输出编码、校验 65001、失败 exit7 显式标记不调用；父 UTF-8 解码一致，中文+空格路径 | SelfTest 探针 + 静态索引序 + 字节往返（不称子进程实测） | 开发 PASS / Win NOT_RUN |
| P7 | here-string 检查去自匹配：拼接针、连续针恰一次、删探针/双引号负例执行失败 | SelfTest 静态负例 + Python 等价执行 | 开发 PASS / Win NOT_RUN |
| P8 | 命令/join 单双引号+零一双空格变体回归（6+8 全捕获、四脚本干净） | 执行型检测器；静态枚举形态边界已声明，不证动态 | 开发 PASS / Win NOT_RUN |
| P9 | 入口锁 scenarios/passed=27、static=51、27 名集全等，删场景/静态不假过 | 入口断言 + 合同节点 + 遗漏模拟 | 开发 PASS / Win NOT_RUN |
| P10 | Docker 脚本编码首设补齐编码对（入口 UTF-8 解码日志路径） | Docker 脚本 + 合同节点 | 开发 PASS / Win NOT_RUN |
| W3 | 所有者 PS5.1 入口复测（期望 static_checks=51，取代 W2 的 44） | 待回传 | **NOT_RUN** |

结论不变：开发侧 CONDITIONAL_PASS，停独立复审；
Windows/Docker 验收 NOT_RUN。

## 实机失败修复轮（入口 aea1a494，shim_bad_exec_argv）

| # | 验收项 | 证据 | 状态 |
|---|---|---|---|
| P11 | 根因：equals 为 cmd 批处理分隔符，ON_ERROR_STOP=1 拆两参数（12 个），旧垫片查 %~6 合并形永败于 stdin 前；中文+空格/引号无误 | 根因报告续节位置对账表 + 实机计数吻合 | 开发已证；实机失败已证 |
| P12 | 垫片按真实位置分查 name/value、四次 SHIFT、user/db 非空、无多余参数后才读 stdin；检查不跳 | SelfTest 垫片 + 行序/等价模拟合同断言 | 开发 PASS / Win NOT_RUN |
| P13 | bad-argv 只报固定 reason token、不泄参数值 | 11 token 全集断言 | 开发 PASS / Win NOT_RUN |
| P14 | 主白名单删 comma（分隔符同类），equals 仅固定一处 | 主脚本 + 合同断言 | 开发 PASS / Win NOT_RUN |
| P15 | 27/27/51+名集锁保留，217 零增删，head/main 不变 | 入口不变 + 节点差集 | PASS（静态） |
| W4 | 所有者 PS5.1 入口复测（期望 static_checks=51；下游 stdin/timeout/stderr 分支首次可达） | 待回传 | **NOT_RUN** |

结论不变：开发侧 CONDITIONAL_PASS，停独立复审；
Windows/Docker 验收 NOT_RUN。

## 实机失败修复轮（入口 aebc7b3，SQL 误分类）

| # | 验收项 | 证据 | 状态 |
|---|---|---|---|
| P16 | 根因：计数 SQL 含 pg_database_size(current_database())，旧垫片 current_database 首匹配误判 identity 返回 identity.txt；11 到达计数−required_table 先 SCHEMA=10 失败 | 根因续节三 SQL 对账表 + 合成模拟旧分类复现 | 开发已证；实机失败已证 |
| P17 | 互斥独有标记分类 DB_SIZE/IDENTITY/information_schema.tables，恰一命中，零/多 exit8 fail-closed，无兜底 | SelfTest 垫片行序 + 模拟 unknown/ambiguous | 开发 PASS / Win NOT_RUN |
| P18 | 每 psql 记录 sql_class/return_file + 完整 SQL；harness 核类序/逐块只读 timeout ROLLBACK/恰一标记/计数含 current 仍 count | harness 断言 + 合同节点 | 开发 PASS / Win NOT_RUN |
| P19 | 反例：9999 打印 VERSION、缺列 SCHEMA、stderr 成功 VERIFIED、失败/超时各自 QUERY_FAILED、四日志唯一旧不变 | 既有 27 场景期望 + 第三次行断言 | 开发 PASS / Win NOT_RUN |
| P20 | 上轮 exec 参数/stdin 错误检查保留；27/51/名集、217、manifest、head/main 不变 | 行序/节点差集/静态审计 | PASS（静态） |
| W5 | 所有者 PS5.1 入口复测（期望 scenarios=27 passed=27 static_checks=51） | 待回传 | **NOT_RUN** |

结论不变：开发侧 CONDITIONAL_PASS，停独立复审；
Windows/Docker 验收 NOT_RUN。

## 实机失败修复轮（入口 4e61e348，返回行误判）

| # | 验收项 | 证据 | 状态 |
|---|---|---|---|
| P21 | 根因：harness 按 psql 次数推断返回行，失败/超时已提交无行返回，两场景仅 identity_row_count 误判 | 根因续节 + 等价模拟旧推断复现 | 开发已证；实机失败已证 |
| P22 | 22 场景显式 SqlOutcome，成功精确 IDENTITY+discover/count，失败/超时零行+各自标记/reason/无 VERIFIED/非零，超时 elapsed 有界 | SelfTest helper + 映射全表 + 静态正反例执行 | 开发 PASS / Win NOT_RUN |
| P23 | 同类：count/discover/日志行断言按 outcome，提交 SQL（类序/只读/timeout/ROLLBACK/argv）保留 | harness 断言 + 合同节点 | 开发 PASS / Win NOT_RUN |
| P24 | 27/51/名集、217、manifest、head/main 不变，主脚本字节不变 | 静态审计/节点差集/哈希表 | PASS（静态） |
| W6 | 所有者 PS5.1 入口复测（期望 scenarios=27 passed=27 static_checks=51；两场景 sql_outcome/elapsed_sec 行） | 待回传 | **NOT_RUN** |

结论不变：开发侧 CONDITIONAL_PASS，停独立复审；
Windows/Docker 验收 NOT_RUN。

## VERSION_MISMATCH 适配轮（业务库 0011，独立候选）

| # | 验收项 | 证据 | 状态 |
|---|---|---|---|
| V1 | 允许集 {0009,0010,0011} 累积 schema 合同（迁移源码逐列核对），未知版本 VERSION_MISMATCH | Verify 脚本合同表 + 静态审计逐列对账 | 开发 PASS / Win NOT_RUN |
| V2 | 0011 缺 impacts 表/缺列 SCHEMA_MISMATCH，版本字符串不单独证明 | SelfTest 新场景期望 + 合同节点模型 | 开发 PASS / Win NOT_RUN |
| V3 | -ExpectedAlembic 只收窄不扩集；收窄不符/未知期望 VERSION_MISMATCH | SelfTest 两场景 + 静态 token | 开发 PASS / Win NOT_RUN |
| V4 | 场景 34/34、静态 52、入口名集锁同步；217 节点零增删，manifest 含三脚本新哈希 | 入口锁 + 节点差集 + manifest 清单核 | PASS（静态） |
| V5 | C02 Python 合同 83（折入既有节点，无新增） | pytest 83 passed + JUnit（证据包） | PASS（开发） |
| W7 | 所有者 PS5.1 入口复测（期望 scenarios=34 passed=34 static_checks=52） | 待回传 | **NOT_RUN** |
| W8 | Docker 217 全量重跑（新候选 manifest） | 待回传 | **NOT_RUN** |
| W9 | 业务库只读核验 -ExpectedAlembic 0011 重跑 | 待回传日志 | **NOT_RUN** |

1481539 的 SelfTest/Docker 证据不转移到本候选；
结论 CONDITIONAL_PASS（开发侧），停独立复审。

## 实机失败修复轮（候选 8d24f7e，三缺表/缺列场景）

| # | 验收项 | 证据 | 状态 |
|---|---|---|---|
| V10 | 根因：逗号返回行数组直管道 Where-Object，过滤不见逐行，discover 乱行/空，更早 missing_required_tables 掩盖合同 reason（状态/退出巧合正确） | 源码对账 + 等价模拟旧构造复现；实机 31/34、静态 52、入口 exit 1（日志在所有者 PC 不可得） | 开发已证；实机失败已证 |
| V11 | 修复：先赋值再过滤变量；三场景断言完整具体 reason（缺失表/列 + alembic），通用 discover/count 行保护保留 | SelfTest 三场景 + 静态折入合成执行/形态针 + 合同节点模拟新构造逐字命中、完整行 VERIFIED | 开发 PASS / Win NOT_RUN |
| V12 | 34 场景/52 静态/入口名集锁不变，原 27 与正向/未知版本场景不变；主脚本/入口/Docker 脚本字节不变 | 静态审计/哈希表 | PASS（静态） |
| V13 | C02 Python 合同 83（折入既有节点，无新增） | pytest 83 passed | PASS（开发） |
| W10 | 所有者 PS5.1 入口复测（期望 scenarios=34 passed=34 static_checks=52） | 待回传 | **NOT_RUN** |
| W11 | Docker 217 全量 + 业务库只读（入口 PASS 且复审后才跑） | 待回传 | **NOT_RUN** |

8d24f7e 证据不转移；结论 CONDITIONAL_PASS
（开发侧），停独立复审。
