# D02-B02 实施报告（ETF 底座）

基线：分支 `feature/d02-b02-etf-foundation`，B01 封版
`271c51a67a84aa494b7dc4c11107f860cdb46d9a`（tag d02-b01-final），
backend 基线 351 passed。迁移 `0020_quant2_d02b02_etf` 单 head
（down 0019）。A02 冻结六文件重算 6/6 未改。开关默认关
（QUANT2_ENABLED=false → 404，collect 另需 AKSHARE_ENABLED）；
未合并 main、未迁移真实业务库、未实盘、未推进 A03/ML；
采集只入隔离库（/tmp/b02_probe.db），未大规模采集。

## 审计结论（先审计，后实施）

对既有 ETF 实现的审计（models.Quant2Etf/Quant2EtfDaily、
sync_service、akshare_provider、security_identity、
index/fund foundation 服务）：

1. **占位档案**：S02.3-B 已加 name=code 占位守卫
   （`_valid_profile_name`）与占位审计，但旧库中已存在的占位行
   （如 561980 name=code）仍保留待修复；legacy 表无版本、无
   available_at 治理，不能作 PIT 档案。
2. **碰撞跨市场**：`quant2_etfs.code` 为裸代码主键，无 market
   列。沪深同码、港股 5 位与深市 6 位 zfill 碰撞（S02.3-D 已证
   HK 00175→000175 污染）在 ETF 表无任何防护；身份必须
   market:code。
3. **tracking 文本可信度**：`tracking_index` 为自由文本，且
   AKShare `get_etf_list` 从不填充（EtfRecord.tracking_index
   恒 None），实际恒为空或人工文本，无证据来源、无生效区间、
   无发布机构命名空间，不可作映射依据，更不能凭名称猜指数。
4. **行情净值错配**：legacy 日行情无 NAV/IOPV 字段、无折溢价
   实现；场内价与单位净值/累计净值/IOPV 无口径区分，任何
   直接相除都会混口径。`amount_cny` 列名预设币种，跨境 ETF
   币种无记录。
5. **退市清盘缺失**：无上市/退市/清盘状态版本，trading_status
   恒 unknown；幸存者偏差在 ETF 域同样未解（与 D02-A 基金域
   SURVIVORSHIP_BIAS_UNRESOLVED 同级，本阶段不伪造解决）。
6. **收益复权混用**：legacy 日行情无 adjustment 列，
   `get_etf_daily` 硬编码 adjust=""，复权口径不可追溯；
   sync 以 (code,date,source) 唯一约束跳过已存在行，修订被
   静默丢弃，无 append-only 版本、无 PIT。

结论：legacy `quant2_etfs`/`quant2_etf_daily` 只读保留、不升级
为 PIT 数据（兼容说明见下）；B02 新建版本化映射 + append-only
行情版本 + 折溢价底座，风格对齐 B01。

## 1. 版本化 ETF-指数映射 `quant2_etf_index_mappings`

- 身份 `etf_security_id=MARKET:CODE`（DB CHECK 与 market/etf_code
  拼接一致；裸代码、UNKNOWN 市场、非规范形式服务层拒绝）。
- `index_id` 关联 B01 指数档案身份，已知关系必须有现行 B01
  档案（无占位指数）；relation UNKNOWN ⇔ index_id NULL（DB
  CHECK 双向）。未验证不凭名称猜。
- relation_type：FULL_REPLICATION/SAMPLING/ENHANCED/
  CROSS_BORDER/COMMODITY/OTHER/UNKNOWN（DB CHECK）。
- evidence_source/evidence_detail/evidence_on、valid_from/
  valid_to、available_at/basis/basis_level（D 级 NULL，DB
  CHECK）、version、source_record_id（长度前缀编码复用 D01
  机制）、raw_payload_hash（完整 SHA256）、quality_status。
- 当前关系不倒填历史：valid_from 不得早于证据日（服务层 +
  DB CHECK）；历史证据晚观察为 B 级 BACKFILL_FIRST_OBSERVED，
  无证据时间为 D 级隔离。
- append-only：同源同主张幂等（默认 valid_from 随观察日变化
  不产生伪版本），主张变化追加新版本，valid_to 只来自插入时
  证据、从不被后知改写，历史截面可复现。
- 历史映射 PIT：有效区间覆盖查询日 + available_at 严格
  <cutoff + A/B + PASS/WARNING；同源取最新可用（同时异载荷=
  冲突）；UNKNOWN 为非主张，不覆盖也不与已知冲突，单独存在
  时显式返回 UNKNOWN；跨源已知主张不一致 →
  DATA_SOURCE_CONFLICT 隔离、无赢家（ETF 域无批准优先级）。

## 2. ETF 行情版本 `quant2_etf_daily_versions`

- append-only，OHLC/volume/amount 原始值 + 原单位
  （volume_unit/amount_unit，异单位不直比）、change_pct、
  currency、market、adjustment（NONE/FORWARD/BACKWARD/
  UNKNOWN 严格区分，DB CHECK；UNKNOWN 为上游复权口径未验证，
  永不冒充 NONE）、source/source_record_id（长度前缀，含
  adjustment）/version/raw_hash/fetched/available/basis/
  level/evidence_class/quality。
- 证据分级对齐 B01：大陆及时观察 ORIGINAL_RULE/MARKET_CLOSE
  A（16:00 上海）；历史补采 BACKFILL_UNVERIFIED B 首见；
  修订 REVISION 自有 available 不继承；无证据 D_UNKNOWN
  NULL 隔离。境外市场不套大陆 16:00（首见 B）。
- 缺失 NULL 不补零（amount/change_pct 缺失保留 NULL；OHLC
  缺失/非法标 INVALID 保留不选）。
- 幂等只对同源最新版；A→B→A 全保留；PIT 严格 <cutoff、
  A/B、单 adjustment 口径选择，其他口径不替代，区间内无版
  本报 MISSING（仅其他口径时 reason=ADJUSTMENT_ONLY）。
- 跨源字段级容差复用 B01 `bars_agreement_detail`；不一致
  DATA_SOURCE_CONFLICT 隔离；币种/口径不一致亦冲突。
- 采集层剔除未收盘当日 bar（探针实证东财盘中返回当日形成中
  bar，泄漏守卫整批拒绝后修复：counted
  excluded_incomplete_rows，永不作最终日 bar 入库）。
- 兼容说明：旧 `quant2_etf_daily` 为当前物化、无 PIT 治理，
  不升级、不回填；正式路径只用新版本表（测试覆盖 legacy
  行存在时 PIT 仍 MISSING）。

## 3. 折溢价底座

- 纯函数 `compute_premium` + 查询服务 `premium_for`；
  premium=price/comparable_nav−1。
- premium_kind 分记：HISTORICAL_NAV（不复权收盘 vs 同日单位
  净值）与 IOPV（盘中价 vs IOPV，时间戳容差内）永不混记；
  累计净值永不可比（ACCUMULATED_NAV_NOT_COMPARABLE）。
- 同口径（复权价/UNKNOWN 口径阻断）、同币种（跨境币种不一致
  阻断，不发明汇率换算）、同日期（nav_date≠price_date 阻断，
  含未来净值日期）、双方 available 严格 <cutoff 才计算。
- 未来净值泄漏阻断：NAV available≥cutoff →
  FUTURE_NAV_LEAKAGE（查询服务区分"无净值"与"净值未披露"）；
  无效/缺失净值 NULL + 阻断原因枚举（PREMIUM_BLOCKERS 20 项）。
- IOPV 无受治理数据源表：无显式 IOPV 观察时
  BLOCKED/IOPV_SOURCE_MISSING，不用净值伪造。
- NAV 取 D02-A `quant2_fund_nav_versions` 生产 PIT 单位净值，
  累计净值不替代；价格取 NONE 口径 PIT 收盘；价格/净值冲突
  分别 PRICE_CONFLICT/NAV_CONFLICT 阻断。

## 4. 数据源探针（详见 DATA-SOURCE-EVIDENCE）

宽基/行业/跨境/债券/商品各 1 只隔离采集入版本表：东财
510300 成功 14 行（NONE）后第 2 只限流即停（不暴力重试）；
新浪五类各 15 行（UNKNOWN 口径）。映射五只全 UNKNOWN（探针
未取得跟踪关系证据，不猜）。覆盖五口径分开，门禁 PARTIAL。

## 5. API

`/api/v1/quant2/etf-foundation/`：`{id}/mapping`、`{id}/pit`、
`{id}/premium`、`coverage`（登录读）；`mapping`、`collect`
POST（登录+CSRF，collect 另需 AKSHARE_ENABLED，服务层幂等）。
开关默认关 404。无交易能力。

## 6. 验收

专项新增 20 例（见 TEST-REPORT），backend 全量见
TEST-REPORT。Docker 脚本
`docs/quant/d02/D02-B02-Docker-PG-Acceptance.ps1` 复用 B01
R1.2 机制（git ls-tree 白名单、隔离临时 PG、JUnit 22 节点
含新增 20 + B01 回归 2、0019↔0020 往返、清理逐项验、失败
不 PASS、纯 ASCII PS5.1），VM NOT_RUN 待所有者 PC。
