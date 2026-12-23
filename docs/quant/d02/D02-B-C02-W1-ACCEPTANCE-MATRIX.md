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
