# D02-B04 复权因子验证报告

新表 `quant2_factor_verification_evidence`：一次验证绑定因子
版本+前因子版本+事件版本集+价格证据+cutoff+证据哈希，
append-only；未来修订不追溯旧 cutoff（新验证=新行）。

## 七维（独立结果，非单布尔）
convention / effective_date / event_mapping / numeric /
source_authenticity / historical_availability /
revision_completeness，各 PASS/FAIL/UNKNOWN。
三层范围：current_semantics（前四维）、current_visible
（+真实性）、historical_pit（七维全 PASS 才 PASS）。
当前匹配不升历史合格；formal_research_eligible 仅七维全
PASS，DB CHECK 约束同门禁兜底。

## 数值方法
交易所除权参考价辅助核：P_ref=(P_prev−D)/(1+R)，配股
P_ref=(P_prev−D+KQ)/(1+R+Q)；理论因子比=P_prev/P_ref 与
观测因子步进比对（默认容差相对 1e-6）。不无条件覆盖厂商
因子、不混理论/实际价、不以价格比反推冒充原始因子；
必需分量未知→UNKNOWN 不填零；方向错误→FAIL；单位错误
（每10股/每股混淆）数值 FAIL。复杂/未知情形 UNVERIFIED。

## 三样本隔离验证（2026-12-18 探针数据，隔离库）
| 样本 | 事件（巨潮） | 因子步进（新浪 hfq） | P_prev | 理论比 vs 观测比 | numeric |
|---|---|---|---|---|---|
| CN_SH:600519 | 2026-06-26 除息 10派280.2423，公告 2026-06-22 | 8.6771454752→8.8825126710（变动日=除权日） | 1212.1（06-25） | 相对差 3.9e-12 | PASS |
| CN_SZ:000001 | 2026-09-24 除息 10派2.49，公告 2026-09-17 | 150.7260378297→154.0324234715（变动日=除权日） | 11.6（09-23） | 相对差 2.7e-13 | PASS |
| CN_SZ:300750 | 2026-08-10 除息 10派14.11，公告 2026-08-04 | 1.9497770649→1.9568463393（变动日=除权日） | 388.07（08-07） | 相对差 2.34e-5 | FAIL（超容差） |

结论：600519/000001 当前语义 PASS（约定 CUMULATIVE、变动日
=除权日、事件对应、数值精确）；300750 数值偏差 2.34e-5
未决（隐含 D≈1.402 元/股 vs 公告 1.411，原因未证实，
不降标、不调容差掩盖）。三样本 source_authenticity=
UNKNOWN（二级聚合、无官方原件绑定）、historical_
availability=UNKNOWN（补采 first-observed，不能证明历史
时点可知）、revision_completeness=UNKNOWN（无修订完整性
证明）→ current_visible 与 historical_pit 均 BLOCKED/FAIL，
formal_research_eligible=false。FACTOR_HISTORICAL_PIT=BLOCKED，
正式研究与 Qlib/Chronos 消费继续阻断。
