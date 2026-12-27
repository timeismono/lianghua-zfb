# C29 净值第二源扩样探针摘要

日期：2026-12-27。PC 出口 one-off 容器（lianghua-s023-api:latest，
无 DB、运行 api 未动、业务库未写、避让 21:10 NAV 批次），
已知 C03/C24 接口，2026-12-27T12:11:47Z–12:12:31Z，
间隔 ≥4s、无重试、429 全停（未触发）。available_at=观察时间
FIRST_OBSERVED，不倒填。证据只存计数/哈希/分类，不转载
完整净值序列。探针脚本 scp 传 PC 哈希一致
（ad2bdc33…）后执行；结果 JSON 经 SSH base64 回传
（scp 下载用户名解析失败保留，与 C28 同类）。

主体：易方达新 3 只 110005/110009/110013（身份以东财
fS_name 核实：易方达积极成长混合A/价值精选混合A/科翔混合A）
+ 睿远 008969 扩窗/008970 新份额（睿远均衡价值三年持有
混合A/C）+ 南方 160119 单次重试（C03 BLOCKED 后 3 日，
不 seed、不反复重试）。

| 主体 | 东财 vs 管理人官网 | 结果 |
|---|---|---|
| 110005 | 共同 60 日 2026-09-28→2026-12-25，单位 60 EXACT、累计 60 EXACT | RECONCILED_PENDING |
| 110009 | 同窗，单位 59 EXACT+1 WITHIN_TOLERANCE（浮点表示差 1E-16）、累计 60 EXACT | RECONCILED_PENDING |
| 110013 | 同窗，单位 60 EXACT、累计 60 EXACT | RECONCILED_PENDING |
| 008969/008970 | 睿远官网接口 HTTP 200 但返回 `{"message":"请求来源非法！"}`（35 字节） | **BLOCKED**（不伪造 Referer 绕来源校验，未重试） |
| 160119 | 南方官网历史下载 HTTP 200、OLE2 XLS 魔数，但仍恰 **4096 字节截断**（与 C03 一致） | **BLOCKED**（无成功观察，仍不 seed） |

合计新对账 360 格（单位 179 EXACT+1 WITHIN_TOLERANCE、
累计 180 EXACT、0 CONFLICT）。批次汇总
`summarize_nav_multi_fund_sample` 六主体三缺对 →
**UNRESOLVED**（blocker SUBJECT_PAIR_MISSING），不以易方达
三只一致冒充批次一致。verified_count=0、formal=false。
东财转载生产链未证、授权 UNVERIFIED、修订 UNKNOWN、
独立性 UNKNOWN 不变；数值一致仅 PENDING_VERIFICATION。
