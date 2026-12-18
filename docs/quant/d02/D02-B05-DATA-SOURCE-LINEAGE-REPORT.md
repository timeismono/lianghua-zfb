# D02-B05 数据源谱系与独立性报告

## 谱系目录（9 条接口级记录，seed 后为 append-only 版本）

| provider_id | upstream | 域 | 接口 | 角色 | 授权 | 单位/口径 | 独立性 |
|---|---|---|---|---|---|---|---|
| akshare_sina | sina | STOCK_DAILY | stock_zh_a_hist_sina | AGGREGATOR | UNVERIFIED | CNY/股/元，未复权 | UNKNOWN |
| akshare_tx | tencent | STOCK_DAILY | stock_zh_a_hist_tx | AGGREGATOR | UNVERIFIED | 价格 CNY，量额 UNKNOWN | UNKNOWN |
| akshare_em | eastmoney | STOCK_DAILY | stock_zh_a_hist_em | AGGREGATOR | UNVERIFIED | 量额 UNKNOWN | UNKNOWN |
| baostock | baostock | STOCK_DAILY | query_history_k_data_plus | AGGREGATOR | UNVERIFIED | 量额 UNKNOWN | UNKNOWN |
| akshare_sina_factor | sina | ADJUST_FACTOR | stock_zh_a_hist_sina:adjust=hfq-factor | AGGREGATOR | UNVERIFIED | CUMULATIVE 后复权因子 | UNKNOWN |
| akshare_cninfo_dividend | cninfo | CORPORATE_ACTION | stock_dividend_cninfo | AGGREGATOR（二级视图，非官方原件） | UNVERIFIED | 每10股；实施公告日语义 | UNKNOWN |
| akshare_sina_dividend | sina | CORPORATE_ACTION | stock_history_dividend_detail | AGGREGATOR | UNVERIFIED | 每10股；公告阶段未标明 | UNKNOWN |
| akshare_em_fhps | eastmoney | CORPORATE_ACTION | stock_fhps_detail_em | AGGREGATOR | UNVERIFIED | 每10股 | UNKNOWN |
| tushare | tushare | STOCK_DAILY | daily | AGGREGATOR | BLOCKED（无 token/积分） | 量额 UNKNOWN | UNKNOWN |

每条记录含 supported_markets/security_types/fields、time_precision、
update_frequency、revision_policy、semantic_basis、units、source_ref
与 observed_at/available_at（seed 时 first-observed，B 级）。

## 独立性判定（实测，隔离库）

- akshare_sina（行情） vs akshare_sina_factor（因子）：同 upstream
  sina → **SAME_UPSTREAM**，源数 2、独立源数 1。不同接口/不同域
  不构成独立。
- akshare_sina vs akshare_tx：上游名不同但无独立性证据 →
  **UNKNOWN**，独立源数 NULL。不同品牌名不自动证明数据生产独立。
- akshare_cninfo_dividend vs akshare_sina_dividend：同理 UNKNOWN。
- 仅当双方谱系均登记 `INDEPENDENT_EVIDENCED` 且带证据引用、且
  上游不同，才计独立源数 2（工程测试以合成谱系验证；真实源
  目前无一满足）。

结论：SOURCE_INDEPENDENCE_GATE=UNKNOWN。真实小样本中没有任何一对
源达到可验证独立，因此没有任何 VERIFIED_CURRENT/
VERIFIED_HISTORICAL_PIT 真实结论；数值一致至多 PENDING_VERIFICATION。
这不是工程失败，而是证据现状的如实记录。
