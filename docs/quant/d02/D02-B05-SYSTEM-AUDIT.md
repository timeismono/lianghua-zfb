# D02-B05 系统审计与架构复用矩阵（实施前审计）

基线：分支 `feature/d02-b05-cross-source-governance`，自 D02-B04 封版
提交 `fabb79d277242813e16f20842aaaa843beacdc1c` 创建；B04 候选
`e8d6c34`，tag `d02-b04-final`。B04 封版报告
`D02-B04-FINAL-REPORT.md` 已确认存在并在本阶段证据中引用；其保留
限制（DATA_COVERAGE=PARTIAL、CROSS_SOURCE_VERIFIED=BLOCKED、
AUTHORITATIVE_CALENDAR=UNKNOWN、300750 因子数值 FAIL、正式研究
BLOCKED）不因 B05 实施自动解除。

## 路线调整记录（不修改 A02 冻结规范）

原 D02-B-00 规划：B04 商品合约与连续序列治理、B05 行业指数与成分
区间、B06 六类质量门禁与覆盖报告。所有者后续逐阶段指令已调整为：
B04 公司行为与复权因子验证（已封版）、B05 多数据源交叉验证及冲突
治理（本阶段）。**商品合约治理与行业指数/成分区间顺延**，未取消、
未在本阶段擅自实施；B05 数据域枚举预留 `COMMODITY` 仅为架构扩展位，
无商品数据采集。A02 冻结六文件原始哈希保持不变（见冻结门禁）。

## 架构复用矩阵

| 既有能力 | 位置 | B05 复用方式 | 是否重复建设 |
|---|---|---|---|
| 证券身份 MARKET:CODE、跨市场同码区分 | `security_identity.py`、`parse_stock_identity` | 全部比较前置身份检查复用 | 否 |
| 基金档案/净值/分红/费率 PIT 版本化（D02-A） | `fund_foundation_service`、迁移 0016-0018 | 数据域枚举预留 FUND_NAV/FUND_PROFILE；无优先级冲突隔离原则沿用 | 否 |
| 指数档案/日线版本/来源优先级（B01） | `index_foundation_service`、`upstream_of`、`bars_agreement_detail` | 上游概念扩展为谱系版本；字段级一致性思想复用，容差改版本化 profile | 否（不复制优先级择优） |
| ETF 映射/日线版本/冲突隔离（B02） | `etf_foundation_service` | DATA_SOURCE_CONFLICT 隔离原则沿用；域枚举预留 ETF_DAILY | 否 |
| 股票未复权日线/复权因子版本化（B03） | `stock_adjustment_service`、迁移 0022 | 直接比较其版本行；采集复用 `collect_stock`/`collect_adjust_factors`；新增腾讯接口注册 `akshare_tx`（单位 UNKNOWN） | 否 |
| 公司行为/七维因子验证（B04） | `corporate_action_service`、迁移 0023 | 事件聚合 `_aggregate_events` 复用；`factor_b04_status` 只读引用七维证据，不建绕过路径 | 否 |
| 数据源注册/健康（S02.3） | `providers/registry.py`、`Quant2MarketProvider` | 保留为供应商健康注册；B05 谱系是接口级上游/独立性版本，不替代健康注册 | 否（职责分离） |
| 采集运行记录 | `Quant2StockCollectionRun` 等 | 小样本任务复用既有采集器与运行记录，失败如实落库 | 否 |
| 覆盖率/质量 | 各域 `coverage_report` | B05 覆盖报告只汇总治理证据，不改各域口径 | 否 |
| PIT 选择/严格 available_at<cutoff | B01-B04 全部服务 | 同一规则应用于源记录、谱系、证据、治理动作四层 | 否 |
| API 规范/开关/登录/CSRF | `quant2/api/*_routes.py`、`api/deps.py` | 同路径规范 `/quant2/cross-source/*`；新增独立开关+操作员白名单 | 否 |
| 迁移/验收门禁 | Alembic 单 head、B04 R1/R2/R3 机制 | 新增迁移 0024；验收脚本继承五道永久门禁 | 否 |

## 审计发现（B05 需补的缺口）

1. 既有 `source` 字符串无统一上游谱系：同一上游经不同接口
   （新浪行情/新浪分红/新浪因子）可能被误计为多源独立。
2. 既有跨源比较散落在各域 PIT 选择内（冲突隔离），无统一证据
   模型记录比较维度、容差版本、差异原因与历史 cutoff 状态。
3. 容差散落为常量（如 B04 `DEFAULT_TOLERANCE=1e-6`、指数
   `FIELD_TOLERANCES`），无版本化 profile 与来源说明。
4. 冲突处理无 append-only 治理历史；候选选择依据/适用范围无处
   记录，易被误读为真实性裁决。
5. 当前一致性与历史 PIT 一致性在跨源层未分离：补采后两源一致
   不能证明历史时点可知。

## B05 新增（最小增量）

三张 append-only 表（迁移 `0024_quant2_d02b05_xsrc`）：
`quant2_source_lineage_versions`（谱系/独立性证据）、
`quant2_cross_source_evidence`（比较证据，formal 恒 false DB 锁）、
`quant2_conflict_governance_versions`（治理动作历史）；
服务 `cross_source_service.py`；API `cross_source_routes.py`；
开关 `QUANT2_CROSS_SOURCE_ENABLED=false`（默认）+
`CROSS_SOURCE_OPERATOR_USERNAMES`（空=无人，fail-closed）。
不改 0023 及之前迁移，不升级旧数据可信等级，不改 legacy 语义。
