# 历史数据资产对账草稿（只读调查，未改仓库、未连任何数据库）

- 日期：2026-12-21。基线：`~/workspace/private-fund-manager` @ f62ffac
  （`feature/d02-b-c02-authoritative-calendar`）。
- 问题：S02.1 档案 30,927 / 净值 387,768，与覆盖矩阵「业务档案 30,915
  净值 0；隔离 6 只 20,709 行」是什么关系？资产现在在哪、还剩多少？
- 方法：仅 grep/阅读仓内 docs/quant 报告与代码表结构。本环境**无所有者
  数据库、无 VM 当年隔离库文件**（A01 审计明示「本 VM 无所有者数据库」）。
  凡仓内报告不能证明的，一律标 NOT_ACCESSIBLE，不推测现存状态。

## 1. 三组数字的出处（逐组溯源）

### 1.1 S02.1：30,927 档案 / 387,768 净值（VM 隔离库，2026-12-16）

- 出处：`docs/quant/S02-1-VALIDATION-EXPANSION-REPORT.md` §1–§2。
  环境：AKShare 1.20.81、**嵌入式真实 PostgreSQL 16.2 隔离库**
  （非 Docker、非业务库），Alembic 0006→0007，分支
  `feature/quant-lab-2-s02-1-validation-expansion`，未合并 main。
- 档案全量重同步 30,927 只（较 S02 的 30,838 增长 +89）；
  净值尝试 146 只、同步成功 146/146、零限流（nav_batch 队列 1.0s 间隔），
  净值 387,768 条、有净值基金 144 只（2004-08-11~2026-12-16）。
  146 成功 vs 144 有净值之差：报告 §2 记 2 只新 ETF 空净值，如实记录
  ——口径自洽（成功含空返回）。
- 落表（A01 §3.1 溯源）：`akshare_provider.get_fund_list`→
  `sync_service.upsert_funds`→`quant2_funds`；`get_fund_nav`→
  `sync_nav/nav_batch_service`→`quant2_fund_nav`（legacy 物化表，
  非 version 表）。available_at 全量 NULL/unknown，研究用 ASSUMED T+2。
- 前序同实例链（HANDOFF/S01/S02 报告）：S01 档案 30,838、样本净值
  13,341；S02 档案 30,838、扩样本 15 只净值 53,790；S02.1 扩至
  30,927/387,768。**注意**：S02.2 报告 §（2026-12-17）又记档案
  30,838、144 只成功——与 S02.1 的 30,927 不一致，仓内未解释是
  不同隔离实例重跑还是回退；对账时不得把 S02.2 数字与 S02.1 拼接。
- 仓内**无**该隔离库的 dump、原始响应包、行数哈希或备份清单
  （grep 387,768/30,927 仅命中报告文本）。资产存续证据只有报告数字。

### 1.2 业务库：30,915 档案 / 净值 0（所有者 PC）

- 出处一（A01 审计 §0/§3.1，2026-12-17）：「所有者库最近回报停在
  Alembic 0009（档案 30,915、012650 持仓 183 条、新闻链接 97 条）」；
  §3.1 记「所有者回报 30,915 **唯一**、缺名 0」。证据档位：所有者
  回报，VM 不可复核。0010/0011 迁移、97 条回填、561980 修复当时未回报。
- 出处二（D01.2 终版验收报告 §1，`docs/quant/d01-2/`）：所有者 PC
  Docker 隔离验收中**业务库备份恢复**记录数：用户 1、基金档案
  30,915、**基金净值 0**、基金持仓 268、新闻 40、新闻实体关联 97，
  全部 PASS；业务库备份 SHA256 9f4b1043…（备份文件不入 Git/证据包）。
  这是仓内对业务库内容最强的一次对账（恢复计数），但仍是所有者
  终端结果固化，原始日志未入仓（覆盖矩阵证据口径明示）。
- 此后全部 D02 阶段报告一致声明：业务库未升级（0015→0025 均未上
  业务库）、未批量写入、净值 0 条风险不变（D02-A 终报、B01/B05
  实施报告、C01/C02 封存报告等）。覆盖矩阵
  （`D02-B-ACTUAL-DATA-COVERAGE-MATRIX.md`）「业务档案 30915 净值 0」
  即源于此链，**不是 2026-12-21 的实时查询结果**。
- 持仓数 183（A01，012650 单只）vs 268（D01.2 恢复，全库）口径不同，
  不矛盾；新闻 40 vs 链接 97 亦为不同表。

### 1.3 隔离 6 只 / 20,709 行（D02-A version 表小样本，2026-12-18）

- 出处：`docs/quant/d02/D02-A-DATA-COVERAGE-REPORT.md`。环境：隔离
  SQLite（迁移 head 0016）先验小样本，后经所有者 Docker PG 验收
  （隔离栈）；AKShare 1.20.81、间隔 1s。
- 逐只净值**版本行**：110011=4,461、012650=1,272、019632=781、
  000001=6,068、110017=4,572、510300=3,555；**加总恰为 20,709**
  （本轮复算一致）。另有分红/费率阶梯行不计入此数。
- 落表：`quant2_fund_nav_versions` 等 fund_*_versions 六表
  （迁移 0016–0018，SCD2/PIT 版本模型），与 1.1 的 legacy
  `quant2_fund_nav` 是**不同表、不同采集批次**；20,709 不是
  387,768 的子集计数证明，两者重叠量仓内无对账记录（UNKNOWN）。
- 门禁口径：每类 ≥50/ETF ≥20 未达，DATA_COVERAGE_GATE=PARTIAL；
  矩阵记合格 6 只、历史 PIT 合格 0、跨源验证 0（补采
  available_at=观察时刻，历史截面不可用）。

## 2. 对账结论

| 对照 | 结论 | 依据 |
|---|---|---|
| 30,927 vs 30,915（差 12） | **不同实例、不同时点、可能不同口径**：前者 VM 隔离库 2026-12-16 全量重同步计数；后者所有者业务库回报「唯一」计数（时点 ≤2026-12-17）。差 12 的构成（新发基金/去重口径/同步时点）仓内无记录 | S02.1 §2；A01 §0/§3.1 |
| 387,768 vs 业务净值 0 | **从未入业务库**：387,768 只存在于当年 VM 隔离库 legacy 表；业务库净值经恢复计数为 0，此后各阶段声明未批量写入 | S02.1 §1；D01.2 终报 §1；D02 各报告 |
| 387,768 vs 20,709 | **两次独立采集、两套表**：前者 legacy 物化表 144 只；后者 version 表 6 只重采。无行级对账、无重叠证明 | A01 §3.1；D02-A 覆盖报告 |
| 30,838（S01/S02/S02.2）vs 30,927（S02.1） | S01→S02.1 为同链增长 +89（报告明示）；S02.2 再现 30,838 未解释，疑不同实例，**不得拼接** | HANDOFF；S02.2 报告 |
| legacy vs version 双轨 | 现模型 71 表（models.py 实查）；legacy 物化表与 *_versions 成对双写、存在一致性面（收口审计）；C01 后 legacy 历史结果标 LEGACY_UNVERIFIED/ARCHIVED_CONDITIONAL、原始浏览保留、正式研究硬阻断 | D02-B-CLOSURE-AUDIT；C01-FINAL §C01 |

一句话：三组数字**不矛盾**，因为它们从来不是同一个库：
VM 隔离库（30,927/387,768，legacy 表）≠ 所有者业务库
（30,915/0）≠ D02 隔离小样本（6 只/20,709，version 表）。
真正的资产风险不是数字对不上，而是**387,768 那批数据现在是否
还存在、无任何仓内备份证据**。

## 3. NOT_ACCESSIBLE 清单（仓内证据不能回答）

1. VM 当年隔离库（嵌入式 PG 16.2）现状：387,768 条净值/30,927 档案
   是否仍可访问、有无 dump。仓内无备份清单/哈希。**NOT_ACCESSIBLE**。
2. 所有者业务库**当前**（2026-12-21）实际行数与 Alembic 版本：
   最近仓内证据为 D01.2 恢复计数与各阶段「未升级」声明，
   非实时查询。**NOT_ACCESSIBLE**（待 §4 脚本）。
3. 差 12 只的构成；30,915「唯一」口径与 30,927 同步计数的
   去重规则差异。**NOT_ACCESSIBLE**。
4. 20,709 与 387,768 的行级重叠/数值一致性（同基金同日期净值
   是否一致）。**NOT_ACCESSIBLE**（需两库同时可达）。
5. D02 隔离栈（Docker 验收库）中 20,709 行及 B01–B06 小样本
   （宽基 43,111 行等）现状：验收后临时资源清理为既定流程，
   是否保留卷仓内未记。**NOT_ACCESSIBLE**。
6. 业务库备份文件（SHA256 9f4b1043…）现存位置与可恢复性：
   不入 Git，仓内仅哈希。**NOT_ACCESSIBLE**。

## 4. 所有者 PC 只读核验脚本草稿（PowerShell + psql，只读）

原则：**只连已运行的 db 容器做 SELECT**；不 `docker compose up api`
（api 启动自动跑 Alembic 迁移，会升级业务库——既有红线）；
不跑 alembic、不写任何表；事务级只读 + 超时。密码不打印：
借容器内已有环境变量在容器内执行 psql。

```powershell
# ===== 只读核验草稿：先改目录为业务栈所在目录（docker-compose.yml 所在处）=====
Set-Location 'D:\<业务栈目录>'   # ← 改成实际路径，不要在隔离验收目录跑
docker compose ps               # 只看状态；db 应为 running。若 db 未运行：停下回报，不要 up api

# 一次性只读查询（容器内 psql，事务只读，30s 超时）
$sql = @'
BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '30s';
SELECT current_database() AS db, version() AS pg_version;
SELECT version_num FROM alembic_version;              -- 业务库当前迁移版本
SELECT count(*) AS funds_rows,
       count(DISTINCT code) AS funds_distinct_code,
       count(*) FILTER (WHERE name IS NULL OR name='') AS funds_missing_name
  FROM quant2_funds;                                   -- 对照 30,915 唯一/缺名0
SELECT count(*) AS nav_rows,
       count(DISTINCT fund_code) AS nav_funds,
       min(nav_date) AS nav_min, max(nav_date) AS nav_max,
       max(fetched_at) AS nav_last_fetched
  FROM quant2_fund_nav;                                -- 对照业务净值 0
SELECT count(*) AS holdings_rows FROM quant2_fund_holdings;  -- 对照恢复计数 268
SELECT count(*) AS news_rows FROM quant2_news_items;         -- 对照 40
SELECT count(*) AS news_links FROM quant2_news_entity_links; -- 对照 97
-- version 表是否存在（业务库未升级则应为 NULL；存在才说明已升级）
SELECT to_regclass('public.quant2_fund_nav_versions')     AS nav_versions_tbl,
       to_regclass('public.quant2_fund_profile_versions') AS profile_versions_tbl,
       to_regclass('public.quant2_trading_calendar')      AS calendar_tbl;
SELECT pg_size_pretty(pg_database_size(current_database())) AS db_size;
ROLLBACK;
'@
$sql | docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

注意与判读：

- 若某表不存在 psql 会报错停下（ON_ERROR_STOP）——把报错原文回报，
  不要自行改表/补迁移；表缺失本身就是版本证据。
- `quant2_funds.code` / `quant2_fund_nav.fund_code, nav_date, fetched_at`
  列名按仓内模型与 A01 溯源（nav/holdings→funds.code）拟定；
  若报列不存在，先只读查列名再回报，不要猜：
  `SELECT column_name FROM information_schema.columns WHERE table_name='quant2_fund_nav';`
- 期望对照（仓内证据）：alembic ≤0011 量级（A01 回报 0009，
  0010/0011 未回报——实际值以脚本为准）；funds_distinct_code≈30,915；
  nav_rows=0；holdings≈268；news≈40；links≈97；version 表为 NULL。
  任何偏差都先记录、不要「修复」。
- VM 隔离库 387,768 的存续不在本脚本范围：需另行确认当年嵌入式
  PG 数据目录/dump 是否保留（NOT_ACCESSIBLE #1），确认前不得宣称
  该资产可用，也不得据此规划 C03 扩采量。
- 隔离验收栈的 20,709 若要核验，在隔离目录对隔离 db 容器同法
  只读查 `quant2_fund_nav_versions` 按 fund_code 分组计数，
  对照 §1.3 逐只行数；切勿与业务栈混跑。

## 5. 建议（待所有者裁决）

1. 先跑 §4 只读脚本，把业务库现状从「声明」升级为「实测」，
   结果回填覆盖矩阵（注明查询日期）。
2. 明确 387,768 资产处置：若 VM 隔离库已不可达，正式记
   ASSET_LOST/不可恢复，C03 净值扩容按从零低频渐进规划
   （nav_batch 队列+额度护栏既有），不假定存量可用。
3. 差 12 与 S02.2 的 30,838 在下次档案同步时以唯一代码集合
   哈希对账关闭，不再只报计数。
