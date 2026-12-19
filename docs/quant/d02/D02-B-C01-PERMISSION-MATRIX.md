# D02-B-C01 权限矩阵

operator 白名单 = B05（cross_source_operator_usernames）与 B06（quality_operator_usernames）并集；空并集无人可写（fail-closed）。require_operator 依赖先 CSRF 后查白名单。

| 入口类 | 登录 | CSRF | operator | 开关 | 正式门禁 | 结果 |
|---|---|---|---|---|---|---|
| 研究写（screener run/compare、stability/validation run、factor research/ablation/create experiment、quant job/backtest create、benchmark import、screener config create） | 必须 | 必须 | 必须 | 必须 | 必须 | 当前恒 403 FORMAL_RESEARCH_BLOCKED（benchmark import 为治理写，operator 通过后按原校验） |
| 治理写 B01–B04 及 data/foundation/index/etf/stock/corporate_action/news/calendar sync/ingest/collect/verify/mapping/enqueue 等 | 必须 | 必须 | 必须 | 按原开关 | 不适用（非正式研究） | operator 通过后按原业务校验 |
| calendar review | 必须 | 必须 | reviewer 白名单（更严，保留） | 按原开关 | 不适用 | 不变 |
| B05 cross-source / B06 quality governance 写 | 必须 | 必须 | 各自白名单（保留） | 按原开关 | 不适用 | 不变 |
| 普通只读/原始浏览/质量诊断/历史档案元数据 | 必须 | 不适用 | 不要求 | 按原开关 | gate 标记 | 200，formal_research_eligible=false |
| 个人持仓/账务/普通浏览（/funds、/portfolio、/accounts） | 必须 | 写操作按原规则 | 不要求 | 不适用 | 不适用 | 不变 |
| 后台 quant_scheduler.run_once | 系统 | — | — | QUANT_ENABLED | 必须 | no-op 返回 None，job 保持 pending，worker 不调用 |

管理员身份、客户端 eligible 参数、开关全开均不能绕过正式门禁（反例 11/13 覆盖）。普通用户治理写被拒（反例 12 覆盖 B01–B04、data sync、screener、factor 写入口）。
