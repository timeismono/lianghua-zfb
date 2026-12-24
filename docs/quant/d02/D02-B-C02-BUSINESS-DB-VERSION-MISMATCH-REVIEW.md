# D02-B-C02 业务库 VERSION_MISMATCH 审查（2026-12-24）

结论：**VERSION_MISMATCH 成立且处置正确**（退出 2、未改参数重跑）。
业务库与 C02 最终验收**均未通过**；`BUSINESS_DB_AUDIT=VERSION_MISMATCH`
（已运行、未通过），available_at/PIT/日历合同适用性仍 NOT_RUN。

## 1. 证据边界

完整日志在所有者 PC
`C:\Users\曹天赐\AppData\Local\lianghua-asset-verify\business-db-readonly-20261224141837-4b603a21e7b9458daf25dc342a8cbb61.log`，
开发环境不可直接读取；以下“已观测”仅来自所有者回报的终态与计数，
日志原件待上传归档后复核，开发侧未伪造日志内容。

已观测（所有者回报）：Compose project `lianghua-s023`、service `db`；
实际 Alembic `0011_quant2_s023e`、预期 `0009_quant2_s023`；
`BUSINESS_DB_AUDIT_STATUS=VERSION_MISMATCH`、退出 2；
计数 funds 30915（distinct 30915、missing_name 0）、nav 0、
holdings 268、news 40、links 97。计数成功返回证明容器身份、
数据库身份与三段只读 SQL（身份/发现/计数，含 READ ONLY +
statement_timeout + ROLLBACK）在本次运行中实际执行成功——脚本
顺序为先计数、后版本判定（Verify 脚本 §3–§4），版本不符在计数
之后才 Finish，故计数是真实只读观测，不是推断。

未验证：日志逐行内容（working_dir 实测值、DB/user 回读行、
TABLE/COLUMN 发现清单、DB_SIZE、stderr 行）待原件；必需列
完整检查在版本判定之后，本次未执行到（funds.code/name 已由
FUNDS_DETAIL 查询实际证明存在）；available_at/PIT/日历适用性
脚本本就不覆盖，NOT_RUN。

旁证（不替代原件）：五项计数与 D01.2 封版时业务库记录
（档案 30915/净值 0/持仓 268/新闻 40/关联 97）逐项相同，
支持“同一业务库、资产未变”的判断，但仍须日志原件确认身份行。

## 2. 0009 与 0011 的关系

迁移链线性：`0009_quant2_s023` → `0010_quant2_s023d`
（down_revision=0009）→ `0011_quant2_s023e`（down_revision=0010）
→ `0012`（D01 日历）→ … → `0025`（当前 head）。
0011 是 0009 的合法后代，不是分叉或未知版本。

- 0010（S02.3-D 证券身份）：仅给 `quant2_fund_holdings` 加
  raw_security_code/market/exchange/security_id 并扩唯一约束，
  保守回填分类，不删数据。
- 0011（S02.3-E 新闻可靠性）：仅给 news 三表加列、新建
  `quant2_news_fund_impacts`，保守回填 available_at_basis
  （mentions→fetched_at、UNKNOWN_DISCLOSED_ON 保持 NULL）。
- 两者均不触碰 `quant2_funds`/`quant2_fund_nav` 的表与列。

0011 是否属预期业务环境：S02.3-E 报告（`docs/quant/s02-3/
NEWS-RELIABILITY-E-REPORT.md`）当时待办即“所有者库迁移 0011 后
核对 97 条链接回填”；本次 links=97、news=40 与该语境一致，
且计数与 D01.2 封版记录相同。证据支持 0011 是所有者业务库的
真实既有状态，而脚本预期 0009 来自更早的历史记录、已过期。
但“较新”本身不构成兼容证明，兼容须按 §3 合同核对后由所有者
裁决更新预期基线。

## 3. 脚本合同在 0011 下的适用性与最小适配

现有查询合同（必需表 alembic_version/quant2_funds/
quant2_fund_nav，可选 holdings/news/links，funds.code/name 列，
五表计数）在 0011 下全部仍然适用——0010/0011 为纯增量迁移，
未改这些表列；本次实测计数全部成功即为实证。

但不得只把 `-ExpectedAlembic` 改成 0011 重跑宣布通过：那样只
证明版本字符串相等，不证明 0011 schema 真实存在（版本行可与
实际 schema 不一致）。最小适配（独立候选、待所有者批准后实施）：

1. 预期版本改为**显式允许集**（如仅 `0011_quant2_s023e`，
   或经裁决的 {0009,0010,0011}），未知版本仍 VERSION_MISMATCH。
2. 按版本附加 schema 合同：0011 须额外验证
   `quant2_news_fund_impacts` 表存在、news_items.
   available_at_basis/ingestion_mode、holdings.market/
   security_id 列存在（发现查询表清单相应扩展）；缺失 →
   SCHEMA_MISMATCH。版本判定顺序不变，列检查不弱化。
3. SelfTest 新增场景：0011 完整 schema → VERIFIED_READONLY；
   0011 缺 impacts 表/缺列 → SCHEMA_MISMATCH；未知版本
   9999 → VERSION_MISMATCH（保留）；0009 旧合同按裁决保留或退役。
4. 重新验收范围：脚本变更使 1481539 的 W1 自测与 Docker 217
   证据不自动转移——须在新候选上重跑 SelfTest 全场景、Docker
   217 验收（manifest 含脚本哈希）、再跑业务库只读核验；
   业务代码/迁移/main 不动。

## 4. quant2_fund_nav=0 与 387,768

业务库 nav=0 与 D01.2 封版记录一致，是长期既有状态，不是本次
核验造成、也不是新丢失证据。387,768 条为 S02.1 VM 隔离库历史
记录，当前存续 NOT_ACCESSIBLE；两库不同实例，业务库 0 行既不
证明 387,768 丢失，也不证明其可恢复。保持 NOT_ACCESSIBLE，
不认定 ASSET_LOST，不宣称数据完整；净值资产缺口如实保留，
正式研究门禁不变。

## 5. 验收矩阵更新

| 项 | 状态 |
|---|---|
| W1 自测 27/27、静态 51/51、entry 退出 0 | PASS（所有者实测，1481539） |
| Docker PG 217 JUnit 0/0/0、清理 | PASS（所有者实测，1481539） |
| B1 容器身份 / B2 DB 身份 / B4 资产计数 | 已实测（计数与终态回报；日志原件待归档复核） |
| B3 Alembic/Schema | **VERSION_MISMATCH**（实际 0011 vs 预期 0009，退出 2） |
| B5 available_at/PIT | NOT_RUN（脚本未覆盖） |
| B6 日历合同适用性 | NOT_RUN |
| 387,768 净值资产 | NOT_ACCESSIBLE（不判丢失） |
| C02 最终验收 | **未通过**，待 §3 适配裁决与重验收 |

待获取证据：本次日志原件、原始 JUnit/Manifest 归档、
适配后新候选的 SelfTest/Docker/业务库三轮实测。

## 6. 下一步命令（PS5.1 逐条，不改参数重跑）

先回传日志原件（不要重跑 Verify、不要改 -ExpectedAlembic）：

```powershell
Set-Location 'C:\Users\曹天赐\lianghua-s023-review'
Get-FileHash 'C:\Users\曹天赐\AppData\Local\lianghua-asset-verify\business-db-readonly-20261224141837-4b603a21e7b9458daf25dc342a8cbb61.log' -Algorithm SHA256
Select-String -Path 'C:\Users\曹天赐\AppData\Local\lianghua-asset-verify\business-db-readonly-20261224141837-4b603a21e7b9458daf25dc342a8cbb61.log' -Pattern 'BUSINESS_DB_AUDIT_STATUS|ALEMBIC|COUNT\||IDENTITY|working_dir|docker_stderr' | ForEach-Object { $_.Line }
```

回传哈希、上述行与日志文件本身；目视确认无密码再上传。
停止条件：出现任何凭据行即停并只回报行号；不要执行迁移、
降级、compose up 或启动 api。所有者裁决 §3 适配（预期基线
更新为 0011 + 版本 schema 合同）后，再开独立候选实施与重验收。
