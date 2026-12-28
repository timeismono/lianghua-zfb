# C36 并行扩样串行合并报告（指数成功 / 商品·股票续跑完成）

日期：2026-12-28。分支 feature/d02-b-c02-authoritative-calendar，
基线 2d537d0（C35 归档，Docker 466 PASS，lineage 23），
main a0da1a2 不合并，formal_use_allowed=false 全域不变，
VERIFIED 仍 0。本轮无新 seed 批准，业务库未写，只备材料。
背景：净值批次已提 400/天，cron 今晚生效；探针未调用东财，
不扰批次。

## 1. 并行探针三域状态（如实）

并行三域探针串行合并，结果不对称、如实记录：

- **指数域成功**（VM 出口）：新主体 CSI:000010 上证180 /
  CSI:000903 中证100 / SZSE:399673 创业板50，60 日
  720 格 0 冲突，批次 PENDING 上限（§3）。
- **商品域首跑 BLOCKED、续跑完成**：主体 AL/TA/BC/PS
  首跑因 PC 网络/SSH 中途断开（03:19Z–03:26Z DNS/SSL
  EOF，仅首个官方调用成功）无格数；同日下午 PC 恢复
  后原脚本原窗口续跑：48 格 44 EXACT / 4 CONFLICT
  （BC 12-25 换月时点差），批次 CONFLICTED（§5）。
- **股票域首跑 BLOCKED、续跑完成**：主体
  601318/002594/300124 同因首跑无格数；续跑三源
  2160/2160 EXACT，批次 PENDING_VERIFICATION（§5）。

首跑 BLOCKED 结果保留在 PC 探针目录（blocked 备份
文件），不以 C20/C21/C31、C22/C27/C34 旧样本冒充
本轮结果。

## 2. 工程实现：复用既有纯函数（无新函数）

新测试 `test_quant2_c36_parallel_expansion.py` 7 节点，
全部复用既有批次汇总纯函数（cross_source_service，
无 DB）：`summarize_index_multi_subject_sample`（C30）、
`summarize_commodity_multi_subject_sample`（C31）、
`summarize_stock_multi_subject_sample`（C34）。覆盖：
指数新主体全一致上限 PENDING+站立 blockers、0.005 差
恒 WITHIN_TOLERANCE 非 EXACT、冲突不被一致主体掩盖、
商品 BLOCKED 全主体缺对 UNRESOLVED 不丢弃（零格不读
作一致）、股票 BLOCKED 全主体缺汇总 UNRESOLVED 不
丢弃、伪造 VERIFIED/verified_count/formal 与错配发布
机构拒绝、输入契约 fail-closed+目录 26 不变指数三源
UNVERIFIED/UNKNOWN。verified_count 恒 0、formal 恒
false。Docker 必测集 466→473，验收脚本/计数断言全
同步（5 处 exactly 473 + rehearsal EXPECTED_NODES
473 + ps1 节点清单 7 节点）。本地无 pytest 环境，
py_compile + stub 冒烟 7/7 通过，正式证据以 PC Docker
为准（§5）。既存 300750 FAIL 保留不删不弱化。

## 3. 指数探针（新 3 主体 720 格 0 冲突）

VM 出口，AKShare 1.20.81，已知 C17 接口（新浪
index_zh_daily_sina vs 中证 index_hist_csindex / 国证
index_hist_cni），2026-12-28T03:28:11Z–03:28:31Z，
间隔 ≥4s、无重试、429 全停未触发、未调用东财。
available_at=观察时间 FIRST_OBSERVED，不倒填。证据
`evidence/c36/`（结果 JSON+探针脚本+summary+
SHA256SUMS，只存计数/哈希/分类；结果 JSON SHA256
b6035303…a1907 与探针交付一致，脚本原样存档、头注释
沿用 C30 模板以主体表为准）。

- CSI:000010 上证180：EXACT 21 + WITHIN 219，最大差
  0.005；CSI:000903 中证100：EXACT 42 + WITHIN 198，
  最大差 0.005；SZSE:399673 创业板50：EXACT 24 +
  WITHIN 216，最大差 0.0006。共同 60 日
  （2026-09-28→2026-12-25），合计 720 格：EXACT 87 +
  WITHIN_TOLERANCE 633 + CONFLICT 0 + MISSING 0。
- 与 C17+C30 合计指数域 9 对×60 日 2160 格 0 冲突
  （仍 PENDING，非 VERIFIED）。量/额单位未声明恒
  UNRESOLVED 不比较；精度形态仅观察不记 ROUNDING。

批次汇总三主体全 PENDING → **PENDING_VERIFICATION**
上限。探针数据未入库、未扩大采集；目录 payload 未改。

## 4. VERIFIED 判定与门禁

**VERIFIED 仍 0。** 指数域缺口未齐：①C18 负证据：
新浪为发布机构授权转载，一致不证独立生产，独立性
UNKNOWN；②授权 UNVERIFIED（中证/国证书面许可未
持有）；③修订政策 UNKNOWN；④量额单位未声明。
商品批次 CONFLICTED（BC 换月冲突保留）、股票批次
PENDING 上限，均不升级。
CROSS_SOURCE_VERIFIED 维持 BLOCKED，AUTHORITATIVE_
CALENDAR=UNKNOWN、正式研究/A03/live BLOCKED 不变，
formal 恒 false、权重 0。谱系目录 26 不变、业务库
23 不变，业务库未写。

## 5. PC 验收与探针续跑（2026-12-28 下午完成）

候选 5be8b7d19754a2cff46bf5df24df0188a1fed94a，PC 独立
clone C:\Users\Public\lianghua-c36-20261228（业务 Compose
目录未 checkout、业务库未写）。W1 entry PASS（14:10–
14:21 HKT，selftest 34/34、static 52、preflight manifest
12b6f9c1…），Docker 全量 **473 passed**（514.30s，JUnit
473/0/0/0，junit_sha256 9bc981c4…，manifest 同
12b6f9c1…，run dir 20261228142142-284514），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，cleanup 已核。
原 NOT_RUN 记录保留于归档提交 597c7b0，不回写。

探针续跑（PC 出口 one-off 容器 lianghua-s023-api:latest，
无 DB、未调用东财避让 21:10 净值批次 400/天首跑、
间隔 ≥4s、无重试、限流未触发、available_at=
FIRST_OBSERVED 不倒填，证据 evidence/c36/）：

- 商品 AL/TA/BC/PS（06:38:38Z–06:39:38Z，16/16 OK）：
  AL/TA/PS OHLC 各 12/12 EXACT 主体 PENDING；BC
  12-25 官方最大持仓合约换月 BC2701→BC2702、新浪
  主连当日旧口径，OHLC 4/4 CONFLICT（差
  2490–3030）主体 CONFLICTED。合计 48 格 44 EXACT/
  4 CONFLICT，批次 CONFLICTED（规则推导，见
  evidence summary）。商品域累计 14 品种 144 格
  140 EXACT/4 CONFLICT。
- 股票 601318/002594/300124（06:41:31Z–06:42:07Z，
  10/10 OK）：三源不复权 60 日，每主体 720 格、
  合计 **2160/2160 EXACT**，批次
  PENDING_VERIFICATION 上限，verified_count=0、
  formal=false。

验收后运行 api health 200、quant2 路由 404、23 开关
全 false、4 白名单空；业务计数不变 funds 30915 /
NAV 376 只 1,095,875 行 / holdings 268 / calendar
1460 / lineage 23，alembic 0032_quant2_c09_cov。
未部署（纯扩样+纯函数，运行代码无需同步），未手动
跑 21:10 批次。纯探针结果归档，无新代码/测试，
不产生新候选。

## 6. 待所有者裁决 / 后续

1. BC 换月口径：接受 CONFLICTED 保留，或后续以
   合约级（非主连）对账复核 12-25；商品四所官方
   日数据正式准入仍待裁决。
2. 中证/国证指数数据正式准入（书面许可路径，C18
   遗留）与指数域扩至业务库逐格对账。
3. 既有待决不变：公司行为公告原件准入、腾讯 ETF
   谱系 seed、北交所第三源、四市场 formalization、
   0033、CSI/CNI 许可等。C03–C09 数据补齐继续
   （剩余 6 大阶段中进行中）。
