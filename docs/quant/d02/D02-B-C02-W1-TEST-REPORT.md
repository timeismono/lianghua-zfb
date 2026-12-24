# D02-B-C02 W1 测试报告

环境：开发环境 Python 3.12.3 / pytest。无 Windows、
无 PowerShell（pwsh/powershell 均不存在）、无 Docker
验收运行；Linux/PS7 不作替代。业务代码零改动，
P2.2 全后端 781 passed / 2 failed（既存 B05 300750）
结论不重跑不冒充，本轮只跑受影响面。RETURN_FOR_FIX
入口 `e741b4c6b63cfbe752c7de707b8226bda8c16659`，
保持 W1 范围三项整改。

证据三列分列，互不替代：源码静态（文本/正则/索引
执行检查）≠ 开发运行（Python 合同）≠ Win PS5.1
动态（所有者 PC）。83 Python 只证源码合同与业务
逻辑回归，不证任何 PowerShell 动态行为。

| 项目 | 源码静态 | 开发运行 | Win PS5.1 动态 |
|---|---|---|---|
| C02 全部专项 9 文件单轮 | — | **83 passed** / 0 failed / 0 skipped（JUnit 见证据包） | — |
| 字面量单引号（`UTF8Encoding($false)`、`UseShellExecute = $false` 命中，展开形 False 负对照不命中；四脚本 Contains/-match 等无双引号 `$` 参数） | PASS（Python 执行同表达式 + 正则扫描） | 合同节点含于 83 | **NOT_RUN**（静态检查待 PS5.1 执行） |
| Assert-ShimHit 顺序（解析→比类型/完整路径→调用已验证路径；无裸 docker probe；替代命令调用次数机制） | PASS（索引顺序断言） | 合同节点含于 83 | **NOT_RUN**（四守卫场景待实测） |
| 日志 GUID 唯一名（旧秒级名已删、只追加） | PASS | 合同节点含于 83 | **NOT_RUN**（快速连续+并发场景待实测） |
| 静态审计（四脚本 ASCII/LF/无 BOM、旧引号模式零残留、27 场景唯一、217 节点唯一、manifest 七文件三处一致、入口 PASS 门禁顺序、根因引号模型） | STATIC_AUDIT_RESULT=PASS | — | — |
| RequiredNodes 差集（入口 e741b4c6 vs 本候选） | removed=∅、added=∅、217=217 | — | — |
| 脚本 LF SHA256 | 见实施报告表（四脚本） | — | — |
| PS5.1 SelfTest 27 场景 | 场景清单静态核 | — | **NOT_RUN**（待所有者 PC） |
| 一键入口（自测+preflight） | 门禁顺序静态核 | — | **NOT_RUN**（待所有者 PC，Docker daemon 需运行） |
| Docker 217 全量 | 节点清单静态核 | — | **NOT_RUN** |
| 业务库只读核验 | — | — | **NOT_RUN**（本轮未连接） |
| Windows 实机 | — | — | **NOT_RUN** |

场景矩阵（SelfTest 动态 27，全部待 Win 实测）：
unique_correct、unique_wrong、multiple_postgres、
business_container_stopped、working_dir_mismatch、
labels_missing、chinese_path、space_path、
chinese_space_path、db_identity_mismatch、
alembic_version_mismatch、required_table_missing、
sql_query_failed、multiple_exact_labels、
required_column_missing、container_env_mismatch、
container_env_missing、sql_stderr_on_success、
sql_timeout、docker_ps_failed、inspect_json_invalid、
shim_missing_fail_closed、shim_invalid_fail_closed、
shim_wrong_resolution_fail_closed、
shim_type_mismatch_fail_closed、
chinese_space_user_profile_path、
log_unique_rapid_concurrent。
每场景核：唯一状态行、退出码、exec 目标/参数/次数、
stdin SQL 完整只读、子 stderr 为空、日志状态恰一；
四守卫场景核替代命令调用次数为 0 且主脚本不运行；
日志场景核快速连续+并发四路径互异、各含自身状态、
旧日志不变。

证据包：W1 六文档、候选节点清单、入口 diff、四脚本
副本、静态审计日志与脚本、C02 pytest 日志与 JUnit、
SHA256SUMS，ZIP 另给 SHA256。开发 PASS 不替代所有者
Windows/Docker 验收；结论 CONDITIONAL_PASS，停独立
复审。

## 实机失败修复轮（入口 6de923e）

所有者实机（PS5.1）：`SELFTEST_RESULT=FAIL
scenarios=27 passed=3 failed=24 static_checks=40
static_failed=0`，子进程 `GetExtension(; ...)`
解析错误。此为真实失败证据，不以开发结果覆盖。

证据三列分列：

| 项目 | 源码静态 | 开发运行 | Win PS5.1 动态 |
|---|---|---|---|
| 根因重构（锁定 blob 片段按逗号优先语义展开） | 25 片段全独立、分号插入与实机日志逐字吻合（static-audit.log） | Python 重构执行 PASS | 实机失败已证（6de923e） |
| 探针 here-string + EncodedCommand | 无片段数组/分号 join/裸命令参数；GetExtension 连续；解析→比对→调用顺序 | Python 提取探针 UTF-16LE Base64 往返 + argv 安全字符 PASS（合同节点内） | **NOT_RUN** |
| 同类陷阱扫描（四脚本数组顶层逗号+加号） | 修复前 1 处（探针）→修复后 0 | 静态审计 PASS | — |
| powershell 调用盘点 | `-Command` 0、EncodedCommand 探针唯一、其余 `-File` | 静态审计 PASS | **NOT_RUN** |
| 守卫退出码片段（exit=4/5） | 源码在位 | 合同节点断言 PASS | **NOT_RUN**（四守卫待实测） |
| C02 专项 9 文件单轮 | — | **83 passed** / 0 failed（JUnit 见证据包；无新增节点） | — |
| 场景/静态计数 | 27 场景唯一、静态 44（自动变量 17 + 命名 27） | 静态审计 PASS | **NOT_RUN**（期望 `scenarios=27 passed=27 failed=0 static_checks=44 static_failed=0`） |
| 217 节点差集 | removed=∅、added=∅、217 唯一 | — | Docker 217 **NOT_RUN** |
| child_count/log 唯一性 | 判定守卫首错下游（子进程未启动），非独立根因 | 场景逻辑静态推理 | **NOT_RUN**（修复后待实测） |

开发 PASS 不替代所有者 Windows/Docker 验收；
结论 CONDITIONAL_PASS（开发侧），停独立复审。

## 探针修复轮（入口 6bfe8b2）

证据三列分列，互不替代：

| 项目 | 源码静态 | 开发运行 | Win PS5.1 动态 |
|---|---|---|---|
| 探针编码首设（UTF-8/65001/exit7/父 UTF-8 解码，中文+空格路径） | PASS（提取探针索引序 + 拼接针防自匹配） | 合同节点含于 C02 专项；UTF-8 字节往返执行 PASS（不称子进程实测） | **NOT_RUN** |
| here-string 去自匹配（连续针恰一次；删探针/双引号负例执行失败） | PASS（正例真、两负例假，PS 静态与 Python 等价各执行） | 合同节点含于 C02 专项 | **NOT_RUN**（静态检查待 PS5.1 执行） |
| 命令/join 单双引号+零一双空格变体（6+8） | PASS（检测器执行：变体全捕获、四脚本干净；仅静态枚举形态，不证动态、不覆盖运行时拼装） | 合同节点含于 C02 专项 | **NOT_RUN** |
| 入口锁 27 名集 + static 51 | PASS（入口断言 + SelfTest 静态核入口 + Python 核 27 名全在入口） | 合同节点含于 C02 专项；遗漏模拟见证据包（26 名集/静态 50 均不等锁值） | **NOT_RUN** |
| Docker 脚本编码首设（同类编码对） | PASS | 合同节点含于 C02 专项 | **NOT_RUN** |
| C02 专项 9 文件单轮 | — | 见证据包日志/JUnit（无新增节点） | — |
| 场景/静态计数 | 27 场景唯一、静态 51（自动变量 17 + 命名 34） | 静态审计 PASS | **NOT_RUN**（期望 `scenarios=27 passed=27 failed=0 static_checks=51 static_failed=0`，取代 44 期望） |
| 217 节点差集 | removed=∅、added=∅、217 唯一 | — | Docker 217 **NOT_RUN** |

开发 PASS 不替代所有者 Windows/Docker 验收；
结论 CONDITIONAL_PASS（开发侧），停独立复审。

## 实机失败修复轮（入口 aea1a494，shim_bad_exec_argv）

所有者实机（PS5.1.26100.10248，中文+空格路径）：
探针/env 过，第一次 psql 被垫片拒绝
（shim_bad_exec_argv、exit 8、QUERY_FAILED/
identity_query_failed；unique_correct exec=3、
psql=1、env_args=0、stdin 块=0；日志 4/4 唯一，
状态非预期为本故障下游）。此为真实失败证据。

证据三列分列，互不替代：

| 项目 | 源码静态 | 开发运行 | Win PS5.1 动态 |
|---|---|---|---|
| 根因对账（equals 为 cmd 批处理分隔符，12 参数位置表，旧查 %~6 合并形永败、stdin 未读） | PASS（主脚本 argv/垫片检查逐项对账，与实机计数吻合） | 等价模拟：旧检查 %~6 拒绝、新检查通过提取合成 user/db | 实机失败已证（aea1a494） |
| 垫片拆分 token 检查（%~6/%~7 分查 name/value、四次 SHIFT、user/db 非空、无多余参数） | PASS（行序断言 + 静态折入既有检查，针拼接防自匹配） | 合同节点内等价模拟正例 + 六变异（值改 0/缺 -At/多余参数/缺 db/错 -U/引号合并形）全拒绝 | **NOT_RUN** |
| bad-argv reason token（固定词表、不输出参数值） | PASS（11 token 全集断言） | 合同节点含于 C02 专项 | **NOT_RUN** |
| 主白名单删 comma（分隔符同类收紧） | PASS（正则断言；全部调用点参数无 comma） | 合同节点含于 C02 专项 | **NOT_RUN** |
| 此前被首错遮蔽的下游（stdin 读取、hang/timeout、stderr 成功/失败、计数 SQL、日志场景状态） | 逐分支静态审计（findstr stdin、ping hang、findstr 分流） | — | **NOT_RUN**（修复后首次可达，待实测，不假定同因全解） |
| C02 专项 9 文件单轮 | — | **83 passed** / 0 failed（无新增节点，JUnit 见证据包） | — |
| 场景/静态计数 | 27 场景唯一、静态 51 不变（断言折入既有检查） | 静态审计 PASS | **NOT_RUN**（期望 `scenarios=27 passed=27 failed=0 static_checks=51 static_failed=0`） |
| 217 节点差集 | removed=∅、added=∅、217 唯一 | — | Docker 217 **NOT_RUN** |

开发 PASS 不替代所有者 Windows/Docker 验收；
结论 CONDITIONAL_PASS（开发侧），停独立复审。

## 实机失败修复轮（入口 aebc7b3，SQL 误分类）

所有者实机：`scenarios=27 passed=17 failed=10
static_checks=51 static_failed=0`（unique 等
VERSION_MISMATCH exec5/psql3；9999 未打印；缺列
提前 VERSION；sql_stderr 第三次 IDENTITY 行；
log 四唯一状态错）。根因：计数 SQL 含
current_database() 被旧垫片首匹配误判 identity。

证据三列分列，互不替代：

| 项目 | 源码静态 | 开发运行 | Win PS5.1 动态 |
|---|---|---|---|
| 根因对账（三完整 SQL/标记/current 含否/旧分支返回；11 到达−1=10 失败） | PASS | 合成模拟保存 sql-1/2/3 + 旧分类 identity.txt 复现 | 实机失败已证（aebc7b3） |
| 独有标记分类（DB_SIZE/IDENTITY/information_schema.tables 恰一，零/多 exit8） | PASS（垫片行序 + 静态折入，旧 needle 缺席） | 模拟三类正确、计数含 current 仍 count、unknown/ambiguous 拒绝 | **NOT_RUN** |
| harness 逐 SQL 断言（类序/完整块只读 timeout ROLLBACK/恰一标记/IDENTITY 恰一/DB_SIZE·ALEMBIC·COUNT） | PASS | 合同节点内等价模拟 | **NOT_RUN** |
| 状态反例（9999 VERSION 打印/缺列 SCHEMA/stderr VERIFIED/失败·超时 QUERY_FAILED/四日志唯一旧不变） | PASS（既有场景期望不变） | 模拟状态序全对 | **NOT_RUN** |
| 上轮参数检查保留（equals 拆 token/四 SHIFT/reason/stdin 错误） | PASS（行序断言不变） | 合同节点 | **NOT_RUN** |
| C02 专项 9 文件单轮 | — | 见证据包日志/JUnit（无新增节点） | — |
| 场景/静态计数 | 27 场景唯一、静态 51 不变 | 静态审计 PASS | **NOT_RUN**（期望 `scenarios=27 passed=27 failed=0 static_checks=51 static_failed=0`） |
| 217 节点差集 | removed=∅、added=∅、217 唯一 | — | Docker 217 **NOT_RUN** |

开发 PASS 不替代所有者 Windows/Docker 验收；
结论 CONDITIONAL_PASS（开发侧），停独立复审。

## 实机失败修复轮（入口 4e61e348，返回行误判）

所有者实机：`scenarios=27 passed=25 failed=2
static_checks=51 static_failed=0`，两失败仅
identity_row_count=0 expected=1。修复前后断言：
旧 psql>=1=>IDENTITY 恰一、psql>=3=>count 行；
新按显式 SqlOutcome 断言返回行（成功精确行、
失败/超时零行+各自标记+reason+无 VERIFIED+
超时 elapsed 有界），提交 SQL 断言不变。

证据三列分列，互不替代：

| 项目 | 源码静态 | 开发运行 | Win PS5.1 动态 |
|---|---|---|---|
| 根因对账（提交≠返回；两场景状态/exit/标记已对、仅行断言错；其余 25 成立原因逐类） | PASS | 等价模拟旧推断复现两失败 | 实机失败已证（4e61e348） |
| outcome 映射（22 场景显式声明：all 10/no_sql 8/identity 2/failed 1/timeout 1；守卫+日志另断言） | PASS（映射全表断言） | 合同节点内 | **NOT_RUN** |
| 成功正例（精确 IDENTITY 恰一 + TABLE/DB_SIZE/ALEMBIC/COUNT；mismatch 精确错行） | PS 静态执行 helper 正例（折入既有检查） | Python 等价模拟正例 PASS | **NOT_RUN** |
| SQL 失败独立证据（shim_sql_failure_stderr + docker_exit psql exit1 + reason，零行无 VERIFIED） | 同上正例 | 等价模拟 PASS | **NOT_RUN**（期望 scenario 行 sql_outcome=identity_sql_failed） |
| SQL 超时独立证据（docker_timeout timeout_sec=5 + reason，零行无 VERIFIED，elapsed>=4 且<25） | 同上正例 | 等价模拟 PASS | **NOT_RUN**（期望 sql_outcome=identity_sql_timeout + elapsed_sec 有界） |
| 负例（成功零/错行、缺 count、失败/超时带 IDENTITY 或 VERIFIED、缺标记、exit0、标记互串、超时 31s/1s、no_sql 带行、未声明 outcome） | PS 静态执行 15 负例全拒绝 | Python 等价模拟 17 负例全拒绝 | **NOT_RUN** |
| 同类复查（count/discover/日志场景行断言；提交 SQL 类序/只读/timeout/ROLLBACK 保留） | PASS | 合同节点 | **NOT_RUN** |
| C02 专项 9 文件单轮 | — | **83 passed** / 0 failed（JUnit 见证据包；无新增节点） | — |
| 场景/静态计数 | 27 场景唯一、静态 51 不变（自动变量 17 + 命名 34） | 静态审计 PASS | **NOT_RUN**（期望 `scenarios=27 passed=27 failed=0 static_checks=51 static_failed=0`） |
| 217 节点差集 | removed=∅、added=∅、217 唯一 | — | Docker 217 **NOT_RUN** |

开发 PASS 不替代所有者 Windows/Docker 验收；
结论 CONDITIONAL_PASS（开发侧），停独立复审。

## VERSION_MISMATCH 适配轮（业务库 0011，独立候选）

设计依据：迁移链线性纯增量。0009 建 news 表；
0010 holdings 加 raw_security_code/market/exchange/
security_id；0011 news_fetch_runs 加 retry_count/
failure_reason、news_items 加 available_at_basis/
ingestion_mode、news_events 加 direction/intensity，
新建 quant2_news_fund_impacts（19 列）；funds/nav
未触碰。故允许集 {0009,0010,0011} 各带累积合同，
而非仅改字符串到 0011；业务库验收命令以
-ExpectedAlembic 0011 收窄锁定基线，旧版本 VERIFIED
只证明该版本合同，不冒充业务基线通过。

| 项目 | 源码静态 | 开发运行 | Win PS5.1 动态 |
|---|---|---|---|
| 合同逐列对账（0010 4 列、0011 6 列+impacts 19 列，迁移源码提取比对脚本与 SelfTest 行） | PASS | 静态审计脚本 PASS | **NOT_RUN** |
| 新场景 7（0010 完整/缺列、0011 完整/缺表/缺列、收窄不符、未知期望拒绝）+ 9999 保留 | 34 名集入口锁 | 合同节点 outcome 映射全表 | **NOT_RUN**（期望 scenarios=34 passed=34 static_checks=52） |
| C02 专项 9 文件 | — | **83 passed** / 0 failed（JUnit 见证据包；无新增节点） | — |
| 217 节点差集 / manifest | removed=∅、added=∅、217 唯一；三脚本在 manifest 清单 3 处以上，哈希随候选更新 | — | Docker 217 **NOT_RUN** |
| 业务库只读（0011 收窄） | runbook 命令 | — | **NOT_RUN** |

开发 PASS 不替代所有者 Windows/Docker/业务库验收；
1481539 证据不转移。结论 CONDITIONAL_PASS
（开发侧），停独立复审。
