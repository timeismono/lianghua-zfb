# S02.4-A / D01 交易日历技术设计

- 日期：2026-12-17；基线 `f97c217`；设计基线 A02 R1.2（已冻结，
  见 A02-FREEZE-RECORD.md）。本阶段只做交易日历，不做因子引擎/ML。
- 执行计划（实施前检查结论）：仓库无既有日历表（仅
  `trading_rules.TradingCalendar` weekday-only 内存规则与
  calendar_basis 标注）；Alembic 最新 0011。故新建两表 + 0012
  迁移，不重复建表问题不存在；trading_rules 本阶段不改默认行为。

## 1. 市场与时区

SSE（上海）/ SZSE（深圳）/ BSE（北京）/ HKEX（香港）四市场隔离；
trade_date 为市场本地自然日（Asia/Shanghai / Asia/Hong_Kong），
所有时刻 UTC 存储。注：A02 字典 §1 原 market 取值 CN_A/HK/US，
负责人 D01 指令要求四交易所独立，本实现按 D01 指令取
SSE/SZSE/BSE/HKEX（更细粒度，不改变 PIT 规范性定义）。

## 2. 数据模型（迁移 0012_quant2_d01_calendar）

- `quant2_calendar_snapshots`：append-only 抓取批次。market/source/
  source_tier（OFFICIAL/THIRD_PARTY）/source_url/calendar_basis/
  published_at/fetched_at/available_at(+basis/level)/coverage/
  record_count/raw_payload（原始响应全文）/raw_payload_hash/
  quality_status/detail/created_at。
- `quant2_trading_calendar`：append-only 版本行。market/trade_date/
  is_open（可空：未验证日期隔离存 NULL，禁止断言开/闭市）/
  session_type（FULL/HALF_DAY/CLOSED/UNKNOWN）/day_type/
  holiday_name（来源可证才填）/source/source_tier/
  source_record_id（长度前缀编码，冻结补充 I）/version/snapshot_id/
  published_at/fetched_at/available_at/available_at_basis/basis_level/
  calendar_basis/quality_status/quality_detail/raw_payload_hash/
  detail/created_at。
- 约束：版本行唯一键 (source, market, source_record_id, version,
  available_at, raw_payload_hash)；CHECK market/tier/basis_level 枚举；
  CHECK `(basis_level='D') = (available_at IS NULL)`；PIT 索引
  (market, trade_date, available_at)。原始行不可覆盖：服务层只有
  insert 路径，无 update/delete。

## 3. 时间口径

- available_at = 首次可验证观察时刻 fetched_at（A02 §3.1
  max(published_at, fetched_at) 在本系统观察语义下的取值：
  published_at 作为证据单独保存，绝不把可用时刻提前到观察之前）。
- 历史日期（trade_date < 观察日）basis=BACKFILL_FIRST_OBSERVED（B 级）：
  补采不伪装历史时点已知；当前/未来排期 basis=FIRST_OBSERVED（A 级）。
- 未验证日期 is_open=NULL、basis=UNKNOWN、D 级、QUARANTINED，
  PIT 永不可见，派生不得使其可用。
- 第三方源 calendar_basis=`sina_calendar_unverified`、quality=WARNING，
  未经交易所公告核对不得升级权威；官方公告 quality=PASS。

## 4. PIT 查询（calendar_service.pit_query）

- 逐 trade_date 只取 `available_at < as_of_cutoff`（严格小于，
  等于即泄漏）、basis_level ≤ max_basis_level（默认 B）、
  quality ∈ {PASS, WARNING} 的版本；INVALID/QUARANTINED 修订
  不取代此前有效版本。
- 同源取 available_at 最大版本；同 available_at 多载荷无法判先后
  → 该源冲突。跨源按预声明版本化优先级
  `calendar-source-priority-v1`（官方公告 10 > 证监会 20 >
  新浪 50 > 未登记 90）选值；禁止最新 fetched_at 定胜负；
  等优先级分歧 → CONFLICT 返回缺失；低优先级分歧记录在
  disagreements，不静默。
- 相同载荷多版本确定性去重（冻结补充 H）；全部版本行保留审计。
- 缺失日期返回 MISSING/is_open=NULL，永不默认填充，永不用
  周一至周五规则替代。latest_query 与历史 as_of 明确区分
  （mode=latest/pit），latest 不得模拟历史信息环境。
- is_trading_day_pit / next_trading_day_pit：无证据返回 None；
  next 扫描遇未知日期即停（该日可能开市，不得假设闭市跳过）。

## 5. 数据源适配器

- `SinaCalendarAdapter`（THIRD_PARTY）：AKShare
  `calendar_trade_date_hist_sina` 交易日清单 → SSE 逐日行；
  非交易日由覆盖内缺失推导并标注 derived_from_absence，
  节假日名称不编造。清单为内地统一口径，未逐交易所验证，
  故 SZSE/BSE/HKEX 对该源 BLOCKED（抛 CalendarSourceBlocked）。
- `OfficialNoticeAdapter`（OFFICIAL）：解析结构化公告载荷
  （market/year/published_on/notice_no/source_url/closed 区间/
  half_days），生成全年逐日行（半日市 session_type=HALF_DAY）。
  自动化抓取交易所网站暂 BLOCKED（页面格式/访问条款未逐所验证），
  支持路径为人工核对后录入结构化载荷、原始载荷全文保存。

## 6. API（QUANT2_ENABLED 默认关 → 404；读需登录，写需 CSRF）

- GET `/api/v1/quant2/calendar/{market}?start&end&as_of&max_basis_level`
- GET `/api/v1/quant2/calendar/{market}/quality?start&end&as_of`
- POST `/api/v1/quant2/calendar/sync/sina`（另需 AKSHARE_ENABLED）
- POST `/api/v1/quant2/calendar/ingest/official-notice`

## 7. 质量检查（quality_report / compare_markets，D01.4 十项）

周末开市清单、周末闭市计数、工作日闭市清单（名称仅来源可证）、
跨市场差异（compare_markets）、修订键数、冲突/分歧日、
PIT 截止不可见行数与泄漏行数、缺失日清单、重复载荷行数、
完整率、隔离行数、basis 分布、calendar_basis 取值集。
