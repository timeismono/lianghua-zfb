# D02-B05-R1 根因报告

基线：B04 已验收 `fabb79d277242813e16f20842aaaa843beacdc1c`
（tag `d02-b04-final`）；B05 候选
`5f31e66ade43db23052f8b61de2a554082c09e29`，验收锁定 HEAD
`e299e2bbedcfe94ac58090275eaf29edcba9cfd9`（开工前 fetch 核实
远程与本地一致，未覆盖任何新提交）。
R1 实现候选：`01a49dc35fc9e6798004720f55cdb1dc5f3e8b64`。
迁移 head 不变：`0024_quant2_d02b05_xsrc`（未重写历史 migration，
未新增 migration；整改全部在服务层校验与测试/脚本层完成）。

## 1. 全量回归唯一失败根因

`test_b02_api_default_off_and_auth` 在 B05 候选与 B04 基线
（独立 worktree `fabb79d`）同条件复现，原始日志见证据包
`repro-b05-e299e2b.txt` / `repro-b04-fabb79d.txt`：
2026-12-18T16:24Z（Asia/Shanghai 2026-12-19 00:24）运行，
断言 `status == "UNKNOWN"` 实得 `"MISSING"`。

根因：映射注册 `valid_from` 按 Asia/Shanghai 业务日期推导
（`observed_at.astimezone(SHANGHAI).date()`），而测试用
`datetime.now(UTC).date()` 作为 `query_date`。上海 00:00–08:00
窗口内业务日期比 UTC 日期大一天，刚注册的映射对 UTC 日期
查询尚不可见，返回 MISSING。这不是 B05 引入的回归，而是
B02 以来一直存在的日期边界缺陷，仅在该时段运行才暴露。

修复（未改预期、未跳过、未靠调整运行时间）：

- `etf_routes._now()` 成为服务端时钟单一注入点，注册
  `observed_at` 永远来自服务端，客户端不能倒签证据；
  测试 monkeypatch 固定在失败窗口内
  （2026-12-18T16:30Z = 上海 2026-12-19 00:30）。
- `etf_foundation_service.business_date()` 作为上海业务日期
  唯一推导来源，naive datetime 直接拒绝。
- 测试显式给出业务日期 `query_date` 与 PIT cutoff。
- 新增上海跨日（15:59:59Z/16:00:00Z）、UTC 跨日不移动业务
  日期、naive 拒绝、历史查询（valid_from 前 MISSING、
  当日 UNKNOWN、cutoff 严格边界）测试。
- 原 519 个全量节点全部保留（节点清单 diff 为空），R1 新增
  24 节点，全量 543。

## 2. 数值精度根因

`_decimal_places()` 用 `Decimal.normalize()` 后的小数位数
推断供应商精度：`10.00` normalize 为 `1E+1`，推断 0 位小数，
舍入界 0.5，于是 10.00 与 10.40 被判 ROUNDING，绕过 0.01 元
价格容差。存储值的小数位数（DB Numeric scale 填充、尾零
剥离）不构成精度证据。

同时 WITHIN_TOLERANCE 的非零差异不产生任何差异类，最终落入
`EXACT_MATCH`，非零差异被归类为精确匹配。

## 3. 因子阶跃根因

前序日期未校验严格早于当前日期（相等时比率恒为 1 可假
验证）；前序版本冲突被丢弃；前序与当前口径（convention/
base）未逐源证明可比；中间阶跃可藏进比率；历史 PIT 只查
当前记录 A 级；证据只绑定当前两条记录，前序记录 ID/版本/
哈希/available_at 未绑定；B04 七维 FAIL 不阻断 B05 VERIFIED。

## 4. PIT 替代与治理根因

supersedes 关系写入时不校验、读取时只看 available_at，
伪造/错配/未来替代行可改变过去状态；治理可选任意
record_id（包括未来记录），observed_at 可倒签，prev 链用
`observed + 1s` 时间偏移容忍；冲突列表与覆盖率按存储状态
统计，已替代冲突仍计为当前冲突、已替代 VERIFIED 仍计入
覆盖，历史审计与当前状态混算。

## 5. 独立性与口径根因

独立性正向证明可由跨领域谱系授予（any-domain fallback）；
同刻冲突谱系任意取一条；谱系可倒签注册改写历史判断；
证据哈希未绑定谱系版本/详情/替代关系；前复权对前复权
可进入不复权比较；公司行为币种、事件状态、组成成分
（送股/转增/拆股）、配股成分未检查，配股差异可藏在
现金一致之后；同刻公司行为版本冲突未检出。

## 6. 验收基础设施根因

验收脚本 manifest 引用不存在的
`test_quant2_d02b05_r3_frozen_integrity.py`，所有者 PC
preflight 必然失败；契约测试对 CREATE DATABASE 模板
跳过真实执行。
