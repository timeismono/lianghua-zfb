# D02-B 缺口与风险登记

- 基线：tag `d02-b06-final` → `016619e4a37c3da14bc3bec53e6578d841aaa5e1`，验收候选 `0968e3c37ce0d1961ad076d54dfb91389ed16ed1`，Alembic `0025_quant2_d02b06_quality` 单 head。
- 性质：只读审计与工程设计；不改标签/冻结规范/业务代码/迁移/测试，不合并 main，不升级业务库，不大采集，不训练模型，不启动 A03/B07，不开放实盘。
- 证据口径：开发侧代码/Git/测试收集为本轮实测；所有者 Docker 证据为终端报告固化，原始日志未入仓；模拟数据不计真实覆盖，未知记 UNKNOWN。

| ID | 缺口/风险 | 等级 | 证据 | 影响 |
|---|---|---|---|---|
| G1 | 研究链legacy绕行B05/B06门 | P0 | screener/factor读legacy仅nav_date | 未验证数据可入描述研究 |
| G2 | 权威日历BSE/US/历史/R1-R6 | P0 | UNKNOWN贯穿 | 分母/开放日不可证 |
| G3 | 跨源VERIFIED=0无独立源 | P0 | 东财限流BaoStock重置 | CROSS/FORMAL BLOCKED |
| G4 | 历史PIT合格个位数 | P0 | 补采B级 | 回测/因子无合格输入 |
| G5 | A03前置②③⑤未满足 | P0 | 行业/面板/样本 | A03不得启动 |
| G6 | ETF映射0/5 IOPV无源 | P1 | 合同证据缺 | 折溢价阻断 |
| G7 | 公司行为官方原件未绑定300750偏差 | P1 | 巨潮二级聚合 | 因子历史BLOCKED |
| G8 | 行业指数/历史成分未建 | P1 | 申万不通 | 行业因子BLOCKED |
| G9 | 商品换月/夜盘未证 | P1 | CU0探针 | MISSING |
| G10 | 覆盖分母UNKNOWN幸存者退市清盘 | P1 | 全集无源 | 覆盖不可证偏差 |
| G11 | 质量双轨/权限分级/PIT分散 | P1 | 旧check仍调用 | 一致性债 |
| G12 | 矩阵未回填原始证据未归档 | P2 | B05/B06矩阵旧 | 审计成本 |

## C02-R1-P1 封存更新（2026-12-21）

G1 已由 C01 封存关闭（RESEARCH_CHAIN_ENFORCEMENT=PASS）。
G2 部分推进：工程判定链封存，数据链未闭环，拆分如下
（详见 D02-B-C02-REMAINING-GAP-AUDIT.md）：

| ID | 缺口/风险 | 等级 | 证据 | 影响 |
|---|---|---|---|---|
| G2a | 官方原件未保存/未审核准入(BSE/NASDAQ/NYSE) | P0 | 转录非原件,注册表无BSE/US升级 | 权威行不可增 |
| G2b | TRADING_CALENDAR谱系领域未迁移 | P0 | register恒BLOCKED零写入 | 双源独立性不可证 |
| G2c | 双源对账第二源不读入/裁决无落库 | P0 | agree/conflict恒0 | CROSS保持BLOCKED |
| G2d | R5未落库/R6未抽样/政策零消费者 | P1 | 设计/清单文档 | 开放日恒UNKNOWN |
| G2e | fund_code空白口径/跨度无上限/同刻同版静默选边 | P1 | 代码实测 | R5落库后放大 |
| G2f | R1-R4未裁决 | P0决策 | RULES安全默认 | 产品口径不可证 |
