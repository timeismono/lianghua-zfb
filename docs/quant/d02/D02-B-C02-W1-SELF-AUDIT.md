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
