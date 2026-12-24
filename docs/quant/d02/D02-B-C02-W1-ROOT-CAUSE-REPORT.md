# D02-B-C02 W1 根因报告（Windows PS5.1 引号故障）

基线候选：`2b9c6e29fefde4ff64d071521182a351b2fcc411`
（head `0025_quant2_d02b06_quality`，Docker 必测 217 节点）。
P2.2 业务已过，本轮仅验收故障；不改业务代码、不迁移、
不启动/升级业务库、不合并、不正式研究、不实盘。

## 真实错误

所有者 PC 运行 SelfTest 时报 `-U ... not recognized`
（cmd.exe 的 “is not recognized as an internal or external
command” 类错误），位置在 SelfTest 调用主脚本处
（旧 SelfTest 约 126 行的原生调用）。旧主脚本 163-165 行：

```powershell
$sqlOut = $Sql | & docker exec -i $DbContainer sh -c `
  'psql -v ON_ERROR_STOP=1 -At -F "|" -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

## 根因链（逐环验证，非猜测）

1. PowerShell 侧字符串本身无误：单引号内 `$POSTGRES_USER`
   不展开，本意是交给容器内 sh 展开。
2. Windows PowerShell 5.1 是 legacy 原生参数传递：含空格
   的参数被整体加双引号，但参数内部已有的双引号不转义。
   拼出的原始命令行等价于
   `docker exec -i <c> sh -c "psql ... -F "|" -U "$POSTGRES_USER" -d "$POSTGRES_DB""`。
   Microsoft `about_Parsing` 明确：给批处理文件传参是把
   原始命令行字符串交给 cmd.exe；7.3 才改变原生参数
   解析（`$PSNativeCommandArgumentPassing`），5.1 无此
   变量，行为即 legacy。
3. SelfTest 的 docker 是 PATH 上的 `docker.cmd` 垫片，
   必然经 cmd.exe 二次解析。按 cmd 引号开关逐字扫描
   上述命令行：`-F ` 后的引号关闭引用，`|` 落在引号
   外，成为 cmd 管道运算符；右半段 `" -U "$POSTGRES_USER"
   -d "$POSTGRES_DB""` 被 cmd 当作一条新命令执行，
   首 token 即 `-U`，与真实错误逐字吻合。静态模型
   （引号开关扫描）复现：暴露管道恰 1 处，右半段以
   `-U` 开头（证据包 static-audit.log）。
4. 真实 `docker.exe` 路径同类损坏、表现不同：无 cmd
   二次解析，但 legacy 拼行使内嵌引号在 argv 解析时
   被剥离，容器 sh 收到未引用的 `|`，同样把 psql
   命令在管道处劈开，后半段 `-U ...` 在 sh 内报
   not found。即 exe/cmd 两种目标都坏，只是报错
   shell 不同；靠加转义无法同时满足两者。
5. 次生风险：旧 SelfTest 用 `2>&1` 合并子进程 stderr
   且 `$ErrorActionPreference=Stop`，原生 stderr 可变
   成终止性 NativeCommandError，掩盖状态行与退出码；
   旧主脚本 SQL 经 PS 管道喂原生命令，编码受
   `$OutputEncoding` 影响（5.1 默认非 UTF-8），且无
   超时、无 stderr 分离、无异常状态行。

结论：故障在传输层三层引号（PS 5.1 → cmd.exe/docker.exe
→ 容器 sh），不在 SQL、不在身份锁定逻辑。修复原则是
消除歧义而非叠加转义：argv 只允许无空格/引号/管道/
美元符的安全字符，SQL 只走 stdin 字节，彻底去掉
容器 shell 这一层。

## 证据边界

- 已证：旧代码文本、所有者真实错误、Microsoft 文档的
  legacy/batch 语义、引号开关静态模型、修复后静态
  合同（旧模式零残留）。
- 未证（NOT_RUN）：修复后脚本在所有者 Windows
  PowerShell 5.1 上的真实运行。开发环境无 Windows，
  不以 Linux/PS7 结果替代；停独立复审后由所有者
  按 runbook 实测。

## 续：所有者实机失败 6de923e（探针分号解析错误）

实机 PS5.1 结果：`SELFTEST_RESULT=FAIL scenarios=27
passed=3 failed=24 static_checks=40 static_failed=0`；
子 PowerShell 日志出现
`[System.IO.Path]::GetExtension(; $expectedPath)` 与
`GetExtension(; $resolved)` 解析错误（源码变量为
`$resolved`）。静态 40 全过说明旧静态检查未覆盖探针
构造本身。

### 根因链（定位到数组构造，非传输层）

1. 旧 `Assert-ShimHit` 把探针写成片段数组：15 条预期
   语句中 8 条由 `'...' + '...'` 跨行拼接，元素间以
   逗号分隔，共 25 个字符串片段、10 个顶层 `+`、
   14 个顶层逗号。
2. PowerShell 运算符优先级中逗号 `,` 高于 `+`
   （Microsoft about_Operator_Precedence：逗号在
   `+ -` 之前）。因此逗号先成组：
   `[s0,s1a] + [s1b,s2a] + ...`，数组加数组/字符串
   逐段拼接，最终 25 个片段全部成为独立元素，
   拼接从未在语句内发生。
3. 随后 `$probeParts -join "; "` 在每个片段之间插入
   分号，包括表达式内部，得到子进程实际收到的命令
   文本（开发侧按逗号优先语义从锁定 blob
   `6de923e` 等价重构，证据包 static-audit.log 全文）：
   `...GetExtension(; $expectedPath).ToLowerInvariant();`
   `...GetExtension(; $resolved)...`，与实机日志逐字
   吻合。最小复现即两片段
   `'$expectedExt = ...GetExtension(' + '$expectedPath)...'`
   在逗号数组中被拆开后分号连接。
4. 分号在数组构造 + join 步插入；ProcessStartInfo
   参数引用与 powershell.exe 命令解析只是忠实传递了
   已损坏的文本，不是插入点。子进程在解析期即失败，
   从未执行 Get-Command 解析/比对/调用，故真实
   Docker 未被触碰（fail-closed 方向正确，但全部
   正常场景被误杀）。
5. 下游连锁（非独立根因）：22 个正常场景在
   Assert-ShimHit 处抛错、主脚本未运行；日志唯一性
   场景同样在守卫处抛错，子进程从未启动，故
   `child_count=0`、`log_paths_not_unique count=0`
   是同一首错的下游计数，不另立根因。passed=3 与
   代码一致：missing/invalid 两守卫在子进程前抛错
   确定通过，第三个只能是 wrong/type 守卫之一——
   解析错误文本回显探针源码片段、恰含期望片段且
   替代调用计数为 0 而误判通过（具体哪个无完整
   日志不臆断）。修复同时给 wrong/type 守卫加期望
   子进程退出码片段（exit=4/exit=5），解析错误
   （退出码非 4/5）不再能误判通过。

### 修复

探针改为单一 here-string 字面量（解析→比类型/
扩展名/完整路径→一致才调用已验证路径，顺序与
退出码 3/4/5/6 不变），经 `-EncodedCommand`
（UTF-16LE Base64，powershell.exe 规定格式）传递：
编码文本无空格/引号/分号，ProcessStartInfo 参数
引用无法再拆分或二次解析代码。预期路径仍经环境
变量传递（中文+空格不入引号参数），不匹配不调用
任何 Docker、错误目标计数 0 证明保留。四脚本
同类扫描（数组内顶层逗号+顶层加号）：修复前恰
1 处（本探针），修复后 0 处；其他 powershell.exe
调用均为 `-File` 脚本路径（SelfTest→主脚本、入口
→SelfTest/预检），无代码文本拼接，`-Command`
已清零。新增 4 项静态检查（传输形态、GetExtension
连续、编码往返实执行、here-string 单字面量），
静态总数 40→44，针以拼接构造防自匹配真空。

证据边界：开发环境无 PS5.1，以上为源码静态 +
等价逻辑重构 + Python 合同执行证据，Win PS5.1
动态 NOT_RUN，不冒充实机通过。

## 续：探针编码 P1 与静态自匹配（入口 6bfe8b2 预审）

预审自审发现三处同类「从未通过的成功路径/检查
真空」问题，均为开发侧静态定位，非实机新失败：

1. 编码对不一致：探针子进程未设控制台输出编码，
   重定向管道下默认 legacy 代码页输出中文+空格
   垫片路径，父进程却按 UTF-8 解码比对，成功路径
   可在每轮 fail-closed 误杀（方向安全但永不通过）。
   修复：探针首句设 UTF-8 并校验 CodePage=65001，
   失败 exit 7 显式标记且不调用；父 UTF-8 解码
   不变并显式识别 exit=7。同审其余编码对：主脚本/
   SelfTest/入口已首设，Docker 验收脚本未设而入口
   UTF-8 解码其日志路径，同类补齐。
2. here-string 检查自匹配：检查针以连续字面写在
   检查表达式自身内，删真实探针赋值后针仍命中
   检查源码，检查真空。修复：helper 内拼接构造
   针，连续针全文件恰一次；删探针/双引号
   here-string 两负例执行必须失败。
3. 变体绕过与分母假过：缺席针只覆盖双引号形态，
   单引号/空格变体的命令参数与分号 join 可绕过；
   入口只核 passed=scenarios，删场景可缩小分母
   假过。修复：执行型检测器覆盖单/双引号与零/一/
   双空格变体（6+8，静态枚举边界如实声明，不证
   动态、不覆盖运行时拼装）；入口锁 27 场景名集
   全等 + static_checks=51。

证据边界：字节往返与变体/负例均为静态或等价执行
证据，不称 PS5.1 子进程实测；Win 动态 NOT_RUN。

## 续：所有者实机失败 aea1a494（shim_bad_exec_argv）

实机（Windows PS5.1.26100.10248，中文用户名、中文+空格
路径）：探针解析已过，进入业务库核验；
`container_env_user_db=present_validated_not_printed` 后
`docker_stderr[psql]: shim_bad_exec_argv`、
`docker_exit step=psql exit_code=8`、
`BUSINESS_DB_AUDIT_STATUS=QUERY_FAILED
reason=identity_query_failed`。unique_correct 计数
exec_count=3、psql_count=1、exec_env_args_count=0、
stdin_sql_blocks=0（成功预期 5 次 exec）；多场景第一次
psql 同失败。日志唯一性 log_count=4、unique=4 已成立，
四次查询状态非预期是本故障下游，不是日志重复。

### 逐项对账（确定结论，非推测）

主脚本 psql 调用 argv（Invoke-ReadOnlySql，11 个参数）：
`exec -i <container> psql -v ON_ERROR_STOP=1 -At -U
<user> -d <db>`，经 ProcessStartInfo 以
`cmd.exe /c ""<中文+空格路径>\docker.cmd" <joinedArgs>"`
启动垫片。cmd.exe 批处理参数分隔符为 space、tab、
comma、semicolon **与 equals**（引号外），故未加引号的
`ON_ERROR_STOP=1` 到达 docker.cmd 时被拆成两个位置
参数，垫片实际收到 **12 个参数**：

| 位置 | %1 | %2 | %3 | %4 | %5 | %6 | %7 | %8 | %9 | 10 | 11 | 12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 实际 | exec | -i | 容器 | psql | -v | ON_ERROR_STOP | 1 | -At | -U | user | -d | db |
| 旧垫片预期 | exec | -i | 容器 | psql | -v | ON_ERROR_STOP=1 | -At | -U | user | -d | db | — |

旧垫片 dexecpsql 第一处分歧即
`if not "%~6"=="ON_ERROR_STOP=1" goto dbadargv`：
%~6 恒为 `ON_ERROR_STOP`，永不等于合并形，必然跳
dbadargv 输出 shim_bad_exec_argv 并 exit 8，且在读
stdin 之前拒绝——与实机 exec_env_args_count=0、
stdin_sql_blocks=0、第一次 psql 即失败逐项吻合。
ps/inspect/printenv 参数无 equals，故探针、身份发现、
env 读取全部通过，中文+空格路径与引号包裹已被实机
证明无误；触发项是参数个数/位置（equals 分隔符拆分），
不是中文、空格或引号。主脚本 argv 对真实 docker.exe
正确（CRT 按空格分参，`ON_ERROR_STOP=1` 为一个参数）；
错在垫片按 exe 位置模型检查 .cmd 位置参数。

修复后垫片按真实位置检查：%~4=psql、%~5=-v、
%~6=ON_ERROR_STOP、%~7=1、%~8=-At、%~9=-U；
SHIFT 后 %~9=user（非空），SHIFT 后 %~9=-d，
SHIFT 后 %~9=db（非空），第四次 SHIFT 后 %~9 须空
（无多余参数），随后才记录 user|db 并读 stdin。
name/value 两 token 分别检查，信息量与合并形相等，
不跳任何参数/SQL 检查；`%*` 记录的 argv 行仍含
`ON_ERROR_STOP=1` 原形，harness 逐行核对不变。
拒绝时只输出固定 reason token（如
`shim_bad_exec_argv reason=psql_on_error_stop_value`，
标明哪项检查失败），从不输出参数值；垫片仅存在于
合成 SelfTest，真实业务路径无此输出。同类扫描：
主脚本全部 docker 调用参数中 equals 仅此一处；
白名单此前还放行 comma（另一批处理分隔符，当前无
调用点使用），已收紧为拒绝，semicolon/space/tab
本就拒绝；equals 仅保留给固定 ON_ERROR_STOP=1。

替代方案（主脚本给该参数加引号使 .cmd 收到合并形）
被否：会改变 `%*` 记录形态并引入 argv 引号，破坏
W1「argv 无引号」不变量，且真实 docker.exe 路径
本就正确；正确层是垫片按 cmd 语义建模。

证据边界：本 VM 无 Windows/PS5.1，动态复现 NOT_RUN。
开发证据为等价逻辑模拟（Python 复刻 cmd 批处理分隔符
与 SHIFT 语义：旧检查在 %~6 拒绝且 stdin 未读，新检查
通过并提取合成 user/db，六类变异全部拒绝）+ 源码
静态合同，不冒充实机；timeout 等此前被首错遮蔽的
下游场景（hang/stderr/fail 分支在 stdin 读取之后）
修复后首次可达，须所有者实测逐项确认，不假定同因
已全解。停独立复审。

## 实机失败修复轮（入口 aebc7b3，SQL 误分类）

所有者实机 Win PS5.1：`scenarios=27 passed=17
failed=10 static_checks=51 static_failed=0`。unique 等
预期 VERIFIED_READONLY 实际 VERSION_MISMATCH（exec=5、
psql=3）；alembic_version_mismatch 未打印
9999_unknown_revision；required_column_missing 预期
SCHEMA_MISMATCH 实际提前 VERSION_MISMATCH；
sql_stderr_on_success 第三次 psql 输出
IDENTITY|private_fund_manager|pfm 而非 ALEMBIC/COUNT；
log_unique 四日志唯一但状态错。

### 逐项对账（确定结论，非推测）

主脚本三次 psql SQL（完整文本见证据包 sql-1/2/3，
合成无凭据）：

| # | SQL | 独有标记 | 含 current_database | 旧垫片分支/返回 |
|---|---|---|---|---|
| 1 | identity | `'IDENTITY\|'` | 是（current_database()） | dident / identity.txt ✓ |
| 2 | discover | information_schema.tables | 否 | ddisc / discover.txt ✓ |
| 3 | count | `'DB_SIZE\|'` | **是**（pg_database_size(current_database())） | **dident / identity.txt ✗** |

旧垫片顺序：先 `findstr current_database` → dident，
再 information_schema → ddisc，否则 count。计数 SQL
第一行 DB_SIZE 查询含 current_database()，故第三次
psql 恒返回 identity 行。主脚本解析计数行得
actual_alembic 为空，状态序 missing_required →
VERSION → missing_columns，故：本应 VERIFIED 的场景
全 VERSION；9999 永不打印（count.txt 未被读）；
缺列场景在列检查前被 VERSION 截断；stderr 场景
第三次输出 IDENTITY 行；日志场景四跑同错（日志
唯一性本身成立）。到达计数 SQL 的场景共 11 个，
唯一通过的是 required_table_missing（SCHEMA 检查
在 VERSION 之前），11−1=10，与实机 failed=10 逐项
吻合。真实 docker/psql 不受影响：错在 SelfTest
垫片分类，主 SQL 文本未改（仅加合同注释）。

修复：三类互斥独有标记分类——count `'DB_SIZE|'`
（计数 SQL 首查恒有）、identity `'IDENTITY|'`、
discover information_schema.tables；恰一标记命中
才返回对应文件，零/多标记 fail-closed（exit 8，
固定 token shim_sql_class_unknown/ambiguous）。
垫片在 stderr/hang/fail 分支之前记录每调用
sql_class/return_file（sql_class_all.txt），完整
SQL 仍逐块记录 stdin_all。harness 逐场景核：类序
identity→discover→count、每完整 SQL 块只读
BEGIN/statement_timeout/ROLLBACK + 恰一独有标记 +
类序、计数块含 current_database() 仍须 count、
IDENTITY 行恰一、第三次 psql 须 DB_SIZE/ALEMBIC/
COUNT 行。由此错误版本打印 9999、缺列达 SCHEMA、
stderr 成功 VERIFIED、SQL 失败/超时各自
QUERY_FAILED、四日志不同且旧不变均由既有 27
场景直接断言，不跳删弱退出。静态 51/27 名集/
217/manifest 不变（断言折入既有检查与合同节点）。

证据边界：本 VM 无 Windows/PS5.1，动态 NOT_RUN。
开发证据为合成等价模拟（保存每完整 SQL、旧/新
命中分支与返回文件）+ Python 合同节点 + 静态
审计，不冒充实机。停独立复审。

## 实机失败修复轮（入口 4e61e348，返回行误判）

所有者实机 Win PS5.1：`SELFTEST_RESULT=FAIL
scenarios=27 passed=25 failed=2 static_checks=51
static_failed=0`。两失败均为唯一
`failure_reason=identity_row_count=0 expected=1`：
sql_query_failed（expected/actual QUERY_FAILED、
exit 2/2、日志 shim_sql_failure_stderr、psql exit 1、
reason=identity_query_failed）与 sql_timeout
（expected/actual QUERY_FAILED、exit 2/2）。

根因在 harness 断言，不在主脚本/垫片：旧断言按
psql 调用次数推断返回行（psql>=1 须一条 IDENTITY
行、psql>=3 须 DB_SIZE/ALEMBIC/COUNT 行）。失败/
超时场景身份 SQL 已提交（stdin/class/只读/
statement_timeout/ROLLBACK 记录齐全）但未成功
返回，主脚本记失败/超时标记后以 QUERY_FAILED
结束，根本不输出 IDENTITY 行——把「已提交」误当
「已返回」。同类复查：count 行 psql>=3 同病（计数
SQL 若失败/超时同样无行）；discover 行此前未断言；
日志场景成功路径未核身份/计数行；其余失败场景
（no_sql 类 psql=0、identity mismatch 类行确已
返回）旧断言恰好成立，故只此两场景失败，
25+2=27 逐项吻合。

修复：每 Run-Scenario 显式声明 SqlOutcome
（no_sql / identity_returned / all_sql_returned /
identity_sql_failed / identity_sql_timeout，未声明
fail-closed），Get-SqlOutcomeReasons 按 outcome
断言返回行：成功恰一条精确 IDENTITY 行（mismatch
为精确错行）+ all 时 discover/count 行；失败核
shim_sql_failure_stderr + docker_exit psql exit 1 +
reason=identity_query_failed；超时核
docker_timeout step=psql timeout_sec=5 + reason +
elapsed 有界（>=4s 且 <25s，垫片 hang 约 30s）；
失败/超时 IDENTITY/discover/count 行须零、
VERIFIED_READONLY 须零、退出非零、QUERY_FAILED，
且失败/超时标记互斥。提交 SQL 断言（容器/参数/
stdin 完整块只读 timeout ROLLBACK/类序恰一标记）
对失败/超时保留不变。静态正反例在 PS 内实际执行
helper（折入既有检查保 51），Python 等价模拟同
正反例。主脚本/业务/迁移/main 未改，27/51/名集/
217/manifest 不变。Win 动态 NOT_RUN，停独立复审。
