# C34 股票新层扩样证据摘要

PC 出口 one-off 容器（lianghua-s023-api:latest，无 DB、运行
api 未动、业务库未写），AKShare 1.20.81，
2026-12-28T01:43:49Z–01:44:13Z，间隔 ≥4s，失败停源/
限流全停、不重试不绕过，未调用东财。available_at=观察
时间 FIRST_OBSERVED，不倒填。

对象 sh688981（科创板）+ bj920819（北交所），未复权
（新浪/腾讯 adjust=""、Baostock adjustflag=3），窗口
2026-09-01→2026-12-25（末完成交易日，排除 12-28 盘中
未完成日线）。调用：新浪×2、腾讯×2 各 78 行 OK；
Baostock 登录 OK，sh688981 78 行 OK，bj920819 查询
error_code=0 但 0 行（北交所不在 Baostock 覆盖内，空
返回如实保留，不重试不换源冒充）。

逐格对账（生产 compare_stock_daily_sample + C27 三源
汇总 + C34 多主体批次汇总，近 60 共同交易日，容差
0.01，非零差永不 EXACT）：

| 对象 | 对 | OHLC EXACT | CONFLICT | MISSING | 状态 |
|---|---|---:|---:|---:|---|
| CN_SH:688981 | 新浪-腾讯 / 新浪-Baostock / 腾讯-Baostock | 240/240 ×3 | 0 | 0 | PENDING |
| CN_BJ:920819 | 新浪-腾讯 | 240/240 | 0 | 0 | 主体 UNRESOLVED（Baostock 两对缺失） |
| 合计 | 4 对 | 960/960 | 0 | 0 | 批次 UNRESOLVED |

量/额单位未声明恒 UNRESOLVED 不参与比较。北交所三源
缺口已实测定位：新浪/腾讯可达，Baostock 空覆盖；批次
不因 960 格全等升级，缺口主体不丢弃。

全等只证转载保真，不证独立生产：VERIFIED 仍 0，
formal_use_allowed=false，业务库未写（无新 seed 批准，
lineage 23 不变），探针原始行留 PC probe 目录不入库
不转载（仅计数/哈希/分类，见 stock-new-tier-result.json）。
