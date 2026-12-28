# C33 净值续填顺序变更（货币型/后端收费排队尾）

日期：2026-12-28。分支 feature/d02-b-c02-authoritative-calendar，
基线 622cd4d（C32，Docker 445 已并行验收归档 174d2ff，
本轮 452 全量一并覆盖），main a0da1a2 不合并，formal_use_allowed=false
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

## 4. PC 验收与部署（2026-12-28 上午完成）

候选 6548f44298f50825aa0e6c48e3c241a6d78ab970，PC 独立
clone C:\Users\Public\lianghua-c33-20261228（业务 Compose
目录未 checkout）。W1 entry PASS（selftest 34/34、static
52、preflight manifest 9e619c8f…），Docker 全量 **452
passed**（417.83s，JUnit 452/0/0/0，junit_sha256
34c08d11…），D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS。本地 C33+C25 14 passed、
节点计数契约 5 passed、nav_batch 4 passed。

部署（开关全关，详见 evidence/c33-deploy/EXECUTION-RECORD）：
今晚批次实际代码为挂载 runner（run-navsync.ps1 ro 挂载
pfm-nav-sync-20261225）+ 三文件 compose one-off api 容器；
override 改指 C33 clone（备份保留）、api 重建
5a84e383…、api/frontend 重建、db 容器 id 不变未重启、
health 200、quant2 404、运行 api 23 开关全 false、4 白名单
空；挂载 runner 同步至候选 LF 哈希 6bf8e68c…（旧 C25 版
备份 .bak-20261228-c33），与镜像内 runner 一致。只读 status：
queue 39、done 376、failed 124、paused false、NAV 376 只/
1,095,875 行不变。未手动跑今晚批次（21:10 cron 自动）。

今晚续填预估（只读同口径）：候选 30,415 只、deferred
1,049 只、P1 候选 0；续填 500 头段 000720→001518
deferred 0；今晚 200 = 旧队列 39 + 新段 161
（000720→001021，deferred 0）。

## 5. 门禁与下一步

门禁不变：DATA_EVIDENCE/HISTORICAL_PIT/FUND_POLICY=PARTIAL，
AUTHORITATIVE_CALENDAR=UNKNOWN，CROSS_SOURCE_VERIFIED/
FORMAL_RESEARCH/A03_ML/live BLOCKED；VERIFIED 0、formal
false、开关 23 全关（批次 one-off 除外）。available_at 不
倒填，不绕限流。C03–C09 数据补齐继续；四市场
formalization、0033（与本轮 C33 编号无关，仍暂缓）、CSI/CNI
许可等既有待决不变。
