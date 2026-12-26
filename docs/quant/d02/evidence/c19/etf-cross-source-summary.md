# C19 ETF 跨源小样本证据摘要

观察：2026-12-26T13:14:42Z–13:15:09Z（VM 出口，AKShare
1.20.81）。协议：东财 fund_etf_hist_em 1 次（510300，窗口
2026-09-01→2026-12-26，adjust=""）+ 新浪 fund_etf_hist_sina
3 次（sh510300/sz159915/sh510500），间隔 ≥3.5s，失败即停
不重试。available_at=观察时间（FIRST_OBSERVED），不倒填。
本目录只存计数/哈希/分类，不转载完整上游行情。

结果：

- 东财 VM 出口：**限流**（Push2RateLimitError），未重试。
- 东财 PC 出口（NAV 批次结束后 one-off 容器，无 DB）：
  510300/159915 OK（各 78 行），510500 限流失败即停。
- 逐格对账 60 共同日×2 只：OHLC 480 格全 EXACT、
  零冲突零缺失，PENDING_VERIFICATION，VERIFIED=0。
- 新浪：3/3 OK。510300 3545 行（2012-05-28→2026-12-25）、
  159915 3653 行（2011-12-09→2026-12-25）、510500 3348 行
  （2013-03-15→2026-12-25），末日均为 2026-12-25。

量纲核实（未核实，如实 UNKNOWN）：AKShare 1.20.81 两接口
docstring 与源码均无量/额单位声明。新浪/东财量比恒 ≈100.00000（东财手样、新浪份样）；
东财额/（新浪量×收盘）0.95–1.03（元量级）。量级相容永不
自动升级：两源 volume/amount 单位恒 UNKNOWN，量额不参与
比较，记 UNRESOLVED。

复权口径：东财 adjust="" 为不复权（接口参数声明 NONE）；
新浪 klc 口径未证，恒 UNKNOWN，永不标 NONE。两口径 unlike，
对账 agreement 上限 PENDING_VERIFICATION 并记 blocker
ADJUSTMENT_BASIS_UNVERIFIED。

判定：独立性 UNKNOWN（双聚合转载链未证）、授权双
UNVERIFIED、修订政策 UNKNOWN，VERIFIED=0，
formal_use_allowed=false。原始响应 CSV SHA256 见
etf-cross-source-result.json calls[]。
