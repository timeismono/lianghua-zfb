# D02-B-C02 业务数据库验收只读审查

状态：**BUSINESS_DB_AUDIT=NOT_RUN**（真实业务库尚未运行）。
available_at / PIT / 业务库日历适用性保持 NOT_RUN，
不得由隔离 Docker 验收推断。C02 最终验收未宣布通过。

审查对象：证据包 `D02-B-C02-BUSINESS-DB-CLOSURE-EVIDENCE.zip`
（SHA256 `a9cbfd85b4247ec59e70cbe36096bd29c706d03d850913c2f203b6ddae022be0`，
包内 SHA256SUMS 复核全 OK；原始 JUnit、Manifest、业务库
运行日志不在包内，哈希为所有者提供、待原件归档）。

## 1. 结论：原脚本可安全使用，无需修改

已验收候选 `1481539c2ae692a7015e5086f297689dfd76f9e1`
的核验脚本
`docs/quant/d02/D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1`
（LF SHA256 `9b15fc71869e34907432f3e36d75a352526618d226be00c0462056892e8a6d84`，
git blob `c33b3fe5f163bf6ec2468e612a616ed6ad7c6b58`，
与证据包副本逐字节一致）可原样用于真实业务库只读核验。
本轮不改脚本，因此 1481539 的 W1/Docker 隔离验收证据
不失效、无需重跑。唯一需要修正的是闭环文档
`D02-B-C02-BUSINESS-DB-READONLY-CLOSURE.md` §2 的命令：
它把「候选仓库目录」与「S023 Compose 工作目录」写成
同一个 `lianghua-s023-review`，二者不得假定相同，
以本文 §4 命令为准，闭环文档该段命令作废。

## 2. 两个路径的语义（不得混同）

| 路径 | 用途 | 取值 |
|---|---|---|
| 候选仓库路径 | 确认 HEAD=1481539、读取核验脚本文件 | 所有者验收时的工作目录 `C:\Users\曹天赐\lianghua-s023-review`（W1/Docker 验收在此完成）；只在此目录核 HEAD/status，不 checkout/reset/覆盖 |
| S023 Compose 工作目录 | 与业务容器 `com.docker.compose.project.working_dir` 标签精确比较，即脚本 `-ProjectDir` 参数 | 必须等于容器标签实测值，由 §4 第 3 步只读发现后填入；不得预设等于候选仓库路径 |

脚本 `-ProjectDir` 只做两件事：本地目录存在性检查、
与 working_dir 标签字符串比较（大小写不敏感、去尾斜杠）。
它不读取该目录的 compose 文件、不启动服务。因此即使
两目录不同，脚本路径用候选仓库的绝对路径、
`-ProjectDir` 用标签实测值即可；禁止为迁就脚本去
业务 Compose 目录 checkout 或覆盖文件。若标签目录在
本机已不存在，脚本在身份检查前以
`NOT_ACCESSIBLE / project_dir_not_found` 停止——这是
停止条件，回传输出，不要新建空目录冒充。

## 3. 表名合同核对（仓库合同预期 vs 业务库实测）

仓库合同（候选 1481539 模型+迁移链实查）：

- `quant2_funds`、`quant2_fund_nav`、`quant2_fund_holdings`
  由迁移 `0005_quant2` 创建，`quant2_funds.code/name`
  列同迁移定义；ORM `Quant2Fund`/`Quant2FundNav`
  （`backend/app/models.py`）表名一致。
- 迁移链 0005→0006→0007→0008→`0009_quant2_s023`
  无 rename/drop 上述三表（0005 downgrade 中的 drop
  不在 upgrade 路径）；`quant2_news_items`、
  `quant2_news_entity_links` 由 0009 创建。
- `funds` 是 0001 起的业务持仓基金表（ORM `Fund`），
  与 quant2 档案表是两张不同的表，脚本不查它正确。
- `quant2_nav_series` 在候选仓库 backend 中不存在，
  属历史记录名称，不是当前合同，脚本不查它正确。

结论：脚本必需表 `alembic_version`+`quant2_funds`+
`quant2_fund_nav`、可选表 holdings/news_items/
entity_links、必需列 `quant2_funds.code/name` 与预期
0009 业务库合同一致，无需修改。以上是**仓库合同预期**；
业务库实际表/列/版本以脚本 information_schema 发现与
ALEMBIC 行实测为准，实测不符时脚本输出
SCHEMA_MISMATCH / VERSION_MISMATCH 并停止，
不得删断言或改预期制造通过。

## 4. 只读边界与敏感信息审查

- 容器身份：枚举全部容器、结构化 JSON 读 Compose
  标签，project+service 精确唯一、working_dir 标签
  与 `-ProjectDir` 精确一致、无单容器 fallback、
  镜像名不作身份；多候选/标签缺失/目录不符
  IDENTITY_MISMATCH 退出 2；容器停止 NOT_ACCESSIBLE，
  脚本不启动任何服务。
- inspect 敏感面：`docker inspect` 全量 JSON（含
  Config.Env，可能含密码）只进入进程内存，脚本仅
  提取 Id/Name/Image/Running 与三项标签；stdout
  不写日志、不打印。日志只记候选 name/running/
  标签三项。残余风险：docker stderr 原样入日志
  （正常 inspect/psql 错误不含凭据）；异常 trap 记录
  异常类型与消息。回传日志前所有者可目视确认无密码，
  发现即停止回传并报告。
- 凭据：只 `printenv POSTGRES_USER/POSTGRES_DB`
  （值校验为标识符后用作 -U/-d，本身不打印，
  日志只记 present_validated_not_printed），
  从不读 POSTGRES_PASSWORD、不读 .env、不 dump compose。
- SQL：三段均 BEGIN TRANSACTION READ ONLY +
  SET LOCAL statement_timeout（30s/30s/60s）+ ROLLBACK，
  psql ON_ERROR_STOP=1，UTF-8 stdin，无容器 shell；
  全部为 SELECT（身份/发现/计数），无写入语句。
- 超时/退出码：每条 docker 调用默认 90s 超时杀进程；
  终态唯一 `BUSINESS_DB_AUDIT_STATUS=`，仅
  VERIFIED_READONLY 退出 0，其余七态退出 2；
  日志 GUID 唯一名只追加。
- 已知未覆盖（NOT_RUN）：available_at/PIT、日历合同
  适用、逐行质量；387,768 保持 NOT_ACCESSIBLE。

## 5. 所有者分步命令（PS5.1，逐条粘贴等提示符）

前置：Docker Desktop 已运行、业务 db 容器已在运行
（不要 compose up、不要启动 api、不要停/重建容器）。

第 1 步，候选仓库核身份（只读，不 checkout）：

```powershell
Set-Location 'C:\Users\曹天赐\lianghua-s023-review'
git status --porcelain
git rev-parse HEAD
git rev-parse 'HEAD:docs/quant/d02/D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1'
```

预期：status 无输出；HEAD =
`1481539c2ae692a7015e5086f297689dfd76f9e1`；blob =
`c33b3fe5f163bf6ec2468e612a616ed6ad7c6b58`
（blob 校验不受 autocrlf 影响；不要用 Get-FileHash
比对 LF SHA256，CRLF 工作区副本哈希必然不同）。
任一不符立即停止回传，不要 checkout/reset 覆盖。

第 2 步，只读发现业务容器标签（只取标签，不取 Env）：

```powershell
docker ps -a --filter 'label=com.docker.compose.project=lianghua-s023' --filter 'label=com.docker.compose.service=db' --format '{{.ID}} {{.Names}} {{.State}}'
```

预期恰一行且 State=running。零行/多行/非 running
立即停止回传，不要启动或重建。把该行 ID 填入下条
（尖括号处替换为实测 ID 后再粘贴）：

```powershell
docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}|{{index .Config.Labels "com.docker.compose.service"}}|{{index .Config.Labels "com.docker.compose.project.working_dir"}}' <容器ID>
```

预期：`lianghua-s023|db|<Compose工作目录>`。
第三段即 `-ProjectDir` 应填值（原样抄录，含中文/
空格时下条命令中用单引号包住）。标签缺失或与
project/service 不符立即停止。

第 3 步，运行核验（脚本路径=候选仓库绝对路径，
-ProjectDir=上步标签实测值；下方以标签值恰为
lianghua-s023-review 为例，实测不同必须替换）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File 'C:\Users\曹天赐\lianghua-s023-review\docs\quant\d02\D02-B-C02-R2A-R1-Business-DB-ReadOnly-Verify.ps1' -ProjectDir 'C:\Users\曹天赐\lianghua-s023-review' -ComposeProject 'lianghua-s023' -ComposeService 'db' -ExpectedDatabase 'private_fund_manager' -ExpectedUser 'pfm' -ExpectedAlembic '0009_quant2_s023'
$LASTEXITCODE
```

预期成功：末尾
`BUSINESS_DB_AUDIT_STATUS=VERIFIED_READONLY`、
退出码 0，日志含 IDENTITY/TABLE/COLUMN/ALEMBIC/
COUNT 行与 `log=` 路径。任一其他状态或退出码 2：
立即停止，不要改参数重试、不要迁移/启动服务，
原样回传。

回传证据：上述每步完整输出、`$LASTEXITCODE`、
`log=` 指向的日志文件原件。回传前目视确认日志
无密码。收到后判定 B1–B4；在此之前
BUSINESS_DB_AUDIT=NOT_RUN，C02 最终验收不宣布通过，
不合并 main。
