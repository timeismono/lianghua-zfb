# C27 股票第二样本扩样证据摘要

PC 出口 one-off 容器（lianghua-s023-api:latest，无 DB、运行
api 未动），AKShare 1.20.81，2026-12-27T10:18:06Z–10:18:31Z，
间隔 ≥4s，失败停源/限流全停、不重试不绕过。
available_at=观察时间 FIRST_OBSERVED，不倒填。

对象 sz000001 + sz300750，未复权（新浪/腾讯 adjust=""、
Baostock adjustflag=3），窗口 2026-09-01→2026-12-26 各源
78 行，对账取近 60 共同交易日 2026-09-28→2026-12-25。
6/6 调用 OK（新浪×2、腾讯×2、Baostock 登录+2 查询）。

逐格对账（compare_stock_daily_sample + C27 三源汇总，
容差 0.01，非零差永不 EXACT）：

| 对象 | 对 | OHLC EXACT | CONFLICT | MISSING | 状态 |
|---|---|---:|---:|---:|---|
| 000001 | 新浪-腾讯 / 新浪-Baostock / 腾讯-Baostock | 240/240 ×3 | 0 | 0 | PENDING ×3 |
| 300750 | 同上三对 | 240/240 ×3 | 0 | 0 | PENDING ×3 |
| 合计 | 6 对 | 1440/1440 | 0 | 0 | PENDING_VERIFICATION |

量/额单位未声明恒 UNRESOLVED 不参与比较；观察差仅描述：
腾讯量/额百位舍入（量差 ≤50、额差 ≤50），新浪-Baostock
量 60/60 全等、额亚元差 ≤0.50。舍入形态不构成单位声明。

保留失败：VM 出口先行尝试新浪 2/2 OK、腾讯超时停源、
Baostock 登录连接重置，未在 VM 重试，改 PC 出口完成；
VM 记录在结果 JSON vm_egress_attempt_retained。

全等只证转载保真，不证独立生产：VERIFIED 仍 0，
formal_use_allowed=false，业务库未写（无新 seed 批准），
探针原始行不入库不转载（仅计数/哈希/分类）。
