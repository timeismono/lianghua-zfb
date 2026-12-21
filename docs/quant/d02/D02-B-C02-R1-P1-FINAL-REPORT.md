# D02-B-C02-R1-P1 工程整改封存报告

## 验收身份（锁定，不因封存文档提交而替换）

- 仓库：`timeismono/lianghua-zfb`
- 分支：`feature/d02-b-c02-authoritative-calendar`
- **验收 Candidate**：`b26ebacec9769d65d0fb62135bf2cbd5c21df833`
- 证据包提交（Candidate 之上，仅新增证据包 zip）：
  `ad561fb899643bbd704c29aada50fa63e775b719`
- 本封存提交为其后的纯文档提交，**不替换验收身份**；
  验收对象始终是 Candidate `b26ebac`。
- Alembic head：`0025_quant2_d02b06_quality`（无新迁移）
- 验收脚本 LF SHA256：
  `54f0e729d36fb9a43f76a4c6053dbfa2489705c9bd387563474225de8ebb23fb`

## 所有者 PC 实测证据（与开发环境证据分开标记）

以下为所有者 Windows PC 真实 Docker PostgreSQL 验收的终端输出
与所有者哈希核验结果，固化于本报告；开发环境未直接读取所有者
本地原始日志、Manifest 与 JUnit 文件，不虚构其已入仓。

- Run ID：`20261221095527-783846`
- Manifest SHA256：
  `97e7b51b4f2f4461cbf282d3683509067e975da9d5289a895cfa4717e783c9ca`
- JUnit SHA256：
  `d1455d80839fd612a18a1497dcd974e12a5dec21abe4309572da3d8170364a3d`
- Backend 全量 732/732 为开发环境证据（见下节），非 PC 实测项
- Docker PostgreSQL 必测节点：166/166 PASS
- Manifest 项目文件：201/201 PASS
- Failures / Errors / Skipped：0 / 0 / 0
- 冻结规范：6/6 PASS
- C02 证据受控上下文：4/4 PASS
- 隔离资源清理：PASS

## 开发环境测试证据（非所有者实测）

- 单轮全量后端：732 passed / 0 failed / 0 errors / 0 skipped
  （950.91s，新 JUnit，未复用旧 JUnit；见
  D02-B-C02-R1-P1-TEST-REPORT.md）。
- 前两轮环境失败（嵌入式 pgserver XDG_RUNTIME_DIR 权限
  700→755，17 failed + 12 errors）日志保留于证据包，
  修正环境后整组单轮重跑，未以累计补跑冒充单轮。
- 专项 C02+R1+R1-P1：32 passed；精确必测清单
  166 = 134 prior + 13 C02 + 10 R1 + 9 R1-P1。
- 开发环境 Docker/PowerShell 为 NOT_RUN；Docker PASS 结论
  仅来自上述所有者 PC 实测。

## 本轮整改范围（REJECT 后定向修复）

1. P0-01 Docker 真实证据上下文：四份文档证据（证据索引 +
   BSE/NASDAQ/NYSE 三份转录 txt）只能以二进制 blob 从锁定
   提交收集到 Git 工作树外受控目录，逐文件 manifest SHA256
   核对、精确四文件集合、只读挂载、显式环境变量定位，
   Docker 模式缺失 fail closed，纳入清理与反向不存在验证。
2. P0-02 日期范围：`coverage_denominator` 反向/缺失返回
   UNKNOWN + `invalid_date_range`，不算 PROVEN/0；
   `coverage_report` 残缺 scope 返回
   `incomplete_calendar_scope` UNKNOWN；HTTP 路由反向/残缺
   返回 422；服务、coverage、HTTP 三层反例齐全。
3. P1：`evidence_verdict` 自填域名/字节/哈希永不 verified，
   须绑定 D01 注册 VERIFIED_OFFICIAL 来源与已审核 VERIFIED
   公告及服务端原件哈希；`fund_open_decision` 只认
   authority-admitted PIT 行；政策字段强化（fund_code 六位
   绑定、clause 非空白、category 枚举、version 正整数、
   published/available 带时区且顺序合法）；
   `register_calendar_lineage` 一律 BLOCKED 零写入，不以
   evidenced 制造独立性、不污染 UNKNOWN 领域；「系统接入」
   表述降级为「coverage endpoint 局部接入」。

整改细节见 D02-B-C02-R1-P1-IMPLEMENTATION-REPORT.md 与
D02-B-C02-R1-P1-ACCEPTANCE-MATRIX.md；C02/R1 历史见各自报告
（首候选 e7e87c4 自审计 P0×7/P1×6、R1 候选 7ecfb1e 复审
REJECT 均保留记录，未删除失败史）。

## 封存结论与门禁

工程整改封存，C02_R1_P1=CLOSED。封存仅为工程验收通过，
不等于权威日历数据验收通过：BSE/NASDAQ 仅有官方页面转录、
NYSE 正文未取得、均未经 D01 公告审核准入，R1–R6 负责人
裁决仍未作出。

| 门禁 | 状态 |
|---|---|
| ENGINEERING | PASS |
| DOCKER_ACCEPTANCE | PASS（所有者 PC 实测） |
| EVIDENCE_INTEGRITY | PASS |
| C02_R1_P1 | CLOSED |
| DATA_EVIDENCE | PARTIAL |
| HISTORICAL_PIT | PARTIAL |
| FUND_POLICY | PARTIAL |
| AUTHORITATIVE_CALENDAR | UNKNOWN |
| CROSS_SOURCE_VERIFIED | BLOCKED |
| FORMAL_RESEARCH | BLOCKED |
| LIVE | BLOCKED |

未合并 main、未升级业务数据库、未启动新采集、未训练模型、
未进入正式研究。剩余缺口与下一阶段建议见
D02-B-C02-REMAINING-GAP-AUDIT.md 与
D02-B-C02-NEXT-STAGE-RECOMMENDATION.md，等待复审。
