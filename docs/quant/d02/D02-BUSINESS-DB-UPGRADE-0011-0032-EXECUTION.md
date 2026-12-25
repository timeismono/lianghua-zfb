# 业务库升级执行报告（Alembic 0011 → 0032）

- 日期：2026-12-25 18:40–18:47 (Asia/Shanghai)，所有者已批准，先备份后升级
- 分支：`feature/d02-b-c02-authoritative-calendar`，升级代码候选
  `73c650257f808e1e9562da177a1d9d7b2bdb87e4`（演练归档 HEAD `3f9fba1`，
  Docker 323 PASS）；main `a0da1a2` 未合并、未改动
- 前置：`D02-BUSINESS-DB-UPGRADE-REHEARSAL-0011-0032.md` §4 清单逐项执行
- 门禁不变：正式研究 BLOCKED、权重 0、首次 NAV 同步未执行

## 1. 身份锁定（只读，升级前）

- Compose project `lianghua-s023` 恰 3 容器：db `cb447144c6b2`
  （postgres:16-alpine，healthy，卷 `lianghua-s023_postgres_data`）、
  api `e19f8b51f18d`（lianghua-s023-api）、frontend `ade5d107f6d3`
  （node:22-alpine），三者 labels project/service 与 working_dir
  （`lianghua-s023-review` 目录）逐项核对；未在业务 Compose 目录
  checkout/reset。db service running 恰一。
- 容器内只读回读：DB `private_fund_manager`、user `pfm`、PG 16.16、
  Alembic `0011_quant2_s023e`（1 行）、表 42（含 alembic_version），
  与基线逐项一致（见 §5 对账表）。quant2_funds code 集
  MD5（string_agg code 排序）`5e532e7a399c8c9dcc9e0ab20e17ede7`，
  distinct code 30,915、缺名 0，DB 大小 16,686,103 字节。
- 独立 clone `C:\Users\Public\lianghua-rehearsal-20261225`
  HEAD=73c6502、工作区干净。

## 2. 停应用写入

- api/frontend 原状态均为 running（18:39 启动），`docker stop -t 30`
  后均 exited（api 容器退出码 137、frontend 143）；db 保持 running。
- 停后复核：Alembic/表数/关键计数/code MD5 与基线逐项一致，
  其他连接数 0。
- 注意：旧 api 容器 env 中 `QUANT2_ENABLED/NEWS_ENABLED/
  AKSHARE_ENABLED=true`（既有部署状态，非本次设置）；升级临时容器
  22 个 `*_enabled` 开关经实测全 False。部署新代码时开关取值需
  所有者另行确认，本次未改任何开关配置。

## 3. 备份与隔离恢复验证（硬前置）

- 备份：db 容器内 `pg_dump -Fc`（引用容器 env 变量名，凭据未打印/
  未入日志）落容器内文件后 `docker cp` 到
  `C:\Users\Public\lianghua-backups\pfm-business-0011-20261225-184308.dump`
  （ASCII 路径；备份不入 Git、未回传 VM）。
- 大小 621,984 字节；SHA256
  `429ce8d4345bb3989502fa7755283b97457977747622a576a480ef46d63783f3`
  （容器内 sha256sum 与宿主 Get-FileHash 一致，恢复前复算一致）；
  `pg_restore --list` 退出 0，TOC 263 条。
- 隔离恢复：独立容器 `pfm-restore-verify-20261225` + 独立卷
  （postgres:16-alpine，与业务库同镜像，未发布端口），
  `pg_restore --exit-on-error` 退出 0；回读 Alembic 0011（1 行）、
  表 42、关键计数与 code MD5 与基线逐项一致。验证后隔离容器与卷
  已删除（残留 0）。恢复验证通过后才执行升级。

## 4. 升级执行

- 镜像：由独立 clone backend 构建 `pfm-upgrade-alembic:73c6502`
  （构建退出 0，保留在 PC 供部署参考）；`alembic heads` 单 head
  `0032_quant2_c09_cov`；开关默认全关（§2）。
- 方式：业务网络 `lianghua-s023_default` 内临时容器（--rm），
  DATABASE_URL 由 db 容器 env 在脚本内拼装（不打印、不落盘），
  单次 `alembic upgrade head`，应用保持停止。
- 2026-12-25T18:44:35+08:00 开始，18:44:41 结束（约 6 秒），
  退出码 0；0012→0032 共 21 步逐条 Running upgrade 日志完整，
  无报错、无重试。

## 5. 升级后核验与计数对账

- Alembic `0032_quant2_c09_cov`（1 行，单 head）；表 83
  （82 业务 + alembic_version，与演练预期一致）。
- 42 张存量表逐表行数与升级前逐项一致（0 不符），41 张新表全部
  0 行；quant2_funds code 集 MD5 与升级前一致
  （`5e532e7a399c8c9dcc9e0ab20e17ede7`）；只读冒烟
  funds LEFT JOIN holdings 31,182 行正常。

| 项 | 升级前 | 升级后 |
|---|---|---|
| Alembic | 0011_quant2_s023e | 0032_quant2_c09_cov |
| 表数（含 alembic_version） | 42 | 83 |
| quant2_funds | 30,915 | 30,915 |
| quant2_fund_nav | 0 | 0 |
| quant2_fund_holdings | 268 | 268 |
| quant2_news_items | 40 | 40 |
| quant2_news_entity_links | 97 | 97 |
| quant2_news_fund_impacts | 0 | 0 |
| 其余 35 张存量表 | 逐表计数 | 逐项相同（etfs 1、providers 11、news_events 9、fetch_runs 8、sentiment 57、sources 1、sync_runs 9、users 1、user_sessions 3，其余 0） |
| 新表 41 张 | 不存在 | 全部 0 行 |

## 6. 应用容器处置（待部署新代码）

- 旧 api 镜像实证无法在 0032 运行：以旧镜像对业务库执行
  `alembic current` 退出 255，
  `Can't locate revision identified by '0032_quant2_c09_cov'`；
  其启动命令为 `alembic upgrade head && uvicorn ...`，重启必失败
  并陷入 unless-stopped 重启循环。故 **api/frontend 保持停止**，
  未恢复原状态，待部署含 0032 代码的新 api 镜像后由所有者批准
  启动（并确认 §2 开关取值）。db 保持 running/healthy。
- 新镜像 `pfm-upgrade-alembic:73c6502` 对业务库
  `alembic current` 退出 0，显示 `0032_quant2_c09_cov (head)`。
- 容器内临时 dump 副本已删除；备份仅保留 §3 宿主路径一份。

## 7. 失败历史（如实保留，均未触碰业务库数据）

- 首轮 scp 参数转义失败、SSH config `~` 解析到 /root 致公钥失败，
  改绝对路径后通；未执行任何业务操作。
- docker inspect Go 模板中标签键引号被 PS5.1 剥离，模板解析失败；
  改 json labels 正则提取后核对通过。
- 一次 `docker inspect | ConvertFrom-Json` 因中文路径编码失败，
  inspect JSON（含 env 行）打印到该会话 stderr；运行时对凭据值
  做了脱敏显示，未记录、未写入任何文件/日志/证据包（证据包已
  grep 复核无凭据值）。后续脚本只取所需字段。
- 备份、恢复、升级、核验各步首跑通过，无重试、无参数变更。

## 8. 未覆盖项

- 新 api 代码部署与完整业务回归未跑（api 停机待部署，§6）；
  前端随之停机。
- 备份为单份本地文件（PC `C:\Users\Public\lianghua-backups\`），
  异地/第二份备份未做；restic 备份链未验证。
- 升级后新表写入、开关开启、首次 NAV 同步均未执行，逐项另批。
- 回滚路径：新表无数据时可 downgrade 0011（演练已证）；一旦新表
  写入，唯一回滚为恢复 §3 备份。
