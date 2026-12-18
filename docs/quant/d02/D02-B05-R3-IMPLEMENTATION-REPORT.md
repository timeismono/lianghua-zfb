# D02-B05-R3 实施报告（开发侧证据）

唯一整改项：公司行为逻辑身份错误合并。R2 已通过的完整
PIT 绑定、证据替代、历史时点隔离与数值容差机制全部保留，
未重构、未扩大功能范围、未放宽容差、未改历史 migration。

- R2 实现候选（锁定基线）：
  `64147dbf0815aedb26be5cf3690db32a48c05cc3`
- R2 验收锁定 HEAD：
  `c7f2353d4ef435a2643aef64a2531d5a0067b6e5`
- R3 实现候选：
  `6f66005ad628e056cc103b2b41f4a33ef9720a28`
- 迁移 head：`0024_quant2_d02b05_xsrc`（不变）
- 规则版本：`cross-source-v4`（v3/v2 为 legacy 只读校验；
  身份语义变更必须换版本，不得同版本静默改义）
- 验收脚本 LF SHA256：
  `d1d13a8e03beed3f49c6b29f3b49de9c822d9a74f9a11dbc4b27db25da539741`
  （LF 行尾，0 CRLF；必需节点 92）

## 根因

R2 `_corp_identity_keys()` 同时返回显式
`detail.logical_event_id`、`source_record_id` 与
`announcement_date + event_subtype` 三类键，
`_events_visible()` 对全部键做 union-find：两个携带不同
明确 `logical_event_id` 的独立事件，只要公告日期与子类型
相同即被合并为一个逻辑事件，最新版本选择使另一事件消失，
分红聚合失真。`ingest_corporate_actions()` 的判重/修订匹配
同样接受公告日期+子类型弱匹配。

## 身份策略（入库、PIT 查询、聚合一致）

1. 可信明确身份优先：非空字符串
   `detail.logical_event_id` 为唯一强身份；不同明确身份
   禁止自动合并，无论公告日期、子类型、除息日期或派生
   `source_record_id` 是否相同。
2. 无明确身份时以 B04 `source_record_id`（证券+锚点日期+
   子类型）为身份；仅当恰有一个明确身份携带该
   `source_record_id` 时，未标识版本才归入该明确身份
   （身份被获知前采集的旧版本）。
3. 相同公告日期、事件类型、子类型（弱键）不再作为修订
   关系的充分证明，永不参与合并；仅用于歧义检测。
4. 无可靠身份且无法证明修订关系时保持独立记录并标记
   身份不确定（入库 `detail.identity_uncertainty`，查询侧
   按 cutoff 可见行动态判定），不任意选择最新记录，
   不授予 VERIFIED（差异类 `UNRESOLVED`，结果
   `UNRESOLVED`，歧义对手方记录全部绑定进证据 manifest）。
5. 防弱桥：未标识行与两个以上明确身份共享
   `source_record_id` 时独立成组，标记
   `UNIDENTIFIED_BRIDGE_BETWEEN_EXPLICIT_IDS`，不得间接
   连接不同明确身份。
6. 弱键歧义：不同身份组共享公告日期+子类型且至少一组
   无明确身份时，相关组标记 `WEAK_IDENTITY_AMBIGUITY`；
   全部为明确身份的组已被证明互不相同，保持确定。
   不确定仅在触及所查除息日期时阻断该次比较。
7. 已通过的 A→B→A 真实修订、取消修订与历史 cutoff
   测试保留；修订测试按任务书补明确事件身份
   `evt-600519-2025-annual` 作为可审计修订依据。
8. 入库时存在但无效的 `logical_event_id`（空/空白/
   非字符串）直接拒绝，不静默降级为弱匹配。

## 修改范围

- `cross_source_service._corp_identity_keys()`：只返回强
  身份键；新增 `_corp_explicit_id()` / `_corp_weak_key()`
  （弱键仅供歧义检测）。
- `cross_source_service._events_visible()`：显式分组优先，
  删除 union-find；身份不确定判定与证明记录返回。
- `cross_source_service.compare_corporate_actions()`：消费
  身份不确定状态（`UNRESOLVED` 类、证明绑定、证据详情
  `identity_uncertainty`），不改变数值/容差/独立性机制。
- `corporate_action_service.ingest_corporate_actions()`：
  判重/版本/修订匹配与查询侧同一策略；身份不确定落
  `detail`。
- 验收脚本必需节点 86 → 92，manifest 必备清单加入 R3
  测试文件；三处脚本节点一致性测试同步枚举 R3 文件。

## 门禁

`WINDOWS_PREFLIGHT=NOT_RUN`、`DOCKER=NOT_RUN`、
`OWNER_ACCEPTANCE=BLOCKED`、
`CROSS_SOURCE_VERIFIED_GATE=BLOCKED`、
`FORMAL_RESEARCH_GATE=BLOCKED`、实盘交易能力阻断。
真实 VERIFIED 样本仍为 0，未制造样本，未扩大采集，
未操作业务库。未封存 B05、未进入 B06、未合并 main。
不宣称所有者本地 Windows Docker 验收通过。
