# C30 指数扩样报告

日期：2026-12-27。分支 feature/d02-b-c02-authoritative-calendar，
基线 9f11ae9（C29 归档，Docker 424，lineage 23，
NAV 262 只/773175 行，今晚 21:10 批次 C25 停闩首跑），
main a0da1a2 不合并，formal_use_allowed=false 全域不变，
VERIFIED 仍 0。本轮无新 seed 批准，业务库未写，只备材料。

## 1. 选域

候选：指数扩样 / 商品扩样 / 股票扩样 / ETF 第二源 /
持仓披露 / 基金档案。选指数扩样：①今晚 21:10 NAV 批次
用东财，探针避东财（push2 限流亦未解，C28），ETF 第二源
与持仓/档案域均重依赖东财，本轮不扰批次；②指数域
C17 后只有单对比较、无批次汇总（股票 C27/ETF C28/净值
C29 已有），是真实工程缺口；③新指数族（上证50/科创50/
创业板指）扩覆盖面，接口已知（C17）、谱系已登记入
业务库（C18），授权内低频可行。商品/股票再扩为同族
加样，增量低于新指数族+工程缺口。

## 2. 工程实现：指数批次汇总纯函数

`summarize_index_multi_subject_sample`（cross_source_service，
纯函数无 DB）：聚合多主体新浪 vs 发布机构对账。发布机构
由主体前缀绑定（CSI:→akshare_csindex、SZSE:→akshare_cni），
错配发布机构/双聚合商/同源两次全部 ValueError。任一主体
CONFLICTED→CONFLICTED；任一主体缺对（源 BLOCKED）/
UNRESOLVED→UNRESOLVED（缺主体显式 missing_subjects+
SUBJECT_PAIR_MISSING，不丢弃冒充批次一致）；全主体
PENDING→PENDING 上限。blockers 恒含 AUTHORIZATION_
UNVERIFIED/INDEPENDENCE_UNKNOWN/REVISION_POLICY_UNKNOWN/
VOLUME_AMOUNT_UNITS_UNKNOWN（C17/C18 站立缺口）。伪造
VERIFIED/verified_count/formal、意外/重复/畸形主体、
非 INDEX_DAILY、未知状态全部 ValueError。verified_count
恒 0、formal 恒 false，OHLC 格计数汇总。

新测试 `test_quant2_c30_index_expansion.py` 7 节点
（全一致上限 PENDING+站立 blockers、0.005 差恒
WITHIN_TOLERANCE 非 EXACT、冲突不被掩盖、BLOCKED 主体
不丢弃+缺键同义、缺日 UNRESOLVED、伪造 VERIFIED 与
错配发布机构拒绝、输入契约 fail-closed+零主体
UNRESOLVED+目录 26 不变指数三源 UNVERIFIED/UNKNOWN）。
Docker 必测集 424→431，验收脚本/计数断言全同步
（5 处 exactly 431 + rehearsal EXPECTED_NODES 431）。
本地无 pytest 环境，py_compile + stub 冒烟 7/7 通过，
正式证据以 PC Docker 为准（§5）。既存 300750 FAIL
保留不删不弱化。

## 3. 低频探针（新 3 指数族 720 格 0 冲突）

PC 出口 one-off 容器（lianghua-s023-api:latest，无 DB、
运行 api 未动、业务库未写、未调用东财避让 21:10 批次），
已知 C17 接口，2026-12-27T12:39:52Z–12:40:12Z，
间隔 ≥4s、无重试、429 全停未触发。available_at=观察
时间 FIRST_OBSERVED，不倒填。证据 `evidence/c30/`
（JSON+run1 JSON+summary+probe+SHA256SUMS，只存计数/
哈希/分类）。探针脚本 scp 传 PC 哈希一致
（8b5d14c9…）后执行；结果 scp 下载用户名解析失败
保留，改 SSH base64。

- CSI:000016 上证50、CSI:000688 科创50（新浪 vs 中证）、
  SZSE:399006 创业板指（新浪 vs 国证），共同 60 日
  （2026-09-28→2026-12-25）逐格：EXACT 77 +
  WITHIN_TOLERANCE 643 + CONFLICT 0 + MISSING 0，
  最大差中证对 0.005、国证对 0.0006。合计 720 格。
  与 C17 合计指数域 6 对×60 日 1440 格 0 冲突
  （仍 PENDING，非 VERIFIED）。
- 保留失败：首跑国证列名开盘价/最高价/最低价/收盘价
  变体未映射判 BLOCKED，系探针 bug 非源 BLOCKED；
  修映射整轮重跑一次（每接口本轮 ≤2 次），两跑
  新浪/中证计数逐格一致，首跑证据保留。
- 量/额单位未声明恒 UNRESOLVED 不比较；精度形态
  （新浪 3 位/中证 2 位/国证 4 位）仅观察不记 ROUNDING。

批次汇总三主体全 PENDING → **PENDING_VERIFICATION**
上限。探针数据未入库、未扩大采集；目录 payload 未改。

## 4. VERIFIED 判定与门禁

**VERIFIED 仍 0。** 缺口未齐：①C18 负证据：新浪为
发布机构授权转载，一致不证独立生产，独立性 UNKNOWN；
②授权 UNVERIFIED（中证/国证书面许可未持有，正式准入
待所有者裁决）；③修订政策 UNKNOWN；④量额单位未声明。
CROSS_SOURCE_VERIFIED 维持 BLOCKED，AUTHORITATIVE_
CALENDAR=UNKNOWN、正式研究/A03/live BLOCKED 不变，
formal 恒 false、权重 0。谱系目录 26 不变、业务库 23
不变。23 开关全关，运行 api 未重启。

## 5. 待所有者裁决（不自授）

1. 中证/国证指数数据正式准入（书面许可路径，C18 遗留）
   与指数域扩至业务库逐格对账。
2. 公司行为公告原件准入路径（C24 遗留）。
3. 睿远官网来源校验/南方截断合规路径或接受 BLOCKED
   （C29 遗留）；净值第二源逐管理人正式准入。
4. 东财 ETF push2 限流后续（C28 遗留）、申万二级
   替代、Tushare、0033 仍待裁决。

## 6. PC Docker 验收

候选 182d4588877a66adbd860549522df337fc84d7ee，PC 独立
clone C:\\Users\\Public\\lianghua-c30-20261227（业务 Compose
目录未 checkout、运行 api 未重启、业务库未写）：W1 entry
PASS（selftest 34/34、static 52、preflight PASS，w1_rc=0），
Docker 全量 **431 passed**（270.49s，JUnit tests=431
failures=0 errors=0 skipped=0，expected 431 seen 431
problems []），D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，
exit 0，20:57 HKT 完成、未与 21:10 NAV 批次并发。
manifest_sha256=
e8364d5519c35c2b6428fd4b8e7e6c8969223ebc2cb0f537fadf7f6a8cdca4fd，
验收日志在 PC AppData\\Local\\lianghua-d02bc02\\
20261227204701-162164\\acceptance.log。验收后只读核验：
运行 api health 200、quant2 404、容器未重启（Up 4 hours）。
保留失败：首跑国证列名变体探针 bug（§3）、探针结果 scp
下载用户名解析失败改 base64。
