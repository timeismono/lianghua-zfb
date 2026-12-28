# C32 ETF 跨源补完探针摘要

日期：2026-12-28。PC 出口 one-off 容器（lianghua-s023-api:latest，
无 DB、运行 api 未动、业务库未写），AKShare 1.20.81 个人研究
授权，间隔 ≥5s，失败停源、限流全停、不重试不绕限流（不换
出口）。available_at=观察时间 FIRST_OBSERVED，不倒填。证据
只存计数/哈希/分类，不转载完整行情。注：probe_c32c.py 为
实跑脚本原样归档，其 docstring 沿用 C32 首探表述，实际调用
为新浪先行+腾讯（stock_zh_a_hist_tx），以本摘要与 result
JSON 为准。

## 三次尝试

| 尝试 | 时间 (UTC) | 结果 |
|---|---|---|
| 东财 ETF 隔日重试（probe_c32） | 00:50:37 | em_etf_510500 首调 **Push2RateLimitError**（隔日仍限流），全停，余调用未发 |
| 持仓/费率备选（probe_c32b） | 00:51:59–00:52:09 | fundf10.eastmoney.com 持仓+费率均 **SSL EOF BLOCKED**，无样本 |
| 新浪 vs 腾讯 ETF（probe_c32c） | 00:53:19–00:53:45 | 6/6 OK（见下） |

## 新浪 vs 腾讯对账（720/720 EXACT）

主体同 C28：510500/511010/513100。腾讯 adjust=""（NONE），
新浪复权口径 UNKNOWN。窗口 2026-09-01→2026-12-25 共同日期
各 78 日（腾讯各 78 行、新浪全史 3348/3335/3259 行），无
单边日期；末 60 共同日（2026-09-28→2026-12-25）×4 OHLC
×3 主体 = **720 格全 EXACT**，WITHIN_TOLERANCE/CONFLICT/
MISSING 均 0，OHLC 合理性违例 0。量额两源量级近乎一致
（腾讯取整到百），但单位均未声明，恒 UNRESOLVED 不参与
比较。批次汇总 `summarize_etf_tx_sina_multi_subject_sample`
→ **PENDING_VERIFICATION**，blockers 含
ADJUSTMENT_BASIS_UNVERIFIED / INDEPENDENCE_UNKNOWN /
VOLUME_UNIT_UNVERIFIED / AMOUNT_UNIT_UNVERIFIED /
SOURCE_LINEAGE_UNREGISTERED（腾讯 ETF 源无谱系登记、无
所有者准入，仅探针证据）。verified_count=0、formal=false。

东财对批次（C28）维持 **UNRESOLVED**：腾讯一致不冒充东财
补完，两批次在纯函数层互斥（错对拒绝）。持仓/费率域本轮
BLOCKED 无样本，待东财 fundf10 出口恢复或换授权内路径。
