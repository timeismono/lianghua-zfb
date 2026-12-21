# D02-B 需求追溯矩阵

- 基线：tag `d02-b06-final` → `016619e4a37c3da14bc3bec53e6578d841aaa5e1`，验收候选 `0968e3c37ce0d1961ad076d54dfb91389ed16ed1`，Alembic `0025_quant2_d02b06_quality` 单 head。
- 性质：只读审计与工程设计；不改标签/冻结规范/业务代码/迁移/测试，不合并 main，不升级业务库，不大采集，不训练模型，不启动 A03/B07，不开放实盘。
- 证据口径：开发侧代码/Git/测试收集为本轮实测；所有者 Docker 证据为终端报告固化，原始日志未入仓；模拟数据不计真实覆盖，未知记 UNKNOWN。

| 原始需求 | 实现 | 代码/DB | 测试 | 真实证据 | 门禁 |
|---|---|---|---|---|---|
| PIT严格<cutoff/D级不可派生/append-only/冲突隔离/长度前缀(A02) | D01.2→B06 | 各域 *_versions+服务选版 | 各专项PIT节点 | Docker专项全过 | 工程PASS/历史数据BLOCKED |
| 日历双源10年+trading_rules注入 | D01.2 0012-0015 | quant2_trading_calendar | 并发/权威11/11 | 2026三所官方 | UNKNOWN(BSE/US/历史/R1-R6) |
| 基金SCD2/净值PIT/分红/费率/幸存者 | D02-A 0016-0018 | fund_*_versions等6表 | 316/Docker27 | 6只20709行,业务库净值0 | PARTIAL/SURVIVORSHIP BLOCKED |
| 宽基≥10年双源 | B01 0019 | index_*5表 | 351/Docker31 | 8只43111行,A级8 | PARTIAL/CROSS BLOCKED |
| ETF tracking/折溢价 | B02 0020-21 | etf_*4表 | 403/Docker54 | 5只探针,映射0/5 | MAPPING/IOPV BLOCKED |
| 股票原始价+因子版本 | B03 0022 | stock_*3表 | 426/Docker23 | 2证券60行因子65 | FACTOR_VERIF BLOCKED |
| 公司行为+因子验证(原规划无) | 实际B04 0023 | corp_action/factor_evidence | 474/Docker48 | 3样本,300750偏差2.34e-5 | PARTIAL/HIST_PIT BLOCKED |
| 跨源冲突治理 | 实际B05 0024 | lineage/evidence/governance | 566/Docker92 | VERIFIED=0 | CROSS_VERIFIED BLOCKED |
| 质量六检查+覆盖 | B06 0025 | quality_*3表+复用data_quality | 658/Docker92 | 七域分母UNKNOWN | PARTIAL,裁决不授资格 |
| 商品9品种/换月/夜盘(原B04) | **未实施** | 无commodity表,仅MISSING标签 | 无 | CU0探针5341未落库 | MISSING |
| 申万31行业+成员区间(原B05) | **未实施** | 无membership表 | 无 | 申万不通,成分快照300 | BLOCKED/PARTIAL |
| 因子/标签面板+1708对账+样本50/20 | 未实施 | 无panel表 | 案例A/B/E/F/G未自动化 | — | A03 BLOCKED |
| 持仓披露日期源 | 未解决 | — | — | 183/183空D级 | BLOCKED |

## C02-R1-P1 封存更新（2026-12-21）

| 原始需求 | 实现 | 代码/DB | 测试 | 真实证据 | 门禁 |
|---|---|---|---|---|---|
| 权威日历证据绑定/PIT判定/双源对账/逐基金政策/B06分母 | C02→R1→R1-P1 封存 b26ebac | calendar_governance_service+coverage局部接入,无新迁移 head0025 | 732/Docker166 | BSE/NASDAQ转录,NYSE正文缺,未审核准入 | 工程PASS/日历UNKNOWN |
| R1-R6裁决 | 安全默认,未裁决 | RULES常量+rule_decision | 默认状态节点 | 无裁决记录 | BLOCKED/CONDITIONAL |
| R5政策持久化/R6抽样 | 仅设计/清单 | 无表 | — | 无真实样本 | PARTIAL/NOT_APPROVED |
