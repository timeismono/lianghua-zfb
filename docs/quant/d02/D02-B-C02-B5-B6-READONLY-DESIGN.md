# D02-B-C02 B5/B6 只读核验：最终合同核对与隔离实现

日期：2026-12-24。候选区分（不得混用证据）：
- 原工程验收候选 `d51fbe940f3798870f83c7d02e184caf4f312341`
  （W1/Docker/业务库实测证据只属于它）；
- 上一候选 `8d7e0438e5bae457397821f0f8c4a59a6c2ee579`
  （B5/B6 合同核对 + 隔离实现首版）；
- 上一候选 `74f98dbb0c92d8107ebb1162118a4d7fcb8e46c8`
  （隔离边界修复；所有者 PS5.1 自测 18/18、静态 29/29、
  退出码 0 实测通过，完整输出未入仓，证据等级为所有者
  终端回报）；
- 本轮候选为本文件所在提交（完整 SHA、父提交与文件 LF
  SHA256 见证据包 `candidate.txt`），父提交即 74f98db，
  内容为最终审查的日志防伪最小修复（见 §5.2）。脚本已
  变更，74f98db 的自测证据不转移，本轮候选须重跑
  PS5.1 自测 18/18 后才可讨论真实业务库运行。
总体保持 **CONDITIONAL_PASS**；B5/B6 真实业务库
**NOT_RUN**，本轮未对真实业务库执行任何查询、迁移、写入
或回填，未合并 main，未停/重建任何容器。旧候选证据不转移
到本轮新代码；新候选须经独立复审 + 所有者 PS5.1 自测后，
才可讨论真实业务库运行。d51fbe9 的 W1/Docker/业务库
B1–B4 证据不属于 74f98db 或本轮候选；74f98db 自测证据
不属于本轮候选。

本轮交付实现（隔离可测）：
`D02-B-C02-B5-B6-ReadOnly-Audit.ps1`（只读审计脚本）、
`D02-B-C02-B5-B6-ReadOnly-Audit-SelfTest.ps1`（docker 垫片
18 场景自测）、`backend/tests/test_quant2_d02bc02_b5b6_readonly.py`
（抽取脚本 SQL 原文在嵌入式真实 PostgreSQL 执行）。

## 1. 证据等级（不变）

- manifest/junit/业务库日志三原件：所有者提供、独立审核
  读取复核，SHA256 与登记一致；开发环境引用独立复核回报。
- W1 入口日志、Docker acceptance.log 原件：仍待获取。
- B5/B6：未运行。计数 funds=30915、nav=0、holdings=268、
  news=40、entity_links=97、fund_impacts=0 为所有者实测（B4）。

## 2. 逐表字段类型核对（模型 + 迁移，0011 时点）

全部时刻字段为 `timestamptz`、全部日字段为 `date`，但这是
逐字段核对的结果而非假设；审计脚本在发现阶段逐列核对目录
`data_type`，`timestamp without time zone` 等任何偏差记
SCHEMA_MISSING 并停止该表指标。

| 表 | 时刻字段（timestamptz） | 日字段（date） | 来源 |
|---|---|---|---|
| quant2_fund_nav | event_time, available_at, fetched_at | nav_date | 0005；models Quant2FundNav |
| quant2_etf_daily / index_daily / stock_daily | event_time, available_at, fetched_at | trade_date | 0005 / 0005 / 0009 |
| quant2_fund_holdings | fetched_at（无 available_at 列） | disclosed_on | 0005 + 0010 身份列 |
| quant2_news_items | published_at, fetched_at, available_at | — | 0009 + 0011 basis/mode 列 |
| quant2_news_entity_links | valid_from, valid_to, available_at, created_at | data_as_of | 0009 |
| quant2_news_fund_impacts | signal_created_at, available_at, created_at | execution_date, confirm_date | 0011 建表 |
| quant2_calendar_snapshots / trading_calendar | published_at, fetched_at, available_at, created_at | coverage_start/end, trade_date | 0012（业务库 0011 不存在） |

比较语义：
- timestamptz 之间是绝对时刻比较，源市场 DST 不影响结果
  （例：2026-03-08 America/New_York 春跳 01:30-05:00 与
  14:30+08:00 为同一时刻，相等不产生异常；已在嵌入式 PG
  测试实证）。
- date 与 timestamptz 比较一律显式
  `date::timestamp AT TIME ZONE 'Asia/Shanghai'` 转换
  （nav/trade/disclosed 日均为中国业务日；现代日期上海无
  DST）。禁止裸比（PG 会按会话时区隐式转换，结果随会话变）。
- NULL 不满足任何比较，单独计分布；空值含义逐表逐 basis
  见 §3 矩阵与上一版 §2.2（不变）。
- 临界：available 恰为 nav_date 上海零点不算「净值日前」
  （硬计数用严格 `<`）；恰为 trade_date 16:00 上海不算
  16:00 前。两临界均有种子测试。

## 3. 逐指标「规则—源码依据—适用条件—合法反例—状态」矩阵

分类原则：只有源码能证明「写入路径必然如此」的关系才记
`hard_*`（CONTRACT_INCONSISTENCY_FOUND）；存在合法写入
路径或历史写入者不可证的关系降为 `anomaly_*` 异常候选；
无合同依据的关系不查或只报分布（NOT_EVALUATED）。
派生表绝不与新闻 fetched_at 做无条件相等检查。

| 编号 | 规则 | 源码依据 | 适用条件 | 合法反例（为何不硬判） | 状态 |
|---|---|---|---|---|---|
| B5-01 | basis∈{unknown,UNKNOWN,UNKNOWN_DISCLOSED_ON} 且 available 非空 = hard；A02 非 D basis 且 available 空 = hard；available < nav_date 上海零点 = hard | A02 PIT §2 D 级恒 NULL/同生同灭；sync_service.py:155-156 存量写 NULL+小写 unknown；净值事件语义 | nav 表 0011 合同列齐全 | available>fetched 可合法（ASSUMED_T_PLUS_N 假设时刻晚于采集）只报分布；available 落 nav_date 当日只报分布（披露时刻未知） | NO_DATA（当前 0 行预期）/ OBSERVED / CONTRACT_INCONSISTENCY_FOUND |
| B5-02/03/04 | legacy 行情表无 basis 列：available 非空、available<trade 日、available<当日 16:00 上海均为 anomaly | sync_service.py:227-253 etf/index 写 available=NULL（默认）；news_routes stock 同理；A02 §2.2 MARKET_CLOSE=16:00 是治理目标非存量合同 | etf/index/stock daily | 15:30 上海实时收盘价 available 可合法早于 16:00；美股指数 trade_date 的 available 在次日上海清晨；无 basis 不可判级 | NO_DATA / OBSERVED / ANOMALY_CANDIDATES（无 hard） |
| B5-05 | disclosed_on 空值率逐 source 分布；disclosed_on 晚于 fetched 上海日期 = anomaly | models holdings disclosed_on NULL=披露未知；holding_quality_status（sync_service） | holdings | 预告/口径差可使 disclosed_on 晚于抓取日期，无合同禁止 | OBSERVED / ANOMALY_CANDIDATES |
| B5-06 | D basis 非空 / 已知 basis 空 = hard；FIRST_OBSERVED 类 available≠fetched = **anomaly（本轮降级）**；available<published、fetched<published = anomaly；published 标签、mode/basis 不一致 = anomaly | time_engine.classify_availability（73-97）新摄入 available=fetched；news_service.py:205-214；0011 迁移回填 `available=COALESCE(available,fetched)` 且覆盖 basis | news_items | **0011 回填保留 0011 前已存在的 available 并改标 FIRST 类 basis，存量行 available≠fetched 可合法存在**，故不能硬判；源时钟超前（lag<0）time_engine 已处理降可信度 | OBSERVED / ANOMALY_CANDIDATES / CONTRACT_INCONSISTENCY_FOUND |
| B5-07 | D basis 非空 / 已知 basis 空 / 孤儿 news_id = hard；FIRST 类 link available≠item.fetched、非持仓 link available≠COALESCE(item.available,item.fetched)、holding link available<disclosed 日零点或 <item.available、valid_from>valid_to = anomaly；holding available>item.fetched 只报分布 | news_service._link（293-318）非持仓继承 item；holding_link_availability（time_engine 151-161）max(新闻,disclosed 上海零点)；_holding_time_validity（340-365）；backfill_legacy_link_availability（195-226）；0009 FK | links join items | link 修复（backfill）后 available=fetched 而 item.available 可能不同；既存 link 重跑不更新（_link exists 返回）；ASSUMED_AVAILABLE_AT 为 E 阶段前 holding link 旧 basis（行业映射报告），语义不可证只计数；其 available 为 NULL 记 `anomaly_assumed_basis_null` 异常候选，**不记 hard**（本轮复核修正：旧版误入 hard_known_basis_null 名单）；valid_from/to 0011 代码从不写，无合同 | OBSERVED / ANOMALY_CANDIDATES / CONTRACT_INCONSISTENCY_FOUND |
| B5-08 | D basis 非空 / 已知 basis 空（ASSUMED_AVAILABLE_AT 空除外，记 anomaly，语义不可证）/ 孤儿 = hard；eligible 且（signal 空或 ≠available 或 execution/confirm 空）= hard；ineligible 且 signal/execution/confirm 任一非空 = hard；无匹配 fund link、execution 早于 available 上海日期、confirm<execution = anomaly；available>item.fetched 只报分布 | news_impact.compute_fund_impacts（86-157）：eligible 才写 signal=available+execution/confirm，ineligible 全 NULL；available/basis 继承 link；signal_timing（time_engine 117-148） | impacts（0011 新表，唯一写入者为 compute_fund_impacts） | impacts 无 link_id，link 后续被修复而 impact 不更新（existing 直接返回）→ 无匹配 link 可合法；execution 经 weekday-only 日历，日期关系只作 anomaly | NO_DATA（当前 0 行预期）/ OBSERVED / ANOMALY_CANDIDATES / CONTRACT_INCONSISTENCY_FOUND |
| B6-01 | 日历两表发现事实（存在/缺失、权限） | 0012 迁移建表；2026-12-24 业务库只读日志 public 表清单未显示两表 | 发现查询实测并记录时间 | 当次未发现 ≠ 当前保证；表存在 ≠ 覆盖/权威证明 | OBSERVED（发现事实）/ DISCOVERY_FAILED |
| B6-02 | 日历覆盖/policy/独立性/特殊交易日 | 无表、无权威准入、R5 未实施、R1–R6 未裁决 | — | — | **BLOCKED**（不因 0011 无表记总体 NOT_APPLICABLE） |

未评估项（NOT_EVALUATED，明确不查）：event_time 先后语义、
report_period 与 disclosed_on 间隔、execution/confirm 自然日差
的业务正确性（须权威日历）、跨源同键 available 先后、
最小样本阈值（未批准，行数只报分布不设 INSUFFICIENT_SAMPLE
判定）、holding link 日期口径 00:00 vs A02 23:59:59 裁决。

状态枚举（不变）：NO_DATA / OBSERVED / ANOMALY_CANDIDATES /
CONTRACT_INCONSISTENCY_FOUND / SCHEMA_MISSING /
PERMISSION_DENIED / DISCOVERY_FAILED / QUERY_TIMEOUT /
QUERY_FAILED / PARTIAL（汇总）/ NOT_RUN / BLOCKED。
单项失败保留已完成观测；汇总 PARTIAL；脚本绝不输出全局
通过字样；退出 0 仅表示审计干净跑完（无不一致/异常/
schema/权限/查询失败），NO_DATA 与 BLOCKED 是已定义终态，
退出 0 不是 B5/B6 通过。

## 4. B6 证据更新（三分不变）

- (i) 当次观察：2026-12-24 业务库只读日志
  （`business-db-readonly-20261224154744-…log`，SHA256
  `7a10c7eb…`，独立复核）列出当次 public 表清单，未显示
  `quant2_calendar_snapshots` / `quant2_trading_calendar`。
  这是「当次未发现」的证据，不是当前状态保证；新发现查询
  仍 NOT_RUN，脚本 B6-01 将在运行时实测并记录时间。
- (ii) 0011 合同预期：日历表由 0012 创建，「应存在」预期
  不适用于 0011，缺表不是错误（仅此单项 NOT_APPLICABLE）。
- (iii) 日历功能/数据能力：无表、无权威准入、R5/R1–R6
  未决 → **BLOCKED / NOT_RUN**，不合并推断。

## 5. 实现与隔离测试记录

实现要点：容器标签+working_dir+DB/user+Alembic 精确校验
（仅 0011）；先发现表/列/类型/权限（权限优先于列缺失
判定，因 information_schema 隐藏无权列）；白名单聚合 SQL
只读事务+30s 超时+ROLLBACK，UTF-8 stdin 安全 argv；
逐指标状态与 GUID 日志；不读密码、不启停容器。

### 5.1 隔离边界修复（本轮，父提交 8d7e043）

已确认问题：旧 SelfTest 仅把 shim 目录前置 PATH，审计子
进程自行按 PATH/PATHEXT 解析 `docker`，shim 未命中只能
事后判定。解析规则：PATH 目录按序走，**同一目录内按
PATHEXT 顺序**（典型 `.COM;.EXE;.BAT;.CMD;...`），故同
目录 `docker.exe` 先于 `docker.cmd`；更靠前目录的任意
`docker.*` 也先于 shim。仅前置 PATH 不能事前证明将执行
的是 shim。

修复（事前 fail-closed）：
1. SelfTest 每次启动审计子进程**之前**，用子进程将继承
   的确切 PATH/PATHEXT 模拟解析，验证结果恰为预期临时
   shim 绝对路径且类型 batch；不匹配**不启动**审计子
   进程（以 launch marker 缺失 + shim 调用日志缺失 +
   审计日志缺失证明未启动）。
2. 已验证绝对路径经 `-DockerCommandPath` /
   `-DockerCommandType` 显式传给审计脚本；审计脚本**不做
   任何 PATH 解析**（无裸名查找），只执行该路径，并复核
   盘符绝对路径、文件名必须 docker.exe/.cmd/.bat、扩展名
   与类型一致、拒绝 `%`/引号/UNC/盘符相对路径；每次调用
   前复核文件长度/mtime 未变，变化即 fail-closed。真实
   模式的容器标签/working_dir/DB/user/Alembic 0011 身份
   锁定不变。
3. 中文/空格路径：batch 调用用 `cmd /c ""<路径>" <参数>"`
   引号形式，`%`/引号已在校验层拒绝（防 cmd 展开/破
   引号）；exe 路径经 ProcessStartInfo.FileName 绝对路径
   启动，参数为白名单安全 token；shim 设 UTF-8 控制台
   输出，中文 working_dir 标签经 JSON 往返不乱码。
   SelfTest 文件保持纯 ASCII（PS5.1 无 BOM 按 ANSI 解
   码），中文目录名由 Unicode 码点构造。
4. 派生 available_at 硬规则复核：`ASSUMED_AVAILABLE_AT`
   语义不可证，link/impact 其 available 为 NULL 由 hard
   降为 `anomaly_assumed_basis_null`；其余 hard 规则与
   日期/时刻类型逐字段复核无变化（date 与 timestamptz
   仍显式上海时区转换，无合同关系保持 anomaly /
   NOT_EVALUATED）。

真实执行（开发环境）：
- Python 合同/SQL 测试：静态合同、白名单只读、设计矩阵、
  SelfTest 场景声明、显式路径合同、preflight 顺序、
  PATH/PATHEXT 解析**模拟**（Python 镜像 Windows 规则，
  非 PS 执行）+ 嵌入式真实 PostgreSQL（pgserver，非
  Docker、非业务库）种子验证——空表 NO_DATA 前提、合法
  available>fetched（holding link/impact）、派生 link、
  UNKNOWN/NULL、ASSUMED 空值 anomaly、上海零点临界、
  DST 同一时刻、孤儿、eligible/ineligible signal 合同、
  行情表 anomaly-only。结果与 JUnit 见证据包。
- 未运行（环境限制，如实标记）：Windows PS5.1 SelfTest
  18 场景（无 PowerShell，**NOT_RUN**）、Docker 验收
  （无 Docker）、真实业务库 B5/B6（未授权运行，
  **NOT_RUN**）。SelfTest 18 场景 = 原 13（合法晚于
  fetched、硬不一致、异常候选、缺表、缺列、类型不符、
  权限不足、发现失败、单指标超时、部分失败保留已观测、
  容器身份不符、Alembic 不符、空表 NO_DATA + B6 BLOCKED
  汇总 PARTIAL，断言不降）+ 新增 5：PATH 中真实
  docker.exe 在 shim 之后仍解析 shim 并只跑 shim、同目录
  exe 遮蔽 cmd 时 preflight 阻断且审计未启动、非预期
  docker 路径 preflight 阻断且审计未启动、shim 未命中
  检测确实触发、中文空格路径全链路。

### 5.2 最终审查（本轮，父提交 74f98db）

审查范围：审计脚本全文逐段、逐指标 SQL 对 §3 矩阵、
SelfTest 场景声明。所有者自测完整输出未入仓，审查基于
代码 + 所有者终端回报（18/18、29/29、退出 0、preflight
阻断场景 audit_not_started=true、中文空格与未命中场景
通过），不假装已读完整日志。

结论：无 P0；发现并修复 1 项日志完整性问题（P1）：
detail 行的 DB 控制值（source/source_id/entity_type/
relation_type）此前只替换 `|`，含换行的值可注入伪造
`METRIC|...` 行，且指标行解析为后到覆盖，理论上可掩盖
hard 计数。修复：detail SQL 对五处值替换 `|`/CR/LF；
`Log-Line` 中央去除 CR/LF（一调用一物理行，stderr 同
受约束）；指标行与 IDENTITY 行改为首行胜出。新增
Python 回归（嵌入式真实 PG 种子含换行 source_id，detail
单行且不伪造指标行）后 14 passed。SelfTest 场景 18、
静态 29 不变；脚本 LF 哈希已变，须所有者重跑自测。

逐项核对无变更：容器标签+working_dir 唯一性、DB/user
回读、Alembic 仅 0011、固定 Docker 绝对路径（脚本不
解析 PATH、每次调用前复核长度/mtime）、SQL 白名单
（固定聚合 SELECT，表清单为脚本内常量拼接）、只读
事务+30s statement_timeout+ROLLBACK、Docker 进程
90s 超时、凭据不读不打印（仅 POSTGRES_USER/DB 名且
校验后不回显）、派生 available_at 硬规则与 §3 一致
（ASSUMED 空值 anomaly、FIRST 类不等 anomaly、holding
晚于 fetched 只报分布）、NULL/basis 逐表规则、date 显式
上海时区、空表 NO_DATA 不判 PIT 通过、B6 BLOCKED。

自测不能证明的边界（残余风险，运行手册已缓解）：
1. 脚本只校验 Docker 路径的盘符/文件名/扩展名-类型/
   长度/mtime，不能证明该 exe 是 genuine Docker Desktop
   而非同名程序；真实运行须所有者在父 shell 解析
   `Get-Command docker` 并目视确认安装路径、记录哈希，
   且只传 exe 类型（见 §6）。同长度同 mtime 的文件
   替换（TOCTOU）不能被长度/mtime 复核发现。
2. `docker inspect` 全量 JSON（含容器 env）在内存中
   解析、只提取标签/name/running，永不入日志；但内存
   中存在密码字段，日志脱敏不等于进程内存无凭据。
3. stderr 原样入日志（已去 CR/LF）；psql/docker 错误
   理论上可回显路径或值，回传前须目视确认无密码。
4. Docker 进程超时杀的是客户端进程；容器内 psql 由
   30s statement_timeout 约束，只读事务随连接断开
   回滚，但不能证明 exec 会话即时消失。
5. 发现阶段核对表/列/类型/SELECT 权限，不核对列
   可空性、约束、索引与行级安全；basis 列若被改可空
   且存在 NULL，`NOT IN` 计数不含 NULL 行（basis 分布
   合计与 total 的差可人工发现），记 NOT_EVALUATED。
6. 自测用 shim 证明分类与隔离边界，不证明真实 Docker
   Desktop/容器/业务库行为；真实结果以业务库运行日志
   为准，运行前 B5/B6 保持 NOT_RUN。

## 6. 所有者 PS5.1 自测手册与真实运行前审查条件

硬性隔离规则：
- **禁止在业务 Compose 目录**（容器
  `com.docker.compose.project.working_dir` 标签所指目录）
  内执行 `git checkout` / `reset` / `clean` 或任何改动
  工作树的操作；该目录只作为 `-ProjectDir` 的**值**
  传入，脚本文件不得从该目录取、不得在该目录运行 git。
- 脚本仓库路径与 `-ProjectDir` 必须分开：脚本来自独立
  clone/worktree，`-ProjectDir` 是容器标签实测值，两者
  不得混同、不得互相替代。
- 本手册只做 shim 自测；真实 B5/B6 保持 **NOT_RUN**，
  自测通过不等于获准跑业务库。

自测步骤（独立 clone，逐条等提示符；路径可换但必须在
业务 Compose 目录之外；也可用任一非业务 clone 的
`git worktree add` 建独立 worktree，原则相同）：
```powershell
Set-Location 'C:\Users\曹天赐'
git clone <仓库地址> b5b6-review
Set-Location 'C:\Users\曹天赐\b5b6-review'
git fetch origin feature/d02-b-c02-authoritative-calendar
git checkout <本轮候选完整SHA>
git rev-parse HEAD
git status --porcelain
```
`rev-parse` 必须等于证据包 `candidate.txt` 的本轮候选
SHA，`status --porcelain` 必须为空；任一不符即停。再核
脚本 LF SHA256（checkout 可能 CRLF，须先归一化 LF 再
哈希，与 candidate.txt 登记值比对）：
```powershell
$p='C:\Users\曹天赐\b5b6-review\docs\quant\d02\D02-B-C02-B5-B6-ReadOnly-Audit.ps1'
$b=[IO.File]::ReadAllBytes($p); $ms=New-Object IO.MemoryStream
for($i=0;$i -lt $b.Length;$i++){ if($b[$i] -eq 13 -and $i+1 -lt $b.Length -and $b[$i+1] -eq 10){continue}; $ms.WriteByte($b[$i]) }
$sha=[Security.Cryptography.SHA256]::Create()
([BitConverter]::ToString($sha.ComputeHash($ms.ToArray()))).Replace('-','').ToLower()
```
对 SelfTest 脚本同法核对。两者都与 candidate.txt 一致后
才运行自测（只跑 shim，不连业务库、不调用真实 docker）：
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\曹天赐\b5b6-review\docs\quant\d02\D02-B-C02-B5-B6-ReadOnly-Audit-SelfTest.ps1'
$LASTEXITCODE
```
期望 `SELFTEST_RESULT=PASS scenarios=18 passed=18 failed=0`
且 static_failed=0、退出码 0；每个启动场景应有
`preflight=ok`，两个阻断场景应有 `preflight=blocked ...
audit_not_started=true`。任一不符即停，回传完整输出，
不要改参数重试、不要接着跑业务库。若本机 PATHEXT 被改
过（.EXE 不在 .CMD 之前或缺 .CMD），阻断场景预期会变，
同样停下回传，不要自行改 PATHEXT 凑通过。

真实业务库运行前审查条件（全部满足才可运行）：
1. 本轮候选经独立复审（§5.2）；
2. 所有者在本轮候选上重跑 PS5.1 SelfTest 18/18 + 静态
   29/29 并回传输出（74f98db 自测不转移）；
3. 所有者明确批准对业务库执行 B5/B6 只读查询（批准前
   真实 B5/B6 = NOT_RUN）；
4. 按下方锁定命令运行，日志原件+SHA256 回传归档；
   结果只登记观测与状态，不解除正式研究/模型权重/
   实盘门禁。

### 6.1 已准备、尚未执行的真实业务库命令（批准后逐条）

脚本目录与业务 Compose working_dir 严格分开：脚本在
独立 clone `C:\Users\曹天赐\b5b6-review`，`-ProjectDir`
填容器标签实测值，禁止在业务目录 checkout/reset/clean，
禁止 compose up、启停/重建容器与卷。逐条等提示符，
任一步不符即停、不改参数重试。

```powershell
Set-Location 'C:\Users\曹天赐\b5b6-review'
git rev-parse HEAD
git status --porcelain
```
HEAD 必须等于证据包 candidate.txt 本轮候选 SHA、status
为空。核脚本 LF SHA256（函数归一化 CRLF 后哈希）：
```powershell
function Get-LfSha256($p){ $b=[IO.File]::ReadAllBytes($p); $ms=New-Object IO.MemoryStream; for($i=0;$i -lt $b.Length;$i++){ if($b[$i] -eq 13 -and $i+1 -lt $b.Length -and $b[$i+1] -eq 10){continue}; $ms.WriteByte($b[$i]) }; $sha=[Security.Cryptography.SHA256]::Create(); ([BitConverter]::ToString($sha.ComputeHash($ms.ToArray()))).Replace('-','').ToLower() }
Get-LfSha256 'C:\Users\曹天赐\b5b6-review\docs\quant\d02\D02-B-C02-B5-B6-ReadOnly-Audit.ps1'
Get-LfSha256 'C:\Users\曹天赐\b5b6-review\docs\quant\d02\D02-B-C02-B5-B6-ReadOnly-Audit-SelfTest.ps1'
```
两值必须与 candidate.txt 一致。先重跑自测（shim）：
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\曹天赐\b5b6-review\docs\quant\d02\D02-B-C02-B5-B6-ReadOnly-Audit-SelfTest.ps1'
$LASTEXITCODE
```
期望 18/18、静态 29/29、退出 0；不符即停，不跑业务库。
解析并核对真实 Docker（目视确认是 Docker Desktop 安装
路径的 docker.exe，不是临时目录/shim/.cmd）：
```powershell
$docker=(Get-Command docker -CommandType Application).Source
$docker
Get-FileHash $docker -Algorithm SHA256
& $docker ps -a --filter 'label=com.docker.compose.project=lianghua-s023' --filter 'label=com.docker.compose.service=db' --format '{{.ID}} {{.Names}} {{.State}}'
```
期望恰一行 running；零/多/非 running 即停。用实测 ID
查标签，第三段即 -ProjectDir 实测值：
```powershell
& $docker inspect --format '{{index.Config.Labels "com.docker.compose.project"}}|{{index.Config.Labels "com.docker.compose.service"}}|{{index.Config.Labels "com.docker.compose.project.working_dir"}}' <容器ID>
$projectDir='<上一步第三段原样粘贴>'
```
运行审计（脚本内再验标签唯一性/working_dir/DB/user/
Alembic 0011；DB 应 private_fund_manager、user pfm）：
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\曹天赐\b5b6-review\docs\quant\d02\D02-B-C02-B5-B6-ReadOnly-Audit.ps1' -ProjectDir $projectDir -ComposeProject 'lianghua-s023' -ComposeService 'db' -ExpectedDatabase 'private_fund_manager' -ExpectedUser 'pfm' -ExpectedAlembic '0011_quant2_s023e' -DockerCommandPath $docker -DockerCommandType exe
$code=$LASTEXITCODE; $code
```
退出码语义：0 = 审计干净跑完（无 hard/anomaly/schema/
权限/查询失败），汇总仍 PARTIAL（B6 BLOCKED、空表
NO_DATA 为已定义终态），**不是 B5/B6 通过**；2 = 身份/
版本/发现失败或任一指标 hard/anomaly/schema/权限/
超时/查询失败，已完成观测保留在日志；其他退出码 =
脚本未按合同运行，停下回传。无论退出码都不改参数
重跑、不迁移/回填/启停容器。

归档：记下输出最后一行 `log=` 路径，目视确认日志无
密码后回传原件与哈希，并附 HEAD、两脚本 LF 哈希、
$docker 路径与哈希、退出码：
```powershell
Get-FileHash '<log= 路径原样粘贴>' -Algorithm SHA256
Select-String -Path '<log= 路径原样粘贴>' -Pattern 'METRIC_STATUS|B5B6_AUDIT_SUMMARY|TABLE_VERDICT|CALENDAR_TABLE_DISCOVERY'
```

停止条件：preflight/自测不符、身份不符、Alembic 非
0011、发现失败、任一写需求、凭据暴露风险、脚本哈希
不符、Docker 路径非 genuine exe——立即停，不改参数
重试，不迁移/回填/启停容器，不在业务 Compose 目录
checkout/reset。

## 7. 未解决

最小样本阈值、holding link 日期口径裁决、W1 入口/Docker
acceptance 原件、B6 迁移与权威准入决策、R1–R6 裁决、
本轮候选 PS5.1 SelfTest 重跑（脚本已变更，NOT_RUN）、真实业务库 B5/B6 执行批准（NOT_RUN）、本轮候选独立复审、列可空性/约束发现（NOT_EVALUATED）。
总体 CONDITIONAL_PASS，B5/B6 NOT_RUN，门禁不变。

## 8. B7 资产定位扩展（2026-12-24 续作）

B5/B6 已在候选 `01ac4be` 上完成真实业务库只读审计并
归档为 PARTIAL（归档提交 `1cbdc72`）。为解释空表机制，
同一审计脚本新增可选开关 `-IncludeAssetLocation`：
不带开关时不发现 B7 表、不运行 B7 指标，B5/B6 语义
不变；带开关时增加 B7-01 至 B7-06（同步运行历史与
数据源状态、基金档案与 `code_set_md5`、市场/净值空表
机制、持仓分布、新闻抓取与 impact 候选机制、0011
42 张预期表与 public 表清单对照）。B7 只输出聚合与
存在性计数，不输出 error/failure_reason 原文、params
JSON、新闻标题/URL/raw 或任何凭据字段；历史 failed
sync 与空表是分布/NO_DATA，不是质量判定。未知表、
缺失预期表、负计数、finished 早于 started 等内部
不一致记 anomaly 并使退出码为 2，已完成观测保留。

新候选的 SelfTest 为 21 场景、静态检查 33 项；旧
18/18 与 29/29 是 `01ac4be` 的历史证据，不转移到
新脚本。2026-12-24 所有者批准 SSH+Tailscale 后，
开发代理在所有者 PC PS5.1 上实机运行 SelfTest
21/21 + 静态 33/33 通过，并按 §6.1 同一隔离合同
加 `-IncludeAssetLocation` 完成真实业务库 B7 只读
审计：退出码 0，B5B6/B7 汇总 PARTIAL，B6-02
BLOCKED，日志 SHA256
`a9e58922fb6d8c2ff17f59a30da2d2f3933628c65ee126feaf8f10da7d641ba6`。
VM 历史资产盘点、B7 判读矩阵与机制结论见
`D02-B-C02-B7-ASSET-LOCATION-AUDIT.md` §6。总体仍
CONDITIONAL_PASS / PARTIAL，B6 BLOCKED，门禁不变。
