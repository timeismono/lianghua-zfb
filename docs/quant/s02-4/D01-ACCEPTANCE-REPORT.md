# S02.4-A / D01 交易日历验收报告

- 日期：2026-12-17；分支 `feature/quant-lab-2-s02-4-a-factor-research-foundation`；
  基线 `f97c217`；A02 已冻结（A02-FREEZE-RECORD.md，含 G/H/I 补充）。
- 范围：只实施交易日历基础设施。未开发 ML/因子引擎/自动交易；
  未改生产数据、未重置库、未提交未推送。完成后暂停等待验收。
- 总体结论：**CONDITIONAL**（工程与 PIT 语义通过；官方历史全量与
  自动化官方抓取未完成，见未实现/风险；无未处理 P0）。

## 1. 已实现

- 数据模型：`quant2_calendar_snapshots` + `quant2_trading_calendar`
  （append-only 版本行，四市场 SSE/SZSE/BSE/HKEX 隔离，UTC 存储，
  D 级 available 恒 NULL 约束，版本唯一键，PIT 索引）。
- 迁移 `0012_quant2_d01_calendar`（additive，downgrade 只删两新表）。
- 服务 `calendar_service`：ingest（原始响应保存、首次观察、
  basis/basis_level 推导、相同载荷去重、未验证日期隔离）、
  PIT 查询（严格小于、版本选择、预声明源优先级、冲突隔离、
  缺失不填充）、latest 区分、is/next trading day（无证据 None）、
  十项质量报告、跨市场比较。
- 适配器：新浪（AKShare）SSE；官方公告结构化载荷（含 HKEX 半日市）。
- API：calendar 查询/质量/新浪同步/官方公告录入，QUANT2 默认关 404，
  读需登录、写需 CSRF、新浪同步另需 AKSHARE_ENABLED。

## 2. 已测试（真实执行）

- 新增 `tests/test_quant2_d01_calendar.py` 14 项全过：长度前缀编码
  无碰撞（I）、修订版本 PIT 可见性与严格小于（C）、相同载荷去重
  与审计保留（H）、缺失不填充/市场隔离、官方优先于第三方且
  不以抓取时间定胜负（D）、等优先级冲突隔离、同 available 多载荷
  冲突、未验证日期 D 级隔离、BACKFILL/FIRST_OBSERVED basis、
  质量报告与跨市场差异、官方公告半日市、新浪源未验证市场 BLOCKED、
  API 默认关 404、迁移 0011→0012→0011→head（隔离 SQLite）。
- Backend 全量：**175 passed**（`PYTHONPATH=.:tests pytest tests/ -q`，
  139.56s；注：仓库 `tests/__init__.py` 使裸 `pytest tests/` 收集失败，
  A01 已记录的既有问题，本阶段未改测试结构）。
- 嵌入式 PostgreSQL（pgserver，非 Docker）：0011→0012→降 0011→升
  head 全通，PG 上 ingest+PIT smoke 通过。Docker PG 仍待负责人 PC 补验。
- `git diff --check` 通过；git status 仅本阶段文件 + docs/quant/s02-4/。

## 3. 真实数据验证（隔离 SQLite /tmp，非生产库）

- 新浪单次真实采集：交易日 8,797（1990-12-19~2026-12-31），
  逐日行 13,162 入库 SSE，basis=`sina_calendar_unverified`、
  quality=WARNING，未升级权威。
- 官方 2026 公告录入四市场各 365 行：SSE 上证公告〔2025〕45号
  （2025-12-22，官网页实测 HTTP 200）、SZSE 深证会〔2025〕481号
  （官网页 HTTP 200）、HKEX SEHK CT/075/2025（2025-06-02，官网 PDF
  HTTP 200，含 3 个半日市）；BSE 2026 休市安排与沪深一致，但
  bse.cn 直达 URL 未验证，标 WARNING +
  `bse_official_notice_2026_unverified_url`，不宣称 PASS。
- 交叉核对：SSE 2026 官方 vs 新浪 365 天**零分歧**（开市 242 /
  闭市 123，PIT 胜出来源官方，disagreement_days=[]）——新浪日历
  2026 年与上交所公告一致；其余年份尚未逐年核对，basis 不升级。
- SZSE/BSE 2026 开市 242 天；HKEX 2026 开市 247 天（含半日 3）。
- PIT 历史信息环境：as_of=2025-01-01 查询 2025 年 1 月 SSE
  31 天全 MISSING（系统当时未观察，补采不倒填可用时刻，正确）。
- 质量报告 SSE 2026：完整率 1.0、泄漏行 0、冲突 0、重复载荷 0、
  周末开市 0、工作日闭市 19 天均有官方节假日名称。
- basis 分布（隔离库全量 14,622 行）：A 75 / B 14,547
  （历史补采为 B 级，符合首次观察语义）。

## 4. 未实现 / BLOCKED

- 官方公告自动化抓取：BLOCKED（各所页面格式/访问条款未逐所验证；
  当前为结构化载荷录入 + 原始载荷保存）。
- 官方历史全量（2026 以前逐年公告）：未录入；历史仅新浪未核对源。
- SZSE/BSE/HKEX 历史日历：无源（新浪清单未逐所验证，拒绝套用）。
- BSE 官方直达 URL：未验证（WARNING 标注）。
- trading_rules 注入权威日历：未接（默认仍 weekday-only 标注，
  execution 结论保留 CONDITIONAL；接入须另行验收重跑受影响验证）。
- Docker PostgreSQL 验收：待负责人 PC（嵌入式 PG 已过，非 Docker）。

## 5. 风险与诚实声明

- 未来数据泄漏：PIT 严格小于 + 修订独立 available + 补采 B 级，
  测试与真实数据均未发现泄漏；但历史 as_of 查询在首次观察前
  返回全缺失——这是诚实结果，意味着历史回测的「当时已知日历」
  在补录官方历史公告版本前不可用，不得用最新日历回填宣称当时已知。
- 历史覆盖：无覆盖路径（服务层无 update/delete，测试证明版本并存）。
- 数据缺失：四市场 2026 完整；2026 以前仅 SSE 新浪未核对；
  2027 排期未发布/未录入，查询返回缺失不推测。
- 新浪源为第三方转载（RESTRICTED），个人研究用途；节假日名称
  仅官方行有，新浪行工作日闭市标 HOLIDAY_OR_SUSPENDED 不编造。

## 6. 是否允许进入下一阶段

D01 完成标准核对：数据模型通过；官方来源核验 2026 四市场完成
（BSE URL 未验证已标注，其余 BLOCKED 项明确）；历史版本可追溯；
PIT 查询通过；多市场隔离通过；自动化测试通过；无未处理 P0。
建议负责人验收 D01 后，再决定数据基础下一项（如官方历史公告
逐年录入、宽基底座）；**不自动进入因子引擎/A03**，A03 前置
五条件未因 D01 自动满足（日历 basis 升级仅 2026 官方年，
trading_rules 未注入）。
