# D02-B02 PIT 验证报告

冻结 A02 规则在 ETF 域的落地与验证（自动化测试见
TEST-REPORT，专项 20 例）：

## 映射 PIT

- available_at 严格 <cutoff（等号即泄漏，测试覆盖）；
  有效区间 [valid_from, valid_to) 覆盖查询日。
- 当前关系不倒填：valid_from < 证据日拒绝（服务+DB CHECK）；
  历史证据晚观察 B 级，历史截面 MISSING、观察后可复现
  历史区间（测试：2020 证据 2026 观察，2021 截面 MISSING）。
- append-only 不改写 valid_to，历史信念可复现；同源
  A→B→A 全保留，幂等只对同源最新主张。
- 冲突隔离：跨源已知主张不一致 DATA_SOURCE_CONFLICT
  无赢家；UNKNOWN 非主张不参与冲突、单独显式 UNKNOWN；
  同时异载荷冲突。
- D 级（无证据时间）available NULL、隔离、永不选中。

## 行情 PIT

- 证据分级：ORIGINAL_RULE A（大陆及时观察，16:00 上海
  MARKET_CLOSE）/ BACKFILL_UNVERIFIED B 首见不回填 /
  REVISION 自有 available 不继承 / D_UNKNOWN NULL。
- 境外市场不套大陆 16:00（HK 测试 B 级首见）。
- 泄漏整批失败：最终 bar fetched 早于收盘规则时刻整批
  拒绝零写入；采集层剔除上游盘中未完成 bar（探针实证）。
- 修订截面复现：修订前截面见原值、修订后见新值；A→B→A
  三版保留；重复采集幂等。
- 口径隔离：NONE/FORWARD/BACKWARD/UNKNOWN 分开选择，
  无版本 MISSING（ADJUSTMENT_ONLY 标注），不回退未来版、
  不零填；缺失 amount/change_pct NULL。
- 跨源不一致/币种不一致冲突隔离；全字段同单位一致才
  FULL_FIELDS_AGREED，volume/amount 异单位不直比
  （复用 B01 字段容差）。

## 折溢价 PIT

- premium 仅同口径同币种同日期、双方 available 严格
  <cutoff 时计算；未来净值（available≥cutoff 或
  nav_date≠price_date）阻断并给原因枚举。
- 查询服务区分 NAV_MISSING 与 FUTURE_NAV_LEAKAGE
  （净值存在但截面时未披露）；累计净值不替代单位净值；
  IOPV 与历史净值折溢价分记，IOPV 无源 BLOCKED。
- 跨境币种不一致阻断，不发明汇率；时区：价格可用时刻
  为大陆 16:00 上海规则，净值披露时刻为 D02-A 证据时刻，
  均以 UTC 比较。

## 覆盖口径

五口径分开（采集/当前可见/历史 PIT/权威日历/跨源），
历史 PIT 只计 A 级于自身历史截面选中，权威日历无正式
证据时比率 UNKNOWN 不放宽（见 DATA-COVERAGE-REPORT）。

结论：PIT 工程规则 PASS（自动化覆盖）；数据层历史 PIT
覆盖仅探针样本 1 日期，覆盖门禁 PARTIAL，不标合格。
