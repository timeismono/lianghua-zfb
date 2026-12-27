# C30 指数扩样探针证据摘要

观察：2026-12-27T12:39:52Z–12:40:12Z（PC 出口 one-off 容器
lianghua-s023-api:latest，AKShare 1.20.81，无 DB、运行 api
未动、业务库未写）。协议：已知 C17 接口（新浪
index_zh_daily_sina ×3、中证 index_hist_csindex ×2、国证
index_hist_cni ×1），间隔 ≥4s、无重试、429 全停未触发；
**未调用东财**（push2 限流未解且避让今晚 21:10 NAV 批次）。
available_at=观察时间 FIRST_OBSERVED，不倒填。本目录只存
差异分类/计数/哈希，不转载完整上游行情。

扩样主体为 C17 未采样新指数族：CSI:000016 上证50、
CSI:000688 科创50、SZSE:399006 创业板指。窗口每对近 60
共同交易日 2026-09-28→2026-12-25，OHLC 容差 0.01
（非零差永不 EXACT）：

| 对照 | EXACT | WITHIN_TOLERANCE | CONFLICT | MISSING | 最大差 |
|---|---:|---:|---:|---:|---:|
| CSI:000016 新浪 vs 中证 | 29 | 211 | 0 | 0 | 0.005 |
| CSI:000688 新浪 vs 中证 | 14 | 226 | 0 | 0 | 0.005 |
| SZSE:399006 新浪 vs 国证 | 34 | 206 | 0 | 0 | 0.0006 |
| **合计（720 格）** | **77** | **643** | **0** | **0** | — |

与 C17 合计指数域 6 对×60 日 1440 格 0 冲突（仍 PENDING）。
精度形态为观察（新浪 3 位/中证 2 位/国证 4 位小数），无
reported-precision 元数据，不记 ROUNDING。量/额单位上游
未声明恒 UNKNOWN，不比较记 UNRESOLVED。

保留失败：首跑（12:38:53Z–12:39:13Z，
index-probe-result-run1.json）国证列名为开盘价/最高价/
最低价/收盘价变体，探针映射未覆盖判 BLOCKED——系探针
bug 非源 BLOCKED；修映射后整轮重跑一次（每接口本轮
≤2 次调用），两跑新浪/中证计数逐格一致。探针结果 scp
下载用户名解析失败（同 C29），改 SSH base64 回传。

判定：三对均 PENDING_VERIFICATION，批次汇总 PENDING，
VERIFIED=0，formal_use_allowed=false。独立性 UNKNOWN
（C18：新浪为发布机构授权转载，一致不证独立生产）、
授权三方 UNVERIFIED、修订政策 UNKNOWN。

原始响应 CSV SHA256（全量响应，探针计算）：
- sina sh000016 9d3f6d5e368fc144…（5582 行）
- csindex 000016 c8727782d4204d08…（78 行）
- sina sh000688 bae8623645c4e1aa…（1693 行）
- csindex 000688 ca260d7d2804ee0f…（78 行）
- sina sz399006 b15fd3c7f0cd2bfe…（4025 行）
- cni 399006 19f474be302f6590…（78 行）

完整哈希与逐字段计数见 index-probe-result.json。
