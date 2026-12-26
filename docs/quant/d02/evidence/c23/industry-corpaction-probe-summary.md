# C23 探针摘要（申万二级/三级 + 公司行为分红）

PC 出口 one-off 容器（镜像 lianghua-c22-api:81482e9，无 DB、
运行 api 未重启），AKShare 1.20.81，2026-12-26T16:58:29Z–
16:58:42Z，间隔 ≥4s、失败即停不重试、不绕限流/验证码。
available_at=观察时间 FIRST_OBSERVED，不倒填。原始结果
`industry-corpaction-probe-result.json`，脚本 `probe_c23.py`。

| 调用 | 结果 |
|---|---|
| `index_second_info_sw` | **0 行空返回**（列结构正常）BLOCKED_EMPTY，未重试 |
| `index_third_info_sw` | **0 行空返回** BLOCKED_EMPTY，未重试 |
| `stock_dividend_cninfo(600519)` | OK 31 行，最新实施公告 2026-06-22、除权 2026-06-26、10派280.2423 |
| `stock_history_dividend_detail(600519,分红)` | OK 32 行（降序，尾样本为 2002–2006 旧行） |

结论：申万二级/三级分类经 AKShare 此接口当前不可得（一级
31 行业 C22 OK 不受影响），二级成份/指数探针无从执行，
分类层级与 PIT 历史继续 UNKNOWN，不以空返回冒充「无二级
行业」。分红两视图均可达但为聚合二级视图（巨潮视图非
公告原件、新浪公告阶段未声明），行数 31 vs 32 口径差异
未对账、不升 VERIFIED；公司行为原件（公告 PDF）仍缺。
探针数据未入库、未扩大采集、新源正式准入未批准。
