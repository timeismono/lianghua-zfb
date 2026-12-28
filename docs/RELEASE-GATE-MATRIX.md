# 发布门禁矩阵（2026-12-27）

总判定：**NOT_READY_FOR_FORMAL_USE**。技术封存不扩大研究
许可；任一 BLOCKED/UNKNOWN 未经证据+所有者批准不得升级；
开关全关、formal_use_allowed=false、main 未合并。

| 门禁 | 状态 | 解除条件（证据，非声明） |
|---|---|---|
| DATA_EVIDENCE | PARTIAL | 各域原件/注册来源准入（异人审核）齐备 |
| HISTORICAL_PIT | PARTIAL | available_at 证据积累；历史永不倒填 |
| FUND_POLICY | PARTIAL | 逐基金 policy 覆盖扩样（预算批准） |
| AUTHORITATIVE_CALENDAR | UNKNOWN | 四市场源 formal 化单独裁决+美市 0033 裁决（暂缓中）；现 SSE（原件审核）/SZSE/BSE/HKEX 均 VERIFIED_INGESTED 365 行，snapshot UNKNOWN/PENDING、formal false，四市场齐不自动升级 |
| CROSS_SOURCE_VERIFIED | BLOCKED | 独立第二源谱系证明（现 VERIFIED=0；C17 指数 60 日样本零冲突仍 PENDING，C18 条款核查：书面许可口径未持有、授权 UNVERIFIED，INDEX_DAILY 谱系 3 条已入业务库，csindex/cni 正式准入待所有者裁决；C19 ETF 480 格全 EXACT 仍 PENDING，ETF_DAILY 谱系已入业务库（C20，lineage 共 5）、东财 ETF 正式准入待裁决；C20 商品新浪主连 vs 上期所官方 24/24 EXACT 仍 PENDING，商品谱系 3 条已入业务库（C21，lineage 共 8）；C21 CZCE/INE/GFEX 官方对账 24/24 EXACT 仍 PENDING、DCE 反爬 BLOCKED 无样本，四所官方谱系 4 条已入业务库（C22，lineage 共 12）、官方正式准入待裁决；C22 申万行业探针 OK/东财行业限流 BLOCKED、股票新浪 vs 腾讯/Baostock OHLC 各 40/40 EXACT 仍 PENDING，申万/股票谱系 4 条已入业务库（C23，lineage 共 16）；C23 申万二/三级空返回 BLOCKED_EMPTY、分红二级视图 OK 非原件；C24 公司行为 3/净值 3/复权因子 1 谱系已入业务库（lineage 共 23，南方净值无成功观察跳过），净值扩样易方达官网 vs 东财 180 格单位 179 EXACT+1 WITHIN_PRECISION 仍 PENDING、正式准入待裁决；C27 股票 sz000001/sz300750×60 日三源六对 OHLC 1440/1440 EXACT 仍 PENDING、正式采集准入待裁决；C28 ETF 扩样东财 push2 限流（含 41 分钟冷却补探）BLOCKED 无新对账、批次 UNRESOLVED；C29 净值扩样易方达新 3 只 360 格 0 冲突仍 PENDING、睿远来源校验/南方截断 BLOCKED、批次 UNRESOLVED、正式准入待裁决；C30 指数扩样新族 720 格 0 冲突仍 PENDING、批次 PENDING、正式准入待裁决；C31 商品扩样 AG/MA/NR/LC 48/48 EXACT 仍 PENDING、批次 PENDING、量差保留、官方正式准入待裁决；C32 东财 ETF 隔日重试仍限流、腾讯 ETF vs 新浪 720/720 EXACT 仍 PENDING、腾讯源谱系未登记/正式准入待裁决） |
| FORMAL_RESEARCH | BLOCKED | 上述门禁全解+服务层门禁放行（C01 硬阻断无绕过） |
| A03_ML | BLOCKED | A02 五项前置逐项验收+所有者批准 |
| 实盘/自动申赎 | BLOCKED（永久红线） | 不设解除路径；仅模拟/决策辅助 |
| 生产开关 | 全关（23 开关 false、4 白名单空） | 所有者逐项批准；日 NAV 批次为唯一已批准例外（一次性容器临时启用） |
| main 合并 | 未合并（a0da1a2） | 所有者批准 |
| 公开/云部署 | NO_GO | 所有者决策（备案/香港未决） |

## 验收证据口径

- Docker 必测集 403 节点（PC PASS @d6e7482，W1 entry
  PASS，JUnit 403/0/0/0；C25 首候选 c0b042c 400/403 失败保留，
  布局修复后全量复跑 PASS 并开关全关部署；C22 首候选 641fd08 381/384
  C18 三节点失败保留，修复后全量复跑）。
- 业务库已升级 0011→0032（备份+隔离恢复验证，开关全关
  部署；重启须三文件 compose）。
- 失败证据保留（B05 300750、HKEX ACCESS_DENIED），
  不删除/放宽/改容差制造通过。SSE 原件已取得并经
  owner 审核 VERIFIED_INGESTED（C16，formal false）。
