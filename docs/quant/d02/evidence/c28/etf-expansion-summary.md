# C28 ETF 扩样探针摘要

日期：2026-12-27。PC 出口 one-off 容器（lianghua-s023-api:latest，
无 DB、运行 api 未动、业务库未写、避让 21:10 NAV 批次），
AKShare 1.20.81 个人研究授权，2026-12-27T10:52:57Z–10:53:09Z，
间隔 ≥4s，失败停源、限流全停、不重试不绕限流（不换出口）。
available_at=观察时间 FIRST_OBSERVED，不倒填。证据只存
计数/哈希/分类，不转载完整行情。

主体：510500（C19 东财限流未完成，补完）+ 511010（债券 ETF
层）+ 513100（跨境 ETF 层），窗口 2026-09-01→2026-12-26。

| 调用 | 结果 |
|---|---|
| sina_etf_510500 | OK 3348 行（2013-03-15→2026-12-25） |
| sina_etf_511010 | OK 3335 行（2013-04-09→2026-12-25） |
| sina_etf_513100 | OK 3259 行（2013-07-31→2026-12-25） |
| em_etf_510500 | **BLOCKED Push2RateLimitError**（PC 出口 IP 临时限流） |
| em_etf_511010 / 513100 | SKIPPED_SOURCE_STOPPED（限流停源，未调用） |

新浪窗口内三只各 78 行（2026-09-01→2026-12-25）、重复日期 0、
OHLC 合理性违例 0；列含 amount/postVol/postAmt（单位未声明，
恒 UNKNOWN 不参与比较）。510500 行数与 C19 新浪观察一致
（3348，末日同为 2026-12-25，周末无新交易日）。

东财首调即限流，本轮无逐格对账可做：批次汇总
`summarize_etf_multi_subject_sample` 三主体全 MISSING_PAIR →
**UNRESOLVED**（blocker SUBJECT_PAIR_MISSING），不以新浪单源
观察冒充跨源一致。verified_count=0、formal=false。
东财补探：冷却 41 分钟后（2026-12-27T11:35:01Z，期间无
push2 调用）单次重探 510500 仍 Push2RateLimitError，余两只
未调用，本轮不再重试、不换出口。PC 出口 push2 处于延长
限流期；批次维持 UNRESOLVED。
