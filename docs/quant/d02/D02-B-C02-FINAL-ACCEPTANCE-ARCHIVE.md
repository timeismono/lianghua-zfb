# D02-B-C02 候选验收证据归档与最终状态判定

日期：2026-12-24。候选：`d51fbe940f3798870f83c7d02e184caf4f312341`
（分支 `feature/d02-b-c02-authoritative-calendar`）。

## 1. 证据分层（不得混同）

### 开发侧实测核对（本环境，2026-12-24）

- 本地 HEAD = 远程分支 = 候选 `d51fbe9…`，工作区干净；
  main `a0da1a2d8326a97aeed508658a9fed4c7d2b56e2` 未动，未合并。
- 四脚本 LF SHA256（git blob 实测）：Docker 验收
  `43251e0c9580b78efa7eff2349571ce9e56cd4c64083345543c30abe938bf1ab`、
  业务库 Verify
  `0d068109cb519f008f6b1783696e4cbedc3c9d8569f1a267f80bde9b1f8ee452`、
  SelfTest
  `23c87407f4018ce8aa48eac7a4eaa00ce60e5d6394cf97e15961e6ca40c3c115`、
  Entry
  `fe474ea2cb2d05e47d2fc3732a42ae4f51fcc55663d3864df566377491b7bf27`。

### 所有者实测回报（Windows PS5.1 / Docker Desktop，未在本环境复跑）

- W1：34/34、静态 52/52、`W1_ENTRY_PASS`、退出码 0。
- Docker PostgreSQL：`ACCEPTANCE_PASS`、退出码 0、隔离资源清理通过；
  JUnit 217 tests / 0 failures / 0 errors / 0 skipped。
- Manifest SHA256：
  `172f58c15d8c98e650f2bfe4a790fe7d375acc6de5695d5cc754979c6cc96e7e`
- JUnit SHA256：
  `771457f2cf42db9b435d42a5604160edb3ff7c3480d3fd1614897d0ffc1d082f`
- 业务库只读：Alembic `0011_quant2_s023e`，
  `BUSINESS_DB_AUDIT_STATUS=VERIFIED_READONLY`、退出码 0；
  计数 funds=30915、nav=0、holdings=268、news=40、
  entity_links=97、fund_impacts=0。
- 业务库日志（所有者 PC）：
  `C:\Users\曹天赐\AppData\Local\lianghua-asset-verify\business-db-readonly-20261224154744-af3de43b0fc1457fafab7efa00861f5c.log`
  SHA256 `7a10c7eb1e38f51d2a1a6284a930e81709b66f396d4dc8445b32750e9516d04e`。

### 原始文件归档状态（2026-12-24 更新）

三原件（manifest.txt / junit.xml / 业务库日志）已由所有者提供
并完成独立复核（哈希与上列一致；JUnit 217 testcase 0/0/0
无重复标识；Manifest 四脚本哈希与候选证据包一致；日志含
身份回读、0011 合同、计数、ROLLBACK、VERIFIED_READONLY）。
原件不在开发环境工作区内，本节为**引用所有者及独立复核回报**，
不假装开发侧已读。W1 入口日志与 Docker acceptance.log 原件
仍未提供，相关 PASS 保持所有者终端回报等级。证据四分与
B5/B6 设计见 `D02-B-C02-B5-B6-READONLY-DESIGN.md`。

## 2. 验收矩阵（更新版）

| 项 | 内容 | 证据 | 状态 |
|---|---|---|---|
| W1 | PS5.1 自测 34/34、静态 52/52、ENTRY_PASS 退出 0 | 所有者回报 | PASS（所有者实测） |
| D1 | Docker PG 217 节点、JUnit 217/0/0/0 | 所有者回报+独立复核原件（开发环境引用回报） | PASS（所有者实测） |
| D2 | 隔离资源清理 | 所有者回报 | PASS（所有者实测） |
| B1 | 业务容器唯一性与身份 | VERIFIED_READONLY 终态+日志哈希 | PASS（所有者实测） |
| B2 | DB 身份回读 | 同上 | PASS（所有者实测） |
| B3 | Alembic 0011 与累积 schema 合同 | 同上（允许集 {0009,0010,0011}） | PASS（所有者实测） |
| B4 | 资产计数 30915/0/268/40/97/0 | 同上 | PASS（所有者实测） |
| B5 | available_at 数据质量 / PIT | 候选 01ac4be 业务库只读审计（所有者回报，日志 SHA256 b571018e… 原件待复核）：holdings/news/links OBSERVED hard/anomaly=0；nav/etf/index/stock/impacts NO_DATA | **PARTIAL**（OBSERVED 不等于 PIT 通过） |
| B6 | 业务库日历合同实际适用 | 本次发现时日历两表不存在（0011 预期内）；覆盖/policy/权威性未评估 | **BLOCKED**（发现事实非能力通过） |
| G | 门禁 | AUTHORITATIVE_CALENDAR=UNKNOWN；DATA_EVIDENCE/HISTORICAL_PIT/FUND_POLICY=PARTIAL；CROSS_SOURCE_VERIFIED/FORMAL_RESEARCH/LIVE=BLOCKED；Qlib/Chronos 权重 0 | 不变 |

## 3. 未覆盖 / 阻塞（不因本轮 PASS 解除）

- B5/B6 业务库审计已运行（PARTIAL，见
  `D02-B-C02-B5-B6-BUSINESS-AUDIT-ARCHIVE.md`）：五表 NO_DATA、
  B6 能力 BLOCKED、审计日志原件待复核；OBSERVED 不扩展为
  PIT/研究/全面通过。
- W1 入口日志与 Docker acceptance.log 原件：仍待获取（Manifest/JUnit/业务库日志三原件已由独立审核读取复核，开发环境为引用回报）。
- 387,768 历史净值：NOT_ACCESSIBLE；nav=0 既不证明丢失，
  也不证明恢复或完整。
- 既有未决：R1–R6 裁决、R5/R6 实施、TRADING_CALENDAR 谱系迁移、
  BSE/NASDAQ/NYSE 正式准入、跨源 VERIFIED=0、正式研究 BLOCKED。

## 4. 最终判定

**CONDITIONAL_PASS（工程+隔离 Docker+业务库只读核验，
所有者实测等级）。**

当前证据满足 C02 本阶段工程验收与业务库只读核验闭环，
但**不满足 C02 全面最终验收**：B5 五表 NO_DATA、B6 BLOCKED、
W1 入口/Docker acceptance 原件未取得、门禁与未决事项仍在。
不得宣布全面通过，不得合并 main，不得放开正式研究/权重/实盘。
下一步：补审计日志与两原件复核，按 B5/B6 归档 §5 做资产定位
与日历准入只读设计，真实新查询须另行批准。
