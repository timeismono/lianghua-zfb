# S02.3-C 所有者本地验收单（lianghua-s023）

状态：**PENDING_OWNER**。开发 VM 无 Docker、无所有者库访问；本单命令在所有者
Windows PowerShell 逐条执行（等提示符回来再粘下一条）。未回报前，561980 修复、
港股污染、012650 2026 持仓、新闻复验、Docker PG 均不得标 PASS。
不删真实数据、不覆盖历史持仓、不虚构披露日、历史持仓不冒充当前持仓、
未知时间不回测、不合并 main、不实盘。AKShare 限流时只记录失败、不要反复重试。

## 0. 准备（路径按你的实际 checkout 改，只改这一处）

```powershell
Set-Location 'D:\ChatGPT\2026-12-15\files-mentioned-by-the-user-codex\lianghua-s023-review'
git status --porcelain
git fetch origin feature/quant-lab-2-s02-3-financial-news-center
git checkout feature/quant-lab-2-s02-3-financial-news-center
git pull --ff-only
git rev-parse HEAD
```

预期：`git status` 无输出（有本地改动先停下回报，勿覆盖）；
HEAD = `a446e9b93f3e9690ef28357fd9a76b407b44e0b6`（或其后仅文档提交，以回报时远程为准）。

```powershell
$C = @('compose','-p','lianghua-s023','-f','docker-compose.yml','-f','compose.s023.local.yml')
$Api = 'http://127.0.0.1:18000'
docker @C up -d --build api
docker @C ps
Invoke-RestMethod "$Api/health"
docker @C exec api alembic current
```

预期：db healthy、api Up、health ok、alembic `0009_quant2_s023 (head)`。
若你的端口/override 文件名不同，只改 $Api 与 $C 两行，后续不变。

登录（密码隐藏输入，不进聊天/文件）：

```powershell
$u = Read-Host '用户名'
$pw = Read-Host '密码' -AsSecureString
$plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($pw))
Invoke-RestMethod "$Api/api/v1/auth/login" -Method Post -ContentType 'application/json' -Body (@{username=$u;password=$plain} | ConvertTo-Json) -SessionVariable S | Out-Null
$plain = $null
$csrf = ($S.Cookies.GetCookies($Api) | Where-Object Name -eq 'pfm_csrf').Value
$H = @{'X-CSRF-Token' = $csrf}
```

预期：无报错、$csrf 非空。401/403 先停下回报状态码，不要改开关绕过。

## 1. ETF 561980 占位修复（同步元数据原地修复，不删数据）

```powershell
docker @C exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT code,name,quality_status,source FROM quant2_etfs WHERE code=''561980'';"'
Invoke-RestMethod "$Api/api/v1/quant2/data/sync/market" -Method Post -Headers $H -WebSession $S -ContentType 'application/json' -Body '{"etf_codes":["561980"],"index_codes":[],"days":30}'
docker @C exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT code,name,quality_status,source,fetched_at FROM quant2_etfs WHERE code=''561980'';"'
```

预期：同步 run status=completed（或如实 failed+限流 error，失败则停、勿反复重试）；
修复后 name 为真实名称（如半导体设备ETF招商，以上游为准）而非 `561980`、
quality_status 非 UNKNOWN。回报：修复前后两条 SELECT + run 的 status/error。

## 2. 历史港股代码污染检查（只查不删）

```powershell
docker @C exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT DISTINCT security_code,security_name FROM quant2_fund_holdings WHERE security_code IS NOT NULL AND (length(security_code)<6 OR security_code LIKE ''000%'') ORDER BY 1,2;"'
docker @C exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT count(*) AS hk_like_rows FROM quant2_fund_holdings WHERE length(security_code)=5;"'
```

判读：5 位码（如 00700）是修复后正确港股格式；6 位 `000xxx` 且名称为港股公司
（如腾讯控股）即历史 zfill 污染，须与深市真代码逐行人工对照。
发现污染不要直接 UPDATE/DELETE，回报清单，由后续受审重采处理。回报：两条输出全文。

## 3. 012650 补采 2026 持仓（单基金，幂等复验）

```powershell
docker @C exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT report_period,count(*),count(disclosed_on) AS disclosed_known FROM quant2_fund_holdings WHERE fund_code=''012650'' GROUP BY 1 ORDER BY 1;"'
Invoke-RestMethod "$Api/api/v1/quant2/data/sync/holdings" -Method Post -Headers $H -WebSession $S -ContentType 'application/json' -Body '{"code":"012650","year":2026}'
Invoke-RestMethod "$Api/api/v1/quant2/data/sync/holdings" -Method Post -Headers $H -WebSession $S -ContentType 'application/json' -Body '{"code":"012650","year":2026}'
docker @C exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT report_period,count(*),count(disclosed_on) AS disclosed_known,min(quality_status),max(quality_status) FROM quant2_fund_holdings WHERE fund_code=''012650'' GROUP BY 1 ORDER BY 1;"'
```

预期：第一次 inserted>0（2026 报告期；上游暂无 2026 数据则 inserted=0，如实回报，
不算故障也不许拿 2025 冒充）；第二次 inserted=0、skipped=第一次 fetched；
disclosed_known 可为 0 且 quality=WARNING（未知不虚构）。回报：两次 run + 前后 SELECT。

## 4. 新闻关联复验（真实采集 + 幂等）

```powershell
docker @C exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT entity_type,count(*) FROM quant2_news_entity_links GROUP BY 1 ORDER BY 1;"'
Invoke-RestMethod "$Api/api/v1/quant2/news/collection/run" -Method Post -Headers $H -WebSession $S -ContentType 'application/json' -Body '{"source":"google_news_rss","query":"半导体设备ETF招商 561980","max_items":10}'
Invoke-RestMethod "$Api/api/v1/quant2/news/collection/run" -Method Post -Headers $H -WebSession $S -ContentType 'application/json' -Body '{"source":"google_news_rss","query":"海光信息 688041","max_items":10}'
docker @C exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT entity_type,count(*) FROM quant2_news_entity_links GROUP BY 1 ORDER BY 1;"'
docker @C exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT entity_type,entity_id,entity_name,relation_type,confidence,left(evidence,120) AS evidence FROM quant2_news_entity_links ORDER BY created_at DESC LIMIT 15;"'
```

预期：company/etf/fund/industry 按新闻实际提及产生（未提及不产生，0 不是故障）；
561980 档案修复后 etf 关联出现 entity_id 含 561980；company 为合格身份如 SH:688041；
证据含权重/报告期/时效或 metadata_only 标注。再把上面两条 collection/run 原样重跑一次，
然后重跑 entity_type 统计：预期 links 总数不增（重复新闻 duplicates 增、inserted=0 或仅新新闻）。
回报：前后统计、15 条明细、两次采集 run 结果。

## 5. T+1 规则抽查（容器内，纯模拟）

```powershell
$code = @'
from datetime import datetime
from zoneinfo import ZoneInfo
from app.trading_rules import timing_for_submission, execution_for_signal, DEFAULT_CALENDAR
tz = ZoneInfo("Asia/Shanghai")
print("basis", DEFAULT_CALENDAR.basis)
print("before15", timing_for_submission(datetime(2026,12,18,14,59,tzinfo=tz), "subscribe"))
print("after15", timing_for_submission(datetime(2026,12,18,15,0,tzinfo=tz), "subscribe"))
print("friday_after_close_news", execution_for_signal(datetime(2026,12,18,16,0,tzinfo=tz), datetime(2026,12,18,16,0,tzinfo=tz)))
'@
$code | docker @C exec -T api python -
```

预期：basis=`weekday_only_holidays_not_configured`（未接权威日历，CONDITIONAL 保留）；
14:59 净值日=当日、15:00 净值日=下一交易日；周五盘后信号净值日为下周一、确认再顺延。
完整 8 项测试在仓库 backend/tests/test_trading_rules_t1.py（api 镜像不含 tests，
宿主机有 Python 环境时可跑 pytest；无则以本抽查+CI 记录为准并如实标注）。
回报：三行输出全文。

## 6. Docker PG 结构与回滚（仅此隔离库，严禁生产库 downgrade）

按 docs/quant/s02-3/DOCKER-PG-ACCEPTANCE.md 的 C/D 步执行并回报：
8 张 quant2_news* 表、alembic current、downgrade -1 后旧表完好、upgrade head 回 0009。
关停 `docker @C down`（不要 -v）。

## 回报清单（发回聊天，勿含密码/.env）
1) HEAD 与 git status；2) health+alembic；3) 561980 前后 SELECT+run；
4) 港股两条输出；5) 012650 两次 run+前后 SELECT；6) 新闻前后统计+明细+幂等重跑结果；
7) T+1 三行输出；8) Docker PG C/D 输出。全部回报后才判定 GO/CONDITIONAL GO。

## 附：开发 VM 侧复验记录（2026-12-17，非所有者环境证据）

- 回归重跑：backend **118 passed**（含 T+1 8 项）、quant **22 passed**、frontend build **PASS**。
- T+1 日历口径确认：`DEFAULT_CALENDAR.basis = weekday_only_holidays_not_configured`
  （周一至周五、未接权威交易日历），CONDITIONAL 状态保留。
- AKShare 单次探针（各一次、未反复请求）：ETF 列表 `fund_etf_spot_em` 东财
  push2delay 502 **BLOCKED**，561980 元数据 VM 侧未能取得，所有者库修复仍
  PENDING_OWNER（上游恢复后按上文第 1 步执行）；012650/2026 持仓单次成功
  **85 条**（2026 Q1/Q2/Q3 三个报告期，disclosed_on 已知 0/85，继续 WARNING），
  证明上游已有 2026 数据，所有者库补采预期 inserted>0。
- 港股污染逻辑隔离验证：`00700/700 → HK:00700`（存储 00700，不再 zfill(6)）；
  历史污染行 `000700` 仍识别为 SZ:000700 不静默重释，须所有者库按上文第 2 步
  人工对照清单处理。
