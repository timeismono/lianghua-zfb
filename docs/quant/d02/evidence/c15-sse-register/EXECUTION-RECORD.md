# C15 SSE 2026 官方证据核验+登记 PENDING（2026-12-26）

Owner 上传证据包 `SSE-2026-____-.zip`。本轮只核验+登记
PENDING，**未自审 VERIFIED**，formal 恒 false，门禁不变，
0033 暂缓。执行代码提交
`df8707c4a8cb23d74223c842ef866b582e3743b5`。

## 1. 核验结果（通过）

- SHA256SUMS 4/4 OK（原件 HTML、capture-metadata、草稿 CSV、
  README）。
- HTML 为上交所官方通知原文：《关于上海证券交易所2026年
  部分节假日休市安排的通知》，**上证公告〔2025〕45号**，
  落款上海证券交易所 2025年12月22日；来源
  `https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml`
  （域名 www.sse.com.cn 在 D01 官方白名单内，
  `validate_official_url` 通过）。原件 SHA256
  `8adf4e5e2c283c886c169bc95f89b23a25c82f8e74bb94520d7e308a5723959d`
  与 capture-metadata 一致（29180 字节，HTTP 200 声称）。
- 休市区间：元旦 01-01~01-03、春节 02-15~02-23、清明
  04-04~04-06、劳动节 05-01~05-05、端午 06-19~06-21、
  中秋 09-25~09-27、国庆 10-01~10-07，另点名周末休市
  01-04/02-14/02-28/05-09/09-20/10-10；显式休市共 39 日。
  星期标注与 2026 实际星期一致（抽查 01-01 周四、02-15
  周日、10-01 周四、10-10 周六）。
- 草稿对账 CSV 365 行：242 开/123 闭，explicit 39 +
  weekend 84，与「通知区间+周末规则」逐日全等（diff=0），
  formal_use_allowed 全 false。
- 与已准入 BSE（北证公告〔2025〕58号）/SZSE（深证会
  〔2025〕481号）区间逐项相同——仅佐证，不证明数据源
  独立性。
- 转录文件 `docs/quant/d02/evidence/sse-2026-notice-2025-45.txt`
  SHA256 `a45fa4a2…974d9` 锁定；登记脚本内独立从转录与
  原件 HTML 双路解析休市日并与区间表三方对账（39 日）。

## 2. 登记（业务库 one-off，运行 api 未重启）

- 镜像 `lianghua-sse-api:df8707c`
  （`sha256:fdcd05f64a381f8009e2c0323929366beaae0995bebf3601b244fdcd592b6c07`，
  独立 clone `lianghua-c10-20261225` ff 至 df8707c 后构建，
  未在业务 Compose 目录 checkout；证据文件 git blob 二进制
  导出，PC 端哈希与锁定值一致）。
- 临时开关仅 QUANT2 + CALENDAR_EVIDENCE_INTAKE，审核名单
  空；脚本无 review 模式（防自审）。每步前后运行 api
  23 开关全 false、名单空、health ok、quant2 404、
  StartedAt 不变。
- dry-run `DRY_RUN_WOULD_REGISTER`（零写入）→ register
  **`REGISTERED_PENDING`** pk
  `0deb736b-e612-4ff9-b9fc-8e39a22fa070` → status 复核。
- evidence_type=`ORIGINAL_DOCUMENT`（原件字节已供，
  `source_document_sha256=8adf4e5e…3959d` 服务端计算，
  与 BSE/SZSE/HKEX 转录型 NULL 不同）；submitted_by=
  `claude-dev-agent`，verified_by=NULL，
  observed_at=`2026-12-26T06:41:52.141716+00:00`（服务端
  时钟，未倒填至公告日 2025-12-22 或声称首观
  2026-12-26T06:36:19Z；声称值仅存 payload 登记信息）。
- 计数：announcements 3→4（仅此 +1）；reviews=3、
  snapshots=3、trading_calendar=1095（SSE 0 行，未 ingest）；
  funds 30915/nav 308260/holdings 268/news 40/links 97/
  impacts 0 不变；alembic `0032_quant2_c09_cov`。

## 3. 所有者审核包（待裁决）

审核人须为 owner 本人（≠ submitted_by claude-dev-agent，
服务层分离校验 fail-closed）。核对要点：

1. 打开官方链接核对文号上证公告〔2025〕45号、落款日期
   2025-12-22、七个休市区间与六个点名周末日（见 §1）。
2. 原件 HTML 已归档本目录，SHA256 `8adf4e5e…3959d`；
   capture-metadata 声称抓取 2026-12-26T06:36Z、HTTP 200
   ——抓取过程本身无第三方证明，靠审核人对原件内容与
   官方页一致性的判断。
3. 批准后果：VERIFIED（method=
   MANUAL_ORIGINAL_DOCUMENT_REVIEW）后另行 ingest 365 行
   （242 开/123 闭）；ingest 源与 formal 口径须随批准一并
   裁决——默认沿用 BSE/SZSE/HKEX 口径（未注册转录源、
   UNKNOWN/PENDING/WARNING、formal=false）；若要用已注册
   `sse_official_notice` 源 formal 化，须单独明确裁决，
   不自动发生。
4. 拒绝后果：REJECTED 终态，SSE 维持无日历行，
   AUTHORITATIVE_CALENDAR 仍 UNKNOWN。
5. 无论批准与否：正式研究/B6/A03/live 门禁不变，权重 0，
   0033 暂缓，不合并 main。

## 4. 门禁（不变）

`AUTHORITATIVE_CALENDAR=UNKNOWN`（SSE PENDING 待审；
NASDAQ/NYSE BLOCKED_SCHEMA）；formal 研究/B6/A03/live
BLOCKED；开关全关。PC 执行目录
`C:\Users\Public\pfm-sse-20261226` 原件留存；三份 JSON
结果在本目录，哈希见 SHA256SUMS。
