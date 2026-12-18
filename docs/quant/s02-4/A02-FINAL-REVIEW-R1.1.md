# S02.4-A / A02 FINAL REVIEW R1.1 报告

- 日期：2026-12-17
- 基线：`f97c217`，分支 `feature/quant-lab-2-s02-4-a-factor-research-foundation`（本地）
- 范围：最终冻结前最后一轮文档修订。只修改 A02 文档，不改业务代码、
  数据库与生产数据，不执行迁移，不提交不推送，不进入 A03。
  保留原设计与 FINAL REVIEW/R1 结论，仅补交叉遗漏。

## 1. 修订差异（逐项）

### P0-1/2/3/4 依赖完整性原则推广至因子面板

- 新增统一原则（PIT 规范 §2.4）：标签与因子共用同一依赖完整性
  原则——派生量计算前按版本预先声明必需/可选输入集，任一必需
  输入 available_at IS NULL、basis_level 为 D、或 quality 为
  INVALID/QUARANTINED 时不得生成有效值；禁止 SQL MAX 忽略 NULL；
  D 级不得经派生计算变成可用数据（派生/聚合/标准化/插值/模型
  推断均不改变 basis_level）。
- 因子输入声明（设计 §D.2）：每个 factor_version 注册时冻结
  `required_inputs`（domain/entity_scope/field/window/
  max_basis_level/allowed_quality）与 `optional_inputs`（另含
  `on_missing` 预定义降级：OMIT_TERM / RENORMALIZE /
  FALLBACK_FORMULA / EXCLUDE_MEMBER+覆盖率）。无声明不得计算；
  声明任何增删改必须升 factor_version，禁止事后调整。
- 必需输入阻断（设计 §D.2.1、字典 §5.2）：阻断时面板写审计行，
  factor_value/factor_value_norm/available_at 均为 NULL，
  available_at_basis=DERIVED（basis_level=D）、quality_status=
  WARNING、quality_detail=INPUT_BLOCKED_NULL/D_LEVEL/INVALID/
  QUARANTINED；研究/信号查询强制排除。禁止部分输入硬算、填零、
  前值填充。可选输入仅按预声明降级并标注覆盖率与实际使用清单，
  未声明降级规则者按必需同等阻断。标准化总体成员与聚合类因子
  （行业暴露）同规则：必需成员/持仓阻断则 norm/聚合为 NULL，
  预声明排除须标覆盖率且不得宣称完整总体。
- PIT §3 因子行、设计 §D.4、验收 §2.4 同步同一表述。

### P1-5 hash_spec_version 入数据字典

- 字典 §5 面板字段新增 `hash_spec_version`（varchar(40)），
  设计 §D.3 哈希输入含 hash_spec_version 本身与
  required/optional_inputs 声明。
- 新增字典 §5.1 演进规则：规则变更必升版本、禁止同版本改规则；
  不同版本哈希不可直接比较；旧行保留原版本与原哈希不回写，
  重算产生新行新旧并存；固定测试向量随版本冻结验收。

### P1-6 source_record_id / version 域级映射

- 新增设计 §D.3.1 映射表，覆盖 fund_nav、fund_holdings、
  fund_profile_versions、fund_fee_tiers、index_daily、stock_daily、
  etf_daily、commodity_daily、trading_calendar、
  industry_membership、news_items、factor_panel、label_panel
  十三域的 source_record_id 构造与 version 取值。
- 构造纪律：确定性自然键拼接，禁止随机 UUID/自增主键/fetched_at
  参与；构成字段缺失的行不得入哈希；新域接入须先登记映射
  （数据源矩阵 §2.7 同步要求）。

### P1-7 basis_level 与 available_at_basis 映射

- PIT §2 表新增 basis_level 列；新增 §2.4 映射全表：
  DISCLOSED_AT/DISCLOSED_DATE_ONLY/FIRST_OBSERVED/MARKET_CLOSE→A，
  BACKFILL_FIRST_OBSERVED/FIRST_OBSERVED_PUBLISHED_UNKNOWN→B，
  ASSUMED_T_PLUS_N→C，UNKNOWN_DISCLOSED_ON/UNKNOWN→D，
  DERIVED 继承实际使用输入最低等级（必需阻断时 D）。
- basis_level 仅 A/B/C/D 四值，A-/B- 为等级内注记；等级序
  A<B<C<D 明确；calendar_basis 与 basis_level 分属两维度不得混填。
- 命名统一：存储值用枚举名 `ASSUMED_T_PLUS_N`+细节 N，
  `ASSUMED_T_PLUS_2` 降为旧称别名（PIT §2.4、字典 §4 已标注）。

### P1-8 UTC 哈希时间序列化精度统一

- 设计 §D.3 ⑤：由「至少毫秒、三位固定、微秒源六位」改为
  **固定六位微秒** `YYYY-MM-DDTHH:MM:SS.ssssssZ` 全文档唯一格式；
  毫秒/秒级源右补零，禁止三/六位并存、禁止截断四舍五入；
  纳秒源在入库规范化阶段处理，哈希只对入库微秒值计算。
  同一时刻任何来源序列化相同，不同毫秒/微秒结果不同。

### P1-9 training_as_of 时区与截止时刻

- PIT §4 新增第 5 点、字典 §6、设计 §E、验收 §2.5 统一：
  training_as_of 日期型截止 = 该日 **00:00:00.000 Asia/Shanghai**
  （日初保守口径）；有可证精确时刻记 training_as_of_at
  （字典 §6 新增字段）并以其为截止；可见条件
  `matured_at < 截止时刻` 严格小于，等于不可见；禁止事后用
  日终放宽。与 feature_as_of 截止（cutoff_date 15:00 上海）区分。

## 2. 交叉检查证据（grep 实测，五份 A02 文件）

| 检查 | 结果 |
|---|---|
| `available(_at)?\s*(<=|≤)` | 零残留（严格小于维持 R1 结论） |
| required_inputs 出现文件 | 设计/字典/PIT/验收四份（矩阵以依赖完整性原则引用 §2.7） |
| hash_spec_version 出现文件 | 设计/字典/PIT/验收四份（矩阵不涉及哈希） |
| basis_level 出现文件 | PIT（映射权威）/字典/设计/验收四份 |
| 哈希时间格式 `sssZ` 三位残留 | 零；仅 `ssssssZ` 六位一处权威定义（设计 §D.3） |
| ASSUMED_T_PLUS_2 | 仅 3 处旧称别名注记，无存储值残留 |
| training 截止 `00:00:00.000` | PIT/字典/设计/验收四份一致 |
| 「D 级不得经派生」表述 | 五份文件各有覆盖（矩阵 §2.7 含聚合/插值/推断） |

五文件六维（时间口径/标签命名/字段/basis/哈希规则/验收标准）
与 R1 核对表结论一致，本轮新增维度（依赖完整性、hash_spec_version、
域级映射、training 截止）均已在相关文件同步，无新不一致。

## 3. 未解决风险

1. 因子阻断行 quality_status 取 WARNING+factor_value NULL 为设计
   选择，落地时须以查询层强制排除测试证明不会被误用为有效因子；
   若落地发现 WARNING 语义过载，应升设计版本改专用状态。
2. 必需输入阻断将使涉及持仓披露（D 级）的因子大面积不可用——
   正确行为，但 A03 前须量化可用截面数，避免立项后才发现样本不足。
3. hash_spec_version 演进与测试向量、SCD 约束、依赖阻断判定
   均未做代码/PostgreSQL 验证（设计阶段）。
4. MARKET_CLOSE 16:00、ASSUMED_T_PLUS_N 09:00、training 日初
   截止均为保守设计值，待落地实测/运行记录校准；training_as_of_at
   的可证来源（运行日志时钟）落地时须定义。
5. 披露日期源仍缺、权威日历未接、A01 P0 未变；申万行业源
   VM 阻断、人工标签 0/260 等既有风险延续。

## 4. 最终验收建议

- A02（含 FINAL REVIEW + R1 + R1.1）建议**冻结验收通过**：
  标签与因子已统一依赖完整性原则，哈希输入（版本/域级映射/
  六位微秒时间/排序键）可确定性复现，D 级派生通道已封堵。
- 下一步仍为数据基础工程落地而非直接 A03；A03 前置五条件与
  A07/A08 ML 不批准状态不变，待负责人另行批准。
- 本报告与全部 A02 文档未提交未推送，等待负责人验收。
