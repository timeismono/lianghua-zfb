# D02-B-C02 W1 对抗自审

范围：消费链全程（入口 → SelfTest 垫片 → 主脚本 →
docker.exe/cmd 垫片 → psql stdin → 状态/日志/退出码；
Docker preflight → manifest/证据上下文/JUnit 节点）。
开发静态审计 PASS（证据包 static-audit.log）；Windows
PS5.1 实测 NOT_RUN，不以 Linux/PS7 替代。

## 反例逐项

| # | 反例 | 预期 | 机制 |
|---|---|---|---|
| 1 | argv 含管道/引号/美元符/空格 | 启动前拒绝 | 安全白名单 + 垫片 argv 形态断言 + harness 逐行核 |
| 2 | docker 解析到 .ps1/函数/未知类型 | NOT_ACCESSIBLE | CommandType Application + 扩展名白名单 |
| 3 | 垫片缺失/无标记/解析到别处/类型不符（.ps1） | 自测 fail-closed、不调用任何 Docker、主脚本不运行 | 同子进程解析→比类型/完整路径→一致才调用已验证路径；四守卫场景核替代命令调用次数=0（不凭 exec 记录空） |
| 4 | 真实 Docker 被自测误触 | 永不 | 调用前先比对完整路径，裸 `docker` probe 已删（静态索引顺序+无裸调用断言） |
| 5 | 容器 env 缺失/多行/含空格/超长 | SQL 前 QUERY_FAILED | printenv 单行+标识符正则+长度上限 |
| 6 | env user/db 与期望不一致 | 用 env 值连接、回读后 IDENTITY_MISMATCH | container_env_mismatch 场景核 argv 参数对 |
| 7 | 密码泄漏 | 从不读取 | 主脚本无 POSTGRES_PASSWORD 字面量（静态断言） |
| 8 | SQL 被截断/写关键字混入 | harness 判 FAIL | stdin 全量记录：begin/timeout/rollback 计数=psql 次数、无写关键字 |
| 9 | stderr 成功时出现 | 记日志、不判失败 | sql_stderr_on_success；退出码决定 |
| 10 | stderr 失败时出现 | 记日志、QUERY_FAILED、退出 2 | sql_query_failed 核 marker 在 stdout 日志 |
| 11 | 子进程 stderr 变 NativeCommandError | 不可能 | 全程 ProcessStartInfo 分离捕获，无 2>&1 |
| 12 | SQL 挂死 | 有界超时、唯一状态、非零退出 | sql_timeout（5s）核 docker_timeout |
| 13 | 未预期异常 | 唯一 QUERY_FAILED、退出 2 | trap + Finished 守卫 + exit 兜底 |
| 14 | 状态行重复/缺失/冒充成功 | harness/入口判 FAIL | 状态计数恰一；入口 PASS 标记恰一且在全部门禁后 |
| 15 | 多精确标签/唯一错容器/停止/标签缺失 | 不 exec、不 fallback | 原场景保留 + multiple_exact_labels，exec 次数核 0 |
| 16 | 中文/空格/组合/profile 路径 | 全通 | 工作根中文+空格 + 四类路径场景；垫片路径同形态 |
| 17 | 版本/schema/列/身份不一致 | 唯一正确错误状态 | alembic/table/column/identity 场景各核状态+退出+exec 次数 |
| 18 | 入口自证候选/脚本哈希 | 不可能 | 期望 SHA 全由外部参数锁定，格式不合 fail-closed |
| 19 | preflight 冒充 217 全量 PASS | 入口判 FAIL | 断言无 ACCEPTANCE_PASS、日志 PASS 恰一、manifest 一致 |
| 20 | 217 节点被删/跳/弱 | 不可能 | 节点集差集为空（217 唯一），仅加强既有合同断言 |
| 21 | manifest/证据文件被换 | preflight 判 FAIL | 入口纳入白名单+must+证据上下文（7 文件哈希绑定） |
| 22 | Quote-Arg 尾反斜杠吞参数 | 已硬化 | 换行拒绝、尾反斜杠加倍、合同断言 |
| 23 | 自动变量碰撞（$matches 等） | 静态判 FAIL | SelfTest 静态检查逐变量扫描主脚本 |
| 24 | 单行输出 unrolling 误读 | 不发生 | 行集函数以逗号返回保数组，计数/遍历均按数组 |
| 25 | 静态针双引号 `$false` 展开为 False 永不命中 | 静态判 FAIL | 单引号字面 + 展开形负对照执行检查 + 自身双引号 `$` 参数正则扫描 |
| 26 | 守卫先调用替代 docker 后比路径 | 不调用 | 子进程内比对在调用前；替代命令只记调用次数，不匹配须 0 |
| 27 | 同秒重跑/并发共用日志互相覆盖 | 路径互异、旧不变 | 日志名 GUID + 只追加；快速连续+并发四跑场景核 |

## 残余风险（诚实保留）

- cmd.exe /c 双引号包裹中文+空格垫片路径、findstr
  读 stdin、ping 挂死后孤儿进程持管道等行为只能在
  所有者 PS5.1 实测证明；开发侧仅静态+模型证据，
  故 W1 结论为开发 CONDITIONAL_PASS、Win NOT_RUN。
- printenv 读取 user/db 名字（非密码）并作 argv：
  名字本就出现在身份回读日志中，不新增泄漏面；
  值不打印、非法即拒。
- 入口要求 PS 恰 5.1：所有者若改用 PS7 验收会被
  拒绝，这是刻意的证据边界，不是兼容缺陷。
- Docker Quote-Arg 仍拒绝内嵌双引号（fail-closed）；
  未来新增含引号参数必须改走 stdin/文件，不得放宽。

## 禁区核验

无业务代码改动、无迁移（head 0025 不变）、无服务
启动、无业务库连接/升级、无采集、无合并 main
（a0da1a2 不变）、无正式研究/实盘、无删跳弱历史
节点（300750 两既存失败未触碰）。停独立复审。

## 实机失败修复轮反例（入口 6de923e）

| # | 反例 | 预期 | 机制 |
|---|---|---|---|
| 28 | 代码片段数组逗号+拼接混用，片段 flatten 后分号连接 | 不发生 | 探针单一 here-string；四脚本同类扫描 0；静态检查禁片段数组/分号 join |
| 29 | 子进程代码被参数引用拆分/二次解析 | 不发生 | EncodedCommand 编码无空格/引号/分号，单 argv token；往返实执行检查 |
| 30 | 解析错误回显源码片段误判守卫通过 | 判 FAIL | wrong/type 守卫核期望退出码 exit=4/5，片段在场不够 |
| 31 | 静态针自匹配真空（针文本本身满足检查） | 不真空 | 缺席针/连续针拼接构造，仅探针字面量可满足 |
| 32 | 守卫首错连锁误报多根因（child_count/log 计数） | 单根因 | 子进程未启动的下游计数明确标注，修复后实机复测确认 |
| 33 | 编码含中文/空格/引号样本损坏 | 往返逐字相等 | 静态往返检查含中文名样本；路径仍走环境变量不入编码 |

残余：EncodedCommand 子进程、here-string 探针、
中文+空格 .cmd 调用仍只能由所有者 PS5.1 实测
证明；开发侧静态+等价重构+Python 合同证据，
Win NOT_RUN。

## 探针修复轮反例（入口 6bfe8b2）

| # | 反例 | 预期 | 机制 |
|---|---|---|---|
| 34 | 子探针 legacy 编码输出中文+空格路径、父 UTF-8 解码乱码 | 成功路径不误杀 | 探针首设 UTF-8+校验 65001，父 UTF-8 解码；字节往返执行核（不称子进程实测） |
| 35 | 编码设置失败后继续解析/调用 | 不调用、显式失败 | exit 7 + ASCII 标记，父显式识别 exit=7 抛错 |
| 36 | 删真实探针后 here-string 静态检查自匹配假过 | 判 FAIL | 针拼接构造、连续针恰一次；删探针负例执行 |
| 37 | 探针改双引号 here-string（变量展开风险） | 判 FAIL | 双引号负例执行，检查须假 |
| 38 | 单引号/空格变体命令参数或分号 join 绕过片段数组禁令 | 静态判 FAIL | 执行型检测器 6+8 变体全捕获；边界：仅枚举引号/空格形态，运行时拼装不覆盖，不称动态证明 |
| 39 | 删一场景后入口 26/26 假过 | 入口首败停 | 锁 27/27/51 + 27 名集全等（行数/唯一/PASS 行各 27） |
| 40 | 删一静态检查后分母缩小假过 | 入口首败停 | static_checks 恰 51 锁 |
| 41 | Docker preflight 中文+空格日志路径 legacy 编码、入口 UTF-8 解码乱码 | 不误杀 | Docker 脚本首设 UTF-8 补齐编码对 |

残余：探针编码成功路径、入口 27/51 锁、变体检测器
在 PS5.1 的真实执行仍只能由所有者实测证明；开发侧
静态+等价执行+Python 合同证据，Win NOT_RUN。
运行时拼装分隔符/参数字符串不在静态枚举覆盖内，
如实保留为残余，不以静态 PASS 冒充动态保证。

## 实机失败修复轮反例（入口 aea1a494）

| # | 反例 | 预期 | 机制 |
|---|---|---|---|
| 42 | argv 含 equals 被 cmd 批处理拆参，垫片按 exe 位置查合并形永败 | 按真实位置分查 | %~6=ON_ERROR_STOP、%~7=1 分别核，四次 SHIFT 取 user/db；等价模拟旧败新过 |
| 43 | 为凑 PASS 跳过 ON_ERROR_STOP 检查 | 不跳 | name/value 两 token 全查，变异值 0 被拒（模拟负例）；`%*` 原形 harness 逐行核 |
| 44 | user/db 缺失或多余参数被放行读 stdin | 拒绝 | user/db 非空 + 第四次 SHIFT 后 %~9 须空，全部在 stdin 读取前 |
| 45 | 诊断输出泄漏真实 user/db/路径 | 不泄 | 只输出固定 reason token 词表，无参数值；垫片仅合成场景，真实路径无垫片 |
| 46 | comma/semicolon 参数未来被批处理静默拆分 | 启动前拒绝 | 白名单删 comma，semicolon/space/tab 本就拒绝；equals 仅固定 ON_ERROR_STOP=1 |
| 47 | 给参数加引号绕拆分、破坏 argv 无引号不变量 | 不采用 | 垫片按 cmd 语义建模，主 argv 对 docker.exe 原样正确 |
| 48 | 日志唯一性被误判为本轮故障 | 不误判 | 实机 log 4/4 唯一已成立，状态非预期为 psql 首错下游 |
| 49 | timeout/stderr 等下游假定同因已解 | 不假定 | hang/stderr/fail 分支在 stdin 后、此前不可达，逐分支静态审计 + 实测 NOT_RUN 明示 |

残余：垫片拆分检查、stdin findstr 读取、timeout
孤儿 ping 持管道、并发日志状态在 PS5.1 的真实执行
仍只能由所有者实测证明；开发侧静态+等价模拟+
Python 合同证据，Win NOT_RUN。

## 实机失败修复轮反例（入口 aebc7b3，SQL 误分类）

| # | 反例 | 预期 | 机制 |
|---|---|---|---|
| 50 | 计数 SQL 含 current_database() 被判 identity | 判 count | 独有标记 'DB_SIZE\|'，current 永不作类标记；harness 断言计数块含 current 且类序第三为 count |
| 51 | identity/discover 标记与计数重叠误判 | 恰一 | 三标记互斥逐块断言 marker_hits=1；多标记垫片 ambiguous exit8 |
| 52 | 未知 SQL 兜底返回 count 掩盖主脚本变更 | fail-closed | 零标记 unknown exit8，无 else 兜底 |
| 53 | 错误版本被空 alembic 掩盖、9999 不打印 | 打印 9999 | 第三次须 ALEMBIC 行恰一 + 场景 substring 9999_unknown_revision |
| 54 | 缺列被提前 VERSION 截断 | SCHEMA | 计数正确返回正确版本后列检查达 SCHEMA；场景期望不变 |
| 55 | stderr 成功第三次返回 IDENTITY 行致 VERSION | VERIFIED | IDENTITY 行恰一 + DB_SIZE/ALEMBIC/COUNT 行断言，stderr 标记仍须日志 |
| 56 | SQL 失败/超时分类记录缺失或互串 | 各自 QUERY_FAILED | 分类记录在 hang/fail 前，类序仍核；失败/超时场景期望分离 |
| 57 | 每 SQL 只读/timeout/ROLLBACK 只查总量不查逐块 | 逐块核 | 完整 SQL 分块逐块断言三件 + 恰一标记 |
| 58 | 四日志唯一但状态错/旧日志被改 | 唯一+VERIFIED+旧不变 | 日志场景四跑状态/唯一/字节不变断言保留 |
| 59 | 为凑 PASS 改主 SQL/业务预期/跳删弱退出 | 不改 | 主 SQL 文本不变（仅注释），27 名/51 静态/217/manifest 不变，上轮 argv 检查保留 |

残余：垫片 findstr 标记（含引号内管道）在 PS5.1/
cmd 的真实执行、并发日志状态仍只能所有者实测
证明；开发侧静态+合成模拟+Python 合同，Win
NOT_RUN。垫片与真实 docker 严格区分：真实路径
无垫片、无分类，业务库预期不变。

## 实机失败修复轮反例（入口 4e61e348，返回行误判）

| # | 反例 | 预期 | 机制 |
|---|---|---|---|
| 60 | 身份 SQL 失败却要求 IDENTITY 行（提交≠返回） | 零行+失败标记 | identity_sql_failed outcome：零 IDENTITY/discover/count、shim_sql_failure_stderr、docker_exit psql exit1、reason、QUERY_FAILED、非零、无 VERIFIED |
| 61 | 身份 SQL 超时却要求 IDENTITY 行 | 零行+超时标记 | identity_sql_timeout：docker_timeout timeout_sec=5、reason、elapsed>=4 且<25（hang 约 30s 不等满）、无 VERIFIED |
| 62 | 为凑 PASS 删光身份行检查 | 不删 | 成功恰一条精确行（mismatch 精确错行）；静态+Python 负例：成功零行/错行必拒 |
| 63 | 失败/超时场景混入 IDENTITY 行或 VERIFIED 误过 | 判 FAIL | 两 outcome 零行+VERIFIED 零断言，负例执行拒绝 |
| 64 | count 行按 psql>=3 推断（计数失败同病） | 按 outcome | all_sql_returned 才要求 TABLE/DB_SIZE/ALEMBIC/COUNT；缺 DB_SIZE 负例拒绝 |
| 65 | 失败与超时标记互串冒充 | 判 FAIL | 失败禁 docker_timeout、超时禁 shim_sql_failure_stderr，负例拒绝 |
| 66 | 超时假报（未等）或等满 hang | 判 FAIL | elapsed 下界 4s/上界 25s，1s/31s 负例拒绝；scenario 行打印 elapsed_sec |
| 67 | 新场景漏声明 outcome 按旧推断假过 | fail-closed | 空/未知 outcome 必拒；22 映射全表合同断言 |
| 68 | 放宽返回行时误伤提交 SQL 检查 | 保留 | 容器/argv/equals 拆分/stdin 完整块只读 timeout ROLLBACK/类序恰一标记/GUID 日志断言不变，失败/超时同样核提交 |
| 69 | 日志场景状态对但行错/重复 | 判 FAIL | 每跑精确 IDENTITY/DB_SIZE 恰一新增断言 |

残余：helper 与 Stopwatch 在 PS5.1 的真实执行、
超时 kill 后 elapsed 实测值仍只能所有者实测证明；
开发侧静态执行设计+等价模拟+Python 合同，
Win NOT_RUN。主脚本未改，业务预期不变。
