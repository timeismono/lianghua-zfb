# TomijiRou/private-fund-manager 量化引擎开发交接 · 2026-12-15

请继续原有 Vue 3 + TypeScript + Vite、FastAPI、SQLAlchemy 2、PostgreSQL 16、Alembic、Docker Compose 项目，只做 Q00–Q03。Q00–Q03 均已 CONDITIONAL_PASS（见各阶段报告），用户电脑隔离目录 Docker 构建/容器联调已于 2026-12-15 通过（五容器 Up、worker healthy、/health ok、alembic 0004_quant head、qlib/chronos 容器内冒烟通过），真实数据端到端工程链路已于 2026-12-16 在隔离环境验收通过（见 Q02.md/Q03.md 末节），但 Qlib 未跑赢零收益基线、Chronos 精度待未来实际值验证，整体仍 CONDITIONAL_PASS；不得擅自进入 Q04。目标为中国场外公募基金，日频默认未来 20 个交易日。先读 README.md、docs/quant 和本文件，核对当前分支。不要重建主系统，不要把旧 VSEP 游戏或 Fund20 示例混进来。

## 仓库说明
本仓库已合入原项目 PR 1 的 7786fd3d8ed99b38fe58a803fdbe1aa0ae4555fe 文件快照及 Q00、Q01 改动。下方 SHA 属于原本地开发历史。请从本仓库 main 新建分支继续。日志已隐藏本机工作路径。模型权重、数据库、密钥均不随仓库分发。

## 已完成的代码与证据
- Q00 CONDITIONAL_PASS · f5ad89fb63a99e8c34ad352d795bb562deda8f8d
  compose.quant.yml 为可选 overlay，两个私网 CPU worker 无数据库凭据，无宿主机推理端口。quant/Dockerfile、qlib.in/lock、chronos.in/lock，Linux amd64 哈希锁。Qlib Python 3.11 + NumPy 1.26.4，Chronos Python 3.12 + NumPy 2.2.6。quant/server.py 仅为 HTTP 框架，按 MODEL 延迟导入，真正的 baseline.py 和 mini.py 尚不存在。健康检查只证明 HTTP 可达。Windows 两环境 pip check 通过，Qlib LGBModel 导入成功，quant/test_runtime.py 两项通过，含健康检查和拒绝非法请求。日志 docs/quant/Q00.txt、runtime.txt。Docker 命令不可用，只解析过 YAML，尚未验证最终合并配置、构建镜像或容器联调。
- Q01 CONDITIONAL_PASS · 9b874a4752f91dd628012c09e6b5bb4a7eb86b28
  backend/app/api/daily_quotes.py 支持可选带时区 available_at，csv_quotes.py 支持披露时间列。沿用 daily_quotes.payload，无新迁移。backend/app/quant_data.py 的 series(db, fund_id, cutoff, cadence) 读取同市场、代码、份额的 nav，双白名单 QUANT_FUNDS 和 QUANT_SOURCES 默认空，逗号分隔。输出 fund_id、share_class、nav_date、available_at、unit_nav、accumulated_nav、source、quality_status。后两类净值以十进制字符串或空值传递。缺少披露时间、重复、乱序、过大间隔、过期或极端跳变等会拒绝。最多最近 2000 条，至少 32 条。日周月频按间隔启发式检查，未接入交易日历。backend/tests/test_quant_data.py 两项通过，SQLite 合成样本，日志 docs/quant/Q01.txt。全量回归、真实历史、PostgreSQL 联调均未验收。
- Q02、Q03 CONDITIONAL_PASS（2026-12-15，分支 feature/q00-q03）· 持久化（Alembic 0004_quant）、统一 API（默认关闭、所有者隔离）、任务调度器、quant/baseline.py（Qlib LGBModel walk-forward）、quant/mini.py（Chronos-3 Mini 本地权重 q10/q50/q90）已实现；真实 Qlib 训练与真实 Chronos 推理均在合成数据上冒烟通过，真实 PostgreSQL（隔离 pgserver）迁移/领取冒烟通过。仍无授权真实基金历史证据、无超额收益证据；Docker 构建/容器联调已在用户电脑隔离目录通过（见 Q00.md/Q02.md/Q03.md）。详见 Q02.md/Q03.md 与 Q02.txt/Q03.txt。未对用户实际数据库执行迁移。

- 2026-12-16 短板修复（所有者批准 6 项清单）：worker ThreadingHTTPServer+readiness、真实峰谷回撤、walk-forward 步长加密+OOS 报告、pinball/CRPS 近似评分、备份校验含 0004_quant 表、基准导入 API、accumulated_nav 总回报口径（nav_basis 标注）。backend 37 passed、quant 21 passed（合成）。未引入 AKShare/第三方抓取/新重依赖。仍 CONDITIONAL_PASS，见 Q02.md/Q03.md 末节。2026-12-16 用户电脑隔离目录已 pull 12b0d1f 并重建容器：/health ok，qlib readiness `ready:true qlib/lightgbm importable`，chronos readiness `ready:true chronos weights present, SHA256 verified`，容器重验通过。

- 2026-12-16 真实数据端到端验收（所有者隔离环境 lianghua-quant-review）：易方达 110011 共 1276 条（2021-09-10..2026-12-15，source=efunds-official，available_at 为 T+2 零点保守假设、非真实披露时刻）导入隔离库，QUANT_ENABLED 与双白名单仅隔离环境开启。Chronos 任务 dc33f4d1 succeeded（快照 1275 点、20 条预测、nav_basis=total_return、趋势 -0.44%、q10 回撤 -8.70%）；Qlib 任务 fe42ab59 succeeded（972ff6e 修复后，20 折 walk-forward MAE 0.02863 vs 零收益基线 0.02725、方向准确率 0.50、beats_zero_baseline_mae=false）。工程链路验收通过，模型有效性未证，整体仍 CONDITIONAL_PASS。合并 main 与对现有库迁移启用需所有者批准（启用前备份）；Q04 未授权。

- 2026-12-16 Restic 真实备份恢复验证 PASS（隔离环境，详见 RESTORE-VERIFICATION.md）：加密仓库初始化（repo 42cae9949a，口令未入 Git），真实备份快照 5ae8ba22（2026-12-16 09:50:57 CST，137.207 KiB，manifest schema=0004_quant/users=1/funds=1/quotes=1276/quant_jobs=4/quant_forecasts=60），restore-verify 恢复至隔离库 pfm_restore_verify_20261216015137_1 并校验 Alembic 版本、核心表、0004_quant 四表与 manifest 计数零差异，RESTORE_VERIFY_PASS elapsed_seconds=2；API 指向恢复库实测 HEALTH/LOGIN/FUNDS/FORECASTS 均 200。RTO 实测 2 秒（137 KiB 小库，不代表大库）；RPO 本次快照零丢失，但仅单个手动快照、无定时计划，生产 RPO 需装定时备份后另行评估。未覆盖隔离主库/现有库。Q02/Q03 仍 CONDITIONAL_PASS；合并 main、现有库启用、Q04 仍待所有者批准。

## 下一步开发顺序
1. 补 Q00/Q01 验收。用隔离测试库执行 backend 下 python -m alembic upgrade head、python -m alembic check、python -m pytest -q，quant 下 python -m unittest -v test_runtime。配置测试用 .env，运行 docker compose -f docker-compose.yml -f compose.quant.yml --profile quant config --quiet，再构建并联调。补 CSV、JSON 端到端披露时间测试。审核数据来源授权，现有 source 是导入者提供的标签，不能单凭标签判定来源可信。旧无时间记录应走受审的独立补录流程，禁止倒填虚构时间。补真实交易日历与缺报识别，未验证时只能称 20 次披露。处理分红拆分对单位净值收益的影响，区分原始净值和总回报。
2. Q02 先做持久化和任务隔离。backend/app/models.py 和 backend/alembic/versions/ 现有 head 0003_holdings。新增 Alembic 可回滚迁移，持久化模型版本、任务所有者、状态、参数、时间、快照及哈希、评估、预测和失败原因。原库无独立指数表，建议新建获授权本地指数序列表，带 available_at，不可将 ETF 冒充指数。后台调度独立服务领取任务，行锁、超时恢复、幂等、失败隔离。worker 仅接收经过授权和时间过滤的有限数据，禁任意 URL、路径和代码。
3. 在 backend/app/main.py 注册 /api/v1 下 GET /quant/models、POST /quant/jobs、GET /quant/jobs/{job_id}、GET /funds/{fund_id}/forecasts、POST /quant/backtests。复用 app.api.deps.get_current_user、require_csrf，任务和结果按所有者隔离。缺省关闭，测试未登录、跨用户、CSRF、并发和失败场景。
4. quant/baseline.py 实现 predict(request) 返回字典。实现 FundDataProvider 接入真实 Qlib LGBModel 和 LightGBM，收益、滚动收益、波动、回撤、指数特征。以每个历史决策时刻的可见数据构建特征，不能只按任务最终 cutoff 过滤。训练标签在验证开始前已披露，验证标签在测试前已披露，隔离跨界预测窗口，滚动样本外测试，比较零收益或净值不变基线，保留每折训练时间、参数和误差。禁止未来泄漏。
5. quant/mini.py 实现 predict(request)。官方 https://huggingface.co/amazon/chronos-3-mini/tree/5cb6b99d5bc3d8c2817dd54045e683835aba4746 。请在 imports/models/chronos-3-mini 放置下列两文件，Docker 只读挂载 /models/mini。异机须从受控存储准备并复核许可证、固定版本和 SHA256。
   - config.json 3cef5aa4c2a8621292c12b2918b43a817a303efca30af38859726c4245a7b014
   - model.safetensors dc42c2b3f18cfac3838af76fc325a54a88ddf44b170268a80f719b133504ca4c
   启动时拒绝不匹配文件和符号链接。使用 chronos-forecasting 3.0.0 的 Chronos3Pipeline 本地 CPU 加载，禁远程代码和在线回退，predict_quantiles 显式 cross_learning=False，单基金及批量多步 q10、q50 中位、q90，验证形状、有限性、正值、顺序、披露频率，记录耗时与版本。检查预训练截止时间，无法确认历史污染时不声称严格样本外。
6. 每阶段提交代码、必要迁移、Compose 配置、单元及集成测试、真实运行日志、阶段报告和 Git SHA。缺少授权真实数据、许可不明或未超过基准只能 BLOCKED 或 CONDITIONAL_PASS。合成测试仅作工程验证。不得擅自进入 Q04。

## 安全边界
禁止实盘、自动下单、券商接入、修改实际持仓或收益账本。禁止擅自抓取外部基金数据，禁止将大型模型依赖装入主 API。不得运行模型生成的未经审核代码。不要上传密钥、真实账户或数据库。


## CI
当前 GitHub 凭据缺少 workflow 权限。原 CI 配置保存在 docs/quant/p01-ci.yml.example，未启用。具备权限后可审核并移至 .github/workflows/p01-ci.yml。

- 2026-12-16 Quant Lab 2.0 S01 数据中心（分支 feature/quant-lab-2-s01-data-center，基线 S00 121fa7f，未合并 main）：QUANT2/调度/AKSHARE/TUSHARE 四开关默认关；AKShare 1.20.81 真实采集基金 30838 只、样本净值 13341 条、持仓 123 条入库隔离库，增量去重有效，ETF/指数被东财限流 BLOCKED 如实记录；Alembic 0005_quant2 新增 10 表可回滚（SQLite 验证，PG 待隔离栈）；backend 47 + quant 22 测试通过，前端数据中心页 build 通过（截图待隔离环境）。详见 S01-DATA-CENTER-REPORT.md。结论 PARTIAL，模型决策权限不变。
- 2026-12-16 Quant Lab 2.0 S01.1 补充验收（分支 feature/quant-lab-2-s01-1-acceptance，基线 S01 80f2839，未合并 main）：真实 PostgreSQL 16.2（嵌入式，非 Docker）迁移 0005_quant2 upgrade/downgrade/upgrade 全通、10 表/唯一约束/幂等验证、原业务表完好；4 条 WARNING 逐条复核均为 CORPORATE_ACTION（000001 分红、161725 三次份额折算，真实接口证据）；新增净值批量采集（P0-P3 优先级队列/断点续传/日额度/暂停恢复，真实样本 13341 条入 PG）；浏览器真实截图 7 张（docs/quant/screenshots/s01-1/）；backend 51 + quant 22 + build 通过；ETF 现货/指数仍东财限流 BLOCKED（ETF 日线接口 14:06Z 实证返回 12 行）。结论 CONDITIONAL_PASS，详见 S01-1-ACCEPTANCE-REPORT.md。五开关默认关，模型决策权限不变，停等验收不进 S02。
- 2026-12-16 Quant Lab 2.0 S02 基金筛选（分支 feature/quant-lab-2-s02-fund-screener，基线 S01.1 18fe33e，未合并 main）：分类/覆盖门禁（≥252 样本、完整率≥98% 按 243 交易日/年、陈旧≤14 天、累计净值总回报口径、份额确认）/多因子/同类百分位评分（权重版本化、缺失不填零）/筛选/对比/模板研究报告/walk-forward 验证全链实现；真实隔离 PG：档案 30838、扩样本 15 只净值 53790 条、正式评分 13 只（债券2/混合3/指数4/股票3/QDII1）、排除 30825 原因可追溯；验证 PARTIAL（15 只、12 窗、mean Rank IC 0.0932 符号不稳定，不宣称预测力）；Alembic 0006_quant2_screener 嵌入式 PG 升/降/升通（Docker 补验待所有者 PC）；backend 59 + quant 22 + build 通过，截图 docs/quant/screenshots/s02/。结论 PARTIAL，详见 S02-FUND-SCREENER-REPORT.md。五开关默认关，Qlib/Chronos 权重 0，停等验收不进 S03。
- 2026-12-16 Quant Lab 2.0 S02.1 扩容与有效性验证（分支 feature/quant-lab-2-s02-1-validation-expansion，基线 S02 940e9c5，未合并 main）：真实扩容档案 30927、净值 387768 条/144 只、正式评分 116 只（股票23/混合25/债券23/指数24/QDII17/ETF4，独立主体116，未降252/98%门槛；修复 ETF 分类不可达与雪球成立时间/规模映射）；评分可信度系统（真实分布 MEDIUM 116/HIGH 0）；权重扰动 Top20 重合 0.971 但时间窗口 Spearman 仅 0.63-0.79；扩大 walk-forward 134 主体/7 窗 Mean Rank IC 0.021、Bootstrap CI [-0.024,0.055] 跨零、Top20 5.63% 低于等权 6.84%，评分预测区分能力未证；费用 COST_DATA_INCOMPLETE、幸存者 SURVIVORSHIP_BIAS_UNRESOLVED、Docker PG 仍 BLOCKED 待所有者 PC；Alembic 0007 新增 3 表嵌入式 PG 升降通；backend 70 + quant 22 + build 通过，截图 docs/quant/screenshots/s02-1/。结论 PARTIAL，详见 S02-1-VALIDATION-EXPANSION-REPORT.md。五开关默认关，Qlib/Chronos 权重 0，停等验收不进 S03。
- 2026-12-16/17 Quant Lab 2.0 S02.2 因子诊断（分支 feature/quant-lab-2-s02-2-factor-diagnostics，基线 S02.1 fa836e9，未合并 main）：因子注册表 34 条（22 实现/12 不可算）、单因子 IC 704 尝试 BH FDR 无一显著（最小 q≈0.40，return_6m/1y IC≈0.11 q=0.73）、相关 30 对 |rho|≥0.7/VIF 最高 185/条件数 2048（13 因子约 3 独立维度）、消融 A-H 全部 CI 跨零、Nested WF 封存期原始评分 IC=-0.189 显著反向、精简候选 -0.122，均未优于等权；新评分 EXPERIMENTAL，原始评分仅描述工具。真实重采集 137 主体/1708 面板行（隔离 SQLite，非 PG 验收）；Alembic 0008 新增 5 表；backend 81 + quant 22 + build 通过，截图 docs/quant/screenshots/s02-2/。详见 S02-2-FACTOR-DIAGNOSTICS-REPORT.md 与 research/。五开关默认关，Qlib/Chronos 权重 0，停等验收不进 S03。
