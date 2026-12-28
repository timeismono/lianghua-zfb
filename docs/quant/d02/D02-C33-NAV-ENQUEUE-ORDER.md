# C33 净值续填顺序变更（货币型/后端收费排队尾）

日期：2026-12-28。分支 feature/d02-b-c02-authoritative-calendar，
基线 622cd4d（C32，Docker 节点 445 待验收归档，本轮全量验收
一并覆盖），main a0da1a2 不合并，formal_use_allowed=false
全域不变，VERIFIED 仍 0，门禁不变。

## 1. 所有者批准与动因

所有者 2026-12-28 批准：enqueue 续填时货币型（fund_type 含
「货币」）+ 后端收费名称（name 含「后端」）排队尾，其余代码
序；不排除，已耗尽/停闩/200 上限/开关不变；持仓 P1 优先保持。

动因：这两类正是 C25 实测的无净值页失败主体（货币基金东财页
无 Data_netWorthTrend、后端份额返回 HTML）。按纯代码序续填时
它们散布在队列前段，逐日占用 200 额度中的失败名额（虽已 1 次
耗尽，仍挤占当晚成功名额）；排队尾后普通基金先行，覆盖速度
提升，deferred 基金在普通基金续填完后照常入队采集。

## 2. 实现

`backend/scripts/nav_batch_controlled.py`：

- 纯函数 `is_deferred_enqueue(name, fund_type)`：fund_type 含
  「货币」或 name 含「后端」；NULL/空字段为普通基金（不因缺失
  降级）；子串规则严格按字段（name 含「货币」不算、fund_type
  含「后端」不算）。
- 纯函数 `order_enqueue_candidates(rows, p1_codes)`：三组排序
  ——P1（持仓）最前（deferred 的 P1 不降级，P1 优先不变）、
  普通基金次之、deferred 最后；组内代码序。返回全量有序表，
  调用方按 limit 切片：limit 紧时优先普通基金，limit 足够时
  deferred 照常入选（不排除）。
- `cmd_enqueue` 改查 (code, name, fund_type) 后走纯函数；跳过
  口径不变（已入队/done、已有净值行、默认跳过已耗尽，
  --include-failed 才重排）。返回新增 selected_p1 /
  selected_deferred / deferred_candidates 构成字段；
  remaining_unqueued 口径不变（= 未被本次续填选中的全部候选，
  含 deferred），构成变化如实单列不藏进总数。
- 队列服务 `nav_batch_service.enqueue` 未改：按 priority 稳定
  排序，P3 内保持入队顺序，deferred 尾置在真实队列成立；
  已耗尽 1 次、停闩、每日 200、开关语义全部不变。

## 3. 测试

新测试 `test_quant2_c33_nav_enqueue_order.py` 7 节点：货币型
后置、后端名后置+NULL 字段普通+字段严格性、普通代码序+
deferred 组内代码序、P1 最前（deferred/晚代码不降级）、
deferred 不排除（limit 足够全入选/紧时普通优先）、cmd_enqueue
集成构成与 remaining_unqueued 口径+真实队列顺序、已耗尽默认
跳过不变+--include-failed 重排到 deferred 队尾。Docker 必测集
445→452，验收脚本/计数断言全同步（5 处 exactly 452 +
rehearsal EXPECTED_NODES 452）。

## 4. PC 验收与部署

见归档提交（候选 SHA / W1 / Docker 452 节点结果 / JUnit
哈希 / 部署核验）。验收在独立 clone 进行，避业务 Compose
目录，不写业务库。部署只同步批次运行脚本来源并核开关全关，
不重启业务 db，不手动跑 21:10 批次（cron 自动）。

## 5. 门禁与下一步

门禁不变：DATA_EVIDENCE/HISTORICAL_PIT/FUND_POLICY=PARTIAL，
AUTHORITATIVE_CALENDAR=UNKNOWN，CROSS_SOURCE_VERIFIED/
FORMAL_RESEARCH/A03_ML/live BLOCKED；VERIFIED 0、formal
false、开关 23 全关（批次 one-off 除外）。available_at 不
倒填，不绕限流。C03–C09 数据补齐继续；四市场
formalization、0033（与本轮 C33 编号无关，仍暂缓）、CSI/CNI
许可等既有待决不变。
