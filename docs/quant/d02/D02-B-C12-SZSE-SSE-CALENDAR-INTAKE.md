# D02-B-C12 SSE/SZSE 2026 日历转录登记（2026-12-26）

状态：SZSE 已按 owner 裁决完成准入审核（2026-12-26，
VERIFIED_INGESTED 转录一致性，365 行 open242/closed123，
formal_use_allowed=false，见
`evidence/c12-szse-review/EXECUTION-RECORD.md`）；SSE 官方
原文未取得，显式登记 BLOCKED_OFFICIAL_NOT_RETRIEVED
（2026-12-26 低频重试仍未定位到官方页）。门禁不变：
AUTHORITATIVE_CALENDAR=UNKNOWN、正式研究 BLOCKED、权重 0；
main 不动、无迁移、开关默认关不变。

## 来源与证据

- **SZSE（已取得）**：《关于2026年部分节假日休市安排的通知》
  深证会〔2025〕481号，落款深圳证券交易所 2025-12-18，
  发布时间 2025-12-22 15:26:21，依据证监办发〔2025〕130号。
  来源为巨潮资讯（深交所控股披露平台）PDF：
  `http://dataclouds.cninfo.com.cn/sjother2/regulatory/2025/20251222/50b258f0d89b4076b459eb746a7e100d.pdf`
  （2026-12-26 低频检索取得并逐字核对）。转录归档
  `docs/quant/d02/evidence/szse-2026-notice-2025-481.txt`
  （含来源 URL、文号、落款日、发布时间、首次观察时间；
  PDF 抽取的日期内多余空格已规范化并在文件头注明），
  SHA256 `df3952d6…3fd5fabf` 锁定进 C10 intake MANIFEST。
  `available_at` = 首次观察 2026-12-26，永不倒填落款日
  （2025-12-18，单独存 `signed_date`）或发布时间
  （2025-12-22，存 `claimed_publication_date`）。
- **SSE（未取得）**：sse.com.cn 搜索接口返回系统繁忙；
  2026-12-26 低频官方渠道重试仅定位到 2027 年休市通知与
  第三方转述，2026 年官方原文未取得。census 显式登记
  `blocked_items=[SSE BLOCKED_OFFICIAL_NOT_RETRIEVED]`：
  无条目、无文号（第三方标注的上证公告〔2025〕45号未经
  官方核实，严禁用第三方转述冒充官方转录、不得编造）。

## 解析与对照

- 中文区间解析器泛化为 `_parse_cn_exchange(text, year, market)`
  （`_parse_bse` 保留别名），兼容 BSE 句式与 SZSE
  「另外，X为周末休市」句式（含并列枚举周末日）。
- SZSE 计数 **39 日** = 休市区间 33 日 + 周末单日 6 日
  （1/4、2/14、2/28、5/9、9/20、10/10）；复开日不计。
- SZSE↔BSE 逐日对照：39/39 完全一致，记
  `cross_check_cn = CORROBORATION_ONLY`（independence=UNKNOWN、
  verified=false）——转录互证不证明独立性/真实性，不推断
  SSE 或任何其他市场交易状态。

## 工程变更

- `calendar_evidence_intake_service.py`：MANIFEST 增 SZSE；
  新增 `BLOCKED_ITEMS`（SSE）与 census `blocked_items` /
  `cross_check_cn`；条目增 `formal_use_allowed=false`、
  `signed_date`。仍纯只读、无 DB/provider/网络。
- 测试：C10 文件 9→12 节点（新增 SZSE↔BSE 互证、SZSE
  available_at 不倒填、SSE BLOCKED 显式登记）；顺带修复
  `_census()` 本地路径无限递归（原 `return _census()`，
  Docker 路径未触发）改为 `svc.intake_census(REPO)`。
  本地相关测试全过（C10 12 + 静态契约 7）。
- Docker 必测集 337→**340**（+3 C12 节点），同步验收 ps1
  节点清单/计数断言/文件头、W1 入口注释、5 处静态断言与
  rehearsal `EXPECTED_NODES`；受控证据上下文 8→9 文件
  （SZSE 转录入白名单/manifest-must/context/精确文件集，
  r1p1 契约测试同步）。

## 下一步（所有者决策）

1. SSE 官方原文后续低频重试或所有者提供官方链接/原件后，
   同法转录登记并解除 BLOCKED。
2. ~~SZSE 走 D01 公告审核~~ 已完成（见执行记录）；
   NASDAQ/NYSE 待 0033 裁决（暂缓）；HKEX PENDING 待
   owner 批准；SSE 未取得前日历恒 UNKNOWN。

## PC Docker 验收

2026-12-26 所有者 PC（SSH 自行执行，独立 clone
`C:\Users\曹天赐\lianghua-b5b6-final-review-20261224-170954`，
未在业务 Compose 目录 checkout、业务库未写）：
候选 `a742dbef4662e81a12dbf27cd8177698c78e0b47`，
W1 entry 全门通过（selftest 34/34、preflight 340 节点、
c02 证据上下文 9 文件），Docker PG 验收 **340 passed**
（JUnit tests=340 failures=0 errors=0 skipped=0，
`D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS`，DOCKER_EXIT=0）；
junit SHA256 `ea2d5f39…15792a`，manifest SHA256
`309e5468…f38ca6a`，验收全日志 SHA256 `bf999467…b2b84`
（VM /tmp/docker340.log 副本）。所有者最终验收仍待。
