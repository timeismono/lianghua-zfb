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
