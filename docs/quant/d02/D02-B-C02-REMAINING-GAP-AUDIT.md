# D02-B-C02 剩余缺口只读审计

基线：验收 Candidate `b26ebacec9769d65d0fb62135bf2cbd5c21df833`
（证据提交 ad561fb，封存文档在其后）。性质：只读审计，
不实施迁移、不采集、不改代码。证据口径：代码/文档为本轮实测
（file:line 指 Candidate 内容）；所有者 Docker 证据为终端
输出固化；未知记 UNKNOWN，模拟不计真实覆盖。

总览：C02 工程链（证据绑定、PIT 判定、覆盖分母局部接入、
fail-closed）已封存；数据链仍未闭环——无任何市场/年度完成
「官方原件 → D01 审核准入 → 权威行 → 双源独立复核」全链，
逐基金政策无持久化、无真实样本，R1–R6 未裁决。

## 1. 官方日历原件获取、存储及 D01 审核准入

- 当前实现：D01 公告表 `quant2_calendar_announcements`
  （models.py:912）含 evidence_type、structured_payload_sha256、
  source_document_sha256（仅服务端收到真实原件字节时计算，
  否则 NULL，models.py:918-920）；submit/review 流程与
  CALENDAR_REVIEWER_USERNAMES 白名单审核（calendar_service.py:342/418，
  calendar_routes.py:225）；`authority_admission` 默认拒绝，
  注册表仅 SSE/SZSE/HKEX 为 VERIFIED_OFFICIAL，BSE 为
  UNVERIFIED_OFFICIAL（calendar_service.py:147-156）。
  C02 `evidence_verdict` 已强制绑定注册来源+已审核公告+
  服务端原件哈希（calendar_governance_service.py:110-196）。
- 真实证据：BSE 2026 公告（北证公告〔2025〕58号）与 NASDAQ
  2026 日程仅有 STRUCTURED_TRANSCRIPTION 转录 txt 入仓
  （evidence/ 三文件，哈希见证据索引，本轮实测一致）；
  原件字节未保存、未提交公告审核、来源未注册升级。
  SSE/SZSE/HKEX 2026 为 D01 既有官方证据（隔离库）。
- 剩余缺口：①原件字节无受控存储位置（表内只有哈希与
  document_content 文本，无原件文件仓/对象存储约定）；
  ②BSE 注册升级需负责人批准+审核流程，未执行；
  ③NASDAQ/NYSE 无注册表条目、无公告编号/发布时间证据，
  动态页转录永不能满足 ORIGINAL_DOCUMENT 绑定；
  ④历史年度（2026 以前）各所原件基本缺失。
- 优先级：P0（G2 核心）。依赖：负责人批准 BSE 注册与审核人
  名单；原件存储约定（仓内 evidence/ 或隔离文件仓+哈希登记）。
- 完成标准：至少 BSE 2026 完成原件保存→公告提交→审核
  VERIFIED→注册表升级→权威行可判定，authority_admission
  对 BSE 2026 返回 admitted 的真实调用链测试。
- 验收：隔离库端到端 + Docker 必测节点新增；原件哈希与
  服务端 source_document_sha256 一致；未审核/PENDING 仍拒绝。

## 2. NYSE 缺失日历正文与历史年度覆盖

- 当前实现：NYSE/NASDAQ 在治理服务登记为 BLOCKED 场所
  （calendar_governance_service.py:23-31），不进 cal.MARKETS，
  coverage_denominator 对其返回 venue_not_registered_or_blocked；
  fund_open 对未注册场所状态恒 None→UNKNOWN。
- 真实证据：NYSE 仅脚注转录（2026-11-27、2026-12-24 提前
  收市），假日表正文未取得；NASDAQ 2026 表完整转录但无
  发布时间、无原件。历史年度两所均无证据。
- 剩余缺口：正文获取路径未定（官网动态页渲染/官方 PDF/
  年度公告），每所每年 1 份预算内需单独批准追加请求；
  QDII 美股基金开放日因此恒 UNKNOWN（正确但不可用）。
- 优先级：P0（与 #1 同包）。依赖：采集预算批准、原件存储
  约定、场所注册表扩展设计（MARKETS/SOURCE_REGISTRY/
  OFFICIAL_DOMAINS 三处同步，属代码变更需单独阶段）。
- 完成标准：NYSE 2026 正文原件+哈希+观察时间登记，
  或书面确认不可得并保持 BLOCKED 附理由；不以第三方汇总替代。
- 验收：证据索引更新 + 转录/原件哈希核对节点；未取得时
  门禁不升。

## 3. TRADING_CALENDAR 正式谱系领域及迁移需求

- 当前实现：B05 DATA_DOMAINS 无 TRADING_CALENDAR
  （cross_source_service.py:63-65）；
  `register_calendar_lineage` 一律 BLOCKED 零写入
  （calendar_governance_service.py:326-343）；
  dual_source_reconciliation 独立性恒 False/UNKNOWN，
  second_confirmed 恒 0（同文件 346-443）。
- 真实证据：无日历谱系行（设计上零写入已验收）。
- 剩余缺口：领域枚举扩展需 Alembic 迁移（data_domain 为
  String(40) 无 DB CHECK，约束在服务层 DATA_DOMAINS；
  迁移主要为契约/种子与 schema contract 更新，风险低但
  须走完整五门禁）；independence_assessment 需支持新领域
  且不 honoured UNKNOWN 旧行；EVIDENCE_DOMAINS 是否纳入
  决定日历能否走 B05 证据比较全链，须设计裁决。
- 优先级：P0（双源复核前置）。依赖：迁移批准；与 #4 同包。
- 完成标准：TRADING_CALENDAR 谱系可登记（evidenced 须真实
  证据引用、observed_at 不可回填）、独立性仅由谱系证据
  判定、UNKNOWN 领域不被污染的回归节点。
- 验收：迁移往返+非空降级保护+schema contract+Docker 节点。

## 4. 独立双源复核与冲突裁决机制

- 当前实现：dual_source_reconciliation 逐日五桶计数
  （confirmed/agree/conflict/unknown/missing 分离）、同刻
  版本冲突隔离、仅 authority-admitted 官方日计 confirmed；
  冲突保留双方版本信息并置 adjudication_required。
  但 independent 恒 False，第二源行根本不读入比较
  （second_all 为空），agree/conflict 实际恒 0。
- 真实证据：SSE 2026 官方 vs 新浪零分歧为 D01 既有记录，
  未经本机制以独立第二源身份复核；真实 VERIFIED 仍 0。
- 剩余缺口：①#3 谱系领域；②第二源候选与独立性证据
  （新浪日历 upstream 身份、授权状态）；③冲突裁决落库
  （现仅返回 dict 标志，无裁决记录表/流程，复用 B05
  governance 还是 B06 adjudication 须裁决）；④裁决不得
  授予正式资格的约束需新节点锁定。
- 优先级：P0。依赖：#1 官方准入、#3 谱系迁移。
- 完成标准：至少一个市场-年度完成官方（已准入）vs 独立
  第二源逐日对账，agree/conflict/unknown 计数真实，
  冲突有裁决记录且不静默覆盖。
- 验收：真实小样本对账报告 + 伪独立拒绝节点保留 + Docker。

## 5. R5 逐基金政策持久化设计

- 当前实现：FundCalendarPolicy 为内存 dataclass，
  select_fund_policy/policy_problems/fund_open_decision
  判定点全校验（calendar_governance_service.py:460-598），
  但零生产消费者（grep 实测：三函数在 backend/app 内无
  调用方），无表、无 API、无录入路径。
- 真实证据：设计文档 D02-B-C02-R1-R5-POLICY-MIGRATION-DESIGN.md
  （拟 quant2_fund_calendar_policies append-only 表、
  UNIQUE(fund_code,version)、非空降级拒绝），未批准未实施。
- 剩余缺口：迁移批准、触发器与否、首批录入范围（与 R6
  联动）、政策录入权限（operator 白名单+CSRF）、
  evidence_announcement_id 绑定语义、pause_events 结构化
  （现 JSON 设计与 dataclass tuple 需对齐校验）。
- 优先级：P1（依赖 R6 样本先行验证可得性，否则空表）。
  依赖：负责人批准设计；R6 抽样结果。
- 完成标准：表+迁移+服务读表选版与现判定语义等价的
  回归（同输入同结论）、录入写路径权限节点。
- 验收：迁移往返、Docker 节点、旧内存路径测试保留。

## 6. R6 真实基金抽样验证计划

- 当前实现：16 只候选清单文档（3 只具名、13 只待选），
  未采集、未录入，RULES R6=NOT_APPROVED。
- 真实证据：无合同条款样本；019632 已核实为 ETF 联接
  非港股基金（不得替代港股样本）。
- 剩余缺口：抽样批准、13 只具体选定标准（规模/代表性）、
  合同/招募说明书原件获取路径与预算、条款页码登记格式、
  披露周期可得率的判定标准（多少只取得正式证据算 R5
  可行）。
- 优先级：P1。依赖：负责人批准清单与采集预算（低频、
  官方渠道、原件哈希登记）。
- 完成标准：16 只逐只给出 contract_clause_ref 证据或
  UNKNOWN 理由，披露周期不以类别推断。
- 验收：证据索引+哈希、政策判定真实样本节点（隔离库）。

## 7. B06 覆盖率分母正式消费路径

- 当前实现：coverage_report 局部接入 coverage_denominator
  （quality_governance_service.py:2238-2265），结果以
  authoritative_calendar_denominator 独立字段返回，
  partial_denominator_only=True、global_quality_pass 恒
  False；各域 expected/missing 仍为 None，未消费分母
  计算 expected_keys 对账；正式研究/评分消费者不存在
  （C01 硬阻断），表述已降级为局部接入。
- 真实证据：分母 PROVEN 仅在权威行完整覆盖区间时成立
  （现实中仅 SSE/SZSE/HKEX 2026 隔离数据可能），
  业务库无权威日历行，分母现实恒 UNKNOWN。
- 剩余缺口：①分母→各域 expected/missing 的正式对账
  语义（预期净值日=基金开放日而非市场交易日，依赖
  #5/#6 政策）；②分母证据身份进 input_hash/规则版本
  绑定；③缺失原因 NON_TRADING_DAY 与分母同源一致性。
- 优先级：P1。依赖：#1 准入行真实存在、#5 政策。
- 完成标准：指定域+区间以 PROVEN 分母算出 expected/
  missing 且 UNKNOWN 分母时整域不 PASS 的端到端节点。
- 验收：隔离库真实权威行样本 + Docker 节点。

## 8. fund_code 强制绑定及严格格式校验

- 当前实现：policy_problems 校验六位数字（正则
  ^[0-9]{6}$，但先 strip 后匹配，
  calendar_governance_service.py:481-490）；
  fund_code 参数可选，传则核对 mismatch；
  select_fund_policy 按 fund_code 精确过滤。
  全局 valid_fund_code 为 \d{6} fullmatch 不 strip
  （providers/base.py:64-65），两处口径不一致。
- 剩余缺口：①带空白 fund_code 在 policy_problems 通过
  格式检查但与绑定值不等（mismatch 兜底，未传 fund_code
  时空白代码政策可被判合格——判定点不传 fund_code 的
  调用路径存在风险）；②fund_open_decision 的 fund_code
  仍可选，强制绑定未落；③代码存在性（档案中真实基金）
  未校验，任意六位数字可构造政策。
- 优先级：P1（小修复，可随下一包）。依赖：无。
- 完成标准：格式校验与 valid_fund_code 同口径（不 strip）、
  fund_open_decision 强制 fund_code、空白/不存在代码反例。
- 验收：新增反例节点入 Docker 清单。

## 9. 日期范围最大跨度限制

- 当前实现：日历 GET 路由限 (end-start).days ≤ 3662
  （calendar_routes.py:86/104）；但 coverage 路由与
  coverage_denominator/coverage_report 无跨度上限，
  pit_query 逐日构造结果，超大区间（如 1900-2100）将
  生成数万 unknown_days 列表，属资源与响应体风险；
  dual_source_reconciliation 按年固定无此问题。
- 真实证据：无超大区间反例节点。
- 剩余缺口：服务层统一跨度上限（与路由 3662 对齐或
  更严）、超限返回 UNKNOWN/422 的语义裁决、unknown_days
  截断/计数化。
- 优先级：P1（小修复）。依赖：无。
- 完成标准：服务直调与 HTTP 两层超限反例，正常区间
  行为不变。
- 验收：新增节点入 Docker 清单。

## 10. 同时刻同版本政策冲突拒绝机制

- 当前实现：select_fund_policy 以 (available_at, version)
  max 选版（calendar_governance_service.py:539-549）；
  同 available_at 同 version 两条内容不同的合格政策
  并列时，max 取先遇者，结果依赖输入顺序，静默选边；
  同 available_at 不同 version 静默取高版（无冲突标记）。
  对照：日历行同刻异载荷已有版本冲突隔离
  （_source_version_conflicts），政策侧无等价机制。
- 真实证据：无此反例节点；政策未持久化，风险在 R5
  落库后放大（UNIQUE(fund_code,version) 只防同版重复
  入库，不防同刻异版语义冲突与内存构造路径）。
- 优先级：P1（应在 R5 落库前或同包修复）。依赖：无
  （内存路径即可修）。
- 完成标准：同刻同版异内容→冲突拒绝（返回 None+
  冲突原因或抛错，语义需裁决）；顺序互换结论一致；
  同刻异版行为明确定义并有节点。
- 验收：顺序互换反例节点入 Docker 清单。

## 汇总优先级

| 项 | 优先级 | 前置依赖 |
|---|---|---|
| 1 原件+D01 准入 | P0 | 负责人批准注册/审核、原件存储约定 |
| 2 NYSE 正文/历史 | P0 | 采集预算、场所注册设计 |
| 3 谱系领域迁移 | P0 | 迁移批准 |
| 4 双源复核裁决 | P0 | #1、#3 |
| 5 R5 持久化 | P1 | 设计批准、R6 结果 |
| 6 R6 抽样 | P1 | 清单与预算批准 |
| 7 B06 分母正式消费 | P1 | #1、#5 |
| 8 fund_code 强制绑定 | P1 | 无 |
| 9 跨度上限 | P1 | 无 |
| 10 同刻同版冲突 | P1 | 无（R5 前修） |

另：R1–R4 负责人裁决仍未作出（RULES 安全默认 BLOCKED/
CONDITIONAL，rule_decision 不授正式资格），是 #1/#4 之外
的独立决策前置，工程侧不可代裁决。
