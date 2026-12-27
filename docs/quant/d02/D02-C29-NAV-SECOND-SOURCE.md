# C29 净值第二源扩样报告

日期：2026-12-27。分支 feature/d02-b-c02-authoritative-calendar，
基线 0d67f0f（C28 归档，Docker 417，lineage 23，
NAV 262 只/773175 行，今晚 21:10 批次），main a0da1a2
不合并，formal_use_allowed=false 全域不变，VERIFIED 仍 0。
本轮无新 seed 批准，业务库未写，只备材料。

## 1. 选型

二选一：公司行为原件 / 净值第二源扩样。选净值扩样：
公司行为原件准入路径（原件下载/哈希/异人评审）仍是
C24 §4.2 待所有者裁决项，未裁决前不擅自下载登记原件；
净值第二源接口已知（C03/C24）、谱系已登记（C24 seed
东财/易方达/睿远），可在授权内低频扩样，且此前净值
对账只有探针脚本、无工程函数，是真实工程缺口。

## 2. 工程实现：净值对账纯函数

`compare_fund_nav_sample` + `summarize_nav_multi_fund_sample`
（cross_source_service，纯函数无 DB）：

- 对源锁定 eastmoney_fund_nav vs 注册管理人官网源
  （efunds/foresightfund/nffund_official_nav），非注册对
  fail-closed；单位/累计净值逐格 EXACT（diff=0 唯一）/
  WITHIN_TOLERANCE（≤0.00005，4 位净值量子之半；东财
  浮点表示差如 3.9878999999999998 vs 3.9879 恒非 EXACT）/
  CONFLICT/MISSING； present 非正/非有限净值、重复
  nav_date、坏容差全部 ValueError。任一冲突→CONFLICTED，
  任一缺失（含累计缺失，blocker ACC_NAV_MISSING）或空
  →UNRESOLVED，否则上限 PENDING_VERIFICATION；声称
  INDEPENDENT_EVIDENCED 也不升 VERIFIED。blockers 恒含
  AUTHORIZATION_UNVERIFIED/REVISION_POLICY_UNKNOWN
  （+独立性未证时 INDEPENDENCE_UNKNOWN）。
- 批次汇总：任一主体 CONFLICTED→CONFLICTED；任一主体
  缺对（源 BLOCKED）/UNRESOLVED→UNRESOLVED（缺主体显式
  missing_subjects+SUBJECT_PAIR_MISSING，不丢弃冒充批次
  一致）；全主体 PENDING→PENDING 上限。伪造 VERIFIED/
  verified_count/formal、意外/重复/畸形主体、非注册对、
  非 FUND_NAV、未知状态全部 ValueError。verified_count
  恒 0、formal 恒 false，净值格计数汇总。

新测试 `test_quant2_c29_nav_second_source.py` 7 节点
（全一致上限 PENDING+声称独立不升、浮点表示差非 EXACT、
冲突/缺日/缺累计/空、批次 BLOCKED 主体不丢弃+混合管理人
全一致 PENDING+冲突不被掩盖、伪造 VERIFIED 拒绝、输入
契约 fail-closed、目录 26 不变南方仍 BLOCKED 标注）。
Docker 必测集 417→424，验收脚本/计数断言全同步
（5 处 exactly 424 + rehearsal EXPECTED_NODES 424）。
本地无 pytest 环境，py_compile + stub 冒烟通过，
正式证据以 PC Docker 为准（§5）。既存 300750 FAIL
保留不删不弱化。

## 3. 低频探针（易方达扩样 360 格，睿远/南方 BLOCKED）

PC 出口 one-off 容器（lianghua-s023-api:latest，无 DB、
运行 api 未动、业务库未写、避让 21:10 NAV 批次），
已知 C03/C24 接口，2026-12-27T12:11:47Z–12:12:31Z，
间隔 ≥4s、无重试、429 全停未触发。available_at=观察
时间 FIRST_OBSERVED，不倒填。证据 `evidence/c29/`
（JSON+summary+probe+SHA256SUMS，只存计数/哈希/分类）。
探针脚本 scp 传 PC 哈希一致（ad2bdc33…）后执行；
结果回传 scp 下载用户名解析失败保留，改 SSH base64。

- 易方达新 3 只（身份 fS_name 核实）：110005 易方达
  积极成长混合A、110009 价值精选混合A、110013 科翔
  混合A。共同 60 日（2026-09-28→2026-12-25）逐格：
  单位 179 EXACT + 1 WITHIN_TOLERANCE（110009 浮点
  表示差 1E-16）+ 0 CONFLICT；累计 180/180 EXACT。
  合计 360 格。与 C24 三只合计易方达域 6 只×60 日
  720 格 0 冲突（仍 PENDING，非 VERIFIED）。
- 睿远 008969 扩窗 + 008970 新份额（身份核实：睿远
  均衡价值三年持有混合A/C）：官网接口 HTTP 200 返回
  `{"message":"请求来源非法！"}`（35 字节，C03 时可达）。
  来源校验不伪造 Referer 绕过、未重试，**BLOCKED**
  保留；C03 的 008969 约 20 日样本结论不变。
- 南方 160119 单次重试（C03 BLOCKED 后 3 日）：官网
  历史下载 HTTP 200、OLE2 XLS 魔数，仍恰 4096 字节
  截断、不可解析，**BLOCKED** 保留。南方仍无成功
  观察，谱系不 seed（目录仅登记），不因重试冒充证据。

批次汇总六主体三缺对 → **UNRESOLVED**，不以易方达
三只一致冒充批次一致。探针数据未入库、未扩大采集；
目录 payload 未改（南方 BLOCKED 标注经测试锁定）。

## 4. VERIFIED 判定与门禁

**VERIFIED 仍 0。** 缺口未齐：①东财转载生产链未证，
全等不证独立生产；②授权 UNVERIFIED（东财/易方达/
睿远/南方条款未核）；③修订政策 UNKNOWN；④睿远接口
来源校验 BLOCKED、南方下载截断 BLOCKED，均无新样本；
⑤公司行为原件仍缺（待准入路径裁决）。CROSS_SOURCE_
VERIFIED 维持 BLOCKED，AUTHORITATIVE_CALENDAR=UNKNOWN、
正式研究/A03/live BLOCKED 不变，formal 恒 false、
权重 0。谱系目录 26 不变、业务库 23 不变。23 开关
全关，运行 api 未重启。

## 5. 待所有者裁决（不自授）

1. 公司行为公告原件准入路径（C24 遗留；原件下载/
   哈希/异人评审，本轮未擅自做）。
2. 睿远官网接口来源校验后的合规路径（官网页面内
   正常浏览路径核查 vs 接受 BLOCKED）；南方净值
   下载截断的合规替代路径或接受长期 BLOCKED、
   不 seed。
3. 净值第二源正式准入（逐管理人条款核查后）与扩至
   业务库已同步基金逐格对账。
4. 东财 ETF push2 限流后续（C28 遗留）、申万二级
   替代、Tushare、0033 仍待裁决。

## 6. PC Docker 验收

候选 29b8f0026226bdf044b7557f5d795ab38f37f51d，PC 独立
clone C:\\Users\\Public\\lianghua-c29-20261227（业务 Compose
目录未 checkout、运行 api 未重启、业务库未写）：W1 entry
PASS（selftest 34/34、static 52、preflight PASS，w1_rc=0），
Docker 全量 **424 passed**（259.85s，JUnit tests=424
failures=0 errors=0 skipped=0，expected 424 seen 424
problems []），D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，
exit 0。manifest_sha256=
0e5cc2ef31a99a049bfe4ed5b60f375a92ba4d211b784e1f7c4c691b2ff726e1，
junit_sha256=
7294ab2191a730d8c7a317d23d18c2ea420669b1abfd4e0a3dc17f6b7845e945，
验收日志在 PC AppData\\Local\\lianghua-d02bc02\\
20261227201941-374992\\acceptance.log。验收后只读核验：
运行 api health 200、quant2 404、容器未重启（Up 4 hours）、
23 个 *_ENABLED 全 false、4 白名单全空，21:10 NAV 批次
未并发。保留失败：睿远来源校验 BLOCKED、南方 4096
截断 BLOCKED（§3）、探针结果 scp 下载用户名解析失败
改 base64、白名单核查一次 PowerShell 引号语法失败后
改 cmd findstr 复核。
