# D02-B-C02 W1 实施报告

基线 `2b9c6e29fefde4ff64d071521182a351b2fcc411`；
RETURN_FOR_FIX 定向整改入口
`e741b4c6b63cfbe752c7de707b8226bda8c16659`（保持 W1
范围三项，见文末整改节）。head
`0025_quant2_d02b06_quality` 不变，Docker 必测仍 217
节点（W1 不新增、不删除、不弱化任何节点；仅加强既有
脚本合同节点断言）。业务代码零改动。

## 主脚本 ReadOnly-Verify（W1 传输重构）

- docker 只解析一次（`Get-Command -CommandType
  Application` 首命中）：`.exe` 用 ProcessStartInfo
  直调、无 shell；`.cmd/.bat` 垫片经 `cmd.exe /c` 且
  垫片路径只引一次；其他类型或路径含 `%`/引号
  fail-closed（NOT_ACCESSIBLE）。
- 每个 docker 参数必须匹配安全 argv 白名单
  （无空格/引号/管道/美元符/cmd 元字符），否则在
  启动进程前拒绝（unsafe_docker_argument_rejected）。
  无 PS 管道喂原生命令、无容器 shell、无 `-F "|"`
  （psql `-At` 默认分隔符即 `|`）。
- SQL 只以 UTF-8 无 BOM 字节写 stdin；管道与引号是
  数据不是 argv。只读事务、ROLLBACK、statement_timeout、
  ON_ERROR_STOP=1 全部保留，输出解析不变。
- 容器 `POSTGRES_USER/POSTGRES_DB` 用 printenv 读取
  （只读名字变量，密码变量从不读取/打印/传递），
  校验为普通标识符后作 `-U/-d`；缺失/非法在任何
  SQL 前 QUERY_FAILED。身份仍由
  current_database()/current_user 回读证明，env 值
  本身不打印。
- stdout/stderr 原始字节分离捕获、UTF-8 解码；stderr
  恒记日志（docker_stderr[...]）不吞、不变
  NativeCommandError；成功只看退出码。单次 docker
  调用超时（默认 90s，参数 5-600）杀进程并记
  docker_timeout。未预期异常经 trap 收敛为唯一
  QUERY_FAILED 状态行 + 退出 2；状态行恒恰一行，
  VERIFIED_READONLY 才退出 0。身份锁定（精确标签+
  working_dir+回读）、多容器/停止/版本/schema 状态
  语义全部保留。

## SelfTest（垫片合同一致 + 守卫）

- 工作根目录本身含中文+空格，垫片/项目/日志路径
  每场景都走所有者 profile 形态。
- 每场景执行前在同 PATH 的全新子 PowerShell 中验证，
  同一子进程内严格顺序：解析 docker（全命令类型）→
  比较命令类型/扩展名/完整路径与预期垫片 → 一致才
  调用已验证完整路径 probe。缺失/无效（无标记）/
  解析错位/类型不符四守卫场景证明 fail-closed 且
  不调用任何 Docker：替代命令只记录调用次数，
  不匹配时次数须为 0（不凭 exec 记录为空），主脚本
  根本不运行，真实 Docker 永不被误触。自测不碰
  真实容器/库/服务。
- 垫片严格断言 exec argv 形态（printenv 形与 psql
  形，含 ON_ERROR_STOP/-At/-U/-d 位置与无多余参数），
  记录每次 exec 目标、argv 行、user/db 参数对与完整
  stdin SQL；harness 逐场景核目标、参数值、exec
  次数、SQL 完整性（只读 begin/timeout/rollback 计数
  与 psql 次数相等、身份/发现/计数 SQL 齐全、无写
  关键字）、argv 无管道/引号/美元符/shell token、
  状态行恰一行且为期望值、退出码、子进程 stderr
  为空、日志文件存在且状态行恰一行。
- 子进程 stdout/stderr/退出码用 ProcessStartInfo
  分离捕获，不再 `2>&1` 合并。
- 动态场景 13 → 27：原 13 全保留，新增多精确标签、
  必需列缺失、容器 env 不一致、env 缺失、成功带
  stderr、SQL 超时、docker ps 失败、inspect JSON
  无效、垫片缺失/无效/错位/类型守卫、中文+空格
  profile 路径、日志 GUID 唯一（快速连续+并发四跑，
  各含自身状态、旧日志不变）。静态检查独立计数：
  自动变量碰撞 + W1 传输合同 + 入口门禁标记 +
  字面量单引号执行检查（展开形负对照）+ 守卫顺序
  索引比较 + 日志 GUID。汇总计数来自实际执行。

## 一键入口 W1-Acceptance-Entry（新增）

单函数 `Invoke-W1AcceptanceEntry` 顺序门禁、首败即停：
PS 恰 5.1 → 候选 HEAD 等于外部锁定 SHA 且 tracked
干净 → head 恰 0025 → 三脚本（Docker 验收/ReadOnly/
SelfTest）LF SHA256 等于外部锁定值（入口自身 SHA
记日志并由候选锁定绑定）→ SelfTest 子进程退出 0、
stderr 空、SELFTEST_RESULT=PASS 恰一且 passed=
scenarios、failed=0 → Docker `-PreflightOnly` 子进程
退出 0、stderr 空、PREFLIGHT_PASS 恰一、无 FAIL、
不冒充全量 PASS、preflight 日志存在且 PASS 恰一、
manifest SHA256 与子输出一致。全过才
`W1_ENTRY_PASS`（恰一、退出 0），否则
`W1_ENTRY_FAIL`（恰一、退出 1），无无条件 PASS。
范围诚实：入口只证自测+preflight，不跑 217 全量、
不验业务库。

## Docker 验收同风险只读审计

结论：无同故障。Docker 脚本本就 ProcessStartInfo
直调（UseShellExecute=false，只解析 .exe，不经
cmd/垫片）、无容器 shell、Quote-Arg 对内嵌双引号
fail-closed；Iso-Sql 的 SQL 含单引号与管道但作为
一个带空格参数被双引号包裹后直达 docker.exe，
引号完整、无二次解析。唯一同类残余：Quote-Arg
未处理“带空格且以反斜杠结尾”的参数（闭合引号
可被转义吞并下一参数）与换行；当前调用点无此
形态（ProjectDir 已 TrimEnd、上下文/凭据/挂载
均不以反斜杠结尾），仍作最小硬化：换行 fail-closed、
尾反斜杠加倍，并加合同断言。另把 W1 入口脚本纳入
manifest 白名单+must+C02 证据上下文（6→7 文件，
哈希绑定加强），217 节点与证据哈希机制不删不弱。

## 脚本 LF SHA256（锁定值）

| 脚本 | LF SHA256 |
|---|---|
| D02-B-C02-Docker-PG-Acceptance.ps1 | `43251e0c9580b78efa7eff2349571ce9e56cd4c64083345543c30abe938bf1ab` |
| D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1 | `9b15fc71869e34907432f3e36d75a352526618d226be00c0462056892e8a6d84` |
| D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1 | `73ade4cd7810a98b5f28f6ad3475e5ee87cf714d35afa6aa08031049c0919f39` |
| D02-B-C02-W1-Acceptance-Entry.ps1 | `0682965191ae7070b68a201ebf8bb272269c9d6f1ac4818ab29203a105576ff9` |

四脚本纯 ASCII、LF、无 BOM。Windows 实测 NOT_RUN，
停独立复审。

## RETURN_FOR_FIX 三项整改（入口 e741b4c6）

1. 字面量展开：SelfTest 静态检查
   `Contains("UTF8Encoding($false)")` 与
   `Contains("UseShellExecute = $false")` 双引号使
   `$false` 展开为 `False` 永不命中，改单引号字面；
   同类 `Contains("$")` 一并改单引号。四脚本全部
   Contains/-match/-notmatch/-replace/-split 参数已
   扫：无双引号含 `$` 的字面量参数残留（Docker 模板
   反引号转义 `` `$k `` 为正确字面，非检查参数）。
   验证执行检查表达式而非只查存在：静态检查以
   单引号针执行命中、展开形 `UTF8Encoding(False)` /
   `UseShellExecute = False` 作负对照须不命中，并
   以正则扫描自身无双引号 `$` 的 Contains/-match；
   Python 合同节点同扫。无 PowerShell 环境，
   PS 动态执行如实 NOT_RUN，83 Python 不证 PS 动态。
2. Assert-ShimHit 顺序：原为子进程先 `& docker
   __shim_probe__`、父进程后比路径，错位时已调用
   替代命令。改为同一子进程解析→比类型/扩展名/
   完整路径→一致才调用已验证完整路径；预期路径
   经环境变量传递不入引号参数。缺失/不匹配/类型
   不符不调用任何 Docker。错误解析强化：替代命令
   （错位 .cmd、类型 .ps1、无效 .cmd）只记录调用
   次数作错误目标证明，不匹配时次数须为 0，另核
   probe/docker 调用计数为 0，不凭
   exec_targets_all.txt 为空。
3. 业务核验日志：原秒级时间戳名 + AppendAllText，
   同秒重跑共用一文件。日志名加 GUID
   （`business-db-readonly-<秒>-<32位GUID>.log`），
   仍只追加不清不覆盖；新场景快速连续两跑+并发
   两跑（并发各用独立垫片目录、仅共享日志目录）
   核四路径互异、各含恰一自身状态、旧日志逐字
   不变。

参数传递修复（安全 argv/stdin/printenv）保留；
EvidenceStore、B05、迁移、main 未改；217 节点
零增删（仅加强既有合同节点断言），manifest 七
文件与证据上下文不变（无新增仓库文件）。

## 实机失败修复（入口 6de923e，探针分号）

所有者 PS5.1 实测 `scenarios=27 passed=3 failed=24
static_checks=40 static_failed=0`，子进程解析错误
`GetExtension(; $expectedPath)`。根因：探针片段数组
中逗号运算符优先级高于 `+`，25 片段全成独立元素，
分号 join 把分号插入表达式内部（详见根因报告续节
与证据包等价重构）。修复仅动 SelfTest 脚本：

- 探针改为单一 here-string 字面量，解析→比类型/
  扩展名/完整路径→一致才调用已验证完整路径的
  顺序、退出码与环境变量传路径全部保留；经
  `-EncodedCommand`（UTF-16LE Base64）传递，编码
  无空格/引号/分号，参数引用无法拆分代码。
- wrong/type 守卫新增期望子进程退出码片段
  （exit=4/exit=5）核对，解析错误回显源码片段
  不再误判守卫通过；替代命令调用计数 0 证明保留。
- 新增 4 项静态检查（静态 40→44）：传输形态、
  GetExtension 连续且无分号形、编码往返实执行
  （含中文样本）、here-string 单字面量；缺席针与
  连续针均拼接构造，防自匹配。
- 同类扫描四脚本数组顶层逗号+加号陷阱：修复前
  1 处、修复后 0；powershell.exe 调用盘点：
  `-Command` 清零，探针唯一 EncodedCommand，其余
  均为 `-File` 脚本路径。`child_count=0` 与
  `log_paths_not_unique count=0` 判定为守卫首错
  下游，非独立根因，日志 GUID 机制未改。
- 其余三脚本字节不变（LF SHA256 见上表，仅
  SelfTest 行更新）；业务代码/EvidenceStore/B05/
  迁移/main 未改，217 节点零增删，manifest 七
  文件不变，参数传递修复与前三项整改保留。
  Win PS5.1 动态 NOT_RUN，停独立复审。

## 探针修复轮（入口 6bfe8b2，预审 P1 + 静态自匹配）

入口候选 `6bfe8b219d2393503d0a7a833d32b972de0b5c1b`
预审自审 P1：Assert-ShimHit 子探针未设控制台输出
编码，父进程按 UTF-8 解码，中文+空格垫片路径在
从未通过的成功路径上可 fail-closed 误杀。本轮定向
修复（业务代码/EvidenceStore/B05/迁移/main 未改，
head 0025、217 节点零增删、manifest 七文件不变，
仅加强既有合同节点断言）：

1. 编码对：探针首句设 `[Console]::OutputEncoding`
   为 UTF-8 并校验 CodePage=65001，失败或未生效
   以 ASCII 标记 `shim_probe_output_encoding_utf8_failed`
   退出 7 且不调用任何命令；父进程显式识别 exit=7
   抛同名错误，捕获字节恒 UTF-8 解码。中文+空格
   垫片路径成功路径与失败路径均明确。编码对全审：
   主脚本/SelfTest/入口本已首设 UTF-8，Docker 验收
   脚本此前未设而入口按 UTF-8 解码其中文+空格日志
   路径，同类补首设（其 LF SHA256 已更新上表）。
   字节往返只证编码往返，不称子进程实测；PS5.1
   动态 NOT_RUN。
2. here-string 静态自匹配：原
   `probe_here_string_single_literal` 两针以连续字面
   写在检查表达式内，删真实探针仍可自匹配假过。
   改为 helper 内拼接构造针（连续针在全文件恰出现
   一次，即真实探针），并执行两负例：删真实探针
   赋值、改双引号 here-string，检查必须失败。
3. 传输变体回归：原缺席针只覆盖双引号命令参数与
   双引号分号空格 join，单引号/空格变体可绕过片段
   数组回归。新增执行型检测器覆盖命令参数单/双
   引号、引号内零/一/双空格与裸形（6 变体），及
   分号 join 单/双引号、分号前后零/一/双空格与
   引号前空格变体（8 变体），变体样本拼接组装防
   自匹配，本文件须干净。静态覆盖边界诚实声明：
   仅枚举的引号/空格形态的源码扫描，不证 PS 动态，
   不覆盖运行时拼装的分隔符/参数字符串。
4. 入口锁分母：入口此前只核 passed=scenarios>0，
   删场景可 26/26 假过。现锁 scenarios=27、
   passed=27、static_checks=51，且子输出场景名集
   与锁定 27 名集全等（行数/唯一/集合/PASS 行各
   恰 27），删/改名场景或删静态检查均首败停。
   静态检查 44→51（新增 7：命令变体、join 变体、
   here-string 删/双引号负例、编码首设、UTF-8
   中文空格路径往返、入口 27/51 锁），27 场景不变；
   期望汇总
   `scenarios=27 passed=27 failed=0 static_checks=51 static_failed=0`，
   取代此前 static_checks=44 期望。报告/runbook/
   矩阵计数已同步。

ReadOnly 脚本字节不变（LF SHA256 见上表）；其余
三脚本新 LF SHA256 见上表。Win PS5.1/Docker 217/
业务库 NOT_RUN，停独立复审。

## 实机失败修复轮（入口 aea1a494，shim_bad_exec_argv）

所有者 PS5.1 实测：探针过、env 过，第一次 psql exec
被垫片以 shim_bad_exec_argv/exit 8 拒绝（exec=3、
env_args=0、stdin 块=0）。根因见根因报告续节：
cmd 批处理参数分隔符含 equals，未加引号的
`ON_ERROR_STOP=1` 到达 docker.cmd 时拆为
ON_ERROR_STOP 与 1 两个位置参数（共 12 个），旧垫片
按 11 参数 exe 模型查 %~6 合并形，永不通过且在读
stdin 前拒绝。中文+空格路径/引号已被实机证明无误。

本轮定向修复（业务逻辑/PIT/迁移/main 未改，head
0025、217 节点零增删、manifest 七文件不变，仅加强
既有合同节点断言）：

1. SelfTest 垫片 dexecpsql 按 cmd 真实位置检查
   %~4=psql、%~5=-v、%~6=ON_ERROR_STOP、%~7=1、
   %~8=-At、%~9=-U，四次 SHIFT 依次取 user（非空）、
   核 -d、取 db（非空）、核无多余参数，全部通过后
   才记录 user|db 并读 stdin。参数/SQL 检查一项不跳；
   `%*` argv 行原形与 harness 逐行核对不变。拒绝只
   输出固定 reason token 标明失败检查项，不输出
   参数值（垫片仅合成场景存在）。
2. 主脚本安全 argv 白名单收紧：删除 comma（批处理
   分隔符同类，当前无调用点使用，未来含 comma 参数
   启动前 fail-closed）；equals 仅保留固定
   ON_ERROR_STOP=1 一处。容器身份、只读事务、
   ROLLBACK、ON_ERROR_STOP、statement_timeout、
   退出码/stderr 语义全部不变。
3. 静态检查计数不变（27 场景/51 静态/27 名集锁
   保留）：垫片拆分合同断言折入既有
   selftest_shim_guard_probe（拆分 token 位置、四次
   SHIFT、reason token、合并形缺席，针拼接防自匹配）；
   Python 合同节点同加垫片行序、reason 全集、白名单
   与等价 SHIFT 模拟正负例（无新增节点）。
4. Docker 验收/入口脚本字节不变；SelfTest 与
   ReadOnly 新 LF SHA256 见上表。Win PS5.1 动态
   NOT_RUN（等价模拟不冒充实机），停独立复审。

## 实机失败修复轮（入口 aebc7b3，SQL 误分类）

所有者实机 `scenarios=27 passed=17 failed=10
static_checks=51`：计数 SQL 含
pg_database_size(current_database())，旧垫片先
findstr current_database 把第三次 psql 误判 identity
并返回 identity.txt，actual_alembic 空致一切到达
计数场景 VERSION_MISMATCH（详根因报告续节，
11 到达 − required_table_missing 先 SCHEMA = 10）。

本轮定向修复（业务/PIT/迁移/main 未改，head 0025、
217 零增删、manifest 七文件不变）：

1. SelfTest 垫片按互斥独有标记分类：count
   `'DB_SIZE|'`、identity `'IDENTITY|'`、discover
   information_schema.tables；恰一命中返回对应
   文件，零/多标记 exit 8 固定 token fail-closed，
   不再有 current_database 首匹配与 count 兜底。
   分类在 stderr/hang/fail 之前完成并逐调用记录
   sql_class/return_file；完整 SQL 逐块记录不变。
   上轮 exec argv 参数检查（equals 拆 token、四次
   SHIFT、reason token）与 stdin 错误语义保留。
2. harness 逐场景强化：类序、每 SQL 块只读/
   timeout/ROLLBACK/恰一标记、计数含 current 仍
   count、IDENTITY 行恰一、第三次 DB_SIZE/
   ALEMBIC/COUNT 行。9999 打印、缺列 SCHEMA、
   stderr 成功 VERIFIED、失败/超时各自、四日志
   唯一旧不变由既有场景断言。
3. 主脚本仅加 SQL 类合同注释，SQL 文本/身份/只读/
   退出语义不变；Docker/入口字节不变。ReadOnly 与
   SelfTest 新 LF SHA256 见上表。27/51/名集锁保留
   （静态断言折入既有检查，Python 断言折入既有
   合同节点，无新增节点）。Win PS5.1/Docker 217/
   业务库 NOT_RUN，停独立复审。

## 实机失败修复轮（入口 4e61e348，返回行误判）

所有者实机 `scenarios=27 passed=25 failed=2
static_checks=51`，两失败仅 identity_row_count=0
expected=1（sql_query_failed / sql_timeout，状态
QUERY_FAILED 与 exit 2 均已正确）。根因：harness
按 psql 调用次数推断返回行，已提交但失败/超时的
身份 SQL 无 IDENTITY 行返回（详根因报告续节）。

本轮定向修复（主脚本字节不变，业务/PIT/迁移/main
未改，head 0025、217 零增删、manifest 七文件不变）：

1. SelfTest 新增纯函数 Get-SqlOutcomeReasons，
   22 个 Run-Scenario 逐一显式声明 SqlOutcome
   （all_sql_returned 10 / no_sql 8 /
   identity_returned 2 / identity_sql_failed 1 /
   identity_sql_timeout 1；守卫 4 + 日志 1 另有
   断言，合计 27）。成功恰一条精确 IDENTITY 行
   （mismatch 精确错行）+ discover/count 行；
   失败/超时零返回行、各自标记+reason、非零
   退出、QUERY_FAILED、无 VERIFIED、标记互斥，
   超时 elapsed 有界（Stopwatch 实测，>=4 且
   <25 秒，scenario 行新增 sql_outcome/elapsed_sec）。
   未声明 outcome fail-closed。
2. 同类一并修：count 行不再按 psql>=3 推断，
   discover 行纳入 all_sql_returned 断言，日志
   场景每跑核精确 IDENTITY/DB_SIZE 恰一；提交
   SQL 断言（垫片先验路径、argv/equals 拆分、
   stdin 完整块只读 timeout ROLLBACK、类序恰一
   独有标记、GUID 日志）全部保留。
3. 正反例：静态检查在 PS 内实际执行 helper
   （5 正例 + 15 负例，折入既有
   main_stderr_logged_exit_decides 保 51 不变）；
   Python 合同节点加 outcome 映射全表 + 等价
   模拟正反例（无新增节点，83 不变）。
   SelfTest 新 LF SHA256 见上表；其余三脚本
   字节不变。Win PS5.1/Docker 217/业务库
   NOT_RUN，停独立复审，勿跑入口。
