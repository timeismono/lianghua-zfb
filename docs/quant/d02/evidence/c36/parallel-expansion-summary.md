# C36 并行扩样探针证据摘要（三域）

日期：2026-12-28。并行三域探针串行合并：指数域成功；
商品域与股票域首跑因 PC 网络/SSH 中途断开 BLOCKED
（2026-12-28T03:19Z–03:26Z，DNS/SSL EOF，仅商品
首个官方调用成功，余全 BLOCKED，原始 BLOCKED
结果保留在 PC 探针目录 result-blocked-20261228-1126
.json / raw-blocked-20261228-1125.json），同日下午
PC 恢复后以原脚本原窗口续跑完成（见下）。本目录
只存计数/哈希/分类与探针脚本，不转载完整上游行情；
股票原始行只留 PC 探针目录，不入库不提交。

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

## 商品域（续跑完成，48 格 44 EXACT / 4 CONFLICT）

PC 出口 one-off 容器（lianghua-s023-api:latest，无
DB、未调用东财、DCE 未调用），AKShare 1.20.81，
观察 2026-12-28T06:38:38Z–06:39:38Z，间隔 ≥4s、
无重试、429 未触发，16/16 调用 OK。官方逐日文件
20261223/24/25 三日最大持仓量合约 vs 新浪主连：
SHFE:AL（AL2702）、CZCE:TA（TA703）、GFEX:PS
（PS2704）OHLC 各 12/12 EXACT，主体
PENDING_VERIFICATION；INE:BC 12-23/24（BC2701）
8/8 EXACT，12-25 官方最大持仓合约已换月至
BC2702 而新浪主连当日仍为旧合约口径，OHLC
4/4 CONFLICT（差 2490–3030），主体 CONFLICTED，
冲突保留不调和——换月时点差实测定位。合计
48 格：44 EXACT / 0 WITHIN / 4 CONFLICT /
0 MISSING；批次按汇总规则（任一主体 CONFLICTED
→ 批次 CONFLICTED；探针主体结构非生产 pair
形状，批次状态为规则推导、未冒充生产函数输出）。
与 C20/C21/C31 合计商品域 14 品种、OHLC 144 格
140 EXACT / 4 CONFLICT。结算观察：AL/TA/PS
9/9 EXACT，BC 12-25 差 −2650；量/持仓差保留
（AL 量官方−新浪 +1/+343/+183、持仓 12-24 +1；
TA/PS 全等；BC 12-25 量 −5479、持仓 +2077），
单位未声明恒 UNRESOLVED。独立性 UNKNOWN、
授权 UNVERIFIED、换月规则未披露。结果 JSON
SHA256 4e9b1547…a04947，脚本 commodity-probe.py
原样存档（头注释沿用 C31 模板文字，主体表已
更新为 AL/TA/BC/PS，以主体表与结果 JSON 为准）。

## 股票域（续跑完成，2160/2160 EXACT）

PC 出口 one-off 容器，AKShare 1.20.81，观察
2026-12-28T06:41:31Z–06:42:07Z，间隔 ≥4s、
无重试、限流未触发，10/10 调用 OK（新浪/腾讯/
Baostock 各 3 主体 78 行 + Baostock 登录）。
新主体 CN_SH:601318 / CN_SZ:002594 /
CN_SZ:300124，不复权，共同 60 日
2026-09-28→2026-12-25，生产
compare/summarize 纯函数（cross_source_service
与候选 5be8b7d blob SHA256 620da7f5…d2643
一致）对账：每主体 3 对×60 日×4 OHLC=720 格
全 EXACT，合计 **2160/2160 EXACT**，0 冲突
0 缺失，批次 PENDING_VERIFICATION 上限
（blockers INDEPENDENCE_UNKNOWN /
VOLUME_UNIT_UNVERIFIED / AMOUNT_UNIT_UNVERIFIED，
verified_count=0、formal=false）。结果 JSON
SHA256 a8100c58…cc592，脚本 stock-probe.py /
stock-analyze.py 原样存档，原始行只留 PC。

## 判定

指数批次 PENDING_VERIFICATION 上限；商品批次
CONFLICTED（BC 换月冲突保留）；股票批次
PENDING_VERIFICATION 上限；三域合并 VERIFIED=0，
formal_use_allowed=false，业务库未写，未扩大采集，
available_at=FIRST_OBSERVED 不倒填。
