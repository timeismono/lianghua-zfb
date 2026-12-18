# D02-B05 实施报告

## 建设目标达成（工程机制）

统一多数据源治理基础设施：来源谱系与独立性判定、比较前置可比性
检查、多原因差异分类、版本化容差 profile、append-only 交叉验证
证据、PIT 与版本安全、冲突治理与候选选择记录。重点股票未复权
行情/复权因子/公司行为三域已接通比较；基金/ETF/指数/商品为数据域
枚举与谱系架构扩展位，未扩容采集。

## 核心规则实现

1. **独立性**：同 provider 或同 evidenced upstream =
   `SAME_UPSTREAM`（伪独立，独立源数=1）；不同上游仅在双方均有
   `INDEPENDENT_EVIDENCED`+证据引用时计独立（=2）；否则 `UNKNOWN`
   且独立源数=NULL（不猜测）。禁止多数投票/最新/最高/默认主源；
   无绝对可信度排名。
2. **可比性前置**：身份/市场/日期/币种/单位/复权口径/事件粒度/
   共享 cutoff 全一致才数值比较；不复权/前复权/后复权混合 =
   `SEMANTIC_MISMATCH`+NOT_COMPARABLE，无数值裁决。不同基准累计
   因子拒绝绝对比较，仅比已验证步进比例。
3. **差异分类**（多原因并存）：EXACT_MATCH、ROUNDING_DIFFERENCE
   （须精度证据）、UNIT_MISMATCH、SEMANTIC_MISMATCH、
   TEMPORAL_MISMATCH、SOURCE_LAG、MISSING_DATA、
   EVENT_GRANULARITY_MISMATCH、VERSION_CONFLICT、NUMERIC_CONFLICT、
   SOURCE_INDEPENDENCE_UNKNOWN、UNRESOLVED。
4. **容差 profile**（版本化、注明来源/条件）：`stock-daily-cny-v1`
   （价格 0.01 最小报价单位）、`dividend-cash-per-share-v1`
   （每股 0.00005，源于新浪 3 位/巨潮 4 位每10股精度证据）、
   `factor-ratio-v1`（相对 1e-6，沿用 B04，未放宽；300750
   2.34e-5 保持 FAIL）。关键数值 Decimal；单位标准化：成交量
   股/手（×100）、金额元/千元/万元、分红每股/每10股；未知单位
   不猜测、不补零。
5. **证据模型**：绑定双方记录版本 id/原始哈希/各自 available_at、
   独立性判定、可比性检查、标准化值、字段差异、规则版本、容差
   profile、差异分类、结果状态、verification_cutoff、证据自身
   available_at、supersedes 链；append-only，不覆盖原始数据、
   不删除冲突。
6. **PIT**：源记录、谱系、证据、治理动作均须 available_at 严格
   早于查询 cutoff；未来源/修订/处理不改旧 cutoff 判断；A→B→A
   可复现；当前一致不升历史可信（VERIFIED_HISTORICAL_PIT 另需
   双方 A 级及时可用+独立性证据）。
7. **冲突治理**：状态 PENDING_VERIFICATION / VERIFIED_CURRENT /
   VERIFIED_HISTORICAL_PIT / CONFLICTED / UNRESOLVED / SUPERSEDED
   （派生，原始行不改写）；治理动作 append-only，候选选择须记录
   依据+适用范围且不解除冲突/不授予正式研究资格。DB CHECK 锁
   `formal_research_eligible=false`，且 VERIFIED_* 须独立性证据+
   可比；无绕过 B04 七维的消费路径。
8. **API**：`/api/v1/quant2/cross-source/*`（sources、relations、
   comparisons、status、evidence、conflicts 列表/详情、coverage、
   seed、compare、治理动作、sample-validation）。双开关默认关
   （404）；读需登录；写/任务需登录+操作员白名单+CSRF；小样本
   任务另需 AKSHARE_ENABLED 且仅 3 样本白名单。无实盘能力。

## 永久工程门禁执行

- SCHEMA_CONTRACT_GATE：脚本 60 条契约（3 TABLE/3 PK/28 INDEX/
  17 CHECK/3 FKCOUNT/3 UNIQUECOUNT）与 ORM/迁移 0024/真实 PG
  目录对账（契约测试）。
- SQL_EXECUTION_CONSISTENCY_GATE：脚本全部 SQL 收敛
  `$script:SqlTemplates` 单一来源，契约测试逐字执行每个模板
  （create_database 除外，由脚本在隔离实例执行）；无位置 GROUP BY。
- FROZEN_BINARY_INTEGRITY_GATE：冻结六文件自锁定提交二进制提取
  至受控 frozen-ctx、原始 SHA256 6/6、入 Manifest、只读挂载；
  工作树永不挂载。
- WINDOWS_PREFLIGHT_GATE：候选锁定/Manifest/节点/冻结预检在建
  Docker 资源前；`-PreflightOnly` 可单独运行。
- EVIDENCE_AND_CLEANUP_GATE：JUnit 固定 45 节点 expected/seen、
  Manifest 哈希、资源隔离与清理验证、idle-in-transaction=0；
  开发环境真实 Docker/PowerShell = NOT_RUN，不宣称正式通过。

## 边界遵守

不合并 main、不大规模采集、不正式研究、未验证数据不进
Qlib/Chronos、无实盘、不操作业务库、不自封 B05、不进 B06。
AKShare 仅既有授权范围；探针低频受控（retries=1、间隔 2s），
东财限流后未重试、腾讯超时未轰炸、BaoStock 单次登录探针。
