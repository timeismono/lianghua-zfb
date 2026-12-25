# D02-B-C10 日历转录证据准入衔接（intake 普查）实施报告

状态：工程实施完成，待所有者 PC Docker 验收与最终验收。
门禁不变：AUTHORITATIVE_CALENDAR=UNKNOWN、B6/正式研究 BLOCKED、
权重 0。main 不动、不合并；业务库 0032 不写（本轮无迁移、
无 DB 写入）；开关 `quant2_calendar_evidence_intake_enabled`
默认关。

## 选型理由（候选评估）

- **选 C10 日历准入衔接**：路线图 P0 链（BSE/NASDAQ 原件准入 +
  NYSE 正文 → 谱系迁移 → policy 扩样）的直接前置；三份 2026
  转录证据已归档但散落为文本文件、无结构化登记与一致性核对，
  准入审核无可审计输入。本轮把它们衔接为哈希绑定、结构化
  解析、待准入队列普查，不需重大决策、不触采集预算。
- 跨源第二源探针（管理人官网）：真实价值高，但南方官网此前
  BLOCKED、各管理人接口形态不一且授权/限流需逐项核实，单轮
  易成碎片探针；待 C10 后按 C03 可行性逐管理人推进。
- 真实数据补齐：净值已由每日 200 cron 推进（首批 98 只/
  308,260 行），本轮禁写业务库，重复投入价值低。
- 前端测试（仅 1 个）：风险项属实，但不解锁任何门禁，
  流程价值次于 P0 日历链，排后。

## 设计

`backend/app/quant2/services/calendar_evidence_intake_service.py`
（纯只读：无 DB、无 provider、无网络）：

- 清单锁定三份转录（BSE 北证公告〔2025〕58号、NASDAQ、NYSE
  2026），含路径、SHA256、来源 URL、公告编号、首次观察时刻、
  声称发布日期（仅 BSE 落款 2025-12-22，单独存）。
- 解析前先验哈希：缺失=MISSING、哈希不符=HASH_MISMATCH、
  解析失败/为空/重复条目均 fail-closed 且不产出条目。
- 结构化解析：BSE 休市区间展开+并列枚举周末休市
  （2/14、9/20 不漏）=39 休市日；NASDAQ/NYSE 各 10 休市+
  2 提前收市。
- `available_at` 恒等于首次观察时刻，永不倒填声称发布日期。
- NYSE↔NASDAQ 一致记 CORROBORATION_ONLY（12 条一致）：
  转录互证不证明独立性（谱系未证）与真实性，不授予
  VERIFIED；不一致记 CONFLICT 双保留。
- 全部条目 STRUCTURED_TRANSCRIPTION / PENDING_ADMISSION，
  admissible/verified/formal_research_eligible 恒 False；
  转录不升级官方、不自审原件。准入仍须所有者批准的 D01
  注册来源+公告审核流程（审核人≠提交人）。

验收衔接：NYSE 转录纳入 Docker 受控证据上下文（7→8 文件，
二进制 blob+清单哈希+精确文件集），C10 九节点纳入 Docker
必测集 323→332，同步 ps1 节点清单/计数断言/W1 入口注释与
6 处静态断言。

## 测试

新增 `test_quant2_c10_calendar_evidence_intake.py` 9 节点：
开关默认关、真实清单哈希全符且全待准入、解析计数
（39/10+2/10+2，含枚举周末日与复开日排除）、available_at
不倒填、互证仅佐证、哈希不符/缺失 fail-closed、冲突双保留、
无 provider/DB import。Docker 模式只读受控证据挂载、缺失
fail-closed 不回退宿主树。

## 下一步决策（所有者）

1. 是否批准启动 D01 注册来源+公告审核，把三份转录送准入
   审核（审核人须异于提交人）；未批准前日历恒 UNKNOWN。
2. 跨源第二源探针的管理人顺序与逐站授权核实。

## 实机验收归档（2026-12-25，所有者 PC，SSH 执行）

- 候选 `bb3421e99cc8b42aa37aad92e0f3e1f01b3d0d95`，独立 clone
  `C:\Users\Public\lianghua-c10-20261225`（未在业务 Compose
  目录 checkout，业务库未写、开关全关不变）。
- Docker PG 验收：**332 passed**（323 prior + 9 C10），
  JUnit tests=332 failures=0 errors=0 skipped=0，
  `D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`，DOCKER_EXIT=0；
  junit SHA256 `ed3f34e4…e27cc`，manifest SHA256
  `b9d36d7a…c47b`，验收日志 SHA256 `6641a25f…0f91`。
- 失败历史保留：本地首版 BSE 解析漏并列枚举周末休市日
  （2/14、9/20，37→39 修正）；提交前自审抓到 ps1 白名单
  重复行且证据 context 清单未加 NYSE 文件，修正后整轮验收，
  未删/弱化任何检查。所有者最终验收仍待。
