# S02.4-A / A02 数据字典（研究数据基础设施）

- 日期：2026-12-17，基线 `f97c217`，依据 A01 审计。
- 性质：设计字典。标注= 已有表/字段（models.py 实查）；
= A03 后按门槛落地，本阶段不建表不迁移。
- 通用字段（所有研究表）：`source`（数据源标识）、`fetched_at`（首次观察，UTC）、
`last_seen_at`、`available_at`+`available_at_basis`（见 PIT 规范）、
`quality_status`（§8 枚举）、`raw_payload_hash`；`basis_level` 由 available_at_basis 按 PIT 规范 §2.4 映射表唯一派生（A/B/C/D），不独立填报。

### 0.1 修订版本与时间精度通用字段（R1.2）

append-only 原始数据（净值/行情/持仓/档案等）的版本行另含：
- `source_record_id`：同一来源内业务键，长度前缀无歧义编码
  （设计 §D.3.1），修订时不变；跨源对齐用规范业务键
  （domain+entity_id+event_date 等，数据源矩阵 §2.8 登记）。
- `version`：版本标识（上游版本/生效日/复权口径等，域级映射见
  设计 §D.3.1）；无上游版本时以 raw_payload_hash+available_at
  区分修订行。版本行唯一键 =
  (source, domain, source_record_id, version, available_at,
  raw_payload_hash)，原始行不可覆盖改写。
- 每修订版本独立 `available_at`/`available_at_basis`：修订时刻
  不可证时 = 首次可验证观察时间，禁止倒填原始版本时刻
  （PIT 规范 §5 版本选择规则）。
- `source_timestamp_raw`（text NULL）/ `source_timestamp_precision`
  （s/ms/us/ns）：源时间原始字符串与精度留痕。入库 timestamptz
  为微秒精度，纳秒源向上进位到微秒（设计 §D.3⑤），哈希只用入库
  微秒值；亚微秒差异靠 raw_payload_hash 与本留痕区分。
- 冲突标记：quality_status=QUARANTINED +
  quality_detail=DATA_SOURCE_CONFLICT（同可用时刻多载荷或跨源
  超容差冲突且无优先级可裁决时，PIT 规范 §5）。

## 1. 交易日历`quant2_trading_calendar`

| 字段 | 类型 | 说明 |
|---|---|---|
| market | varchar(16) PK 之一 | CN_A（沪深北统一）/ HK / US；基金申赎以 CN_A 为准，QDII 另标 |
| trade_date | date PK 之一 | 自然日逐日一行（含非交易日，保证连续性可校验） |
| is_trading_day | boolean | 是否交易日 |
| day_type | varchar(24) | TRADING / WEEKEND / HOLIDAY / MAKEUP_WORKDAY（调休上班但非交易）/ SUSPENDED_SPECIAL |
| holiday_name | varchar(80) NULL | 节假日名称（来源可证才填） |
| calendar_version | varchar(40) | 日历数据版本（来源+抓取批次），历史修订不覆盖旧版 |
| published_at | timestamptz NULL | 该版本发布时刻（交易所/国务院公告，可证才填）；与 fetched_at 分开（PIT 规范 §3.1） |
| available_at / available_at_basis | timestamptz / varchar | max(published_at, fetched_at)；published 不可证时=fetched_at 并标注；历史查询只取 as_of 时已发布版本 |
| source / fetched_at / quality_status | 通用 | 权威源未接前 source=`weekday_rule` 且 quality=WARNING |

唯一约束 (market, trade_date, calendar_version)；研究查询取 as_of 时已发布（available_at < as_of 截止）的最新版本，禁止默认取全局最新版回填历史（PIT 规范 §3.1）；实际交易日事实与当时版本差异并存记录。`trading_rules.TradingCalendar` 由此表注入 holidays 集合。

## 2. 市场行情

### 2.1 指数档案 `quant2_indices`
现有：code/name/source/fetched_at/quality_status。
扩展：`index_type`（BROAD 宽基/INDUSTRY 行业/STYLE 风格/THEME 主题）、
`provider_code`（上游代码，如 sh000300）、`base_date`、`constituent_count`、
`is_active`。解决 A01「指数档案无创建路径」：种子清单（§数据源矩阵）+ 同步时自动建档，
禁止行情先行无档案（沿用 S02.3-B 占位修复纪律：无有效档案不存行情）。

### 2.2 指数日线 `quant2_index_daily`
现有：index_code/trade_date/close/change_pct/amount_cny/source/event_time/available_at/fetched_at/quality_status，
唯一 (index_code, trade_date, source)。
扩展：open/high/low/volume；available_at 入库填 `MARKET_CLOSE`=trade_date 16:00 上海（PIT 规范 §2.2，非 15:00）。
行业指数与宽基同表，以 index_type 区分；申万/中信行业代码入 provider_code。

### 2.3 股票日线 `quant2_stock_daily`
现有字段以 models.py:608 为准（symbol 裸引用无 FK）。
扩展：`security_id`（MARKET:CODE，S02.3-D 身份体系）、`adjust_type`
（NONE/QFQ/HFQ，复权口径强制声明，禁止混存不标）、`turnover_rate`、`market_cap_cny`。
唯一 (security_id, trade_date, adjust_type, source)。A01 指出 alt 路径北交所前缀错误、
复权不一致：接线前必须修复并以 security_identity 为唯一身份入口。

### 2.4 ETF 档案/日线 `quant2_etfs` / `quant2_etf_daily`
扩展：etfs.tracking_index 填指数 code（FK 语义）、`fund_code` 关联 quant2_funds、
`inception_date`；日线加 `iopv`/`premium_pct`/`shares_outstanding`。
占位档案（name=code）quality=INVALID，不计入有效档案（既有纪律）。

### 2.5 商品期货日线`quant2_commodity_daily`
| 字段 | 说明 |
|---|---|
| symbol | 主力连续代码（如 CU0 沪铜、AU0 沪金、RB0 螺纹、SC0 原油），品种字典表声明交易所/夜盘/乘数 |
| trade_date / open/high/low/close / volume / open_interest / settle | 日线 OHLC+持仓量+结算价 |
| contract_roll_note | 主力切换日标记（连续合约跳变审计） |
唯一 (symbol, trade_date, source)。用途限定：有色/黄金/能源行业暴露的解释变量，
不作交易标的。

### 2.6 行业分类成员`quant2_industry_membership`
security_id / taxonomy（SW2021 申万一级/二级、CSRC 等）/ industry_code / industry_name /
valid_from / valid_to / source / available_at+basis。分类调整历史保留，
禁止当前分类套历史（与档案版本同一原则）。新闻 17 类 taxonomy 与申万的映射表
单独维护（`quant2_taxonomy_map` 设计），不混用。

## 3. 基金档案历史版本

### 3.1 版本表 `quant2_fund_profile_versions`（SCD Type 2）
| 字段 | 说明 |
|---|---|
| fund_code | FK quant2_funds.code |
| valid_from / valid_to | 版本生效区间 [valid_from, valid_to)，valid_to NULL=当前版；约束设计见 §3.1.1 |
| valid_from_basis | varchar | 生效日依据：DISCLOSED（上游明示生效/报告期）/ OBSERVED（首次观察，补采默认）/ ASSUMED（禁止用于研究，见 §3.1.1） |
| name / fund_type / company / share_class | 版本内属性 |
| manager_names | 经理名单（多经理 JSON 数组）+ `manager_since` |
| scale_cny / scale_as_of | 规模值与其报告期（规模是时点量，as_of 必须同存） |
| management_fee_pct / custody_fee_pct / subscription_fee_pct / redemption_fee_pct | 费率四项；申赎费阶梯另表 §3.2 |
| benchmark_name / risk_level / status | 基准/风险等级/状态（ACTIVE/LIQUIDATED/MERGED/SUSPENDED_SUBSCRIPTION 等，幸存者治理） |
| source / fetched_at / available_at / available_at_basis / quality_status | 通用；补采历史版本 basis=BACKFILL |

`quant2_funds`降级为「当前版物化视图语义」：只作列表展示与 FK 锚点，
研究查询必须走版本表 PIT 入口。当前档案覆盖历史档案被结构禁止：
upsert 改为「属性变化→关旧版开新版」，无变化只更新 last_seen_at。

#### 3.1.1 SCD 历史保护约束（FINAL REVIEW 修订）

数据库层约束（落地迁移时实现，本阶段只设计）：
- 区间不重叠：PostgreSQL exclusion constraint
  `EXCLUDE USING gist (fund_code WITH =, daterange(valid_from, valid_to, '[)') WITH &&)`
  （需 btree_gist 扩展；valid_to NULL 以 'infinity' 参与 range）。
  同一基金任意两版本区间在 DB 层不可能重叠，不依赖应用层自觉。
- 当前版本唯一：partial unique index
  `UNIQUE (fund_code) WHERE valid_to IS NULL`，保证至多一个当前版。
- 区间合法：CHECK (valid_to IS NULL OR valid_to > valid_from)。
- 关旧开新必须同事务：UPDATE 旧版 valid_to=新版 valid_from 与 INSERT
  新版原子提交，失败整体回滚，禁止出现双当前版或区间空洞被误读。
- 历史补采 valid_from 口径：上游明示生效日/报告期才可填该日期
  （valid_from_basis=DISCLOSED）；无明示时 valid_from=首次观察日
  （OBSERVED），**禁止倒填**为推测的生效日（如经理任职起始、规模
  报告期之前）。OBSERVED 版本在观察日之前的截面查询返回缺失，
  不得回退使用；补采行 available_at=fetched_at、basis=BACKFILL。
- 同原则适用于费率阶梯表（§3.2）与行业成员表（§2.6）：
  exclusion constraint 键分别为 (fund_code, fee_type) 与
  (security_id, taxonomy)。

### 3.2 费率阶梯`quant2_fund_fee_tiers`
fund_code / fee_type（SUBSCRIPTION/REDEMPTION）/ holding_days_min / holding_days_max /
rate_pct / valid_from / valid_to / source / available_at+basis。
成本模型（validation_service 既有公式）由此取数；无数据维持 COST_DATA_INCOMPLETE，
禁止估算冒充。

### 3.3 清盘/合并事件并入版本表 status + `status_event_on`
幸存者治理：清盘基金保留档案与净值至清盘日，样本构建时按 as_of 时点
「当时存续」口径纳入，禁止只用现存基金回测历史。

## 4. 基金净值/持仓

- `quant2_fund_nav`：字段不变；available_at/basis 按 PIT 规范物化
`ASSUMED_T_PLUS_N`（N=2，旧称 ASSUMED_T_PLUS_2，PIT 规范 §2.4）；dividend 填充列入质量待办（分红再投资口径审计）。
- `quant2_fund_holdings`：report_period 规范化为
`period_end_date`与原字符串并存；disclosed_on 维持可证才填；
新增 `asset_allocation` companion 设计（股票/债券/现金占比、行业配置）
`quant2_fund_allocation`，同 disclosed_on 治理。

## 5. 因子数据面板`quant2_factor_panel`

长表，一行 = 一基金 × 一截面 × 一因子：

| 字段 | 类型 | 说明 |
|---|---|---|
| fund_code | varchar(12) | 主体代表份额代码（去重规则见设计文档 §D） |
| cutoff_date | date | 因子截面日（as_of） |
| factor_code | varchar(64) | 注册表因子代码（factor_registry 衔接） |
| factor_value | numeric NULL | 原始值；缺失为 NULL 不填零，缺失原因入 quality_detail |
| factor_version | varchar(40) | 公式版本（窗口/口径变更必升版，旧版保留） |
| data_snapshot_hash | char(64) | 输入快照哈希（构成见设计文档 §D.3，含 hash_spec_version） |
| hash_spec_version | varchar(40) | 哈希规范版本（序列化/排序/时间精度规则版本，演进规则见 §5.1） |
| available_at | timestamptz NULL | 有效因子=max(全部**实际使用**输入 available_at)（必需+实际纳入的可选，R1.2）；必需输入阻断/尚不可用时=NULL（§5.2） |
| available_at_basis | varchar | DERIVED + 瓶颈输入记录；basis_level 继承全部实际使用输入的最低等级（PIT 规范 §2.4），未使用可选不参与 |
| input_usage | jsonb | 实际使用输入清单（必需全集+实际纳入可选，含各输入 available_at/basis_level/版本标识）、被排除/降级可选清单与原因、覆盖率（R1.2，入哈希构成） |
| norm_available_at | timestamptz NULL | 标准化值可用时刻=max(本行 available_at, 实际参与标准化成员原始因子 available_at)；无标准化/norm 阻断时 NULL（R1.2） |
| norm_basis_level | varchar NULL | 标准化值等级=本主体与实际参与成员 basis_level 最低者；与 norm_available_at 同生同灭 |
| quality_status | varchar | §8 枚举 |
| computed_at / run_id | timestamptz / varchar | 计算批次追溯 |
| code_commit | varchar(40) | 计算代码 Git 提交 SHA（运行元数据，设计 §D.3） |
| input_versions | jsonb | 输入版本清单：各输入域版本/快照标识（净值批次、档案版本集、日历版本、PIT 规则版本） |
| norm_universe_hash | char(64) NULL | 标准化总体成员清单哈希（无标准化时 NULL，构成见设计 §D.3） |

唯一 (fund_code, cutoff_date, factor_code, factor_version, data_snapshot_hash)。
同截面重算产生新行（新哈希或新版本），旧行不覆盖——历史重算与版本追溯的根基。
标准化值（同类百分位/z-score）另列 `factor_value_norm` + `norm_method`，
与原始值同行存储，标准化总体（同类集合）入 snapshot 构成。

### 5.1 hash_spec_version 演进（R1.1）

- hash_spec_version 标识 §D.3 规范化序列化规则集版本（如
  `hash-v1`：键序/定点数值/空值/编码/固定六位微秒时间/排序键/
  长度前缀）。任一规则变更（包括时间精度、排序键增删、数值格式）
  必须升 hash_spec_version，禁止同版本内改规则。
- 哈希输入包含 hash_spec_version 本身，不同版本哈希不可直接比较
  相等性；跨版本对账须按各自版本分别重算后比对输入清单。
- 旧哈希兼容：旧面板行保留原 hash_spec_version 与原哈希，不回写；
  规则升级后重算产生新行（新 hash_spec_version、新哈希），旧行
  继续可复现审计。唯一约束含 data_snapshot_hash，天然容纳新旧并存。
- 落地实现须有固定测试向量（给定输入文档→期望哈希）随版本冻结，
  跨运行/跨机器一致性以测试向量验收。

### 5.2 因子必需输入阻断（R1.1）

- 注册表 quant2_factor_registry 每 factor_version 行含
  `required_inputs`/`optional_inputs`（jsonb 声明格式见设计 §D.2），
  声明冻结随版本，变更升 factor_version。
- 必需输入任一 available_at IS NULL、basis_level=D、quality 为
  INVALID/QUARANTINED（或超声明上限）时，面板行 factor_value=NULL、
  factor_value_norm=NULL、available_at=NULL、quality_status=WARNING、
  quality_detail=INPUT_BLOCKED_*（设计 §D.2.1）；该行仅作审计记录，
  研究/信号查询强制排除（factor_value IS NULL 或 available_at
  IS NULL 即不可用）。
- 可选输入仅按声明 on_missing 降级，结果标注覆盖率与实际使用
  清单（input_usage）；未声明降级规则的可选输入按必需同等阻断。
  可选输入 available_at >= as_of 截止时刻（as_of 后才可用）时禁止
  纳入该截面、必须降级（R1.2）；实际纳入的可选输入参与因子
  available_at 的 max 与 basis_level 最低继承，被排除者不参与。
- 必需输入 available_at >= as_of 截止时刻时因子不属该截面：
  审计行 available_at=NULL、quality_detail 含
  INPUT_NOT_YET_AVAILABLE 与瓶颈输入。
- 标准化：norm_available_at/norm_basis_level 按实际参与成员计算
  （见 §5 字段表），必需成员阻断则 factor_value_norm 与
  norm_available_at 均为 NULL；消费 norm 时以 norm_available_at
  做 PIT 过滤（严格小于 as_of 截止）。
- 与标签成熟阻断（§6）为同一依赖完整性原则（PIT 规范 §2.4）：
  先查阻断、再对实际使用集取 MAX，禁止 MAX 忽略 NULL；D 级不得
  经派生、聚合、标准化变成可用数据。

## 6. 预测标签`quant2_label_panel`

| 字段 | 说明 |
|---|---|
| fund_code / cutoff_date | 与因子面板同截面键；cutoff_date 即 feature_as_of（特征截面日） |
| horizon_days | 1/5/20/60（交易日，基金披露日口径声明） |
| label_type | ABS_RETURN / REL_PEER（相对同类中位）/ EXCESS_BENCH（相对基准指数）/ UP_BINARY（上涨二值 0/1）/ RETURN_QUANTILE（同类分位） |
| label_value | numeric；UP_BINARY 为 0/1，概率由模型输出不在标签表（原 UP_PROB 已改名，FINAL REVIEW） |
| label_version | varchar(40)；标签口径版本（收益口径/同类集规则/基准映射/清盘处理任一变更必升版，旧版保留） |
| return_basis | UNIT_NAV（单位净值收益）/ TOTAL_RETURN（累计净值/分红再投资总收益），见下 |
| window_start_date / window_end_date | 收益窗起止（起点=execution_date 净值，T+1 口径） |
| feature_as_of | date；特征截面时点（=cutoff_date，信号可生成日） |
| training_as_of | date；训练/评估查询日期，截止时刻=该日 00:00:00.000 Asia/Shanghai（R1.1，PIT 规范 §4 第 5 点），标签仅当 matured_at < 截止时刻才可见 |
| training_as_of_at | timestamptz NULL；训练运行可证精确时刻（带时区、UTC 落库），有则以此为截止时刻（严格小于）；其 Asia/Shanghai 日期必须与 training_as_of 一致且取自 NTP 同步可信时钟（偏差>1s/不可证/日期不一致则回退日初口径并标 INVALID 元数据，R1.2，PIT 规范 §4 第 5 点）；无则用 training_as_of 日初口径，禁止事后放宽/人工回填 |
| matured_at | 标签成熟时刻 = **全部必需标签依赖的最晚 available_at**（见下） |
| available_at / basis | =matured_at / DERIVED（basis_level 继承全部必需依赖的最低等级，与因子实际使用集规则一致，R1.2） |
| quality_status | 含清盘/合并/停牌处理标记（§E 设计） |

唯一 (fund_code, cutoff_date, horizon_days, label_type, label_version)。

标签成熟与时间（FINAL REVIEW 修订）：
- feature_as_of 与 training_as_of 严格区分：前者决定特征能用什么
  （available_at < feature 截止，feature 截止=cutoff_date 15:00
  Asia/Shanghai），后者决定训练时标签是否已成熟（matured_at <
  training 截止；training 截止为 training_as_of 日 00:00:00.000
  Asia/Shanghai，或可证的 training_as_of_at，严格小于）。用 training_as_of 的数据补特征、
  或在 matured_at 前用标签训练/评估，均为泄漏，查询层强制拦截。
- matured_at = 全部**必需**标签依赖的最晚 available_at（R1 与 PIT
  规范 §3 统一）：ABS_RETURN/UP_BINARY 依赖起止两端净值；
  REL_PEER/RETURN_QUANTILE 另依赖同类集合全部必需主体窗末净值
  （同类集按 feature_as_of 时点分类版本确定，成员清单入 label 元数据）；
  EXCESS_BENCH 另依赖基准指数窗末行情 available_at（MARKET_CLOSE
  16:00 口径）与基准映射表版本。
- 成熟阻断（R1）：任一必需依赖 available_at IS NULL、basis 为 D 级
  （UNKNOWN/UNKNOWN_DISCLOSED_ON）或 quality 为 INVALID/QUARANTINED，
  则标签**不得成熟**：matured_at=NULL、available_at=NULL，
  不得进入训练和评估，查询层强制拦截。禁止用 SQL `MAX(available_at)`
  直接计算成熟时刻——MAX 忽略 NULL 会把缺失依赖误判为已成熟。
  正确判定逻辑（伪代码）：
  ```
  deps = required_dependencies(label)  # 按 label_type/label_version 预先声明的必需集
  if any(d.available_at IS NULL or d.basis_level == 'D'
         or d.quality_status in ('INVALID','QUARANTINED') for d in deps):
      matured_at = NULL  # 不成熟，禁止训练/评估
  else:
      matured_at = max(d.available_at for d in deps)
  ```
  SQL 实现须先做缺失/阻断检查（如 `COUNT(*) FILTER (WHERE
  available_at IS NULL OR basis_level='D' OR quality_status IN
  ('INVALID','QUARANTINED')) = 0` 且依赖行数与必需集一致）再取 MAX，
  两步同事务/同查询完成。
- 必需集纪律：同类成员的纳入/排除规则必须在 label_version 中预先
  声明（如停牌、清盘结算的处置），不得事后因成员净值缺失而将其
  移出必需集以促成成熟；按预声明规则合法排除的成员不属必需依赖，
  排除清单与原因入 label 元数据。成员缺失率超阈值另标 WARNING，
  但不改变上述阻断规则。
- 单位净值收益 vs 总收益：分红/拆分会使单位净值收益系统性低估
  （除息日净值跳降非亏损）。标签默认 TOTAL_RETURN（累计净值或
  分红再投资调整）；累计净值口径不可证的基金标 return_basis=UNIT_NAV
  且 quality=WARNING，禁止两种口径混在同一 label_version 内比较。
  因子侧收益类因子同此口径纪律（dividend 列治理为前置）。

## 7. 新闻/事件

quant2_news_items/events/sentiment_snapshots/entity_links/fund_impacts 字段以
models.py:628-790 为准；A02 不改结构，仅在设计文档中规定其作为因子输入时
的 PIT join 规则（available_at、AMBIGUOUS/UNKNOWN 封顶、metadata_only 标注、
情绪准确率 NOT_TESTED 前不得作正式因子）。

## 8. quality_status 统一枚举

| 值 | 含义 | 研究可用性 |
|---|---|---|
| PASS | 全检查通过 | 可用 |
| WARNING | 有已知缺陷但可限定使用（如 disclosed_on 缺失、规模过期） | 限定可用，须声明 |
| INVALID | 结构性错误（占位档案、价格≤0、时间倒置） | 禁用，入隔离区 |
| UNKNOWN | 未检查/存量未治理 | 禁用（时点用途），待治理 |
| STALE | 超过新鲜度阈值（按域配置） | 展示可用，研究禁用 |
| QUARANTINED | 质量门禁拦截待人工裁决（含 quality_detail=DATA_SOURCE_CONFLICT 的同刻多载荷/跨源冲突，R1.2） | 禁用 |

现有各表 quality_status 取值须映射到本枚举（存量 PASS/WARNING/UNKNOWN 已兼容）。
