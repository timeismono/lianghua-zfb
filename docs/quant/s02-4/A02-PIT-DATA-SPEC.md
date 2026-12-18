# S02.4-A / A02 历史时点（PIT）数据规范

- 日期：2026-12-17
- 基线：`f97c217`，依据 `A01-ARCHITECTURE-AUDIT.md`
- 性质：设计规范，本阶段不改代码、不新增迁移、不回填数据。
- 目标：任何历史交易日 `as_of_date`，系统能回答「当时真正能获得什么」，
  并能区分真实时间、观察时间、披露时间、假设时间。做不到时必须显式降级，
  禁止把回填/假设伪装成时点已知。

## 1. 统一时间字段（全域强制）

所有研究相关数据行（净值、行情、持仓、档案版本、新闻、因子、标签）统一携带：

| 字段 | 类型 | 语义 | 规则 |
|---|---|---|---|
| `event_time` | timestamptz NULL | 事件/行情发生的真实时刻（净值日收盘、行情交易日、新闻事件发生） | 上游可证才填；只有日期时填该日 15:00 Asia/Shanghai 并标 `event_time_precision=DAY`；未知 NULL |
| `published_at` | timestamptz NULL | 来源声称的发布时间（新闻、公告） | 来源原值，保留原始时区换算记录；未来时间（>fetched_at+容差）标异常不采信 |
| `disclosed_on` | date NULL | 基金持仓/报告的实际披露日期（日期级） | 仅公告源可证时填；禁止用 report_period 截止日、fetched_at 冒充；日期级可用规则见 §2.1 |
| `disclosed_at` | timestamptz NULL | 精确披露时刻（公告时间戳可证时） | 与 disclosed_on 分开存：有精确时刻填此列，available 按 `DISCLOSED_AT`；只有日期时此列恒 NULL，不得用 disclosed_on 拼造时刻冒充精确披露 |
| `fetched_at` | timestamptz NOT NULL | 本系统首次可验证观察到该行的时刻 | 入库时由系统时钟写入，不可由调用方传入历史值；重同步不覆盖首次值（另记 `last_seen_at`） |
| `available_at` | timestamptz NULL | 策略最早可使用该行的时刻 | 按 §2 规则推导；不可证时 NULL（= 不可用于时点研究），不得填假设值冒充 |
| `available_at_basis` | varchar NOT NULL | available_at 的依据枚举（§2） | 与 available_at 同生同灭；NULL available 必须有 basis 说明原因 |
| `as_of_date` | date（查询参数/面板列） | 研究截面日期：只允许使用 `available_at < as_of 截止时刻` 的行（严格小于，见 §4.1） | 截止时刻默认 as_of_date 15:00:00 Asia/Shanghai（基金申购截止，严格边界见 §4.1）；盘后信号研究用次日口径须显式声明 |

时区：存储一律 UTC（timestamptz），业务判断一律 Asia/Shanghai；
日期型字段（nav_date/trade_date/disclosed_on）为上海自然日。
现有实现锚点：`backend/app/quant2/services/time_engine.py`（新闻五时间）、
`backend/app/trading_rules.py`（15:00 截止、T+1 确认、calendar_basis 标注）——
本规范将其推广到净值/持仓/档案/市场/因子全域，不另造第二套时间逻辑。

## 2. available_at_basis 枚举与可信度分级

| basis | 含义 | available_at 取值 | basis_level | 可信度 | 允许用途 |
|---|---|---|---|---|---|
| `DISCLOSED_AT` | 有可证精确披露时刻 disclosed_at | disclosed_at 本身 | A | A 真实 | 时点研究、回测、信号 |
| `DISCLOSED_DATE_ONLY` | 只有披露日期 disclosed_on、无精确时刻 | disclosed_on 当日 23:59:59 Asia/Shanghai（§2.1 保守规则） | A | A- 日期级真实 | 时点研究（自披露日次日起可执行）；禁止反推盘中可用 |
| `FIRST_OBSERVED` | 实时采集，系统首次观察 | fetched_at | A | A 观察 | 时点研究（自观察日起）、回测 |
| `BACKFILL_FIRST_OBSERVED` | 历史补采，观察日晚于事件 | fetched_at | B | B 观察（历史不可用） | 仅补采日之后的研究；历史截面禁用 |
| `FIRST_OBSERVED_PUBLISHED_UNKNOWN` | 发布时间未知 | fetched_at | B | B- | 同 FIRST_OBSERVED，新闻可信度降级 |
| `MARKET_CLOSE` | 行情类：交易日收盘后确定 | trade_date **16:00** Asia/Shanghai（§2.2 保守可用时刻，非 15:00 收盘瞬间） | A | A- 规则确定 | 时点研究；注意基金净值不适用；当日截止前不可用，执行自动顺延次日 |
| `ASSUMED_T_PLUS_N` | 假设披露滞后（现行净值 T+2） | event_date+N 个交易日 **09:00** Asia/Shanghai（§2.3，非 00:00），N 与基金类型入 basis 细节字段 | C | C 假设 | 仅带限定的近似 PIT 研究；结论必须携带假设声明并做 N 敏感性 |
| `UNKNOWN_DISCLOSED_ON` | 持仓披露日未知 | NULL | D | D 不可用 | 研究线索；禁止回测/信号/因子历史 join |
| `UNKNOWN` | 依据不明（存量未治理） | NULL | D | D 不可用 | 禁止时点用途，待治理 |
| `DERIVED` | 因子/标签等派生行 | 全部必需输入可用时=max(全部**实际使用**输入 available_at)（必需输入 + 按预声明规则实际纳入的可选输入，§2.4）；任一必需输入阻断时=NULL | 继承全部实际使用输入的最低等级（§2.4） | 继承最低输入 | 输入含 C/D 级则派生行同级降级，basis 细节记录瓶颈输入；未使用/被排除的可选输入不参与 max 与等级继承 |

规则：
1. available_at 只能由上表规则推导，禁止人工填历史时刻。
2. 假设级（C）与真实/观察级（A/B）必须在查询层可过滤；默认研究查询只取 A/B，
   使用 C 须显式开关并在结果元数据中声明。
3. D 级行 available_at 恒 NULL；任何「补一个保守日期让它能用」的做法禁止。
4. 存量治理：现有净值行 available_at 全 NULL/basis=`unknown`（models.py:245），
   治理后 basis 改标 `ASSUMED_T_PLUS_N`（basis 细节 N=2；`ASSUMED_T_PLUS_2` 仅为旧称/别名，存储值统一用枚举名+细节 N，见 §2.4）并物化 available_at（仅研究层视图/新列，
   不改原始 fetched_at）；新闻存量回填已按 FIRST_OBSERVED/BACKFILL 规则内置 0011。

### 2.1 披露日期与披露时刻（FINAL REVIEW 修订）

- `disclosed_at`（精确时刻）与 `disclosed_on`（日期）是两种不同证据等级，
  分列存储、分 basis：前者 `DISCLOSED_AT`（A 级），后者
  `DISCLOSED_DATE_ONLY`（A- 级）。禁止由日期拼造时刻（如把 disclosed_on
  写成当日 00:00/09:30 冒充公告时刻），也禁止由时刻截断后丢弃精度信息。
- 日期级保守规则：只有披露日期时，available_at = disclosed_on 当日
  23:59:59 Asia/Shanghai。理由：公告可能在披露日盘中或盘后任意时刻发布，
  无时刻证据时只能保证「披露日结束前已公开」；据此信号最早在披露日次日
  截止前执行。不得取披露日 00:00（等于假设开盘前已知，盘中前视）。
- disclosed_on 未知继续 D 级：available_at 恒 NULL、basis=
  `UNKNOWN_DISCLOSED_ON`，不因本节规则获得任何保守日期。

### 2.2 MARKET_CLOSE 保守可用时刻（FINAL REVIEW 修订）

- 原设计 trade_date 15:00 恰为收盘瞬间：收盘集合竞价定价、交易所行情
  汇总、供应商日线生成均在 15:00 之后完成，15:00 整尚不存在可核对的
  最终日线；且基金申购截止同为 15:00，T 日收盘数据在物理上不可能
  用于 T 日截止前提交。原口径会让「T 日收盘因子 → T 日净值成交」
  在时间上看似合法，构成隐性前视。
- 修订：`MARKET_CLOSE` 的 available_at = trade_date **16:00:00**
  Asia/Shanghai（收盘后 1 小时，覆盖汇总与供应商延迟的保守值；
  落地时以双源实测的最终日线稳定时刻校准，只可后移不可前移至 15:00）。
- 后果（预期内）：T 日行情因子 signal_created_at ≥ T 日 16:00，
  execution_date 经 §4 自动顺延至下一交易日；同日解释性分析
  （T 日指数收益解释 T 日净值收益）不受影响，预测用途必须 T+1 起算。
- 夜盘期货、港股（16:00 收盘）、美股（次日凌晨）不得套用 16:00：
  按各自市场收盘时刻 +1 小时保守延迟在品种/市场字典声明，basis 细节
  记录 market 与延迟参数。

### 2.3 ASSUMED_T_PLUS_N 时刻审查（FINAL REVIEW 修订）

- 原设计 event_date+N 个交易日 00:00：以净值 T+2 为例，available=
  T+2 日 00:00。多数境内基金 T 日净值于 T+1 晚间披露，00:00 在其后，
  对这类基金不构成前视；但 QDII/特殊基金披露可晚至 T+2 盘中甚至更晚，
  00:00 会假设其在 T+2 开盘前已知，且 00:00 是自然日起点、与任何
  真实披露行为无关，属人为伪造的精确时刻。
- 修订：available_at = event_date+N 个交易日 **09:00:00** Asia/Shanghai
  （开盘前、申购截止前，仍可在当日截止前使用，但不再假设凌晨已知）；
  N 按基金类型分别配置（境内默认 2、QDII 默认 3 起，落地时以披露
  实测分布校准），basis 细节记录 N 与基金类型。假设级 C 定位不变：
  仍须显式开关 + N 敏感性，不得因时刻后移升级为真实级。
- 盘中前视判定标准：任一假设 available_at 若早于该数据域真实披露
  时刻分布的保守分位（落地校准目标：≥95% 样本实际披露不晚于假设
  时刻），即判定口径不合格，必须后移时刻或增大 N。

### 2.4 basis_level 映射与依赖完整性原则（R1.1）

`basis_level` 是由 `available_at_basis` 唯一确定的派生等级，取值仅
`A`/`B`/`C`/`D` 四值（A-、B- 等为同一等级内的证据强弱注记，不是
独立等级）。映射全表（与 §2 表 basis_level 列一致，落地时以此表
生成映射函数，禁止各模块自维护第二份映射）：

| available_at_basis | basis_level | 说明 |
|---|---|---|
| `DISCLOSED_AT` | A | 精确披露时刻可证 |
| `DISCLOSED_DATE_ONLY` | A | 日期级真实，时刻保守（§2.1） |
| `FIRST_OBSERVED` | A | 实时首次观察 |
| `MARKET_CLOSE` | A | 规则确定，16:00 保守可用（§2.2） |
| `BACKFILL_FIRST_OBSERVED` | B | 历史时点不可用 |
| `FIRST_OBSERVED_PUBLISHED_UNKNOWN` | B | 发布时间未知降级 |
| `ASSUMED_T_PLUS_N` | C | 假设级，细节记录 N 与基金类型；`ASSUMED_T_PLUS_2` 为 N=2 的旧称别名，存储统一枚举名 |
| `UNKNOWN_DISCLOSED_ON` | D | 披露日未知，available_at 恒 NULL |
| `UNKNOWN` | D | 依据不明，available_at 恒 NULL |
| `DERIVED` | 继承 | = 全部实际使用输入 basis_level 的最低者（序 A>B>C>D）；必需输入阻断时为 D 且 available_at=NULL |

等级序定义：`A < B < C < D`（字母序即由强到弱），`basis_level <=
max_basis_level` 按此序比较。`calendar_basis`（如
`sina_calendar_unverified`/`weekday_only_holidays_not_configured`）是
交易日历口径标注，与 available_at_basis/basis_level 是两个维度，
不得混填。

**依赖完整性原则（标签与因子统一，R1 推广至因子，R1.1）**：任何
派生量（因子值、标签、聚合暴露、标准化值、模型特征）必须在计算
前按其版本预先声明必需输入集（required_inputs）与可选输入集
（optional_inputs）；任一必需输入 available_at IS NULL、basis_level
为 D、或 quality_status 为 INVALID/QUARANTINED 时，该派生量不得
生成有效值——标签表现为不成熟（§3/字典 §6），因子表现为面板行
factor_value=NULL 且不可用（设计 §D.2.1/字典 §5）。可选输入只能
按预先声明的降级规则处置，禁止事后增删输入集、移出缺失成员或
改降级规则促成可用；声明变更必须升 factor_version/label_version。
**D 级不得经派生计算变成可用数据**：派生、聚合、标准化、插值、
模型推断均不改变输入的 basis_level；只要必需输入含 D 级，输出
即阻断；可选 D 级输入被预声明规则排除时，输出必须标注覆盖率与
排除清单且不得宣称代表完整总体。禁止用 SQL `MAX(available_at)`
忽略 NULL 必需输入（判定逻辑见字典 §6，因子侧同构见设计 §D.2.1）。

**因子 available_at 统一规则（R1.2）**：
- `factor.available_at = max(全部实际使用输入的 available_at)`。
  实际使用输入 = 全部 required_inputs + 按 factor_version 预声明
  规则**实际纳入**的 optional_inputs；未使用、被排除、按 on_missing
  降级省略的可选输入不参与 max，也不参与 basis_level 继承。
- 可选输入只有在其 `available_at < as_of 截止时刻`（严格小于）且
  basis/quality 符合声明时才可实际纳入该 as_of 截面；可选输入在
  as_of 时点尚不可用（available_at >= as_of 截止时刻、NULL、D 级或
  INVALID/QUARANTINED）时，禁止为等它而把历史截面事后改算，必须按
  预声明 on_missing 执行降级（省略/重归一/备选公式/排除成员），
  实际使用清单、被排除清单与覆盖率入面板行元数据（字典 §5）。
  同一可选输入在更晚的 as_of 截面可用时可被纳入，届时因子
  available_at 随之取到该可选输入的 available_at——这是新截面/新
  快照，不得回写旧截面行。
- `factor.basis_level = 全部实际使用输入 basis_level 的最低者`
  （序 A>B>C>D）；实际纳入的 C 级可选输入使因子同为 C 级，未纳入的
  可选输入不降级因子。
- 标准化值同理：`factor_value_norm` 的可用时刻
  （norm_available_at，字典 §5）= max(本主体原始因子 available_at,
  全部**实际参与标准化**成员的原始因子 available_at)，其 basis_level
  继承本主体与实际参与成员的最低者；被预声明规则排除的成员不参与，
  必需成员阻断时 norm 不生成（设计 §D.2.1）。下游消费标准化值时以
  norm_available_at 为其 PIT 边界，消费原始值时以行 available_at 为
  边界，两者不得混用。
- 必需输入在 as_of 截止时刻尚不可用（available_at >= 截止时刻）时，
  该因子不属于该截面：面板写审计行、available_at=NULL 并记录瓶颈
  输入（设计 §D.2.1），禁止把 available_at 填为未来时刻后混入该
  截面查询结果；更晚截面重算产生新行。

## 3. 各数据域时间口径

| 数据域 | event_time | available_at 规则 | 现状（A01） | A02 设计目标 |
|---|---|---|---|---|
| 基金净值 | nav_date 15:00 上海 | 无披露时刻源→`ASSUMED_T_PLUS_N`（N=2，交易日历计，§2.3）；若未来获得精确披露时刻升级 `DISCLOSED_AT`，只有披露日期升级 `DISCLOSED_DATE_ONLY` | 全 NULL，研究靠内存 T+2 假设 | 物化 basis+available，敏感性 N=1/2/3 可配置 |
| 基金持仓 | report_period 截止日 | disclosed_at 可证→`DISCLOSED_AT`；仅 disclosed_on 可证→`DISCLOSED_DATE_ONLY`（§2.1）；未知→NULL/`UNKNOWN_DISCLOSED_ON`（D 级） | 183/183、85/85 全空 | 公告源调研（见数据源矩阵）；在此之前维持 D 级 |
| 基金档案版本 | 版本生效日 | max(生效日, 首次观察)；历史版本补采标 BACKFILL | 当前快照套历史（前视） | SCD 版本表（设计文档 §C） |
| 股票/ETF/指数日线 | trade_date 15:00 上海 | `MARKET_CLOSE`=trade_date 16:00 上海（§2.2）；补采历史行同理（收盘后确定性强，允许历史可用，但须标 source 与复权口径） | event/available 全 NULL | 入库即填 MARKET_CLOSE（16:00 口径） |
| 商品期货日线 | trade_date（夜盘归属下一交易日，口径声明） | `MARKET_CLOSE`=trade_date 16:00 上海（§2.2；夜盘品种同此保守口径，不取夜盘开盘前） | 无数据 | 同左，品种表声明夜盘属性 |
| 新闻 | published_at（声称） | FIRST_OBSERVED/BACKFILL（已实现） | 已治理 | 维持；正文若引入沿用同一规则 |
| 交易日历 | 日期本身 | 日历版本 available=该版本发布/抓取时刻；历史查询只能用 as_of 时已发布的日历版本（§3.1），禁止用未来版本模拟当时信息环境 | weekday-only | 日历表+版本+发布时刻+basis（设计文档 §B.6） |
| 因子值 | cutoff_date | `DERIVED`：available_at=max(全部实际使用输入 available)（必需 + 实际纳入的可选，§2.4 R1.2），basis_level 继承实际使用输入最低者；任一必需输入 NULL/D 级/INVALID/QUARANTINED 或在 as_of 截止时刻尚不可用则不生成有效因子、available=NULL（设计 §D.2.1）；可选输入 as_of 后才可用禁止入该截面、按 on_missing 降级；标准化值另计实际参与成员（norm_available_at） | 内存面板，available 假设 T+2 | 面板落库带 available_at（设计文档 §D） |
| 标签 | 标签窗结束日 | matured_at=全部必需标签依赖的最晚 available_at；任一必需依赖 available_at IS NULL、basis 为 D 级或质量 INVALID/QUARANTINED 时标签不成熟（matured_at=NULL），不得进入训练/评估（R1，细则数据字典 §6） | 无标签体系 | 设计文档 §E |

行情类与净值类的关键区别：日线收盘价在当日收盘后经交易所/供应商汇总确定（保守可用时刻 16:00，§2.2），
历史补采不构成前视；基金净值当日值晚间才披露且时刻不可证，
故净值只能假设级。这一区别必须在因子 join 时体现：用 T 日指数收益
解释 T 日基金净值收益是同日信息，预测 T+1 起收益才合法。

### 3.1 交易日历版本与历史信息环境（FINAL REVIEW 修订）

- 区分两个概念：**历史实际交易日**（事后确定的事实：某日是否开市）与
  **历史时点已知的日历版本**（当时市场参与者能预知的排期）。回测执行日
  判定用实际交易日是合法的（成交发生在实际开市日）；但信号时点的
  「下一交易日」预期、节假日顺延决策只能用当时已发布版本。
- 日历表每版本记录 `calendar_version`、`published_at`（交易所/国务院
  发布时刻，可证才填）、`fetched_at`、available_at=max(published_at,
  fetched_at)（published 不可证时以 fetched_at 为准并标 basis）。
- PIT 查询日历时取 `available_at < as_of 截止时刻` 的最新版本；
  禁止用未来才发布/修订的版本（如事后调休变更、临时休市公告后修订的
  全年表）回填模拟当时的信息环境。实际交易日事实与当时版本不一致时，
  两者并存记录：执行判定用实际，信号预期用当时版本，差异入质量报告。
- 未来排期（年末已发布次年日历）同理：未发布前 execution 计算回退
  weekday 规则并标注 basis，不得用后来发布的日历重算历史信号的
  预期执行日后宣称当时可知。

## 4. T+1 执行对接

1. 信号生成时刻 `signal_created_at >= max(全部实际使用输入 available_at)`（= 因子 available_at，§2.4 R1.2），由 time_engine 统一计算；消费标准化值时以 norm_available_at 为下限。
2. 执行日 `execution_date` 经 `trading_rules.execution_for_signal`：
   15:00 上海截止前→当日净值，截止后/非交易日→下一交易日；确认日为执行日后
   下一交易日（T+1 确认），赎回到账独立。

### 4.1 15:00 截止严格边界（FINAL REVIEW 修订）

- 边界定义：提交/信号时刻 `t`（Asia/Shanghai）满足
  `t < 当日 15:00:00.000` 才归属当日净值；`t >= 15:00:00.000`
  一律归属下一交易日。等于截止时刻不算「截止前」——真实渠道在
  15:00:00 的订单归属取决于渠道时钟与排队，研究口径取保守侧。
- 精度：比较在毫秒级进行，存储 timestamptz（UTC）后换算上海时间判定；
  只有日期、无时刻的信号（如日频截面）默认视为截止后（盘后信号），
  execution 为下一交易日，禁止默认截止前。
- PIT 查询同边界：`available_at < as_of 截止时刻`（严格小于）；
  available_at 恰等于截止时刻的行不进入当日截面。
- 落地核对项：`trading_rules.py` 现行边界实现须与本节逐项对齐并加
  边界测试（14:59:59.999 / 15:00:00.000 / 15:00:00.001 三点），
  不一致以本规范为准修复代码（A03 前置，不在本阶段改代码）。
3. 回测/标签收益窗起点 = execution_date 净值，禁止用信号日净值作起点
   （除非信号在截止前且输入 available 均 < 截止时刻，严格小于、等于不算，须逐条可证；R1）。
4. 日历未接权威源前，execution_date 携带 `calendar_basis=weekday_only_holidays_not_configured`，
   研究结论保留 CONDITIONAL；接入后 basis 升级并重跑受影响验证。
5. training_as_of 截止（R1.1）：training_as_of 为日期型时，截止时刻
   定义为该日 **00:00:00.000 Asia/Shanghai**（日初保守口径：日期型
   只证明训练发生在该日之内，只有此前已成熟的标签保证当时可用）；
   标签可见条件为 `matured_at < training_as_of 截止时刻`（严格小于，
   等于不可见）。若训练运行有可证精确时刻，另记 training_as_of_at
   （timestamptz）并以其为截止时刻（同样严格小于），不得事后用
   日终时刻放宽日期型口径。feature_as_of 截止仍为 §1 的 as_of_date
   15:00 上海，两者不得混用。
   training_as_of_at 规范（R1.2）：必须带时区偏移存储（UTC 落库），
   换算 Asia/Shanghai 后的日期必须与 training_as_of 日期一致，不一致
   时该训练运行元数据判 INVALID 并回退日期型日初口径，禁止静默改
   日期或改时刻凑一致；training_as_of 缺失时由 training_as_of_at 的
   上海日期派生并标注。时刻必须取自运行启动时经 NTP 同步的可信系统
   时钟（记录 clock_source 与同步状态，时钟偏差超 1 秒或同步状态
   不可证时不得使用精确时刻口径，回退日初口径），禁止人工填报、
   回填或用运行结束时刻冒充启动时刻；training_as_of_at 不得晚于
   其记录时刻的可信时钟读数。

## 5. PIT 查询规范（研究层唯一入口）

- 统一函数语义：`pit_query(domain, as_of_date, max_basis_level)` 返回
  `available_at < as_of_cutoff AND basis_level <= max_basis_level`（严格小于，§4.1） 的行，
  并附带每行 basis；禁止研究代码直查原始表绕过。
- 档案类查询取 `valid_from <= as_of < valid_to`（版本有效区间为日期级半开区间，非 available_at 边界）且 available 合规（`available_at < as_of 截止时刻`，严格小于）的版本；
  无合规版本返回缺失，不回退到当前版本。
- 面板构建（因子/标签）必须记录 `data_snapshot_hash` 与 `hash_spec_version`（构成见设计文档 §D.3、字典 §5.1），
  同 as_of+同哈希可复现；输入数据事后修订产生新哈希，旧结果不覆盖。
- 历史修订版本选择（R1.2，append-only 原始数据）：原始行只追加、
  不覆盖。同一业务键 `source + domain + source_record_id` 的多个
  版本行（以 version/raw_payload_hash/available_at 区分，字典 §0.1）
  中，PIT 查询只返回 `available_at < as_of 截止时刻`（严格小于）、
  basis_level 与 quality 符合声明的**最新有效版本**（available_at
  最大者）；修订版本在 as_of 之后才可用时，查询必须返回此前版本，
  禁止用修订值回填历史截面。每个修订版本保留独立 available_at 与
  basis：修订时刻可证时按披露/观察规则推导，无法证实修订时刻时
  available_at=首次可验证观察时间（FIRST_OBSERVED/
  BACKFILL_FIRST_OBSERVED），禁止把修订数据的可用时间倒填到原始
  版本的 available_at、event_time 或披露时刻，禁止伪造历史披露
  时间。INVALID/QUARANTINED 修订行不取代此前有效版本（记录并告警，
  待裁决）；同一 available_at 存在多个不同载荷（raw_payload_hash
  不同）且无法判定先后时，全部标 quality_detail=
  DATA_SOURCE_CONFLICT、quality_status=QUARANTINED，该业务键在该
  as_of 返回缺失/隔离，禁止任意取一行或按抓取顺序定胜负。
- 跨数据源冲突（R1.2）：同一规范业务键（domain + entity_id +
  event_date 等，跨源对齐键在数据源矩阵登记）多源并存时，只在
  as_of 时已可用（available_at < 截止时刻）的源之间按**预先声明、
  版本化的数据源优先级**（数据源矩阵 §2.8）选值；高优先级源在
  as_of 尚不可用时可用已可用的低优先级源（事后高优先级源到达只
  影响更晚 as_of 与新快照，不回写旧截面）。禁止用最新 fetched_at
  决定胜负。未声明优先级的域/字段发生超容差冲突时一律隔离
  （DATA_SOURCE_CONFLICT/QUARANTINED）待裁决，不得静默覆盖、
  不得混合拼接字段冒充单源记录；容差内一致视为交叉印证并记录
  参与源清单。
- 未来泄漏检查（质量体系 §F）：面板任一行 available_at >= as_of 截止时刻（等于亦泄漏，R1）即整批失败；
  标签窗与特征窗重叠检查；封存期（2024–2026）沿用 S02.2 纪律不参与选择。

## 6. 验收要点（详见 A02-ACCEPTANCE-CRITERIA）

- 任一研究数据集可导出「as_of 截面 + basis 分布 + 哈希」三件套。
- 抽查历史截面：不存在 available_at 晚于截面的行；D 级行不出现在回测输入。
- 假设级数据使用处均有显式声明与敏感性结果。
