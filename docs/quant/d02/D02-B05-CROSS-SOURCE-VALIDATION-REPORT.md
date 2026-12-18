# D02-B05 交叉验证报告（真实小样本，2026-12-18 探针值隔离验证）

样本 CN_SH:600519、CN_SZ:000001、CN_SZ:300750。探针低频受控
（AKShare retries=1、间隔 2s）；隔离库以探针真实值落库后运行 B05
比较，证据 append-only。未新增上游调用，未扩容。

| 比较 | 结果 | 差异分类 | 关键数值 |
|---|---|---|---|
| 600519 新浪 vs 腾讯未复权日线 2026-12-18 | UNRESOLVED | MISSING_DATA、SOURCE_INDEPENDENCE_UNKNOWN | 腾讯 proxy.finance.qq.com 读超时（3 样本均超时），无腾讯记录可比；新浪收 1516.44 |
| 600519 巨潮 vs 新浪分红 ex 2026-06-26 | PENDING_VERIFICATION | ROUNDING_DIFFERENCE、SOURCE_INDEPENDENCE_UNKNOWN | 每10股 280.2423 vs 280.242；每股差 0.00003 ≤ 舍入界 0.00005（精度证据） |
| 600519 巨潮 vs 新浪分红 ex 2026-12-18 | UNRESOLVED | MISSING_DATA、SOURCE_LAG、SOURCE_INDEPENDENCE_UNKNOWN | 新浪 10派256.0 已实施；巨潮视图最新仍 2026-06-26（供应商滞后复现 B04 发现） |
| 300750 巨潮 vs 新浪分红 ex 2026-04-22 | CONFLICTED | EVENT_GRANULARITY_MISMATCH、NUMERIC_CONFLICT、SOURCE_INDEPENDENCE_UNKNOWN | 巨潮年度 21.78+特别 47.79=69.57/10股；新浪仅 21.78 单行；每股差 4.779 |
| 300750 新浪因子 vs BaoStock ex 2026-08-10 | UNRESOLVED | MISSING_DATA、SOURCE_INDEPENDENCE_UNKNOWN | BaoStock 登录 10002007 连接重置，无第二因子源 |

## 重点问题逐项

- **茅台分红舍入**：已分类 ROUNDING_DIFFERENCE（有精度证据），
  非冲突；但独立性 UNKNOWN，不升级为已验证。
- **供应商更新滞后**：巨潮滞后新浪约半年（600519），分类
  SOURCE_LAG+MISSING_DATA，保持 UNRESOLVED，不以新浪单方为准。
- **宁德时代粒度**：年度+特别分红巨潮分列、新浪未单列特别分红，
  聚合后数值冲突，CONFLICTED 隔离。
- **宁德时代因子异常**：B04 七维 numeric FAIL（相对差 2.34e-5，
  容差 1e-6 未放宽）在 B05 回归样本中保持；无新证据不解除。
- **新浪/腾讯未复权行情**：腾讯超时 BLOCKED，无法比较；不以
  新浪单源冒充交叉验证。000001/300750 新浪行情探针成功
  （2026-12-18 收 11.70 / 205.30），腾讯同样超时。
- **东方财富**：push2 明确限流（上游提示等待、勿重复调用），
  单次探针后停止，未重试、未绕过；可用性 BLOCKED。
- **BaoStock**：单次低频登录探针仍 10002007 连接重置，未恢复；
  失败证据保留，不轰炸重试。
- **其他候选源**：Tushare 无 token/积分，授权 BLOCKED，仅登记
  谱系候选，未采集、未假设可用。

## 门禁含义

CROSS_SOURCE_ENGINE_GATE=工程通过（机制+测试）；CROSS_SOURCE_
VERIFIED_GATE=BLOCKED（无独立源对、无 VERIFIED 真实结论）。
工程机制通过与真实数据通过分别管理，不互相替代。
