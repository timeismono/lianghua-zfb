# D02-B-C02 W1 实施报告

基线 `2b9c6e29fefde4ff64d071521182a351b2fcc411`，head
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
- 每场景执行前在同 PATH 的全新子 PowerShell 中验证：
  `Get-Command docker` 首命中恰为本垫片且垫片应答
  probe；垫片缺失/无效（无标记）/解析错位三场景
  证明守卫 fail-closed 且主脚本根本不运行，真实
  Docker 永不被误触。自测不碰真实容器/库/服务。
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
- 动态场景 13 → 25：原 13 全保留，新增多精确标签、
  必需列缺失、容器 env 不一致、env 缺失、成功带
  stderr、SQL 超时、docker ps 失败、inspect JSON
  无效、垫片缺失/无效/错位守卫、中文+空格 profile
  路径。静态检查独立计数：自动变量碰撞 + W1 传输
  合同 + 入口门禁标记。汇总计数来自实际执行。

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
| D02-B-C02-Docker-PG-Acceptance.ps1 | `603c24766095e6038b7620aded6bf7dc2359a6239ed22dababb3c641522dbdf3` |
| D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1 | `02c48a4d2103aeb714a3cf30ffe9215f73769f7079e5fad01062ef4eb31fdca0` |
| D02-B-C02-R2A-R1-P1-Business-DB-Verify-SelfTest.ps1 | `e61872626302966be079609a7d087fbe63bd17736995347b7c405cc49445b2a5` |
| D02-B-C02-W1-Acceptance-Entry.ps1 | `db32e5a554abad8ccfa1e88f4367ab9e7e702c8084508560cd1f253cc82500d7` |

四脚本纯 ASCII、LF、无 BOM。Windows 实测 NOT_RUN，
停独立复审。
