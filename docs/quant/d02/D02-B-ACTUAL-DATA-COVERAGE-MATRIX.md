# D02-B 真实数据覆盖矩阵

- 基线：tag `d02-b06-final` → `016619e4a37c3da14bc3bec53e6578d841aaa5e1`，验收候选 `0968e3c37ce0d1961ad076d54dfb91389ed16ed1`，Alembic `0025_quant2_d02b06_quality` 单 head。
- 性质：只读审计与工程设计；不改标签/冻结规范/业务代码/迁移/测试，不合并 main，不升级业务库，不大采集，不训练模型，不启动 A03/B07，不开放实盘。
- 证据口径：开发侧代码/Git/测试收集为本轮实测；所有者 Docker 证据为终端报告固化，原始日志未入仓；模拟数据不计真实覆盖，未知记 UNKNOWN。

| 域 | 真实主体/记录 | 当前可见 | 历史PIT合格 | 跨源验证 | 分母 | 阻断 |
|---|---|---|---|---|---|---|
| 基金 | 业务档案30915净值0;隔离6只20709行 | 合格6只 | 0 | 0 | 每类50/ETF20未达,全集UNKNOWN | PARTIAL/幸存者/费率 |
| 日历 | 隔离14622行;2026四市场各365;新浪8797日 | 三所2026官方 | A级75行(2026) | SSE2026零分歧 | 2026共1460,历史UNKNOWN | BSE/US/R1-R6 BLOCKED |
| 宽基 | 8只43111行 | 40604 | 8 | 入库0,探针13日×2未入库 | 日历61007覆盖0 | PARTIAL/CROSS BLOCKED |
| ETF | 5只探针15日/只 | 510300共14日 | 1 | 0 | 全市场UNKNOWN,映射0/5 | 映射/IOPV BLOCKED |
| 股票 | 2证券60行因子65;退市0北交0 | 60 | A级2,VERIFIED因子0 | BLOCKED | 全A含退市UNKNOWN | 因子语义未核 |
| 公司行为 | 3样本探针31/29/13等 | 600519/000001数值PASS,300750 FAIL | 0 | BLOCKED | 全市场UNKNOWN | 官方原件未绑定 |
| 商品 | CU0探针5341未落库 | 0 | 0 | 0 | UNKNOWN | MISSING换月未证 |
| 行业成分 | 行业0行;成分快照300未落库 | 0 | 0 | 0 | 历史UNKNOWN | BLOCKED/PARTIAL |
| 跨源 | 比较5项UNRESOLVED3/PENDING1/CONFLICTED1 | VERIFIED_CURRENT 0 | VERIFIED_HIST 0 | 本域BLOCKED | 应比较全集UNKNOWN | 无独立第二源 |
| 质量PIT | 七域机制,无全量真实运行计数 | 分离计数可出 | FAIL整批阻断 | 复用B05为0 | 日历UNKNOWN不可证 | FORMAL BLOCKED |

授权：AKShare仅个人研究不分发不绕限流；上游新浪/东财/中证/国证/腾讯/巨潮授权UNVERIFIED；Tushare无token BLOCKED；BaoStock连接重置BLOCKED。补采B级first-observed不倒填不升A。

## C02-R1-P1 封存更新（2026-12-21）

| 域 | 真实主体/记录 | 当前可见 | 历史PIT合格 | 跨源验证 | 分母 | 阻断 |
|---|---|---|---|---|---|---|
| 日历(C02后) | BSE2026公告转录1份/NASDAQ2026转录1份/NYSE脚注转录 | 转录可查,权威行不变 | 不变(A级75行2026三所) | 独立性UNKNOWN,second_confirmed恒0 | 局部PROVEN仅权威行完整区间,现实恒UNKNOWN | 原件/审核准入/谱系领域/R1-R6 |
| 逐基金政策 | 0只真实政策 | 内存判定可运行 | 0 | — | UNKNOWN | R5未落库/R6未抽样 |
