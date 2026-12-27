# C31 商品扩样报告

日期：2026-12-27。分支 feature/d02-b-c02-authoritative-calendar，
基线 84aa95f（C30 归档，Docker 431，lineage 23，
NAV 262 只/773175 行，今晚 21:10 批次 C25 停闩首跑），
main a0da1a2 不合并，formal_use_allowed=false 全域不变，
VERIFIED 仍 0。本轮无新 seed 批准，业务库未写，只备材料；
探针 21:02–21:03 HKT 批次前完成，未调用东财。

## 1. 选域

候选：商品扩样 / 股票再扩 / 公司行为 / 持仓披露 /
基金档案。选商品扩样：①今晚 21:10 NAV 批次用东财，
探针避东财（push2 限流亦未解，C28），持仓/档案域重
依赖东财，本轮不扰批次；②商品域 C20/C21 后只有单对
比较、无批次汇总（股票 C27/ETF C28/净值 C29/指数 C30
已有），是最后一个缺批次汇总的已探域，真实工程缺口；
③新品种族（白银/甲醇/20号胶/碳酸锂）跨四所扩覆盖面，
接口已知（C20/C21）、谱系已登记入业务库（C21/C22），
授权内低频可行；DCE 反爬 BLOCKED 不调用不绕过。

## 2. 工程实现：商品批次汇总纯函数

`summarize_commodity_multi_subject_sample`
（cross_source_service，纯函数无 DB）：聚合多主体新浪
主连 vs 交易所官方对账。官方源由主体前缀绑定
（SHFE:→akshare_shfe_daily、CZCE:→akshare_czce_daily、
INE:→akshare_ine_daily、GFEX:→akshare_gfex_daily、
DCE:→akshare_dce_daily），错配官方/东财复权主连/同源
两次全部 ValueError；口径对须恰为 MAIN_CONTRACT_SPLICED
vs SINGLE_CONTRACT（复权/未知口径拒绝）；逐品种 tick
容差须为正（缺失/非正 fail-closed）。任一主体
CONFLICTED→CONFLICTED；任一主体缺对（源 BLOCKED，
含 DCE）/UNRESOLVED→UNRESOLVED（缺主体显式
missing_subjects+SUBJECT_PAIR_MISSING，不丢弃冒充批次
一致）；全主体 PENDING→PENDING 上限。blockers 恒含
AUTHORIZATION_UNVERIFIED/REVISION_POLICY_UNKNOWN 并
聚合对级 BASIS_MISMATCH/ROLLOVER_EVIDENCE_MISSING/
INDEPENDENCE_UNKNOWN/量额持仓单位未核。伪造
VERIFIED/verified_count/formal、意外/重复/畸形主体、
非 COMMODITY、未知状态全部 ValueError。
verified_count 恒 0、formal 恒 false，OHLC 格计数汇总。

新测试 `test_quant2_c31_commodity_expansion.py` 7 节点
（全一致上限 PENDING+站立 blockers、半 tick 差恒
WITHIN_TOLERANCE 非 EXACT、冲突不被掩盖、BLOCKED 主体
不丢弃+缺键同义+DCE 缺对显式、缺日 UNRESOLVED、伪造
VERIFIED 与错配官方/东财复权/口径/容差拒绝、输入契约
fail-closed+零主体 UNRESOLVED+目录 26 不变商品七源
UNVERIFIED/UNKNOWN）。Docker 必测集 431→438，验收
脚本/计数断言全同步（5 处 exactly 438 + rehearsal
EXPECTED_NODES 438）。本地无 pytest 环境，py_compile +
stub 冒烟 7/7 通过，正式证据以 PC Docker 为准（§6）。
既存 300750 FAIL 保留不删不弱化。

## 3. 低频探针（新 4 品种 48 格全 EXACT）

PC 出口 one-off 容器（lianghua-s023-api:latest，无 DB、
运行 api 未动、业务库未写、未调用东财避让 21:10 批次、
DCE 未调用），已知 C20/C21 接口，
2026-12-27T13:02:47Z–13:03:48Z，间隔 ≥4s、无重试、
429 全停未触发。available_at=观察时间 FIRST_OBSERVED，
不倒填。证据 `evidence/c31/`（JSON+summary+probe+
SHA256SUMS，只存计数/哈希/分类）。探针脚本 scp 传 PC
哈希一致（12e608d6…）后执行，结果 SSH base64 下载。

- SHFE:AG 白银（AG2702）、CZCE:MA 甲醇（MA703）、
  INE:NR 20号胶（NR2702）、GFEX:LC 碳酸锂（LC2705），
  官方逐日文件 20261223/24/25 三日最大持仓量合约 vs
  新浪主连逐格：OHLC **48/48 EXACT**、结算 12/12
  EXACT，0 冲突 0 缺失。官方行数 SHFE 312/CZCE 247/
  INE 66/GFEX 55 每日，新浪各 78 行。与 C20/C21 合计
  商品域 10 品种对、OHLC 96 格全 EXACT（仍 PENDING，
  非 VERIFIED）。
- 量/持仓差保留：AG 量官方−新浪 +38/+37/+34（三日
  同向，疑似时点/修订口径差未解）、MA 量 +1/+3、
  AG 持仓 +2/+1、MA 持仓 +1/−1；NR/LC 量持仓全等。
  量/额/持仓单位未声明恒 UNRESOLVED 不比较为已核，
  exact 计数仅观察。

批次汇总四主体全 PENDING → **PENDING_VERIFICATION**
上限。探针数据未入库、未扩大采集；目录 payload 未改。

## 4. VERIFIED 判定与门禁

**VERIFIED 仍 0。** 缺口未齐：①新浪转载全等不证独立
生产，独立性 UNKNOWN；②授权 UNVERIFIED（四所条款
未核，正式准入待所有者裁决）；③修订政策 UNKNOWN
（AG 量差为实证）；④量额持仓单位未声明；⑤换月规则
未披露；⑥DCE 反爬 BLOCKED 无样本。
CROSS_SOURCE_VERIFIED 维持 BLOCKED，AUTHORITATIVE_
CALENDAR=UNKNOWN、正式研究/A03/live BLOCKED 不变，
formal 恒 false、权重 0。谱系目录 26 不变、业务库 23
不变。23 开关全关，运行 api 未重启。

## 5. 待所有者裁决（不自授）

1. 四所官方日数据正式准入（SHFE/CZCE/INE/GFEX 任一，
   C21 遗留）与商品域扩至业务库逐格对账；DCE 反爬
   不绕，准入亦无采集路径。
2. 中证/国证指数数据正式准入（书面许可路径，C18/C30
   遗留）。
3. 公司行为公告原件准入路径（C24 遗留）；睿远官网
   来源校验/南方截断合规路径或接受 BLOCKED（C29
   遗留），净值第二源逐管理人正式准入。
4. 东财 ETF push2 限流后续（C28 遗留）、申万二级
   替代、Tushare、0033 仍待裁决。

## 6. PC Docker 验收

候选 8961029f97aa267db349b0b226376c2f4b659500，PC 独立
clone C:\\Users\\Public\\lianghua-c31-20261227（业务 Compose
目录未 checkout、运行 api 未重启、业务库验收未写）。
先等今晚 21:10 NAV 批次（C25 新代码首跑）结束：
one-off 容器约 21:16–21:51 运行，21:52 status 只读核
day_count=200、done 262→376（今日成功 114、失败 86）、
NAV 262 只/773175 行→376 只/1095875 行（+322700 行）、
queue=39、failed 记录 124（exhausted 85）、paused=false
（停闩未触发），available_at 未倒填。
批次后验收 21:53–22:13 HKT：W1 entry PASS（selftest
34/34、static 52、preflight PASS，w1_rc=0），Docker 全量
**438 passed**（440.21s，JUnit tests=438 failures=0
errors=0 skipped=0，expected 438 seen 438 problems []），
D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，exit 0。
manifest_sha256=
2985d99009473f7d3b4ea0f095e21fd7cc16cb123068cf1c8ac3f8ca49547b4d，
junit_sha256=
431a601a2eb6359993f1a497f3a6ea87225a7c6d15d3e4aba082dd90243e7b28，
验收日志在 PC AppData\\Local\\lianghua-d02bc02\\
20261227220010-651051\\acceptance.log。验收后只读核验：
运行 api health 200、quant2 404、23 开关全 false、
api/db 容器未重启（restart=0）、业务库计数与批次后
一致（funds 30915、nav 376 只/1095875 行、holdings
268、queue 39/done 376/paused false）。VERIFIED 仍 0、
formal false、门禁不变。既存 300750 FAIL 保留。
