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
