# C36 并行扩样探针证据摘要（三域）

日期：2026-12-28。并行三域探针串行合并：指数域成功，
商品域与股票域因 PC SSH 中途断开 BLOCKED、无格数，
脚本已在 PC 独立目录待恢复续跑。本目录只存指数域
计数/哈希/分类与探针脚本，不转载完整上游行情；
商品/股票无结果文件，不以缺失冒充一致。

## 指数域（成功，VM 出口）

VM 出口 AKShare 1.20.81，观察
2026-12-28T03:28:11Z–03:28:31Z。协议：已知 C17 接口
（新浪 index_zh_daily_sina ×3、中证
index_hist_csindex ×2、国证 index_hist_cni ×1），
间隔 ≥4s、无重试、429 全停未触发、未调用东财。
available_at=观察时间 FIRST_OBSERVED，不倒填。
新主体（C17/C30 未采样）：CSI:000010 上证180、
CSI:000903 中证100、SZSE:399673 创业板50。
共同 60 日窗口 2026-09-28→2026-12-25，OHLC 容差
0.01（非零差永不 EXACT）：

| 对照 | EXACT | WITHIN_TOLERANCE | CONFLICT | MISSING | 最大差 |
|---|---:|---:|---:|---:|---:|
| CSI:000010 新浪 vs 中证 | 21 | 219 | 0 | 0 | 0.005 |
| CSI:000903 新浪 vs 中证 | 42 | 198 | 0 | 0 | 0.005 |
| SZSE:399673 新浪 vs 国证 | 24 | 216 | 0 | 0 | 0.0006 |
| **合计（720 格）** | **87** | **633** | **0** | **0** | — |

三对均 PENDING_VERIFICATION，批次汇总上限 PENDING。
与 C17+C30 合计指数域 9 对×60 日 2160 格 0 冲突
（仍 PENDING，非 VERIFIED）。量/额单位未声明恒
UNRESOLVED 不比较。独立性 UNKNOWN（C18：新浪为发布
机构授权转载，一致不证独立生产）、授权 UNVERIFIED、
修订政策 UNKNOWN。结果 JSON SHA256
b6035303979b1b4686baba81736537c94f5f1ae7b44e49dbfc86ed0f7efa1907，
探针脚本 probe_c36.py 原样存档（脚本头注释沿用 C30
模板文字，主体表已更新为本轮三主体，以主体表与结果
JSON 为准）。

原始响应 CSV SHA256（探针计算，完整值见结果 JSON）：
- sina sh000010 8c65e71398a2911c…（7396 行）
- csindex 000010 ecac40975379059d…（78 行）
- sina sh000903 5ce06def3bd15505…（5823 行）
- csindex 000903 7efcdf6397f2054c…（78 行）
- sina sz399673 a8da3fad63638f2d…（3047 行）
- cni 399673 f340eaa25be241f3…（78 行）

## 商品域（BLOCKED，无格数）

主体 AL/TA/BC/PS 探针因 PC SSH 中途断开未完成：
无对账格数、无结果文件，批次状态 UNRESOLVED
（主体缺对不丢弃）。脚本已在 PC 独立目录，待 SSH
恢复后续跑；本轮不重试、不以 C20/C21/C31 旧样本
冒充本轮结果。

## 股票域（BLOCKED，无格数）

主体 601318/002594/300124 探针同因 PC SSH 中途断开
未完成：无对账格数、无结果文件，批次状态
UNRESOLVED（主体缺汇总不丢弃）。脚本已在 PC 独立
目录，待 SSH 恢复后续跑；不以 C22/C27/C34 旧样本
冒充本轮结果。

## 判定

指数批次 PENDING_VERIFICATION 上限；商品/股票批次
UNRESOLVED；三域合并 VERIFIED=0，
formal_use_allowed=false，业务库未写，未扩大采集。
