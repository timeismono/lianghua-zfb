# C17 指数域跨源小样本证据摘要

观察：2026-12-26T07:10:09Z–07:10:36Z（VM 出口，AKShare
1.20.81）。协议：共 6 次调用（新浪 index_zh_daily_sina ×3、
中证 index_hist_csindex ×2、国证 index_hist_cni ×1），间隔
≥3.5s，失败即停不重试；6/6 成功，无限流信号，未改 PC 探针。
available_at=观察时间（FIRST_OBSERVED），不倒填。本目录只存
差异分类/计数/哈希，不转载完整上游行情。

窗口：每对近 60 个共同交易日 2026-09-28→2026-12-25，
OHLC 容差 0.01（非零差永不 EXACT）。

| 对照 | EXACT | WITHIN_TOLERANCE | CONFLICT | MISSING | 最大差 |
|---|---:|---:|---:|---:|---:|
| CSI:000300 新浪 vs 中证 | 30 | 210 | 0 | 0 | 0.005 |
| SZSE:399001 新浪 vs 国证 | 20 | 220 | 0 | 0 | 0.0009 |
| CSI:000905 新浪 vs 中证 | 21 | 219 | 0 | 0 | 0.005 |
| **合计（720 格）** | **71** | **649** | **0** | **0** | — |

精度形态（观察，非精度证据登记）：新浪 3 位小数、中证
2 位、国证 4 位，非零差与末位舍入量级一致，但无双方
reported-precision 元数据，分类只记 WITHIN_TOLERANCE，
不记 ROUNDING。

量额单位：上游均未声明，恒 UNKNOWN，量/额不比较，
记 UNRESOLVED。量级旁证（不构成单位声明）：中证成交量
与新浪数值 60/60 日 ×2 指数逐日全等；中证成交金额
×1e8/新浪成交量 ≈15.99–25.26（与「亿元」量级相容）；
国证成交量与新浪之比 3.4–3.6M 且非常数倍，量本身口径
UNRESOLVED；国证涨跌幅经 AKShare 源码除以 100（小数
形式，库内变换非上游声明），中证涨跌幅与百分数形态
相容，均未登记为单位。

判定：三对均 PENDING_VERIFICATION，VERIFIED=0，
formal_use_allowed=false。独立性 UNKNOWN（新浪生产链
未证）、授权三方 UNVERIFIED、修订政策 UNKNOWN。

原始响应 CSV SHA256（全量响应，本地探针计算）：
- sina 000300 c4c5416f13003bbb…（6060 行）
- csindex 000300 1a514f0ec8033670…（78 行）
- sina 399001 c7ba1de83621da39…（8701 行）
- cni 399001 68cfed16aedf991c…（78 行）
- sina 000905 fd4c3ce71786a023…（5339 行）
- csindex 000905 e8d9d4740737d4f6…（78 行）

完整哈希与逐字段计数见 index-cross-source-result.json。
