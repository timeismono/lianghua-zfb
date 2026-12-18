# D02-B01-R1 实施报告

基线：分支 `feature/d02-b-market-data-foundation`，B01 提交
`0c2c057a6faac2839bf7ad200f7ce4d041611fa2`，Alembic 单 head
`0019_quant2_d02b01_index`，backend 基线 333、专项 17。本轮仅缺陷
修复、证据补强与候选交付准备；不推进 B02–B06、A03、ML、实盘，
不合并 main，不连接、不迁移真实业务数据库。A02 冻结六文件重算
6/6 与冻结记录一致（见证据包对账）。

## P0 验收脚本修复（新脚本 D02-B01-R1-Docker-PG-Acceptance.ps1）

- 原脚本第 672、674 行反斜杠续行（PowerShell 无此续行语义）改为
  单行断言；全文件零行尾反斜杠。
- 注释 27/17 不一致修正：固定必需节点为 17，JUnit expected=seen=17。
- PS5.1 兼容：纯 ASCII，无 `??`/`?.`/`&&`/`||`/并行 ForEach 等
  PS7 语法；单元素数组标量防护（`@($errors).Count`、
  `@($headLines).Count`、`@($suites).Count`、
  `@($cleanupErrors).Count`、镜像 inspect `@(...)[0]` 等）。
- 失败后不输出 PASS：try 内无 exit，Preflight 与完整验收分别在
  finally 清理裁决后输出各自 PASS/FAIL 标记并返回真实退出码；
  清理失败阻断 PASS。
- 候选精确锁定：`-ExpectedGitSha`（40 位）、
  `-ExpectedHead`（固定 `0019_quant2_d02b01_index`，传其他值失败）、
  `-ExpectedScriptSha256`（LF 规范化哈希，CRLF 检出不漂移）三者
  缺失或不一致均在 Docker 工作前 fail-closed；同时断言无已跟踪
  工作区修改。预检与完整验收共用同一锁定。
- 本环境无 PowerShell、无 Docker：Parser 与 Docker 实跑均为
  **NOT_RUN**，不伪造结果；脚本内含 Parser 自检，待所有者 PC 执行。

## P0 候选源码完整性（白名单构建上下文）

- 候选镜像上下文只由 manifest 白名单逐文件复制：Dockerfile、
  requirements.txt、alembic.ini、`backend/app/**/*.py`、
  `backend/alembic/**`（.py + script.py.mako）。不再整目录复制
  app/alembic，未登记文件无法进入镜像；所有者本地备份不删除、
  不触碰。
- 上下文文件集合与 manifest 白名单精确相等断言（多一少一均失败），
  每文件 SHA256 与 manifest 对账；`.env*`/`.bak`/`.dump`/数据库/
  `.zip`/`.pem`/`.key` 显式拒绝。
- 测试镜像上下文精确等于生成的 Dockerfile 单文件。
- 镜像内源码验证改为精确集合比较：manifest 预期集与镜像
  `/app/app`、`/app/alembic`、`/app` 根文件实际集逐一对账，
  MISSING/EXTRA/HASH 均失败，不仅查预期文件存在；挂载测试目录
  同样精确集合对账。

## P1 数据源证据补强

见 D02-B01-R1-DATA-SOURCE-EVIDENCE.md：8 只宽基发布日/基期/基点/
机构命名空间/代码复核表；PRICE 口径与 TOTAL_RETURN/NET_RETURN
分离；东财低频探针仍限流并已停止重试；中证（csindex）与国证
（cni）合法备选源近期样本实证，2 指数 × 13 日 OHLC 字段级一致、
量额单位未核实不可比；腾讯接口超时未取得。交叉证据仅记录范围，
不自动升级任何历史行 A 级，历史交叉验证维持 BLOCKED。

## P1 覆盖口径强化

`coverage_report` 输出五口径（COLLECTED / CURRENT_VISIBLE /
HISTORICAL_PIT / AUTHORITATIVE_CALENDAR / CROSS_SOURCE_VERIFIED），
B 级补采只计当前可见、不计历史 PIT；权威日历对账接入 D01.2
`pit_query(authoritative_only=True)`，仅正式准入证据计应有/休市，
其余 UNKNOWN 不以工作日填充。详见 DATA-COVERAGE-REPORT。

## 安全回归

新增 `backend/tests/test_quant2_d02b01_r1.py` 7 例（脚本结构、
候选锁定、白名单、五口径、日历对账、跨源证据），既有 333 项
不删除、不跳过、不弱化。冻结哈希、严格 cutoff、D 级 NULL、
A→B→A、修订不继承、发布前隔离、单源不冒充、缺失不填零、
口径隔离、非空降级阻断、泄漏整批失败、清理路径由既有专项与
新脚本测试共同覆盖；真实 Docker 清理验证待所有者 PC。

结论：**D02-B01-R1 CANDIDATE READY — OWNER DOCKER ACCEPTANCE
PENDING**。不自行封版，不启动下一阶段。
