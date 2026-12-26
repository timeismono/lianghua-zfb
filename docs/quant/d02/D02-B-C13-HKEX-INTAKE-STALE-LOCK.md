# D02-B-C13 HKEX 2026 转录登记 + stale 运行锁回收（2026-12-26）

状态：HKEX 转录登记完成（PENDING_ADMISSION，census pending
4→5）；stale 锁回收已实施。门禁不变：
AUTHORITATIVE_CALENDAR=UNKNOWN、正式研究 BLOCKED、权重 0；
不自授 VERIFIED、formal_use_allowed=false、main 不动、
业务库不写、无迁移、开关全关不变、不扩大采集。

## 1. HKEX 2026 日历转录

- 来源：SEHK 通告 CT/075/25（claimed 2025-06-02），官方 URL
  `https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2025/ce_SEHK_CT_075_2025.pdf`
- **原件未取得**：2026-12-26 单次低频下载被 Akamai
  Access Denied（571 字节拒绝页，非 PDF，拒绝响应 SHA256
  `9ebc0faf…42ecb6b` 已登记进证据文件头）；未绕过、未重试
  轰击。转录不携带原件哈希主张，`original_retrieval=
  ACCESS_DENIED` 显式登记。
- 转录归档 `docs/quant/d02/evidence/hkex-2026-ct-075-25.txt`
  （STRUCTURED_TRANSCRIPTION，SHA256 `7097a40e…215a88` 锁定进
  C10 intake MANIFEST）；`available_at`=首次观察 2026-12-26，
  永不倒填 claimed 2025-06-02；admissible/verified/formal 全
  false。
- 全天休市 **14 天**：01-01、02-17/18/19、04-03、04-06、
  04-07、05-01、05-25、06-19、07-01、10-01、10-19、12-25。
  半日市 **3 天**（EARLY_CLOSE，单独标注、不混入全天休市）：
  02-16、12-24、12-31。解析器 `_parse_hkex` 严格区分
  CLOSED/EARLY_CLOSE。
- census：pending 4→**5**（BSE/SZSE/HKEX/NASDAQ/NYSE），
  blocked 仍 SSE BLOCKED_OFFICIAL_NOT_RETRIEVED；admissible/
  verified 计数恒 0。HKEX 在 D01 schema 白名单内，后续可与
  SZSE 一并走 D01 注册来源+公告审核（审核人≠提交人，
  所有者决策）；未准入前日历恒 UNKNOWN。

## 2. stale 运行锁回收

- `sync_service._start_run`：同 job_type 的 running 行超过
  `quant2_sync_stale_lock_seconds`（配置默认 **1800s**，
  ≤0 禁用=fail-closed）判定为死进程遗留 stale 锁，标记
  `failed` + `error=stale_lock_recovered: …` + finished_at
  后放行；未超时（含未来时间戳）仍抛 `SyncLocked`；只回收
  同 job_type，其他任务行不动；多条 stale 一并回收，回收
  记录保留为审计历史不删除。
- `nav_batch_service.run_batch`：捕获 `SyncLocked` 落暂停闩
  （paused=true、run status=paused）返回结构化
  `reason="sync_locked"`+detail，不崩批处理/日调度；未处理
  即不计数——队列头、done checkpoint、day_count 原样保留。
- 回归测试 `test_quant2_stale_lock_recovery.py` 4 节点：
  阈值默认 1800、旧锁回收队列继续（checkpoint/day_count
  只进不退）、新锁拒绝+暂停闩零计数、仅同 job_type 回收+
  阈值禁用 fail-closed。

## 3. 节点同步

Docker 必测集 340→**346**（+2 HKEX census +4 stale-lock），
同步验收 ps1 节点清单/计数断言/文件头、W1 入口注释、5 处
静态断言与 rehearsal `EXPECTED_NODES`；C02 受控证据上下文
9→10 文件（HKEX 转录入白名单/manifest-must/context/精确
文件集，r1p1 契约测试同步）。本地相关测试全过；PC Docker
346 验收留协调者执行（NOT_RUN，非 PASS）。
