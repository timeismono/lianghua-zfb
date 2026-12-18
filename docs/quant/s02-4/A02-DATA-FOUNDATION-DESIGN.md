# S02.4-A / A02 量化研究数据基础设施设计

- 日期：2026-12-17；基线 `f97c217`；前置 A01 审计已通过验收。
- 性质：**只设计 + 只读探针**。未改业务代码、未新增迁移、未批量下载、
  未训练模型、未创建新因子、未接实盘；未提交/推送，停等负责人验收，不自动进 A03。
- 配套：`A02-PIT-DATA-SPEC.md`（时间规范）、`A02-DATA-DICTIONARY.md`（字段）、
  `A02-DATA-SOURCE-MATRIX.md`（数据源/授权/探针证据）、`A02-ACCEPTANCE-CRITERIA.md`（门槛）。
- 每项设计按「来源 / 字段 / 时间口径 / 质量要求 / 缺失处理 / 依赖 / 验收」组织；
  字段细节在数据字典，本文不重复罗列。

## 0. 设计总览与最终问题映射

A01 总判断：脚手架可复用、因子已证无效、差距在数据与时点。A02 不解决
「哪个因子有效」，只解决「未来任何因子/模型结论可不可信」。
最终每只基金要回答的七个问题与数据前置映射：

| 最终问题 | 数据前置（本设计） | 当前状态（A01） |
|---|---|---|
| 未来上涨概率 | PIT 因子面板 + 成熟标签 + 校准样本（§D/§E） | 无标签体系、无校准 |
| 未来可能收益 | 同上 + 成本/费率（§C.3） | 费率覆盖 0% |
| 哪些行业/资产推动 | 行业指数+成员历史+持仓披露时点（§B.2/§C） | 行业无底座、披露日全空 |
| 新闻事件影响多大 | 新闻 PIT join + 事件标签验证（§F.4） | 情绪准确率 NOT_TESTED |
| 相对同类优势 | 同类分类版本 + 相对标签（§C/§E） | 分类当前快照 |
| 模型过去是否可靠 | 快照哈希+封存纪律+标签成熟判定（§D/§E） | 脚手架有、无落库 |
| 当前环境是否可信 | regime 变量（市场/行业行情底座 §B）+ 日历（§B.6） | 市场无底座、日历 weekday-only |

架构分层（落地时）：数据源层（provider 治理沿用 registry+健康机，声明须与实现一致）
→ 原始落库层（带通用时间四件套+raw_payload_hash）→ PIT 查询层（唯一研究入口）
→ 因子面板/标签面板（版本+哈希）→ 研究层（A03+，本阶段不建）。
原始层只追加不覆盖：修订以新行/新版本表达，旧行保留审计。

## A. 统一时间规范

见 `A02-PIT-DATA-SPEC.md` 全文。要点：event/published/fetched/available+basis/
disclosed_on/as_of 七字段全域强制；basis 十枚举分 A/B/C/D 四级（含 DISCLOSED_AT/DISCLOSED_DATE_ONLY 拆分）；
净值假设级、行情 MARKET_CLOSE、持仓未知披露 D 级、新闻观察级；
T+1 执行经 trading_rules 唯一入口；研究查询默认只取 A/B 级。
- 来源：系统时钟（fetched）、上游声称（published/disclosed，须可证）、规则推导（available）。
- 质量：时间倒置（available<event 且 basis 非法）INVALID 入隔离区。
- 缺失：available 不可证=NULL+D 级，禁止补保守日期冒充。
- 依赖：交易日历（§B.6）决定 ASSUMED_T_PLUS_N 与 execution 的交易日计数。
- 验收：PIT 规范 §6 三件套。

## B. 市场数据体系

通用规则（六类数据共用）：
- 来源/备用/授权/频率/覆盖/探针证据见 `A02-DATA-SOURCE-MATRIX.md`；
  授权口径沿用 S02.3 授权矩阵（AKShare CONDITIONAL 个人研究、新浪/腾讯 RESTRICTED
  仅交叉核对、Baostock UNKNOWN、Tushare KEY_REQUIRED 不采购）。
- 字段：数据字典 §2；时间口径：available=`MARKET_CLOSE`（trade_date **16:00** 上海，PIT 规范 §2.2 保守可用时刻，非收盘瞬间）。
- 质量：OHLC 关系校验（low≤open/close≤high）、涨跌幅与昨收自洽、交易日连续性
  （对照日历表，缺失日清单）、双源抽查差异率（新浪/腾讯仅核对不落库为主源，
  差异超阈值标 DATA_SOURCE_CONFLICT 不混合计算，沿用 S02.3 纪律）。
- 缺失：停牌/未上市/退市与「采集失败」严格区分（status 字段），禁止前值填充冒充行情；
  因子层对缺失按 §F 处理。
- 采集治理：复用新闻队列模式（per-provider 并发/间隔/429 冷却/有界退避/失败可恢复），
  东财 push2 限流史（S01–S02.3-C）要求默认低频+断点续传，禁止全市场高频遍历。

### B.1 宽基指数
- 对象种子清单：沪深300(000300)、中证500(000905)、中证1000(000852)、上证50(000016)、
  创业板指(399006)、科创50(000688)、中证全指(000985)、恒生指数/恒生科技（QDII 相关）、
  标普500/纳斯达克100（QDII 相关，源与授权单独评估）。
- 解决 A01 P0-3：指数档案种子+自动建档路径先行，行情后行；
  基准用途（beta/alpha/超额标签）要求指数收益口径声明（价格指数 vs 全收益，
  默认价格指数并标注，股息差异记入质量说明）。
- 验收：种子指数各 ≥10 年日线或上市以来全历史、缺失日可解释、双源抽查通过。

### B.2 行业指数
- 选型：申万一级 31 行业（SW2021）为主（分类成员可得性与基金行业配置口径接近），
  中信为备选评估；概念板块不作正式行业底座（成分漂移大、历史不可复现）。
  探针警告：`index_hist_sw` 申万域名 VM 不通（ProxyError），落地前须所有者 PC
  验证或备源（东财行业板块/中证行业指数）探针成功，未验证前行业底座维持 MISSING。
- 配套行业成员历史表（数据字典 §2.6）；新闻 17 类 taxonomy 建映射表，不混用。
- 验收：一级行业全覆盖、成员变更有 valid 区间、行业收益可与基金持仓行业暴露对账。

### B.3 股票行情
- 范围克制：只采「基金持仓出现过的证券 + 指数成分」相关股票，不全市场遍历
  （授权与限流双约束）；身份一律 security_id（S02.3-D），复权口径强制声明，
  默认不复权原始价 + 复权因子另存（因子计算时选口径并入版本）。
- 验收：持仓证券覆盖率、复权口径一致性、北交所前缀等 A01 P2-5 缺陷修复证明。

### B.4 ETF 行情
- 档案先行（tracking_index/fund_code 关联补全），561980 占位修复为所有者库待办；
  日线 OHLCV+amount，IOPV/折溢价/份额为可选增强。
- ETF 既是研究主体（样本扩容目标 ≥20，A01 P0-5）也是行业暴露的行情代理，
  与行业指数互为交叉验证。

### B.5 商品及有色金属
- 品种种子：沪铜 CU0、沪铝 AL0、沪金 AU0、沪银 AG0、螺纹 RB0、铁矿石 I0、
  原油 SC0、沪镍 NI0、碳酸锂 LC0（以探针确认的接口覆盖为准，矩阵标注）。
- 主力连续合约口径声明+换月标记；夜盘归属口径入品种字典。
- 用途限定解释变量（有色/黄金/能源主题基金的行业 beta），不作交易标的。

### B.6 交易日历（P0-2 核心）
- 候选源（2026-12-17 探针）：AKShare `calendar_trade_date_hist_sina` 实测成功
  （8,797 行，1990–2026 含未来排期）为主源候选；Baostock VM 网络阻断排除；
  交易所官网公告人工年度核对为权威性升级条件。未核对前
  basis=`sina_calendar_unverified` 保留 CONDITIONAL，核对一致后升级
  `exchange_calendar_v{版本}`。
- 落地：日历表（数据字典 §1）逐日一行+版本；`trading_rules.TradingCalendar`
  注入 holidays；basis 由 `weekday_only_holidays_not_configured` 升级为
  `exchange_calendar_v{版本}`；升级后重跑 T+1/新闻 execution 相关验证。
- 过渡：未验证前维持 weekday-only+CONDITIONAL 标注，禁止宣称节假日正确。
- 验收：近 10 年日历双源一致率 100%（或差异逐条有公告依据）、
  已知节假日样本（春节/国庆调休）执行日计算正确。

## C. 基金历史档案

- 机制：SCD Type 2 版本表（数据字典 §3.1），属性变化关旧版开新版，
  当前档案覆盖历史被结构禁止；规模带 scale_as_of、经理带任期、费率带生效期、
  分类/公司/基准/状态同版本管理；清盘/合并以 status 事件保留（幸存者治理 P0-4）。
- 补全链修复（A01 P1-3）：规模/经理/成立日 enrich 从一次性脚本升级为可复现服务
  （provider→版本表，幂等+质量统计），S02.1 的 100% 完整度须能由仓内代码重演；
  registry 能力声明与实现对齐（声明即测试覆盖）。
- 历史版本补采诚实性：今天抓到的「历史规模/经理」若上游不带生效期，
  valid_from 不可证时标 BACKFILL 且 valid_from=观察日
  （valid_from_basis=OBSERVED），禁止倒填生效日；
  只有上游明确给出报告期/任期起止才可建历史区间。
- DB 层历史保护（FINAL REVIEW）：区间不重叠 exclusion constraint、
  当前版本唯一 partial unique index、关旧开新同事务，设计见
  数据字典 §3.1.1，不依赖应用层自觉。
- 费率：四项+阶梯表（§3.2）；数据源调研见矩阵（探针确认接口存在性），
  无源维持 COST_DATA_INCOMPLETE，成本相关结论带限定。
- 缺失处理：版本缺口期查询返回缺失不回退当前版；因子使用档案属性时
  记录所用版本 id 入 snapshot。
- 验收：任一基金 as_of 查询返回当时版本；属性变更审计链完整；
  清盘基金在历史样本中按当时存续口径出现。

## D. 因子数据面板

- 结构：长表（数据字典 §5），键含 factor_version 与 data_snapshot_hash，
  重算不覆盖、版本可追溯；与 S02.2 内存 build_panel 衔接：
  同口径因子先落库逐值复现 S02.2 的 1,708 行面板（对账协议 §D.5），
  再谈新因子（A03）。
- D.1 主体与截面：fund_code 为主体代表份额（A/C 去重规则沿用 S02.1，
  规则入版本）；cutoff 频率设计为月度（研究）+ 信号日（事件研究），
  半年 cutoff 的标签重叠问题（A01 §7）在 A04 以 purge/embargo 处置，
  面板本身不预设频率。
- D.2 因子版本与输入声明（R1.1）：公式/窗口/口径/标准化任一变更升
  factor_version；注册表（quant2_factor_registry）扩展版本与状态
  （EXPERIMENTAL/VALIDATED/RETIRED），未过 FDR+封存门者状态不得为
  VALIDATED（沿用 S02.2 纪律）。每个 factor_version 在注册时必须
  预先声明输入集，声明随版本冻结、入快照哈希构成（§D.3）：
  `required_inputs`（jsonb 数组，每项含 domain、entity_scope、
  field、window、max_basis_level、allowed_quality）与
  `optional_inputs`（同结构，另含 `on_missing` 预定义降级规则：
  OMIT_TERM 省略该项 / RENORMALIZE 按声明权重重归一 /
  FALLBACK_FORMULA 声明的备选公式 / EXCLUDE_MEMBER 按声明规则排除
  成员并记录覆盖率）。无声明的 factor_version 不得计算；声明的
  任何增删改（包括把必需改可选、改降级规则）必须升 factor_version，
  禁止事后调整以促成可用（依赖完整性原则，PIT 规范 §2.4）。
  可选输入的纳入判定（R1.2）：可选输入仅当其
  `available_at < as_of 截止时刻`（严格小于）且 basis/quality 符合
  声明时才可按声明规则实际纳入；as_of 时点尚不可用的可选输入禁止
  进入该历史截面，必须按预声明 on_missing 降级。每次计算必须记录
  实际使用输入清单（必需全集 + 实际纳入的可选）、被排除/降级的可选
  清单与覆盖率（字典 §5 input_usage），实际使用清单入快照哈希构成
  （§D.3）。
- D.2.1 必需输入阻断（R1.1，R1 标签规则推广至因子）：计算截面时
  逐项核必需输入，任一必需输入 available_at IS NULL、basis_level
  为 D、或 quality_status 为 INVALID/QUARANTINED（或超出声明的
  max_basis_level/allowed_quality），则**不允许生成有效因子**：
  面板仍写一行审计记录，factor_value=NULL、factor_value_norm=NULL、
  available_at=NULL、available_at_basis=DERIVED（basis_level=D，
  瓶颈输入入 quality_detail）、quality_status=WARNING、
  quality_detail 原因枚举 INPUT_BLOCKED_NULL / INPUT_BLOCKED_D_LEVEL /
  INPUT_BLOCKED_INVALID / INPUT_BLOCKED_QUARANTINED（多项并列记录）。
  禁止部分输入硬算、禁止缺失填零/前值填充、禁止用 SQL
  MAX(available_at) 忽略 NULL 必需输入（判定与标签同构：先查阻断
  再取 MAX，见数据字典 §6 伪代码）。可选输入缺失/阻断时仅可按
  声明的 on_missing 降级：结果 quality_status=WARNING、实际使用
  输入清单与覆盖率入 input_usage/input_versions/quality_detail；
  未声明降级规则的可选输入按必需输入同等阻断。
  因子可用时刻（R1.2，PIT 规范 §2.4）：有效因子的
  `available_at = max(全部实际使用输入的 available_at)`（必需输入 +
  实际纳入的可选输入），`basis_level` 继承全部实际使用输入的最低
  等级；未使用/被排除的可选输入不参与 max 与等级继承。必需输入
  available_at >= as_of 截止时刻时该因子不属该截面，按阻断审计行
  处理（available_at=NULL、quality_detail 记瓶颈输入与
  INPUT_NOT_YET_AVAILABLE），更晚截面重算产生新行。判定逻辑与标签
  同构：先查必需阻断，再对实际使用集取 MAX，禁止 MAX 忽略 NULL。
  标准化总体成员同理：成员纳入/排除规则在 factor_version 预先
  声明，必需成员阻断则 factor_value_norm=NULL（原始值是否有效按其
  自身实际使用集判定），禁止事后移出缺失成员促成标准化可用；
  norm_available_at = max(本主体原始因子 available_at, 全部实际
  参与标准化成员的原始因子 available_at)，norm basis_level 继承
  本主体与实际参与成员的最低者，被排除成员不参与（字典 §5）。聚合类因子（行业暴露等）
  必需集含全部纳入持仓，D 级持仓阻断聚合；预声明排除时必须标注
  覆盖率且不得宣称完整暴露。D 级数据不得经派生/聚合/标准化/
  插值变成可用数据（PIT 规范 §2.4）。
- D.3 快照哈希构成与规范化序列化（FINAL REVIEW 修订）：哈希输入为
  规范化 JSON 文档，规则固定且版本化（hash_spec_version 为面板行字段，数据字典 §5；哈希输入含 hash_spec_version 本身）：
  ① 字段序：对象键按字典序，数组按业务键排序。输入行完整排序键
  （R1，全部升序）：(domain, entity_id, event_date, source,
  source_record_id, version, available_at, raw_payload_hash)；
  其中 version 为该行版本标识（档案版本/数据版本，无版本域填空串
  并在 hash_spec 中声明），available_at 按 ⑤ 规范化时间字符串排序，
  raw_payload_hash 为原始载荷哈希。仍并列（重复业务键且上述全等）
  时以该行完整规范化序列化字节串的字典序为最终 tie-breaker，
  保证重复业务键亦确定性序列化；排序键中 NULL 一律排在非 NULL
  之后并以显式 null 参与比较，禁止依赖数据库默认 NULL 排序。
  ② 数值：定点字符串，净值/价格保留上游原始精度字符串，派生值
  统一 10 位小数定点、禁止浮点 repr；③ 空值：显式 null 与缺失
  字段严格区分，空字符串不得冒充 null；④ 编码：UTF-8、LF 换行、
  无 BOM；⑤ 时间（R1.1 统一精度）：UTC ISO8601 **固定六位微秒**
  （YYYY-MM-DDTHH:MM:SS.ssssssZ，全文档唯一格式）；毫秒级源时间
  右补零至六位（如 .123000Z），秒级源补 .000000Z，禁止三位/六位
  并存、禁止截断或四舍五入——同一时刻任何来源序列化结果相同，
  不同毫秒/微秒时间戳序列化结果不同，与 PIT 规范 §4.1 毫秒级
  边界一致；纳秒源入库策略（R1.2）：PostgreSQL timestamptz 与
  Python datetime 均为微秒精度，源时间细于微秒时在入库规范化阶段
  对可用性相关时刻（available_at/published_at/fetched_at/
  disclosed_at/training_as_of_at）**向上进位到微秒**（纳秒余数 >0
  则 +1 微秒），保证入库值永不早于真实时刻、不因截断跨过 PIT
  边界提前可用；其余事件时刻同样向上进位以保持全域单一规则。
  原始纳秒字符串与精度标记留痕（字典 §0.1
  source_timestamp_raw/source_timestamp_precision），原始载荷入
  raw_payload_hash；哈希只对入库后的微秒值计算，不在哈希步再
  截断。仅亚微秒差异的两个源时刻入库后可同值（已声明的精度
  合并），其区分靠 raw_payload_hash 与原始留痕，不靠时间字段。
  无时区时间禁止入哈希，须先按 Asia/Shanghai 业务口径转
  UTC 并记录原时区；⑥ 分隔：顶层字段以
  长度前缀拼接防拼接歧义。哈希覆盖：hash_spec_version、输入行标识+关键值、factor_version、required_inputs/optional_inputs 声明、
  实际使用输入清单与被排除可选清单（R1.2）、输入版本清单（各域批次/版本，含修订版本标识）、实际参与标准化成员清单、日历版本、
  PIT 规则版本与 basis 上限配置。代码提交 SHA 与运行元数据
  （run_id/computed_at/随机种子/环境）不入哈希（同输入不同代码提交
  应同哈希以便对账），但随面板行存储（数据字典 §5）供追溯。
  输入修订→新哈希→新面板行，旧结果可复现审计。
- D.3.1 source_record_id 与 version 域级映射（R1.1）：排序键中
  source_record_id 必须是同一来源内稳定、确定性构造的记录标识，
  version 是该行版本标识；禁止随机 UUID、自增主键、fetched_at
  参与构造（重抓同一行必须得到相同值）。各域映射固定如下，
  新域接入须先在此表登记：
  | domain | source_record_id 构造 | version 取值 |
  |---|---|---|
  | fund_nav | fund_code + ':' + nav_date | 空串（净值修订以新行+raw_payload_hash 区分） |
  | fund_holdings | fund_code + ':' + report_period + ':' + security_id | 空串 |
  | fund_profile_versions | fund_code + ':' + valid_from | valid_from 日期串 |
  | fund_fee_tiers | fund_code + ':' + fee_type + ':' + holding_days_min + ':' + valid_from | valid_from 日期串 |
  | index_daily | index_code + ':' + trade_date | 空串 |
  | stock_daily | security_id + ':' + trade_date + ':' + adjust_type | adjust_type |
  | etf_daily | etf_code + ':' + trade_date | 空串 |
  | commodity_daily | symbol + ':' + trade_date | 空串 |
  | trading_calendar | market + ':' + trade_date | calendar_version |
  | industry_membership | security_id + ':' + taxonomy + ':' + industry_code + ':' + valid_from | valid_from 日期串 |
  | news_items | 来源 external_id；无 external_id 时 canonical_url 的 SHA256 前 32 位 | 空串 |
  | factor_panel（作上游输入时） | fund_code + ':' + cutoff_date + ':' + factor_code | factor_version |
  | label_panel（作上游输入时） | fund_code + ':' + cutoff_date + ':' + horizon_days + ':' + label_type | label_version |
  构造规则（R1.2 无歧义组合编码）：上表 '+' 表示组件序列，落库/
  入哈希的 source_record_id 一律编码为长度前缀形式
  `<组件UTF-8字节数>:<组件>` 以 '|' 连接（如 fund_nav 的
  `6:110011|10:2026-12-15`；security_id 本身含 ':' 亦不产生
  歧义），禁止裸 ':' 拼接（组件含分隔符时产生拼接碰撞，如
  ('a:b','c') 与 ('a','b:c')）。日期组件 ISO8601、代码保持原始
  大小写与前导零；构成字段缺失时该行不得入哈希（先治理后计算），
  禁止以空串/占位符拼造。version 为复合值时同用长度前缀编码；
  无版本域填空串并在本表声明（沿用 R1），修订版本以
  version/raw_payload_hash/available_at 区分（PIT 规范 §5、字典
  §0.1），source_record_id 本身不随修订改变。本编码为 A02 冻结
  规范的一部分：任何按旧裸拼接生成的原型哈希与本规范哈希不可比，
  落地 hash_spec_version 测试向量以本编码为准。
- D.4 缺失与质量：factor_value NULL+quality_detail 原因枚举
  （INSUFFICIENT_HISTORY/INPUT_MISSING/INPUT_D_LEVEL/STALE 及
  §D.2.1 的 INPUT_BLOCKED_*/INPUT_NOT_YET_AVAILABLE）；必需输入
  阻断行 available_at=NULL、研究查询强制排除（与标签不成熟同构）；
  禁止填零；标准化总体缺失率超阈值整截面标 WARNING。有效因子行
  available_at=max(实际使用输入 available_at)、basis_level 继承
  实际使用输入最低者（§D.2.1/PIT 规范 §2.4，R1.2）；原始数据修订
  版本选择与跨源冲突按 PIT 规范 §5（append-only、最新有效版本、
  优先级/隔离），修订不回写旧面板行、新快照产生新行。
- 验收：同输入重算哈希一致；输入修订后新旧两版并存可比；
  面板行 available_at（及 norm_available_at）全部 < cutoff 截止
  时刻（严格小于，等于截止时刻亦为泄漏；泄漏检查 §F，R1）；
  R1.2 测试案例 A–F（验收标准 §2.6）全过。

- D.5 S02.2 面板逐值复现对账协议（FINAL REVIEW 修订，A03 前置）：
  目标不是行数相等（1,708 行）而是逐值一致。对账维度：
  ① 主体集：137 主体代码清单逐一相等（含代表份额去重结果）；
  ② 截面集：25 个 cutoff 日期逐一相等，每截面主体数相等；
  ③ 因子集：因子代码与 factor_version 口径映射表逐项确认
  （窗口/标准化/缺失规则与 S02.2 注册表一致）；
  ④ 因子值：逐格比对，容差为相对误差 ≤1e-9 或绝对误差 ≤1e-12
  （浮点重算噪声），超差格逐条登记；
  ⑤ 缺失格局：NULL 位置集合完全一致，缺失原因枚举分布一致；
  ⑥ 计算口径：净值 available 假设（T+2→本规范 09:00 修订口径的
  影响须单独声明：复现对账用 S02.2 原口径，口径迁移另开版本）、
  累计净值/总收益口径、标准化总体成员逐截面一致。
  差异处置：超差或格局不一致即对账失败，定位到输入差异/口径差异/
  代码差异三类，修复后全量重跑对账；禁止调容差或删差异行过关。
  对账报告（差异计数、最大误差、差异清单）为 A03 批准材料之一。

## E. 预测标签设计（只设计，不训练）

- 标签族（数据字典 §6）：未来 1/5/20/60 交易日绝对收益、相对同类中位、
  相对基准超额（基准按基金类型映射宽基/行业指数，映射表版本化）、
  上涨二值 UP_BINARY（原 UP_PROB 改名：标签只存 0/1，概率由未来模型
  输出并校准）、同类收益分位。label_version 随口径变更升版。
- 时间口径（FINAL REVIEW 修订）：区分 feature_as_of（特征截面，
  信号可生成时点）与 training_as_of（训练/评估查询时点）；
  收益窗起点 = 信号 execution_date 净值（T+1 截止规则，15:00 严格
  边界见 PIT 规范 §4.1），终点 = 起点后 horizon 个披露日净值。
- 成熟判定：matured_at = 全部必需标签依赖数据的最晚 available_at
  （两端净值；REL_PEER/分位另含同类成员窗末净值；EXCESS_BENCH
  另含基准指数行情与映射版本，细则见数据字典 §6）。任一必需依赖
  available_at IS NULL、basis D 级或质量 INVALID/QUARANTINED 时
  标签不成熟（matured_at=NULL），不得进入训练/评估；禁止 SQL MAX
  忽略缺失依赖（R1，判定逻辑见数据字典 §6）。
  training_as_of 截止定义：日期型为该日 00:00:00.000
  Asia/Shanghai，有可证精确时刻时以 training_as_of_at 为准（须带
  时区、上海日期与 training_as_of 一致、取自 NTP 同步可信时钟，
  不一致/不可证回退日初口径，R1.2，PIT 规范 §4 第 5 点），
  可见条件 matured_at < 截止时刻严格小于；
  截止前未成熟的标签对训练/评估不可见，查询层强制；
  Chronos 既有 20 步预测按此口径等待实际值（阶段 C 衔接）。
- 收益口径：默认总收益（累计净值/分红再投资），单位净值收益与之
  严格区分并以 return_basis 标注，禁止同 label_version 内混口径
  （数据字典 §6）。
- 幸存者/清盘：窗内清盘以清盘净值结算并标 quality；合并按存续份额
  映射并标注；长期停牌/暂停申购标 WARNING 不删除（删除即幸存者偏差）。
- 相对标签同类集合 = feature_as_of 时点分类版本下的同类主体集（PIT），
  禁止用当前分类回溯分组。
- 验收：标签窗与特征窗零重叠检查；成熟判定自动化；清盘样本不消失。

## F. 数据质量体系

### F.1 检查族（每域配置阈值，入 quant2_data_quality 既有表）
| 检查 | 内容 | 门禁动作 |
|---|---|---|
| 缺失 | 应有行数 vs 实有（对照日历/披露节奏）、字段空率 | 超阈值 WARNING/整批隔离 |
| 异常 | 价格≤0、OHLC 关系、涨跌幅超限（基金单日 \|g\|>20% 须核分红/拆分）、规模跳变 | INVALID 入隔离区待裁决 |
| 过期 | fetched/available 距今超域阈值（如净值陈旧>14 天沿用门禁） | STALE，研究禁用 |
| 重复 | 唯一约束+内容哈希双检；新闻四级去重沿用 | 幂等跳过+计数 |
| 未来泄漏 | 面板/标签 available>=cutoff 截止时刻（等于亦泄漏，R1）、特征窗∩标签窗、档案版本 valid 倒填 | 整批失败，禁止降级放行 |
| 历史回填 | BACKFILL 行占比与 basis 分布监控；回填行进入历史截面即报警 | 截面构建失败 |

### F.2 隔离区与裁决
INVALID/QUARANTINED 行不进研究查询；人工裁决记录（裁决人/依据/结果）入质量表，
禁止直接改原始行「修好」——修正以新版本/新行表达。

### F.3 可复现性
每次研究运行记录：代码版本、数据快照哈希集合、日历版本、PIT basis 上限、
随机种子；同记录可重跑得同结果（A04+ 强制，A02 定规范）。

### F.4 新闻因子前置（防利好=上涨误映射）
情绪/事件作因子输入前必须：人工标签评估完成（现 0/260，NOT_TESTED）、
事件方向经独立验证、AMBIGUOUS/UNKNOWN 封顶维持、过与价格因子相同的
IC/FDR/封存门。未满足前新闻仅作研究线索展示。

## G. A01 P0 回应与分阶段落地顺序

| P0 | 设计回应 | 落地阶段（建议） | 门槛 |
|---|---|---|---|
| P0-1 时点不可证 | PIT 规范+basis 分级+净值假设物化+披露源调研 | A02 后首个工程阶段 | basis 分布可查、D 级零泄漏 |
| P0-2 无权威日历 | §B.6 双源交叉+日历表+basis 升级 | 同上（最先） | 双源一致、节假日样本正确 |
| P0-3 市场无底座 | §B 种子清单+档案先行+队列治理 | 日历后 | 宽基/行业覆盖与缺失可解释 |
| P0-4 幸存者偏差 | §C status 事件+清盘保留+样本口径 | 档案版本阶段 | 历史样本含已清盘基金 |
| P0-5 样本量 | nav_batch 渐进扩容（每类≥50、ETF≥20）+面板落库 | 与市场底座并行低频 | 主体数与覆盖率达标 |

A03（因子计算引擎）前置条件（全部满足才建议批准）：
1. 日历 basis 升级或明确接受 weekday-only 限定并写入研究声明；
2. 宽基+行业指数底座落库且质量门通过；
3. 因子面板落库并复现 S02.2 面板对账一致；
4. PIT 查询入口为研究唯一通道，泄漏检查自动化；
5. 样本扩容达到每类≥50 主体或负责人书面接受功效限定。
A07/A08（ML）维持不批准：另需至少个别因子过 FDR+封存、标签成熟样本充足、
校准与漂移治理设计，届时单独评估。

## H. 探针证据

见 `A02-DATA-SOURCE-MATRIX.md` §探针记录（2026-12-17 只读单次探针，
证据档位逐项标注；失败/限流如实记录不重试）。
