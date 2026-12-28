# C36 并行扩样串行合并报告（指数成功 / 商品·股票 BLOCKED）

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
- **商品域 BLOCKED**：主体 AL/TA/BC/PS 探针因 PC SSH
  中途断开未完成，无格数、无结果文件，批次 UNRESOLVED。
  脚本已在 PC 独立目录，待 SSH 恢复后续跑。
- **股票域 BLOCKED**：主体 601318/002594/300124 同因
  PC SSH 中途断开未完成，无格数、无结果文件，批次
  UNRESOLVED。脚本已在 PC 独立目录，待恢复续跑。

BLOCKED 两域不以 C20/C21/C31、C22/C27/C34 旧样本冒充
本轮结果，主体缺对/缺汇总显式保留不丢弃。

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
商品/股票两域本轮无样本，状态 UNRESOLVED 不升级。
CROSS_SOURCE_VERIFIED 维持 BLOCKED，AUTHORITATIVE_
CALENDAR=UNKNOWN、正式研究/A03/live BLOCKED 不变，
formal 恒 false、权重 0。谱系目录 26 不变、业务库
23 不变，业务库未写。

## 5. PC Docker 验收

候选 5be8b7d19754a2cff46bf5df24df0188a1fed94a 已推送
（ls-remote 核对一致，main a0da1a2 未动）。2026-12-28
单次 SSH 探活（100.102.77.119 经 ts-proxy，key auth，
ConnectTimeout 20s）：连接被关闭，ssh_rc=255，与商品/
股票探针中途断开同一状态。按口径不连环重试：PC W1+
Docker 473 验收 **NOT_RUN**，开关全关核验亦未执行
（未触碰运行 api/业务库，无变更可核）。SSH 恢复后
独立 clone 补跑 W1+Docker 473 并核验开关全关，本地
stub 冒烟 7/7 不替代 Docker 证据。

## 6. 待所有者裁决 / 后续

1. 商品 AL/TA/BC/PS 与股票 601318/002594/300124
   探针续跑（脚本在 PC 独立目录，SSH 恢复后低频续跑，
   避让净值批次东财调用）。
2. 中证/国证指数数据正式准入（书面许可路径，C18
   遗留）与指数域扩至业务库逐格对账。
3. 既有待决不变：公司行为公告原件准入、腾讯 ETF
   谱系 seed、北交所第三源、四市场 formalization、
   0033、CSI/CNI 许可等。
