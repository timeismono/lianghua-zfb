# D02-B-C11 日历准入审核启动 + 所有者审核包（2026-12-25）

状态：**审核已启动，未自审、未授 VERIFIED/admissible。**
BSE 一份已登记业务库 PENDING；NASDAQ/NYSE 两份被 D01 schema
合同阻断（BLOCKED_SCHEMA，未写库、未伪造 market）。所有者
裁决只批准 BSE 准入、0033 暂缓；审核分离服务层校验已补
（2026-12-26，Docker 必测 332→337，PC 验收待跑）。门禁不变：
AUTHORITATIVE_CALENDAR=UNKNOWN、B6/正式研究 BLOCKED、权重 0；
不合并 main；业务库仍 0032；运行 api 22 开关全 false 未重启。

证据包：`docs/quant/d02/evidence/c11-admission/`（脚本、payload、
演练/业务 JSON 与日志、SHA256SUMS 不自列）。

## 合同核对（D01 注册/公告审核）

| 合同项 | 核对结果 |
|---|---|
| HTTPS 精确白名单 | `validate_official_url` 精确 host：BSE `www.bse.cn` 通过。NASDAQ/NYSE 域名仅在 governance `US_VENUES`（状态 BLOCKED），D01 `OFFICIAL_DOMAINS`/`MARKETS` 无此二市场，DB 检查 `ck_q2_cal_ann_market` 仅 SSE/SZSE/BSE/HKEX → 两份 BLOCKED_SCHEMA |
| 服务端 SHA256 | 结构化 payload 哈希服务端计算（BSE `31dd15ca…d558`）；转录文件哈希（`18b692b0…0e1a` 等）写入 payload provenance 并在登记前按 C10 清单复验；客户端哈希不作证明 |
| PENDING/VERIFIED/REJECTED | 检查约束 + append-only reviews 唯一终局决定；本轮仅 PENDING，reviews=0 |
| 审核人白名单默认空 | 运行 api `CALENDAR_REVIEWER_USERNAMES=` 实测空；演练未授权审核被 PermissionError 阻断且仍 PENDING |
| 提交/审核分离 | 提交人明确记 `claude-dev-agent`（开发代理），审核人须所有者本人 ≠ 提交人。**代码缺口已补（2026-12-26，所有者裁决只批准 BSE 准入、0033 暂缓）**：`review_announcement` 服务层 fail-closed——reviewer 与 `ann.submitted_by` 经 `calendar_governance_service.normalize_principal_id` 归一化比对（governance 顶层导入 calendar_service，故函数内延迟导入避免循环）；相同（含大小写/首尾空格变体）、`submitted_by` 为 None/空/非法、reviewer 非法均 PermissionError 且不改状态、不写 review 行。回归测试 `backend/tests/test_quant2_c11_review_separation.py` 5 节点，Docker 必测集 332→337（PC Docker 验收待跑，NOT_RUN） |
| 首观服务端时钟 | BSE `observed_at=2026-12-25T15:36:28Z` 为登记时服务端时钟；声称首观 2026-12-20、声称发布 2025-12-22 仅存 payload/published_at，不倒填 |
| available=max(首观,审核)，未审核 None | 公告表无 available_at 列，未审核状态报告恒 None；未来审核 ingest 的 observed=max(fetched, verified_at)，不早于审核决定 |
| 转录永不升级原件 | 三份均 STRUCTURED_TRANSCRIPTION，未供原件字节，`source_document_sha256=NULL`；登记/审核均不改证据类型 |

## 执行记录

- 基线（只读实测）：业务库 0032、announcements=0、reviews=0、
  snapshots=0、trading_calendar=0、funds=30915、nav=308260、
  nav_versions=308260、holdings=268、news=40、links=97、
  impacts=0、users=1、sync_running=0（未与每日 200 cron 冲突）、
  api 22 开关全 false、4 白名单全空、health ok、quant2 404。
- 隔离演练先行：独立 project/volume `lianghua-calreg-rehearsal`
  （Alembic 0032），dry-run→execute→重复 execute 幂等
  （ALREADY_REGISTERED、delta 0）→未授权审核阻断→status；
  演练资源 down -v 清理，容器/卷残留 0。失败历史保留：
  首轮 PS5.1 docker stderr 终止错误、Tee-Object UTF-16/控制台
  中文乱码，修正为脚本直写 UTF-8 JSON 后整轮重跑。
- 业务登记：one-off 容器（镜像 `lianghua-calreg-api:bb3421e`，
  C10 clone backend 构建），临时开关仅
  `QUANT2_ENABLED=true` + `QUANT2_CALENDAR_EVIDENCE_INTAKE_ENABLED=true`，
  其余 21 个 `*_ENABLED=false`、审核名单空；容器 --rm 即恢复，
  运行 api 未重启（StartedAt 前后一致）、22 开关复核全 false、
  health ok、quant2 status 404。未在业务 Compose 目录
  checkout/reset，未触 Lumivance。含 DATABASE_URL 的
  compose-config.json 已删除、未入证据包。
- 结果：BSE `REGISTERED_PENDING`
  pk=`2ab04e17-7467-467e-9d73-3ea5f42ff33e`，announcement_id
  UTF-8 hex 与「北证公告〔2025〕58号」一致；NASDAQ/NYSE
  `BLOCKED_SCHEMA`。计数仅 announcements 0→1，其余全不变
  （nav 308260 等），snapshots/trading_calendar 仍 0（未 ingest
  任何日历行）。复跑全绿为幂等 ALREADY_REGISTERED。

## 所有者审核包（逐份）

审核人须所有者本人，≠提交人 `claude-dev-agent`。请逐份打开
官方页核对后回复「批准/拒绝 + 备注」；决定前不执行 VERIFIED。

### 1. BSE 2026（已登记 PENDING，可审核）

- 来源：https://www.bse.cn/important_news/200027428.html
- 公告：北证公告〔2025〕58号，落款 2025-12-22（声称发布日）
- 转录哈希：`18b692b0b31076f637ab15a4916e6742d883428cf542c0a509ecfd86fe8e0e1a`
- 结构化 payload 哈希（服务端）：`31dd15ca0d72b28f4d25712f56fc02f719474a10d844d75d6e6f9e037831d558`
- 登记 ID：`2ab04e17-7467-467e-9d73-3ea5f42ff33e`，PENDING，
  submitted_by=claude-dev-agent，available_at=None
- 日期清单（39 休市）：01-01~01-04、02-14~02-23、02-28、
  04-04~04-06、05-01~05-05、05-09、06-19~06-21、09-20、
  09-25~09-27、10-01~10-07、10-10（2026 年）
- 官方页核对要点：公告编号/落款日期；七段休市区间；并列枚举
  周末休市 2/14、9/20 不漏；复开日（1/5、2/24、4/7、5/6、
  6/22、9/28、10/8）不在休市清单。
- 批准后果：记 VERIFIED（转录与官方页一致性审核，非原件
  认证）；ingest 2026 全年行但 BSE 源未注册为
  VERIFIED_OFFICIAL（UNVERIFIED_OFFICIAL），authority 降为
  UNKNOWN/PENDING、formal_use_allowed=false，日历门禁仍
  UNKNOWN（SSE/SZSE 亦缺）。拒绝后果：REJECTED 终局隔离，
  同公告号不得再 ingest，修正须新证据版本。

### 2. NASDAQ 2026（PENDING_ADMISSION，DB 登记被阻断）

- 来源：https://www.nasdaq.com/market-activity/stock-market-holiday-schedule
- 公告编号：无（动态页）；拟登记键
  `NASDAQ-2026-HOLIDAY-SCHEDULE-TRANSCRIPTION`（内部键，
  非官方公告号，payload 已明示）
- 转录哈希：`5606db16b562cd04c790b6f0dbf8a395f85a60fb1a9acd700b66d4d670b0d882`
- 结构化 payload 哈希（拟）：`ca3336da707f01a2309f09a8be0eda94f4d66289e83de26df3958af4eb28a527`
- 日期清单（10 休市+2 提前收市）：休市 01-01、01-19、02-16、
  04-03、05-25、06-19、07-03（Observed）、09-07、11-26、
  12-25；提前收市 11-27、12-24（1:00 p.m.）
- 官方页核对要点：2026 表逐行名称/日期；7/3 为 Observed；
  两提前收市时刻；页面无发布日期（不得倒填）。
- 批准前提：先批准 0033 扩展（见下）完成登记 PENDING，
  再审核。即使 VERIFIED 转录，NASDAQ 源未注册
  VERIFIED_OFFICIAL，formal 仍 false、US 日历仍 BLOCKED。
  拒绝后果：保持未登记，转录仅档案，门禁不变。

### 3. NYSE 2026（PENDING_ADMISSION，DB 登记被阻断）

- 来源：https://www.nyse.com/trade/hours-calendars
- 公告编号：无（动态页）；拟登记键
  `NYSE-2026-HOLIDAY-SCHEDULE-TRANSCRIPTION`（内部键）
- 转录哈希：`561ed1d0277c31c0bd63f5edef06b2e67f5fe734a4a5e05fa8561d3916184c6b`
- 结构化 payload 哈希（拟）：`bd3245015214454bcc12cd07fa532b04798d2e1519155b64d2252aada585054f`
- 日期清单（10 休市+2 提前收市）：与 NASDAQ 同日；提前收市
  11-27、12-24 13:00 ET。转录未载假期名称，未臆造。
- 官方页核对要点：2026 休市/提前收市表；7/3 Closed
  (observed)；Trading_Days.pdf 仅月度天数（2026 共 251），
  不能替代假期表；与 NASDAQ 一致仅 CORROBORATION_ONLY，
  不证明独立性/真实性。
- 批准/拒绝后果：同 NASDAQ。

## 待所有者决定

1. BSE：批准 VERIFIED / 拒绝 REJECTED（附备注）。
2. NASDAQ/NYSE：0033 证据市场扩展**已裁决暂缓**（所有者
   只批准 BSE 准入）；审核分离服务层校验+测试已单独完成
   （见上表），不依赖 0033。0033 若日后批准：迁移放宽
   公告 market 检查至 NASDAQ/NYSE（仅证据登记，不注册
   VERIFIED_OFFICIAL、不开放 formal）、D01 精确域名补
   nasdaq.com/nyse.com、Docker 验收、业务库 0032→0033
   升级（备份+批准）、重部署开关全关。未批准前两份保持
   BLOCKED_SCHEMA。
3. 审核执行方式：决定后由代理以 reviewer=所有者用户名、
   临时开关明确记录并恢复全关的方式执行，执行后复核计数/
   开关；所有者密码不经聊天传递。

## 审核操作步骤（决定后执行，本轮不执行）

1. 所有者按上表核对官方页，回复逐份决定。
2. 代理复核登记行仍 PENDING、哈希未变、提交人
   claude-dev-agent、审核名单临时仅填所有者用户名。
3. 执行 review（VERIFIED/REJECTED + 备注），available 不早于
   max(首观, 审核时刻)；BSE ingest 行 formal 恒 false。
4. 恢复审核名单为空、22/23 开关全 false，复核计数与
   health，归档审核证据并报告。门禁仍 UNKNOWN/BLOCKED，
   直至注册源准入与谱系等后续门槛另行批准完成。

## 执行结果（2026-12-26，owner 裁决只批准 BSE、0033 暂缓）

分离校验提交 5a2c0a5，PC Docker 337 PASS（JUnit 337/0/0/0），
新代码三文件 compose 部署、23 开关全关。BSE 以 owner 为审核人
（≠提交人 claude-dev-agent）VERIFIED（转录一致性，
MANUAL_STRUCTURED_TRANSCRIPTION_REVIEW），ingest 365 行，
formal_use_allowed=false，snapshot UNKNOWN/PENDING/WARNING。
NASDAQ/NYSE 未动仍 BLOCKED_SCHEMA，0033 暂缓。门禁不变：
AUTHORITATIVE_CALENDAR=UNKNOWN。证据：
`evidence/c11-review/EXECUTION-RECORD.md`。
