# Quant Lab 2.0 项目总路线图

更新：2026-12-26（C11 BSE 准入 + C12 SZSE 转录/SSE BLOCKED + C13 HKEX 转录/stale 锁回收）
仓库：timeismono/lianghua-zfb（PUBLIC）
当前工程分支：`feature/d02-b-c02-authoritative-calendar` @ `7052750` 基线（C12 Docker 340 所有者 PC 实机 PASS，2026-12-26；C13 本提交 Docker 346 待 PC 验收 NOT_RUN）
main：`a0da1a2`（2026-12-16 后未推进，未经批准不合并）

## 1. 总目标

面向个人基金投资研究的量化系统：合法数据采集 → 可信数据底座
（PIT/谱系/质量治理）→ 因子与模型研究（样本外/前瞻验证）→
全市场扫描、评分、组合配置、收益模拟、操作计划、模拟持仓与复盘。
不接实盘、不自动申赎；所有建议可追溯到数据、计算、模型版本与证据；
未验证模型决策权重为 0。

## 2. 真实进度（工程 ≠ 数据）

| 阶段 | 工程 | 真实数据 | 证据 |
|---|---|---|---|
| Q00–Q03 | 已合并 main，QUANT_ENABLED 默认关 | Chronos 前瞻未证（T+2 available_at 假设）；Qlib 未跑赢零基线 | Q00–Q03 报告 CONDITIONAL_PASS |
| S00/S01 | 审计/数据中心建成，未合并 | — | S00/S01 报告 |
| S02/S02.1 | 筛选评分基础 | PARTIAL（13→116 只，Rank IC 0.021 CI 跨零）；387,768 条净值 NOT_ACCESSIBLE | S02/S02.1 报告 |
| S02.2 | 因子诊断完成 | 否定结论：704 尝试 FDR 无一显著，所有者已接受，评分 EXPERIMENTAL 权重 0 | S02.2 报告 |
| S02.3 新闻 | 工程建成 | CONDITIONAL；人工标签 0/260；Sina/Tencent 独立性不足；正式封存待批 | s02-3/ 27 文件 |
| S02.4/A02 | 设计冻结 R1.2（六文件 SHA256 锁定） | A03 前置未满足 | A02-FREEZE-RECORD |
| D01.2 日历 | 技术封存 tag d01.2-final | R1–R4 已裁决全 A（2026-12-25）；历史官方覆盖不全 | D01.2 FINAL 三件套 |
| D02-A 基金/净值 PIT | 技术封存 tag d02-a-final | 覆盖 PARTIAL；幸存者偏差未解；分红完整性未证 | D02-A FINAL 三件套 |
| B01 指数 | 封存 d02-b01-final | 业务库指数档案/日线 0 | B01 FINAL |
| B02 ETF | 封存 d02-b02-final | IOPV BLOCKED；业务库 ETF 占位档案 1、日线 0 | B02 FINAL |
| B03 股票 | 封存 d02-b03-final | 业务库股票日线 0 | B03 FINAL |
| B04 公司行为 | 封存 d02-b04-final | 300750 偏差 2.34e-5 FAIL 保留 | B04 FINAL |
| B05 跨源 | 封存 d02-b05-final | 真实 VERIFIED=0 | B05 FINAL+R1/R2/R3 |
| B06 质量/覆盖 | 封存 d02-b06-final | 覆盖 PARTIAL，分母多处 UNKNOWN | B06 FINAL |
| C01 研究门禁 | 封存 d02-b-c01-final | 正式研究服务层硬阻断 | C01 FINAL |
| C02 权威日历 | R1-P1 工程封存 CLOSED；C10–C13 转录 census+准入衔接 | BSE VERIFIED_INGESTED 365 行 formal false；SZSE/HKEX PENDING；SSE BLOCKED_OFFICIAL_NOT_RETRIEVED；NASDAQ/NYSE BLOCKED_SCHEMA（0033 暂缓）；日历 UNKNOWN | C10/C11/C12/C13 文档、DATA-COVERAGE-MATRIX |
| B5/B6/B7 业务库审计 | 脚本+SelfTest 实机通过（21/21、静态 33/33） | PARTIAL：净值从未尝试同步、sync_market 两次失败、impacts=0 因 eligible 条件未成立、持仓披露日期全缺、表 42/42 | B7 文档 §6，日志 SHA256 a9e58922…a6 |

收口判定不变：**工程链闭环、数据链未闭环**。覆盖与门禁矩阵见 `docs/DATA-COVERAGE-MATRIX.md`、`docs/RELEASE-GATE-MATRIX.md`（2026-12-26 新建，工程/数据/研究/产品完成度四分）。门禁：
DATA_EVIDENCE/HISTORICAL_PIT/FUND_POLICY=PARTIAL，
AUTHORITATIVE_CALENDAR=UNKNOWN，
CROSS_SOURCE_VERIFIED/FORMAL_RESEARCH/A03_ML/实盘=BLOCKED。

## 3. 架构与版本基线（三套版本不可混同）

- main 代码 Alembic `0004_quant`；业务库（S023）`0011_quant2_s023e`；
  D02 工程线单一 head `0032_quant2_c09_cov`（32 个 revision）。
- 后端 FastAPI/SQLAlchemy2/PostgreSQL16/Alembic/Docker Compose；
  前端 Vue3，Quant Lab 11 个视图，前端测试仅 1 个（风险项）。
- 分支链：C02 领先 main 138 提交（ca61b98 时实查，后续提交递增）；封存 tag 9 个
  （d01.2、d02-a、b01–b06、c01）；C02/B5/B6/B7 无 tag。
- 同步异常：本地 s02-3 落后 origin 2 提交；s02-4 分支无远程、
  tip 与 origin s02-3 相同（名实不符，待整理，不删分支）。
- 业务库资产：档案 30,915（code_set_md5
  4bcfc48dcf04eee7bb9f3b31e4d36f68）、持仓 268（单基金
  012650）、新闻 40、链接 97；净值/ETF/指数/股票日线/impacts 0。
- 所有者 PC 经 SSH+Tailscale 由开发代理实机执行
  PowerShell/Git/Docker（2026-12-24 批准开通）。

## 4. 风险登记（摘要）

1. 数据授权：AKShare 仅限个人研究/采集（2026-12-16 授权），
   不分发、不绕限流；Tushare stub；其他数据源须逐项核实授权。
2. 历史 PIT：真实披露时刻证据稀缺，禁止倒填；387,768 条
   NOT_ACCESSIBLE，不得宣称丢失或可恢复。
3. 日历：R1–R4 已裁决全 A（2026-12-25，安全默认+逐基金
   policy 覆盖）、R5/R6 已执行；NYSE 正文、BSE/NASDAQ 原件
   准入、谱系迁移任一缺失，B6 保持 BLOCKED。
4. 跨源：独立第二源为零，VERIFIED 不得制造。
5. 模型：Qlib/Chronos 有效性未证，权重 0；分钟级无合规源则冻结。
6. 工程：前端测试薄弱；docs 占比 62%；公开仓库（意图未确认，
   2026-12-22 扫描无密钥命中）；业务库升级须备份+批准。
7. 幸存者偏差、商品/行业数据缺失、IOPV、300750 偏差未解。

## 5. 实施路线（依赖顺序）

### P0 正式研究前置
- C02 续：R5 政策表 0026、R6 抽样 10/16、R1–R4 全 A
  裁决（2026-12-25）均已完成 → BSE/NASDAQ 原件准入与
  NYSE 正文 → 谱系迁移 → policy 覆盖扩样（预算批准）。
  C10 转录证据准入衔接已实施（2026-12-25：三份 2026 转录
  哈希清单+结构化解析 BSE 39/NASDAQ 10+2/NYSE 10+2+
  NYSE↔NASDAQ 互证仅佐证+待准入普查，开关默认关、无迁移
  不写库；Docker 必测集 323→332；见
  docs/quant/d02/D02-B-C10-CALENDAR-EVIDENCE-INTAKE.md）。
  C11 准入审核已启动（2026-12-25：BSE 登记业务库 PENDING
  pk 2ab04e17、提交人开发代理、未自审；NASDAQ/NYSE 被 D01
  schema 阻断 BLOCKED_SCHEMA。所有者裁决只批准 BSE 准入、
  0033 暂缓；审核分离服务层校验已补（2026-12-26：
  review_announcement 归一化比对 reviewer≠submitted_by，
  自审/变体/缺失/非法 fail-closed，Docker 必测集 332→337，
  PC Docker 337 PASS；新代码三文件 compose 部署开关 23 全关；
  BSE 审核已执行 VERIFIED（转录一致性）+ingest 365 行，
  formal 恒 false，NASDAQ/NYSE 仍 BLOCKED_SCHEMA）；见
  docs/quant/d02/D02-B-C11-CALENDAR-ADMISSION-REVIEW.md）。
  日历恒 UNKNOWN。
  C12（2026-12-26）：SZSE 深证会〔2025〕481号转录登记
  PENDING（休市 39 日，与 BSE 逐日互证仅佐证）；SSE 官方
  原文未取得显式 BLOCKED_OFFICIAL_NOT_RETRIEVED，第三方
  转述不冒充官方；Docker 340 PC PASS。
  C13（2026-12-26）：HKEX CT/075/25 转录登记 PENDING
  （全天休市 14+半日市 3 分开标注；官方 PDF 单次下载
  ACCESS_DENIED 原件未取得、不绕过）；census pending 4→5。
  stale 运行锁回收：同 job_type running 超 1800s（可配）
  标记 failed/stale_lock_recovered 后放行，新锁仍拒绝；
  nav_batch 捕获 SyncLocked 落暂停闩结构化返回，队列/
  checkpoint/day_count 不回退。Docker 必测集 340→346
  待 PC 验收。见 D02-B-C12/C13 文档。
- C03 跨源闭环：可行性完成（2026-12-24，
  `D02-C03-CROSS-SOURCE-FEASIBILITY.md`）：基金域推荐管理人
  官网为第二源、指数域中证/国证、日历域交易所官方、
  股票域暂无合格第二源维持 BLOCKED。小样本已执行
  （2026-12-24，`D02-C03-SMALL-SAMPLE-REPORT.md`）：净值
  79/79 可比格 EXACT、0 冲突、南方官网 BLOCKED；BSE 日历
  与新浪 365/365 一致（跨市场佐证）；Baostock PC 探针超时；
  谱系登记已补 4 条 FUND_NAV（目录 13 条，隔离库 seed
  13/13），独立性评估四对全 UNKNOWN（东财生产链/授权/
  修订政策缺口），79 格维持 PENDING_VERIFICATION，
  VERIFIED 仍 0。R6 重试补录 110017（录入 10/16），
  005215/南方净值接口仍 BLOCKED。
- C04 历史 PIT：首次观察登记机制已实施（0027
  quant2_observation_log，服务端时钟、append-only、
  claimed 时间单独存永不回填、重复观察幂等、版本链；
  Docker 节点 224→231）。待采集链接入后持续观察积累，
  历史不倒填，HISTORICAL_PIT 仍 PARTIAL。
- S02.3 封存与人工标签 0/260（人工，AI 不得代标）。

### P1 数据扩展
- C05 ETF 跟踪映射工程已实施（2026-12-24：B02 映射证据
  登记/PIT 选版复用，新增映射普查 mapping_census 显式分母
  KNOWN/UNKNOWN/MISSING/CONFLICT、溢价扫描 premium_scan
  含价格/净值数据等级、IOPV 显式 BLOCKED 状态、开关
  quant2_etf_tracking_enabled 默认关；真实映射覆盖仍 PARTIAL，
  IOPV 无受治理盘中源维持 BLOCKED）；C06 公司行为官方原件
  登记/准入框架工程层已实施（0031 迁移：事件版本-原件绑定、
  公告编号/机构/精确域名白名单/服务端 SHA256/受信首观时刻、
  四类证据、PENDING-VERIFIED-REJECTED 异人审核、未审核
  available_at NULL、转录/第三方永不官方、admissible CHECK
  锁死 False、开关默认关；三样本原件未取得恒 PENDING、
  300750 偏差 2.34e-5 保留，Docker 298 节点待 PC 验收）；
  C07 行业分类/历史成分工程层已实施（0030 迁移：分类版本
  登记 scheme/version/source/available_at、历史成分 PIT 选版
  严格 available_at<cutoff、无证据 UNKNOWN、CURRENT_SNAPSHOT
  回填历史拒绝、HISTORICAL_EVIDENCE 须证据引用、开关
  quant2_industry_enabled 默认关；真实行业数据仍未采集，
  行业状态 UNKNOWN）；C08 商品合约治理工程层已实施（0030：
  合约登记、换月证据强制（无证据 BLOCKED）、夜盘归属
  （交易日判定仍 UNKNOWN 待权威日历）、无合约显式 MISSING、
  开关 quant2_commodity_enabled 默认关；真实商品数据仍
  MISSING）；
  C09 覆盖扩容样本规划框架已实施（2026-12-25，0032 迁移：
  确定性生命周期分层抽样/目标下限不可下调/主体不足
  INSUFFICIENT_UNIVERSE 不填充/批次日额度配额/类别交错/
  collection_authorized CHECK 锁死 False、execute 恒
  BLOCKED、开关默认关；只读档案快照不采集，分母 UNKNOWN、
  幸存者未解、verified 主体仍须 subject_id 证据；净值同步
  首次真实尝试仍须所有者批准采集范围；见
  docs/quant/d02/D02-B-C09-IMPLEMENTATION-REPORT.md）。
  ZFB01 渠道池下一阶段仅设计衔接（证据/观察/池三层复用
  C06/C04/C09 模式，未建表未采集，可购买 0/分母 UNKNOWN
  不变；见 docs/quant/zfb01/
  ZFB01-CHANNEL-POOL-NEXT-STAGE-DESIGN.md）。
- 业务库升级路径：隔离演练已完成（0011→0032，见 docs/quant/d02/D02-BUSINESS-DB-UPGRADE-REHEARSAL-0011-0032.md）→ 所有者批准+备份窗口 → 单次 upgrade head。

### A03 因子研究（前置全齐才启动）
- A02 五项前置逐项验收；因子注册/面板/标签/Rank IC/ICIR/
  分组/衰减/换手/成本/Walk-forward；案例对账；评分可解释。

### 模型层
- Qlib/LightGBM/Chronos 注册、滚动训练、样本外与前瞻验证、
  漂移监测；未跑赢基准权重保持 0。

### 产品层 S03–S10
- S03 资金配置引擎已实施（2026-12-24，allocation_service：
  确定性贪心+约束投影、INFEASIBLE 不强行产出、D级/过期拒绝、
  开关 quant2_allocation_enabled 默认关，API+页面已接）；S04 收益情景模拟
  已实施（2026-12-24，simulation_service：按日期整行联合 Bootstrap 保留
  相关性、禁止逐基金独立采样与中位数相加、7/30/90/180/365 分位/回撤/
  波动/费后/情景表、确定性种子、样本不足 INSUFFICIENT_SAMPLE 不产出、
  D级整单拒绝、开关 quant2_simulation_enabled 默认关，API+页面已接，
  非收益承诺）；S05/S06 分钟级（无合规源冻结）；
  S07 操作建议引擎已实施（2026-12-24，recommendation_service
  纯计算：S03 配置+S04 模拟+带等级/available_at 候选信号+模拟持仓
  → 条件式建议含触发/数据时间来源/净值依据/动作金额/风险提示/
  有效期/失效条件/模型版本，无有效信号默认 NO_ACTION，D级/过期/
  未来/无净值依据不产生建议，未验证模型权重0不得为依据，
  requires_confirmation 恒 True 无自动交易路径，开关
  quant2_recommendation_enabled 默认关，API+页面已接）；
  S08 后端 API 层已实施（2026-12-24，product_routes：
  GET product/status、POST allocation/simulation/recommendation
  compute、sim 账户创建/状态/申购/赎回/确认/现金到账；主开关关
  404、功能开关关 403 DISABLED、POST 登录+CSRF、响应含数据时间/
  来源/接受等级/门禁/模型权重0、D级拒绝透传；sim 账户 owner
  隔离缺口已关闭（迁移 0029 owner_user_id 非空+索引+FK，创建绑定
  登录用户，GET/申购/赎回/确认/结算跨用户 404 不泄露存在性，
  存量无 owner 行升级拒绝不伪造归属）；S08 前端十页面已实施
  （2026-12-24：智能组合配置/收益模拟/操作计划/模拟持仓四页接
  product_routes 真实 API，统一布局+数据时间/来源/等级/门禁显式
  展示，loading/空/失败/DISABLED 完整状态，INFEASIBLE/NO_ACTION/
  INSUFFICIENT_SAMPLE 如实呈现不预填演示数据；工作台/全市场扫描/
  排行榜/模型中心/复盘沿用现有真实 API 页，分钟监控明确 BLOCKED
  无合规源；npm build 通过）；
  S09 模拟账本已实施（2026-12-24，sim_ledger_service + 迁移 0028
  sim_accounts/sim_orders 与真实账本物理隔离，T+1 走 trading_rules
  统一规则层：15:00 截止、T+1 确认、未确认不入持仓、现金预留防
  重复使用、赎回冻结/到账分离、费用扣除、收益曲线/最大回撤/基准
  对比，开关 quant2_sim_enabled 默认关，API+页面已接，Docker 节点
  276，含 C05/C07/C08 与审计回归）；S10 系统级验收框架已实施（2026-12-25，system_acceptance_service 五层派生判定、调用方不可注入状态、开关默认关、总体 NOT_READY_FOR_FORMAL_USE，Docker 284 所有者 PC 实机 PASS 2026-12-25 候选 6061936；见 docs/quant/S10-SYSTEM-ACCEPTANCE.md）。NYSE 2026：2026-12-25 文本抓取重试不完整（证据 nyse-2026-retry-2026-12-25/ 保留），其后 live browser 取得官方完整清单（休市 10 日含 7/3 observed、提前收市 11/27 与 12/24 13:00 ET；Trading_Days.pdf 仅月交易日数总 251 不列假期），已按 STRUCTURED_TRANSCRIPTION 归档 evidence/nyse-2026-holiday-schedule-transcription.txt（SHA256 561ed1d0…84c6b，首观 2026-12-25 不倒填、非原件准入、不自授 VERIFIED）；状态 BLOCKED→证据取得待准入，AUTHORITATIVE_CALENDAR 仍 UNKNOWN、B6 仍 BLOCKED。

## 6. 每阶段验收标准

独立分支、基线锁定、单元+集成+API+DB+PIT+负面+安全+回归测试、
Docker PostgreSQL 真实约束验收、真实数据小样本验收、证据包
（日志/JUnit/SHA256 manifest）、失败证据保留、不降低标准过关。
工程 PASS 不等于数据 PASS；未达标标 BLOCKED/PARTIAL/UNKNOWN。

## 7. 当前 P0 执行项

R5 逐基金日历政策表迁移已实施并实机验收（2026-12-24）：
0026 迁移 aaea176、验收同步 2ecff12、索引名修复 f6c8cb0；
W1 entry PASS，Docker 全量 224 节点 PASS（JUnit 224/0/0/0，
log SHA256 5673be7a…c514，manifest dfe4aaad…32c0）。
业务库不升级、不回填、首批政策录入与 R6 联动待批准。

## 8. 最终交付标准

工程（代码/迁移/测试/部署/灾备/文档）、数据（合法源/明确分母/
时间准确/质量可追踪/历史可复现/PIT 有效/冲突治理）、研究
（筛选有效/因子可复现/样本合格/样本外+前瞻验证/真实成本回测）、
产品（十页面/接口/流程/模拟账户/建议可追溯/异常完备/稳定运行）
全部满足才宣布交付；未达能力如实标注，不降标准。

## 9. C25 部署记录（2026-12-27）

C25 净值无净值页 1 次耗尽 + 无页激增停闩：首候选 c0b042c
PC Docker 400/403 FAIL 保留（验收布局排除 backend/scripts），
修复候选 d6e7482 W1 entry PASS + Docker 403 PASS
（JUnit 403/0/0/0），开关全关部署（api fda449ed…、db 未重建、
计数不变），批次 runner 同步，今晚 21:10 批次使用新代码。
证据：docs/quant/d02/evidence/c25-deploy/EXECUTION-RECORD.md。
门禁不变，formal false，main 未合并。

## 10. HKEX 原件补充（2026-12-27）

CT/075/25 繁体原件 PDF 已登记为 ORIGINAL_DOCUMENT 补充记录
CT/075/25-ZH-ORIGINAL-SUPPLEMENT（pk 18e8af6e…），owner 审核
VERIFIED（MANUAL_ORIGINAL_DOCUMENT_REVIEW），不重复入库、
calendar 1460 不变、formal false、门禁不变。转录 04-06/04-07
标签互换已审计注明。证据：evidence/c26-hkex-original。

## 11. C27 股票第二样本扩样（2026-12-27）

sz000001/sz300750×60 日新浪/腾讯/Baostock 三源六对
OHLC 1440/1440 EXACT、0 冲突，汇总 PENDING（新纯函数
summarize_stock_three_source_sample，冲突不被多数压、
缺源不降级两源、伪造 VERIFIED 拒绝）；量额 UNRESOLVED，
300750 B04 偏差保留，业务库未写（无新 seed 批准），
Docker 必测集 403→410，候选 92d6ec4 PC W1+Docker
410 PASS。见 D02-C27。

## 12. C28 ETF 扩样（2026-12-27）

510500（C19 限流未完成）+511010 债券层+513100 跨境层：
新浪 3/3 OK（窗口各 78 行、末日 2026-12-25），东财 push2
首调限流 BLOCKED、余两只未调用、无对账，批次汇总新纯函数
summarize_etf_multi_subject_sample 三主体 MISSING_PAIR→
UNRESOLVED（冲突不被掩盖、缺主体不丢弃、伪造 VERIFIED
拒绝）；业务库未写，Docker 必测集 410→417 候选 aa48167
PC W1+Docker 417 PASS，
东财 41 分钟冷却补探仍限流、批次 UNRESOLVED。见 D02-C28。

## 13. C29 净值第二源扩样（2026-12-27）

净值对账工程化：compare_fund_nav_sample +
summarize_nav_multi_fund_sample 纯函数（对源锁定东财 vs
管理人官网、浮点表示差恒非 EXACT、BLOCKED 主体不丢弃、
伪造 VERIFIED 拒绝）。扩样易方达新 3 只
110005/110009/110013×60 日 360 格 0 冲突 PENDING；
睿远 008969/008970 官网来源校验 BLOCKED（不伪造
Referer）、南方 160119 单次重试仍 4096 字节截断
BLOCKED 无成功观察不 seed；批次六主体三缺对
UNRESOLVED。业务库未写，Docker 必测集 417→424
候选 29b8f00 PC W1+Docker 424 PASS。见 D02-C29。

## 14. C30 指数扩样（2026-12-27）

指数批次汇总工程化：summarize_index_multi_subject_sample
纯函数（发布机构由主体前缀绑定 CSI:→中证/SZSE:→国证、
错配拒绝、BLOCKED 主体不丢弃、伪造 VERIFIED 拒绝、站立
blockers 恒含授权/独立性/修订/量额单位）。扩样新指数族
CSI:000016 上证50/CSI:000688 科创50/SZSE:399006 创业板指
×60 日 720 格 0 冲突 PENDING（未调用东财避让 21:10 批次；
首跑国证列名变体探针 bug 保留、修后重跑一致）；与 C17
合计指数域 1440 格 0 冲突。业务库未写，Docker 必测集
424→431 候选 182d458 PC W1+Docker 431 PASS。见 D02-C30。

## 15. C31 商品扩样（2026-12-27）

商品批次汇总工程化：summarize_commodity_multi_subject_sample
纯函数（官方源由主体前缀绑定 SHFE/CZCE/INE/GFEX/DCE、
错配/东财复权/口径/容差拒绝、BLOCKED 主体不丢弃、伪造
VERIFIED 拒绝、站立 blockers 恒含授权/修订）。扩样新品种
SHFE:AG 白银/CZCE:MA 甲醇/INE:NR 20号胶/GFEX:LC 碳酸锂
×3 日 OHLC 48/48 EXACT、结算 12/12、量差 AG +38/+37/+34
等保留（未调用东财避让 21:10 批次、DCE 未调用）；与
C20/C21 合计商品域 10 品种对 OHLC 96 格全 EXACT。
业务库未写，Docker 必测集 431→438 候选 8961029 PC W1+Docker 438 PASS（批次后验收）。见 D02-C31。

## 16. C32 ETF 跨源补完（2026-12-28）

东财 ETF 隔日重试首调仍 push2 限流（东财对批次维持
UNRESOLVED），fundf10 持仓/费率备选 SSL EOF BLOCKED；
腾讯 ETF 日线 vs 新浪同三主体 510500/511010/513100
×60 日 OHLC 720/720 EXACT PENDING，批次汇总纯函数
summarize_etf_tx_sina_multi_subject_sample（源对绑定、
与东财批次互斥拒绝、SOURCE_LINEAGE_UNREGISTERED 恒含、
伪造 VERIFIED 拒绝）。业务库未写，Docker 必测集
438→445 候选 622cd4d PC W1+Docker 445 PASS。见 D02-C32。

## 17. C33 净值续填顺序变更（2026-12-28）

所有者批准：enqueue 续填货币型（fund_type 含货币）+ 后端收费
（name 含后端）排队尾、组内代码序，普通基金代码序居中，持仓
P1 最前不变；不排除，已耗尽/停闩/200 上限/开关不变。纯函数
is_deferred_enqueue/order_enqueue_candidates，cmd_enqueue 返回
selected_deferred 等构成字段，remaining_unqueued 口径不变。
Docker 必测集 445→452，候选 6548f44 PC W1+Docker 452 PASS 并开关全关部署（override 改指 C33 clone、挂载 runner 同步 6bf8e68c、db 未动、今晚 21:10 新序续填预估新段 161 只 deferred 0）。见 D02-C33。

## 18. C34 股票新层扩样（2026-12-28）

股票多主体批次汇总纯函数 summarize_stock_multi_subject_sample
（主体/源集绑定、缺口主体不丢弃、伪造 VERIFIED 拒绝），补齐
股票域批次汇总缺口。探针 sh688981 科创板三源 720/720 EXACT
PENDING、bj920819 北交所新浪-腾讯 240/240 EXACT 但 Baostock
0 行空覆盖，主体/批次 UNRESOLVED（960 格全等不升级）。
业务库未写，Docker 必测集 452→459，候选 39814fc PC
W1+Docker 459 PASS（843.03s，JUnit 459/0/0/0），开关全关
计数不变，未部署。见 D02-C34。

## 19. C35 公司行为分红双视图扩样（2026-12-28）

分红对账纯函数 compare_dividend_sample + 批次汇总（注册对
巨潮二级视图 vs 新浪、空白 vs 零记 MISSING 不推断、伪造
VERIFIED 拒绝），补齐公司行为域纯样本对账缺口。探针
000001/300750/600519 2015+ 现金 43 格（38 EXACT/2 WITHIN/
2 CONFLICT/1 MISSING）、登记日 42 EXACT/1 MISSING；300750
特别分红聚合粒度差冲突保留、600519 巨潮滞后缺 2026-12-18，
批次 CONFLICTED 不升级。业务库未写，Docker 必测集
459→466，候选 b9d29de PC W1+Docker 466 PASS（448.59s，
JUnit 466/0/0/0），开关全关计数不变，未部署。见 D02-C35。

## 20. C36 并行扩样串行合并（2026-12-28）

并行三域探针合并：指数域 VM 出口成功，新主体
000010 上证180/000903 中证100/399673 创业板50×60 日
720 格（87 EXACT/633 WITHIN/0 CONFLICT/0 MISSING）
批次 PENDING 上限，指数域累计 9 对 2160 格 0 冲突；
商品 AL/TA/BC/PS 与股票 601318/002594/300124 探针
首跑因 PC 网络/SSH 中断 BLOCKED，同日下午续跑完成：
商品 48 格 44 EXACT/4 CONFLICT（BC 12-25 换月时点
差，批次 CONFLICTED，域累计 14 品种 144 格），股票
三源 2160/2160 EXACT 批次 PENDING。复用既有纯函数
无新函数，业务库未写，Docker 必测集 466→473，候选
5be8b7d PC 独立 clone W1 PASS+Docker 473 PASS
（514.30s，JUnit 473/0/0/0），开关全关计数不变，
未部署。见 D02-C36。

## 21. 产品先行：真实净值描述分析打通（2026-12-28）

所有者方向转产品先行、停止多域扩样。新增产品层
nav_product_service 读真实 quant2_fund_nav（业务库
376 只/1,095,875 行）计算描述指标（收益/波动/回撤/
Sharpe 等）与透明同类百分位实验评分
（EXPERIMENTAL_UNVERIFIED，非预测非投资建议），
API /quant2/product/nav/*（覆盖/筛选/详情/配置/
模拟/恒 NO_ACTION 操作计划）+ 模拟账本真实净值
确认；新开关 quant2_product_nav_enabled 默认关，
配置/模拟/建议/模拟确认另需各自 S03/S04/S07/S09
开关。available_at 永不伪造（UNKNOWN、非 PIT），
FORMAL_RESEARCH 保持 BLOCKED，正式排名档案仍空，
既有调用方准入不放松。前端筛选页真实净值面板 +
配置/模拟/操作计划真实净值主流程 + 模拟持仓真实
净值确认，空状态诚实无演示数据。Docker 必测集
473→483，候选 5f9f2b6 PC 独立 clone W1 PASS+
Docker 483 PASS（392.47s，JUnit 483/0/0/0，
manifest fd3638bc…），业务库未写、开关全关未部署
（部署开关分档决策见
docs/quant/PRODUCT-NAV-DESCRIPTIVE.md）。

## 22. 产品先行：按需单只查看 + 对抗审计修复（2026-12-29）

「数据按需」增量：未同步进 376 只池子的单只基金经
POST /quant2/product/nav/ondemand/{code} 单只实时取数
（既有 AKShare 路径、retries=1、进程内限频并发1/间隔
≥10s/日≤50），内存描述指标+双图，不落业务库、不评分
（单只无同类池）、不进篮子/配置/模拟，available_at
UNKNOWN、EXPERIMENTAL_UNVERIFIED、formal BLOCKED 不变。
新专用开关 quant2_product_nav_ondemand_enabled 默认关
（不借 product_nav、不翻 akshare_enabled），部署需
所有者批准开关 6→7。同期对抗自审 c0df86f 修复未来
净值日误判新鲜、模拟计算量无界、极小金额现金为负、
篮子未入选/类别上限放宽未披露、模拟确认重复来源
取价口径不一致、前端失败清空/响应乱序。Docker
必测集 486→489。见 PRODUCT-NAV-DESCRIPTIVE.md。
