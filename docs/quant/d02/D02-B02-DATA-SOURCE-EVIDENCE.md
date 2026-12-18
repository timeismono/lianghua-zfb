# D02-B02 数据源证据（低频探针）

探针时间 2026-12-18 13:49 Asia/Shanghai（05:49 UTC），
akshare 1.20.81，provider retries=1、interval=2s，隔离库
/tmp/b02_probe.db（SQLite，非业务库）。代表五类各 1 只：
宽基 CN_SH:510300、行业 CN_SH:512880、跨境 CN_SH:513100、
债券 CN_SH:511010、商品 CN_SH:518880（类别为探针选样标签，
跟踪关系未经证据验证，映射全记 UNKNOWN，不凭名称猜）。

## 接口清单（先查 provider 已有，再探）

| 接口 | provider 方法 | 字段 | 复权口径 | 状态 |
|---|---|---|---|---|
| fund_etf_hist_em | get_etf_daily(adjust) | 日期/开盘/收盘/最高/最低/成交量/成交额/涨跌幅 | adjust=""=NONE，qfq=FORWARD，hfq=BACKWARD | 部分成功后限流 |
| fund_etf_hist_sina | get_etf_daily_sina（新增） | date/open/high/low/close/volume | 未验证 → UNKNOWN | 五类成功 |
| fund_etf_spot_em | get_etf_spot_raw（新增） | 实时快照（字段未取得） | — | 502 失败 |

## 东财 fund_etf_hist_em（push2his）

- 510300：参数 symbol=510300, period=daily,
  start=20261128, end=20261218, adjust=""。原始 15 行，
  含当日（2026-12-18）盘中形成中 bar：首次入库被泄漏守卫
  整批拒绝（fetched 13:49 上海 < 16:00 收盘规则时刻），
  实证上游日接口盘中返回未完成 bar。修复采集层剔除未收盘
  bar 并计数（excluded_incomplete_rows=1）后入库 14 行
  NONE，2026-11-30..2026-12-17；12-17 为及时观察
  ORIGINAL_RULE A，其余 BACKFILL B。
- 512880：第二次调用即被限流（"东方财富 push2 行情服务器
  断开了连接…当前 IP 被临时限流"），按规则立即停东财，
  不重试、不换参数绕行。跨境/债券/商品东财未探。
- fund_etf_spot_em：1 次调用 502 Bad Gateway（push2delay），
  字段/IOPV 列未取得；spot 折溢价/IOPV 字段证据 BLOCKED，
  不凭记忆断言列名。

## 新浪 fund_etf_hist_sina（finance.sina klc）

五类各 1 次调用全成功，symbol=sh<代码>，全历史返回
（raw 2,516–3,539 行），只入最近 15 行隔离样本：
2026-11-27..2026-12-17，12-17 及时观察 A、其余 B。
字段 date/open/high/low/close/volume；无 amount/change_pct
（NULL 不补零）；volume 单位未验证 UNKNOWN；复权口径
未验证，记 UNKNOWN 永不冒充 NONE——因此新浪样本不计入
NONE 当前可见/折溢价覆盖，跨源验证亦不可比（口径不同）。

## 授权与限制

- AKShare 库许可：所有者授权个人研究（S01 起）。
- 上游数据授权：UNVERIFIED（东财/新浪均未核实），采集运行
  表 detail 分记，不宣称已授权。
- 限流纪律：东财限流即停；全探针上游调用共 8 次
  （东财 hist 2 + spot 1 + 新浪 5），无暴力重试。
- 映射证据：本次探针未取得任何跟踪关系证据（spot 失败、
  hist 无跟踪字段），五只映射显式 UNKNOWN；已知关系须待
  基金合同/招募说明书等证据源，属后续阶段。
- IOPV：无受治理数据源，折溢价 IOPV 路径 BLOCKED
  （IOPV_SOURCE_MISSING），不伪造。
