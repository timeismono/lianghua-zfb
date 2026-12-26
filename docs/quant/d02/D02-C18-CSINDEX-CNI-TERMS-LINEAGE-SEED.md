# C18 中证/国证授权条款核查 + INDEX_DAILY 谱系入业务库 + 准入审核包

日期：2026-12-26。分支 feature/d02-b-c02-authoritative-calendar，
基线 962d994（C17 归档），main a0da1a2 不合并，开关全关，
formal_use_allowed=false 全域不变，VERIFIED 仍 0。

所有者批准（2026-12-26）：中证/国证准入**准备**与谱系入
业务库。本轮不做正式准入、不扩大采集、不自授 VERIFIED；
正式采集/入库对账仍须所有者另行裁决（见 §4 审核包）。

## 1. 授权条款核查（合法低频，官方站）

方法：VM 出口单次 GET 官方页面/文件（每站 ≤2 次，间隔
≥3s），未登录、未绕反爬/验证码。获取时间
2026-12-26T10:38:35Z–10:39:18Z。原文文件不转载入仓，
仅记录 URL/要点/哈希（与 C17 证据口径一致）。

| 对象 | URL | SHA256（获取字节） | 要点 |
|---|---|---|---|
| 中证官网首页 | https://www.csindex.com.cn/ | 811bcea95a73d37c71c691226e5ab3287047b3494ec54b0bf0be7ee86dc3d8f4 | JS 空壳，无条款文本；未找到网站使用条款/数据使用声明页 |
| 中证官方出版物法律声明 | https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/researches/files/zh_CN/20250704150641-%E4%B8%AD%E8%AF%81%E5%8F%8A%E4%B8%8A%E8%AF%81A%E8%82%A1%E6%8C%87%E6%95%B02025%E5%8D%8A%E5%B9%B4%E5%BA%A6%E5%BF%AB%E6%8A%A5.pdf | 46f093fcd8dbd9b3daaaa1413be0e43947a133f256a2661bf43118f3dc3ce9b3 | 《中证及上证 A 股指数 2025 半年度快报》法律声明：数据仅供参考、不保证准确完整；著作权归中证指数，未经事先**书面同意**不得复制、转载、引用或对外公布；商标未经上交所/中证事先书面同意不得以任何形式使用 |
| 国证官网首页 | https://www.cnindex.com.cn/ | f6e9b07ec4169cfee5547cebcab54b9f47c1d5050fed8f925a950766d322d9b4 | 无条款文本；未找到网站声明/数据使用许可页 |
| 深证成指编制方案（399001，国证/深证信息） | https://www.szse.cn/marketServices/message/index/project/P020190201581531457526.pdf | 212dc87d092d5f40154b0ec466400dfc1027b47d4da81c1c32df10ac86cf9ee6 | 深交所官网官方 PDF（2019-02）：深证成指属深交所资产，未经深交所或深圳证券信息公司**书面许可**，任何单位或个人不得跟踪、交易该指数，或以该指数为评价基准；文件数据属深证信息财产，未经书面许可不得全部/部分复制或再次传播 |
| 上交所数据服务授权商名单 | https://english.sse.com.cn/markets/dataservice/list/ | 4db9772562099d08a9d79f785fc3ae44e0efa0c99841ddde17ac51feb6e04d49 | Real Time China Indices（含中证指数有限公司/上交所创建指数）持牌商名单含 Beijing Sina Finance Information Service Co., Ltd.（北京新浪财经信息服务有限公司） |

结论（如实，不升级）：

1. **未找到**中证/国证官网授予系统采集或个人研究使用的
   条款；官方文件口径为事先书面同意/许可。指数许可为
   付费商业安排（基金指数使用费、资讯商牌照），本项目
   未持有任何许可。两条谱系 `authorization_status`
   维持 **UNVERIFIED**（不写 RESTRICTED：未取得针对本
   用途的明文禁止条款原文；也不写已授权）。
2. **新浪生产链取得部分证据（负证据）**：新浪财经是
   上交所名单内中国指数实时数据持牌商，其指数值是发布
   机构值的授权转载，非独立生产。数值与中证/国证一致
   因此**不能**证明独立性；三对独立性维持 **UNKNOWN**，
   独立源数 NULL。C17 的 720 格零冲突只证明转载保真，
   不证明第二独立源。
3. 修订政策仍 UNKNOWN；量额单位仍未声明（官网未见字段
   单位说明），量额比较维持 UNRESOLVED。
4. AKShare 个人研究低频授权（所有者 2026-12-16）不变；
   本轮未新增采集，仅条款页核查。

谱系 detail 已写入上述 terms_check（URL 要点+哈希前缀），
授权/独立性字段未改（测试锁定，见 §5）。

## 2. 谱系 seed 入业务库（仅 3 条 INDEX_DAILY）

范围：`akshare_sina_index` / `akshare_csindex` /
`akshare_cni` 三条，不 seed 全目录 16 条（业务库谱系
此前 0 行，其余 13 条登记不在本轮批准内）。执行材料
`evidence/c18-lineage-seed/`（脚本/compose/runner/结果
JSON/SHA256SUMS），one-off 容器临时开关仅
QUANT2_ENABLED + QUANT2_CROSS_SOURCE_ENABLED，名单全空，
运行 api 未重启，身份锁定 db=private_fund_manager
user=pfm alembic=0032_quant2_c09_cov，sync_running=0
才写。available_at=登记观察时间（FIRST_OBSERVED，
basis B），不倒填至 C17 探针日。

执行结果（2026-12-26 19:30–19:32，21:10 NAV 批次前）：
dry-run `DRY_RUN_WOULD_SEED`（0→0）→ seed **`SEEDED`**
（三条 INSERTED v1，lineage 0→3，available_at=
2026-12-26T11:31:37.926078+00:00 FIRST_OBSERVED/B，
三条均 UNVERIFIED/UNKNOWN）→ seed 再跑
`ALREADY_SEEDED_IDEMPOTENT`（三条 DUPLICATE）→ status
复核三对 UNKNOWN/独立源数 NULL。四步 exit 0，运行 api
未重启、23 开关全 false、名单空、health ok；funds
30915/nav 308260/holdings 268/news 40/links 97/
calendar 1460/index_daily 0 不变。详见
`evidence/c18-lineage-seed/EXECUTION-RECORD.md`。

## 3. 门禁评估

CROSS_SOURCE_VERIFIED 维持 **BLOCKED**（VERIFIED=0）：
授权未持有、独立性 UNKNOWN（且新浪为持牌转载，独立性
前景更弱）、修订政策 UNKNOWN、量额单位未声明，四缺口
任一未齐不升。AUTHORITATIVE_CALENDAR=UNKNOWN、
FORMAL_RESEARCH/A03/live BLOCKED 不变，formal 恒 false，
权重 0。谱系入业务库只使 PIT 证据可绑定，不产生任何
研究许可。

## 4. 准入审核包（待所有者裁决，不自授）

请所有者裁决以下事项（可分项批准/拒绝）：

### 4.1 中证/国证正式准入（采集+入库对账）

- 批准后果：以中证/国证官网为指数域正式第二源登记
  优先级，低频采集指数日线入业务库（available_at=
  首观时间、formal=false、开关默认关、one-off 执行），
  与新浪逐日对账记 PENDING_VERIFICATION。**仍不产生
  VERIFIED**（独立性/授权/修订/单位缺口不变），不打开
  正式研究/A03/live。法律风险自担：官方口径为书面
  许可，本项目无许可，批准即接受个人研究低频使用
  的合规风险（不分发、不商用）。
- 拒绝后果：维持现状——仅 C17 小样本证据，指数日线
  业务库 0 行，不采集；跨源 VERIFIED 路径继续等待
  其他独立源（Tushare 注册/积分、Baostock 连通性，
  均未决）。

### 4.2 其余 13 条谱系入业务库

- 批准后果：股票/公司行为/基金净值等 13 条谱系登记
  入业务库（授权 UNVERIFIED/独立性 UNKNOWN 不变），
  使既有跨源比较可绑 PIT 谱系版本；不产生 VERIFIED。
- 拒绝后果：业务库仅 3 条 INDEX_DAILY 谱系，其余域
  谱系仍仅代码目录。

### 4.3 授权路径

- 是否向中证/深证信息询价指数数据许可（付费），或
  注册 Tushare（积分/付费）作为替代第二源。涉及费用
  须所有者批准后才联系/注册，本轮未触碰。

## 5. 测试与 PC Docker 验收

新测试 `test_quant2_c18_terms_lineage.py` 3 节点（条款
核查记录且不升级授权/独立性、seed 范围恰 3 条且幂等、
seed 后三对 UNKNOWN 且其余 13 条不可见）。Docker 必测
集 355→358，脚本/计数断言全同步。

验收结果：候选 498d1cf4beac558304564338d98e5b6000fc3211，
PC 独立 clone C:\Users\Public\lianghua-c18-20261226：
W1 entry PASS（selftest 34/34、static 52/52、preflight
PASS），Docker 全量 **358 passed**（JUnit 358/0/0/0，
539.90s），D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，
exit 0，首轮通过。manifest_sha256=
b826b077bc24e0392390eebeae653c5bbe2b972d8018da42901677f181c5c3cb，
junit_sha256=
06fed74f5633b456d6d9a2de669be1f627b2447326d1608c2efa967c867c02b5。

## 证据哈希

条款获取文件 SHA256 见 §1 表。执行材料哈希见
`evidence/c18-lineage-seed/SHA256SUMS`。
