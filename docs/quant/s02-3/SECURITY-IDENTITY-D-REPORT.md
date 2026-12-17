# S02.3-D 证券身份标准化与跨市场持仓数据修复报告

日期：2026-12-17。分支：`feature/quant-lab-2-s02-3-financial-news-center`，
基线 `f3ea7ad52ef5063dc8db083686b2c8462b30422f`。未合并 main、未改生产、
未删任何基金/新闻/持仓数据。

## 1. 根源确认（真实探针，非名称推断）

2026-12-17 单次探针 AKShare 1.20.81 `fund_portfolio_hold_em(symbol="012650",
date="2025")`，真实返回 183 行，列：序号/股票代码/股票名称/占净值比例/
持股数/持仓市值/季度（**无披露日期列**）。原始 `股票代码` 为字符串：

| 原始代码 | 名称 | 季度 |
|---|---|---|
| `00981` | 中芯国际 | 2025Q1–Q4 |
| `688981` | 中芯国际 | 2025Q1–Q4 |
| `00175` | 吉利汽车 | 2025Q2 |
| `00425` | 敏实集团 | 2025Q2 |
| `000988` | 华工科技 | 2025Q2–Q4 |
| `000021` | 深科技 | 2025Q4 |
| `000063` | 中兴通讯 | 2025Q4 |

代码长度分布：6 位 166 行、5 位 17 行。**东财原始港股代码是 5 位**
（`00981/00175/00425`），A 股是 6 位，原始代码长度本身就是市场元数据。
所有者库中的 `000175/000425/000981` 是 S02.3-C 修复前 `zfill(6)` 写入的
历史污染行；现行代码已不再补零，但此前缺少市场维度，且重同步会与污染行
并存成重复——本阶段修复这两点。

## 2. D01 身份标准化设计

统一实现：`backend/app/quant2/security_identity.py`（唯一实现，禁止各模块
自行判断）。

- 市场：`CN_SH`（沪，6/9/5 前缀，920 除外）、`CN_SZ`（深，0/2/3/1）、
  `CN_BJ`（北，920 及 43/83/87/88 等 4/8 前缀）、`HK`（1–5 位，规范补零
  至 5 位）、`US`（ticker，如 `AAPL`、`BRK.B`）、`UNKNOWN`（无法确认）。
- 字段：`raw_security_code`（上游原始值原样保留）、`security_code`
  （规范代码）、`market`、`exchange`（SSE/SZSE/BSE/HKEX/US 与 UNKNOWN 为
  UNKNOWN，不猜交易所）、`security_id = 市场:代码`
  （如 `CN_SZ:000021`、`CN_SH:688981`、`HK:00175`）。
- 禁跨市场统一补零；原始值保留使标准化可逆；市场只由代码形态/前缀
  元数据决定，**不凭名称定市场**；同名证券靠市场身份区分（中芯国际
  `HK:00981` 与 `CN_SH:688981` 为两个证券实体，永不合并）。
- 新闻文本：合格形式（`688981.SH`/`CN_SH:688981`/`00981.HK`/`港股00175`/
  `AAPL.US`）带显式市场；裸 6 位按前缀推断且须下游真实档案验证；裸
  ≤5 位数字与裸美股 ticker 不提取（歧义过大）。

## 3. D02 数据库升级（Alembic 0010_quant2_s023d）

`quant2_fund_holdings` 新增 `raw_security_code`、`market`（默认 UNKNOWN，
索引）、`exchange`、`security_id`（索引）；唯一约束由
`(fund_code, report_period, asset_type, security_code, source)` 改为
`(fund_code, report_period, asset_type, market, security_code, source)`，
同代码不同市场不再冲突。不 DROP TABLE、不清库、不动 Volume。

历史回填（保守，无可靠依据不批量转换）：

- 5 位存储码 → `HK`（S02.3-C 后存储形态）；
- 6 位且不以 0 开头 → 按交易所前缀定市场（不可能是补零污染的港股，
  污染行必以 0 开头）；
- 6 位以 0 开头（`000175/000021/...`）→ `UNKNOWN`：深市与污染港股
  不可区分，保留原码等待重同步凭上游原始码修复；
- 字母 ticker → `US`；`raw_security_code` 历史行保持 NULL（原始值当时
  未记录，不伪造）。

验证：SQLite 与嵌入式真实 PostgreSQL（pgserver，**非 Docker**）均
0009→0010→0009→0010 升/降/升通过，8 条历史样本行完整保留，回填结果
与上表规则一致（`000175/000425/000981/000021`→UNKNOWN，
`688981`→CN_SH，`00981`→HK，`300054`→CN_SZ，`AAPL`→US）；PG 上
同代码异市场可共存、同市场重复被唯一约束拒绝。Docker PG 仍待所有者 PC
验收（BLOCKED，嵌入式不替代）。

回滚方案：`alembic downgrade 0009_quant2_s023`（删新增列/索引、恢复旧
唯一约束，不删数据行）。注意：若已存在同代码跨市场行，旧约束重建会
失败，须先受审处理这些行再回滚——迁移文件内已注明。

## 4. D03 AKShare 持仓同步修复

`akshare_provider.get_fund_holdings` 保存原始代码并生成标准身份；
`sync_service.sync_holdings` 按 `(market, security_code)` 幂等匹配。
历史 UNKNOWN 行修复：同基金/报告期/资产/来源、存储码为规范码或港股
补零污染形态（`000175`↔`HK:00175`）、**且名称一致**时原地标准化
（保留行 id 与历史，计 updated 不 inserted）；名称不一致绝不认领。
市场来自上游原始代码形态，名称仅作佐证。修复后重同步完全幂等
（inserted=0/updated=0/skipped=N，测试覆盖）。

## 5. D04 新闻实体关联

- 公司关联 `entity_id` 改为 `security_id`（`CN_SH:688981`/`HK:00175`）；
  旧拼写（`SH:688981`、裸码）在 company API 查询时仍兼容匹配。
- 代码匹配必须市场一致：新闻显式 `00981.HK` 只关联港股，不认领 A 股；
  显式代码已消歧时，同名其他市场不再被名称匹配带入。
- 同名跨市场仅名称命中：两个实体都关联但置信度降至 0.6 并在证据中
  标 `AMBIGUOUS`，不合并。
- UNKNOWN 市场持仓：代码提及**不**匹配（无高置信代码匹配），仅名称
  匹配且置信度 0.5、证据标注待重同步修复；基金关联置信度随之封顶。
- 行业关联能力保留；证据含 security_id/market/exchange/别名/依据。

## 6. D05 披露日期质量治理

上游无披露日期列（探针证实），`disclosed_on` 继续 NULL、质量 WARNING；
`report_period`/`fetched_at` 不冒充披露日。质量状态现同时要求披露日
已知**且**市场已确认才 PASS。新增
`sync_service.holdings_quality_stats(db, fund_code)` 输出总量、披露已知/
缺失、市场分布、UNKNOWN 数、WARNING 数。012650 2025 年 183 条
`disclosed_on` 缺失 183（所有者库口径，VM 探针同批数据亦无披露列）；
2026 年 85 条同样全缺失（S02.3-C 探针）。实际公告日期数据源未找到，
如实保持 NULL，不虚构。

## 7. D06 测试

新增 `backend/tests/test_quant2_s023d.py`（29 项）：沪/深/北交所/港股
五位/美股/同名异市场/原始保留/未知市场/跨市场唯一约束/重复同步幂等/
历史污染原地修复/名称不符不认领/新闻跨市场/UNKNOWN 低置信/质量统计，
含重点映射 `00175→HK:00175`、`00425→HK:00425`、`00981→HK:00981`、
`000021→CN_SZ:000021`、`000063→CN_SZ:000063`、`000988→CN_SZ:000988`、
`688981→CN_SH:688981`（由原始代码形态支持，非硬编码名称）。断言均查
数据库实际写入。旧 B/C 测试期望更新为新 security_id 格式。

全量回归：backend **147 passed**、quant **22 passed**、frontend build
**PASS**；迁移 SQLite + 嵌入式 PG 升/降/升 PASS（非 Docker）。

## 8. 历史数据兼容与所有者环境待办（PENDING_OWNER）

所有者 lianghua-s023 执行顺序（不删数据）：

1. 拉取本分支最新 HEAD，重启 api 使 Alembic 升至 `0010_quant2_s023d`
   （或手动 `alembic upgrade head`），核对 `alembic current`。
2. 经持仓同步 API 重同步 012650 2025（及 2026）：预期历史 UNKNOWN 行
   原地修复（updated>0、inserted 仅新增期次），`000175` 等污染码消失、
   出现 `HK:00175/HK:00425/HK:00981`，总行数不异常膨胀；第二次同步
   inserted=0 幂等。
3. 核查残留 `market='UNKNOWN'` 清单：应只剩上游未再返回的历史行，
   清单回报后受审处理，不直接 UPDATE/DELETE。
4. 新闻关联重跑：company 关联应为 `HK:00175` 等 security_id 形式。
5. Docker PG 验收仍按 OWNER-ACCEPTANCE.md 执行回报。

在所有者回报前，其环境修复结果标 PENDING_OWNER，不宣称 PASS。

## 9. 最终验收报告（10 项）

1. 最新 Commit SHA：见交付消息（本报告随该提交入仓，远程 HEAD 核对）。
2. 修改文件：security_identity.py、models.py、providers/base.py、
   providers/akshare_provider.py、services/sync_service.py、
   services/news_service.py、api/news_routes.py、alembic 0010、
   tests（新增 s023d，更新 s023b/s023c 期望）、本报告、HANDOFF。
3. Alembic 当前版本：`0010_quant2_s023d`（head）。
4. 测试：backend 147 passed / 0 failed；quant 22 passed；build PASS；
   迁移 SQLite+嵌入式 PG 升/降/升 PASS（Docker BLOCKED 待所有者）。
5. A股/港股识别：探针原始形态证实并映射正确（见 §1/§7）；所有者库
   历史污染行待重同步修复（PENDING_OWNER）。
6. 历史持仓完整保留：迁移与修复均不删行，验证样本 8/8 保留、修复
   原地更新行 id 不变。
7. 错误市场归类：新同步路径无；历史 0 开头行标 UNKNOWN 不误归深市，
   修复前不参与高置信代码关联。
8. 重复记录：同步幂等 + 唯一约束含市场维度，测试覆盖无重复。
9. `disclosed_on` 缺失：012650 2025 年 183/183、2026 年 85/85
   （上游无此字段，NULL+WARNING，不虚构）。
10. 是否允许进入 S02.4：**CONDITIONAL**——工程与 VM 验证完成，但
    所有者环境迁移+重同步修复、Docker PG、新闻重跑回报齐备前不建议
    正式进入 S02.4；且 S02.3 封版与情绪人工标签（0/260）仍未完成。
