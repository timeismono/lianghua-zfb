# D02-B-C02-R2a-R1-P1 定向整改实施报告

基线 `bda207a86d3e3177c5e03656a9669335761d81f3`（753/187），
独立复审 REJECT / RETURN_FOR_FIX。本轮不扩大业务范围，
无新迁移（head `0025_quant2_d02b06_quality`），不合并 main，
不升级业务库。基金身份 PIT 与 fund_code 强制绑定完整保留。

## P0-01 证据索引异常中断恢复

`_replay_index`/`_append_event` 边界重做：完整 JSON+尾换行
正常；完整 JSON 缺尾换行**保留事件**并补写换行
flush+fsync（`boundary_repaired_missing_newline` 计数）；
末行不完整截断+fsync 计数；空索引正常；非末行损坏与
换行终止的末行损坏一律拒绝加载、绝不静默忽略；恢复后
继续追加、连续多次重启、审核事件与修订链一致均有节点。
语义冲突（哈希有效但 PUT 冲突/无 PUT 的 REVIEW）即使在
未终止末行也拒绝，不按撕裂处理。

## P0-02 业务数据库身份锁定

删除单 postgres 容器 fallback。默认 project=`lianghua-s023`、
service=`db`、ProjectDir=`%USERPROFILE%\lianghua-s023-review`、
Database=`private_fund_manager`、User=`pfm`、
Alembic=`0009_quant2_s023`。先以 docker inspect 结构化 JSON
精确验证 Compose 标签与 working_dir，再只读连接回读
current_database/current_user 核验；镜像名仅诊断计数，
永不作身份。标签缺失/身份不符/多候选/不可访问明确失败；
版本不符输出 VERSION_MISMATCH 与真实值，不迁移不改写。

## P0-03 PowerShell 自动变量冲突

`$matches` 全部改为 `$postgresCandidates`，并全面排查
自动/保留变量；标签改结构化 JSON 读取，不再逗号分割。
新增 PS5.1 自测脚本（假 docker.cmd 垫片，不触真实容器）
覆盖九场景：唯一正确、唯一错误、多 postgres、业务容器
停止、工作目录不匹配、标签缺失、中文路径、空格路径、
正则后候选数组完整。开发环境无 PowerShell 5.1，
**SELFTEST=NOT_RUN**，所有者 PC 预检命令见测试报告。

## P1-01 审核权限与证据资格

审核身份只来自可信 `AuthenticatedPrincipal`（认证方法
白名单+`evidence_reviewer` 角色），裸字符串与调用方时间
一律拒绝；审核人与认证提交人分离（提交人未知则分离
不可证、拒绝审核）；审核时间为服务端时钟；put 校验
来源域名/市场/官方机构绑定。五状态分离 BYTES_INTACT /
METADATA_VALID / REVIEW_RECORDED / AUTHORITY_ADMITTED /
FORMAL_RESEARCH_ELIGIBLE；存储层后两者恒 False，
`admissible` 恒 False，正式准入只走 D01。

## P1-02 索引可信边界

文档过度承诺已修正（架构与迁移设计文档 R2a-R1-P1 修订）：
哈希链为 tamper-evident 非 tamper-proof，无签名无独立锚点
时整链重写/尾部截断不可检出；完整性等级 PARTIAL；
生产硬化用成熟机制（WORM/KMS 签名/独立审计锚定/ACL/
备份恢复），不自创密码算法，迁移未批准未实施。

## P1-03 多实例写入保护

跨进程文件锁（flock/msvcrt，有界等待，超时拒绝第二
写入者）+ 写前在锁内重读磁盘索引刷新过期实例，安全
串行化而非分叉哈希链。节点覆盖双实例交错、多进程并发、
写入者异常退出（锁由 OS 释放）、重启恢复、过期实例、
重复提交幂等。非文档声明代替执行约束。

## P1-04 业务库核验结果

删除无条件 DONE。状态仅 VERIFIED_READONLY /
NOT_ACCESSIBLE / IDENTITY_MISMATCH / VERSION_MISMATCH /
SCHEMA_MISMATCH / QUERY_FAILED / PARTIAL；仅身份、必要表、
版本、目标查询全过才 VERIFIED_READONLY 且 exit 0。
保留只读事务、ROLLBACK、超时、凭据脱敏、禁启动服务。

## 门禁（不变）

DOCKER_ACCEPTANCE=NOT_RUN，BUSINESS_DB_AUDIT=NOT_RUN，
AUTHORITATIVE_CALENDAR=UNKNOWN，DATA_EVIDENCE=PARTIAL，
HISTORICAL_PIT=PARTIAL，FUND_POLICY=PARTIAL，
CROSS_SOURCE_VERIFIED=BLOCKED，FORMAL_RESEARCH=BLOCKED，
LIVE=BLOCKED。387,768 历史净值保持 NOT_ACCESSIBLE，
不宣称丢失或恢复。ZFB01 预研，Bayesian RESEARCH_BACKLOG
权重 0。停独立复审，复审通过后再所有者 PC 验收。
