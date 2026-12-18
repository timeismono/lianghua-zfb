# D02-B03 FINAL 验收报告（正式技术封版）

## 封版基线
- 已验收 Candidate: `387f6e486450dbe0cea5056cfd7b3b40aaea762f`
  （封版前经远程 `ls-remote` 核对，远程分支
  `feature/d02-b03-stock-adjustment-foundation` 与 Candidate 一致）
- 分支: `feature/d02-b03-stock-adjustment-foundation`
- Alembic: `0022_quant2_d02b03_stock`（单 head）
- Backend: 426 passed（开发证据，见 D02-B03-TEST-REPORT.md）
- A02 冻结六文件: 6/6（封版时重算 SHA256 与
  docs/quant/s02-4/A02-FREEZE-RECORD.md 逐一全等）

## 所有者真实 Docker PostgreSQL 验收（所有者终端结果固化）
- 环境: Windows PowerShell 5.1 + Docker PostgreSQL 16（隔离）
- Run ID: `20261218171621-177008`
- 专项: 23 passed, 1 warning, 17.47s, exit 0
- JUnit 必需节点全部通过，Failures/Errors/Skips = 0
- `idle in transaction` 连接数 = 0
- 隔离容器、卷、网络、镜像、凭据、构建上下文清理后验证不存在
- 最终标记: `EVIDENCE VERIFICATION PASS`
- Manifest SHA256:
  `b1dbbd2d14db90354ca18aaf3738ca601bcbf98f49ee4defbdd16bc2caf75e0b`
- 验收脚本 LF SHA256:
  `b7b60c89e125fedb4791f89f344c79468787a6dd729f441f3ef49f3c964ad42b`

### 保留的两次前置失败（不删除、不掩盖）
1. `ExpectedGitSha` 参数缺失：脚本在参数校验阶段退出，未进入专项
   测试，隔离资源清理通过。
2. `ExpectedScriptSha256` 参数缺失：同上，未进入专项测试，清理通过。
两次均为调用参数缺失（非代码/数据失败），补齐参数后第三次运行
Run `20261218171621-177008` 全部通过。

### warning 内容与影响（开发侧复现核实）
所有者专项 1 warning；开发 VM 以同一专项复跑得 23 passed,
1 warning（17.38s），warning 为第三方依赖弃用警告：
`starlette/testclient.py:45 DeprecationWarning: The
anyio.abc.BlockingPortal alias is deprecated, use
anyio.from_thread.BlockingPortal instead.`
影响：仅 TestClient 导入期别名弃用提示，不涉及业务代码、数据、
断言或 PIT 逻辑；不改变任何测试结论。所有者原始日志未随本轮
交付，本 VM 未读取其原始日志文件，上文 Docker 结果为所有者终端
报告固化，warning 归因以开发侧同专项复现为准并已标注来源差异。

证据等级说明：Docker/OWNER 结果来自所有者 Windows PC 真实隔离
验收终端报告；开发证据（426 全量、冻结哈希、远程 SHA、warning
复现）来自本 VM。两者分开标注，不互相替代。所有者原始日志、
manifest、JUnit 文件位于所有者 PC，未随本轮交付，状态为
**待上传归档**；本报告仅固化其标识与哈希，不伪造日志内容。

## 保留门禁（不因封版解除）
- FACTOR_VERIFICATION = BLOCKED（新浪 hfq 约定已证、除权日语义
  未与公司行为公告交叉核对，UNVERIFIED；正式研究继续阻断）
- DATA_COVERAGE = PARTIAL（2 证券小样本）
- CROSS_SOURCE_VERIFIED = BLOCKED（东财限流 / baostock 连接重置）
- AUTHORITATIVE_CALENDAR = UNKNOWN
- FORMAL_RESEARCH = BLOCKED（未验证因子不得进入正式研究，
  Qlib/Chronos 不得消费未验证数据）
- 不批准合并 main、不批准业务库升级、不批准实盘/自动下单、
  不批准大规模采集。

## 封版决定
负责人正式批准 D02-B03 技术封版：封版提交仅含文档证据
（本报告 + 验收矩阵更新），业务源码、迁移与测试与已验收
Candidate 一致、未改变（diff 核对见封版提交）。创建 annotated
tag `d02-b03-final` 指向封版文档提交并推送；标签不覆盖、不强推。
技术封版仅确认工程与验收基线，**工程验收 ≠ 数据质量验收**，
不等于因子语义、覆盖或预测能力通过，不扩大研究许可。
后续 D02-B04（公司行为及复权因子验证基础）自封版提交建分支
`feature/d02-b04-corporate-action-foundation` 独立实施。
