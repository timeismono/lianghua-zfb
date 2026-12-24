# D02-B-C02 W1 Runbook（所有者 PC，Windows PowerShell 5.1）

前提：独立复审通过后才执行；Docker Desktop Engine
已运行（preflight 要连 daemon）；候选 SHA 与三脚本
LF SHA256 以交付消息锁定值为准（本文不写死候选
SHA，避免自引用；交付消息给可直接粘贴的整块命令，
含全部实值，无占位符）。

## 1. 同步候选（PowerShell 5.1，一块）

交付块先 `Set-Location` 到检出目录，检查 tracked
改动（有改动即停，不覆盖），fetch 后切到
`feature/d02-b-c02-authoritative-calendar` 并
fast-forward，打印 HEAD 与 status。HEAD 必须等于
交付锁定 SHA，否则停，不要继续。

## 2. 一键入口（同一交付块的函数调用）

入口脚本 `docs\quant\d02\D02-B-C02-W1-Acceptance-Entry.ps1`
以锁定参数运行：ProjectDir、ExpectedGitSha、
ExpectedHead=0025_quant2_d02b06_quality、三脚本
Expected*Sha256。它顺序执行候选/status/三脚本
哈希/SelfTest（27 场景，垫片假 Docker，不碰真实
容器与业务库）/Docker preflight（只建受控上下文
并清理，不跑 217、不连业务库），首败即停。

成功标志（全部同时出现才算过）：

- `SELFTEST_RESULT=PASS scenarios=27 passed=27 failed=0 static_checks=51 static_failed=0`（入口同时锁 27 场景名集全等与 static_checks=51，删场景/静态检查即 FAIL；static_checks=44 为旧候选期望，已取代）
- `D02BC02_DOCKER_POSTGRESQL_PREFLIGHT_PASS`
- `W1_ENTRY_PASS` 恰一行，退出码 0
- 末行 `log=` 指向入口日志，日志内含 preflight
  日志路径与 manifest_sha256

失败标志：`W1_ENTRY_FAIL` 恰一行、退出码非零。
若出现 `shim_bad_exec_argv reason=<token>`，原样
回传该行（固定诊断词，不含参数值），它标明垫片
哪项 argv 检查失败。
若出现 `shim_sql_class_unknown` 或
`shim_sql_class_ambiguous`，原样回传该行及对应
scenario 行：垫片按独有标记（DB_SIZE/IDENTITY/
information_schema.tables）分类 SQL，零/多标记
fail-closed，不兜底返回计数行。
停在此处，保留并回传入口日志全文与终端输出，
不要改脚本、不要换 PS7 重跑冒充、不要跳过失败
场景。失败日志是证据，不删除。

## 3. 回传物

入口日志文件、终端完整输出（含候选 SHA、三脚本
SHA、SELFTEST 汇总、preflight manifest_sha256、
W1_ENTRY_PASS/FAIL 与退出码）。截图须能看清
PowerShell 版本行（5.1）。

## 4. 后续独立门禁（入口 PASS 后另行授权）

- Docker 217 全量：同一 Docker 验收脚本不带
  `-PreflightOnly`，锁定参数同入口；成功标志
  `D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS` +
  JUnit 217/217 + manifest/JUnit 哈希 + 清理通过。
- 业务库只读核验：ReadOnly 脚本单独运行（不启动
  服务、不迁移）；成功标志
  `BUSINESS_DB_AUDIT_STATUS=VERIFIED_READONLY` +
  退出 0 + 日志。业务容器停止时脚本只报
  NOT_ACCESSIBLE，不会自行启动。
- 两者与入口 PASS 互不替代；任一失败保留日志停审。

## 实机失败修复轮（入口 4e61e348）

sql_query_failed / sql_timeout 两场景 scenario 行
新增 sql_outcome 与 elapsed_sec 字段：失败应为
identity_sql_failed，超时应为 identity_sql_timeout
且 elapsed_sec 在 4–25 秒内。若 failure_reason 出现
identity_row_present_on_sql_failure/timeout、
verified_present_on_failure、sql_timeout_elapsed_
out_of_bounds 或标记缺失类，原样回传该 scenario
行与日志全文，不要改断言凑 PASS。停独立复审，
复审通过前勿跑入口。

## VERSION_MISMATCH 适配轮（业务库 0011，独立候选）

所有者实测业务库 Alembic `0011_quant2_s023e` vs 旧预期
`0009_quant2_s023`，退出 2，计数 30915/0/268/40/97，
处置正确。适配：预期版本改为显式允许集
{0009_quant2_s023, 0010_quant2_s023d,
0011_quant2_s023e}，各带累积 schema 合同（迁移源码
核对：0010 给 holdings 加 raw_security_code/market/
exchange/security_id；0011 给 news_fetch_runs 加
retry_count/failure_reason、news_items 加
available_at_basis/ingestion_mode、news_events 加
direction/intensity 并新建 quant2_news_fund_impacts
19 列；两者不触碰 funds/nav）。版本行与实际 schema
不一致（缺表/缺列）= SCHEMA_MISMATCH，未知版本仍
VERSION_MISMATCH；`-ExpectedAlembic` 只能收窄到允许集
内单一版本，不能扩到未知版本。发现查询表清单扩展
impacts/fetch_runs/events，impacts 存在时计数。
只读/身份/超时/退出码不变；业务代码/迁移/main 不动。

复测顺序（新候选，1481539 的 SelfTest/Docker/业务库
证据不转移，须全部重跑）：

1. 一键入口（锁定参数同前，交付消息给实值）：期望
   `SELFTEST_RESULT=PASS scenarios=34 passed=34 failed=0 static_checks=52 static_failed=0`
   （27 旧场景 + 7 alembic 场景：0010 完整、0010 缺
   holdings 列、0011 完整、0011 缺 impacts 表、0011
   缺列、收窄不符、未知期望拒绝；静态 51+1 alembic
   合同检查；入口锁 34 名集/52 静态）。
2. Docker 217 全量：同一 Docker 验收脚本不带
   `-PreflightOnly`；217 节点清单零增删，manifest 由
   候选 git 文件哈希生成，含三脚本新哈希；成功标志
   ACCEPTANCE_PASS + JUnit 217/217 + 清理通过。
3. 业务库只读核验（收窄锁定 0011，PS5.1 一块）：

```powershell
Set-Location 'C:\Users\曹天赐\lianghua-s023-review'
powershell -NoProfile -ExecutionPolicy Bypass -File '.\docs\quant\d02\D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1' -ExpectedAlembic '0011_quant2_s023e'
```

成功标志：`alembic_contract=0011_quant2_s023e` +
`BUSINESS_DB_AUDIT_STATUS=VERIFIED_READONLY` + 退出 0
+ 日志（含 allowed_alembic_set、TABLE/COLUMN 发现、
计数）。失败保留日志停审，不改参数、不迁移、不启动
服务。available_at/PIT/日历适用性仍不在脚本覆盖内，
NOT_RUN；387,768 仍 NOT_ACCESSIBLE。

## 实机失败修复轮（候选 8d24f7e，三缺表/缺列场景）

所有者实机：34 场景 passed=31 failed=3、静态 52、
入口 exit 1；三失败预期/实际均 SCHEMA_MISMATCH
exit 2，但 discover_row_missing /
expected_substring_missing。根因是 SelfTest 行构造：
逗号返回的行数组被直接管道给 Where-Object，过滤器
收到整个数组而非逐行，discover 行乱行/为空，主脚本
更早的 missing_required_tables 先行结束，指定缺失
reason 被掩盖。修复为先赋值再过滤变量，三场景
期望子串强化为完整具体 reason（含 alembic 版本）。
主脚本/入口/Docker 脚本字节不变；场景 34、静态 52
不变。复测顺序不变：先一键入口（期望
`SELFTEST_RESULT=PASS scenarios=34 passed=34 failed=0 static_checks=52 static_failed=0`），
入口 PASS 并经复审后才跑 Docker 217 全量与业务库
只读核验（-ExpectedAlembic 0011 收窄）；入口未过
不跑后两者。若三场景仍失败，原样回传 scenario 行
与 failure_reason 及入口日志全文，不要改断言凑
PASS。停独立复审，复审通过前勿跑入口。
