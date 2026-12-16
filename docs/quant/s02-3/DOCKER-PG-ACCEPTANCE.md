# S02.3 Docker PostgreSQL 验收（所有者 Windows PC 执行）

状态：**BLOCKED（待所有者执行）**。开发环境为无 Docker 的 Linux VM，无法访问所有者
Windows Docker；嵌入式 PostgreSQL 16.2 迁移升/降/升已验，但**不替代** Docker 验收。
以下命令在所有者 PC 的 PowerShell 逐条执行（等提示符回来再粘下一条），全部在全新
隔离目录与独立 Compose Project 中进行，不连接生产库、不删原有卷、不改生产配置。
已知坑：仓库 docker-compose.yml 未把 QUANT2_ENABLED / NEWS_ENABLED /
AKSHARE_ENABLED 透传进 api 容器，只改 .env 新闻接口会 404；第 B 步用本地
override 文件补透传（不进 Git）。其余开关保持关闭。

## A. 环境检查

```powershell
docker version
docker compose version
Set-Location 'D:\ChatGPT\2026-12-15\files-mentioned-by-the-user-codex'
git clone https://github.com/timeismono/lianghua-zfb.git lianghua-s023-review
Set-Location 'D:\ChatGPT\2026-12-15\files-mentioned-by-the-user-codex\lianghua-s023-review'
git checkout feature/quant-lab-2-s02-3-financial-news-center
git rev-parse HEAD
```

预期 HEAD 与 FINAL-REPORT 记录的最终 SHA 一致；不一致停下回报。

## B. 启动隔离 PostgreSQL 与应用栈

```powershell
Copy-Item .env.example .env
notepad .env
```

把 POSTGRES_PASSWORD 改为自有随机串（仅字母数字），保存；密码不发聊天、不进 Git。

```powershell
$lines = @(
'services:',
'  api:',
'    ports: !override',
'      - "127.0.0.1:18000:8000"',
'    environment:',
'      QUANT2_ENABLED: "true"',
'      NEWS_ENABLED: "true"',
'      AKSHARE_ENABLED: "true"',
'  frontend:',
'    ports: !override',
'      - "127.0.0.1:15173:5173"'
)
Set-Content -Path compose.s023.local.yml -Value $lines -Encoding utf8
docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml up -d --build
docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml ps
```

预期 db healthy、api/frontend Up（独立项目 lianghua-s023、全新卷、端口避开隧道栈）。

## C. 迁移与结构检查

```powershell
docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml exec api alembic current
Invoke-RestMethod http://127.0.0.1:18000/health
docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml exec db psql -U postgres -d postgres -c "\dt quant2_news*"
```

预期 alembic `0009_quant2_s023 (head)`、health ok、8 张新表存在
（providers/stock_daily/news_sources/fetch_runs/items/events/sentiment_snapshots/
entity_links 以实际表名为准）。索引/唯一/外键用 `\d <表名>` 逐表核对并截图留档。

## D. 数据与回滚测试（仅此隔离可销毁库）

```powershell
docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml exec api python -m app.bootstrap_admin
```

隐藏输入建本机账号后浏览器开 http://127.0.0.1:15173 登录，进金融情报八页，
在数据源监控页确认各源状态，新闻中心手动采集一次后核对新闻/Provider/情绪/关联
可读。回滚验证（只在此隔离库）：

```powershell
docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml exec api alembic downgrade -1
docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml exec api alembic current
docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml exec api alembic upgrade head
docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml exec api alembic current
```

预期降至前一版本时 S02.3 新表删除、S01/S02/S02.1/S02.2 表与基金/持仓/账本表完好，
再升回 0009_quant2_s023 (head)。严禁对生产库 downgrade。

## E. 输出与关停

回报：C 步三条输出、八页任一截图、D 步降/升 alembic 输出。关停保留卷：

```powershell
docker compose -p lianghua-s023 -f docker-compose.yml -f compose.s023.local.yml down
```

不要加 -v。原目录与 lianghua-quant-review 隧道栈全程不动。
在所有者回报真实结果前，本项状态保持 BLOCKED，不得写 PASS。
