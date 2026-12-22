# D02-B-C02 W1 测试报告

环境：开发环境 Python 3.12.3 / pytest 9.0.2。无
Windows、无 PowerShell 5.1、无 Docker 验收运行；
Linux/PS7 不作替代。业务代码零改动，P2.2 全后端
781 passed / 2 failed（既存 B05 300750）结论不重跑
不冒充，本轮只跑受影响面。

| 项目 | 结果 |
|---|---|
| C02 全部专项 9 文件单轮 | **83 passed** / 0 failed / 0 skipped（21.33s，JUnit 见证据包） |
| W1 合同节点定向复跑（ps_selftest 合同、script_nodes 证据合同、evidence_context 合同） | 3 passed |
| 静态审计（四脚本 ASCII/LF/无 BOM、旧引号模式零残留、25 场景唯一、217 节点唯一、manifest 七文件三处一致、入口 PASS 门禁顺序、根因引号模型） | STATIC_AUDIT_RESULT=PASS |
| RequiredNodes 差集（基线 vs W1） | removed=∅、added=∅、217=217 |
| 脚本 LF SHA256 | 见实施报告表（四脚本） |
| PS5.1 SelfTest 25 场景 | **NOT_RUN**（待所有者 PC） |
| 一键入口（自测+preflight） | **NOT_RUN**（待所有者 PC，Docker daemon 需运行） |
| Docker 217 全量 | **NOT_RUN** |
| 业务库只读核验 | **NOT_RUN**（本轮未连接） |
| Windows 实机 | **NOT_RUN** |

场景矩阵（SelfTest 动态 25，全部待 Win 实测）：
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
chinese_space_user_profile_path。
每场景核：唯一状态行、退出码、exec 目标/参数/次数、
stdin SQL 完整只读、子 stderr 为空、日志状态恰一；
守卫三场景核主脚本不运行。

证据包：W1 六文档、候选节点清单、基线 diff、四脚本
副本、静态审计日志、C02 pytest 日志与 JUnit、
SHA256SUMS。开发 PASS 不替代所有者 Windows/Docker
验收；结论 CONDITIONAL_PASS，停独立复审。
