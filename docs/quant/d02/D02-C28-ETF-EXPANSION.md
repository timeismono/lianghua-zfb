# C28 ETF 扩样报告

日期：2026-12-27。分支 feature/d02-b-c02-authoritative-calendar，
基线 1e15427（C27 归档，Docker 410，lineage 23，
NAV 262 只/773175 行，C25 已部署开关全关，今晚 21:10 批次），
main a0da1a2 不合并，formal_use_allowed=false 全域不变，
VERIFIED 仍 0。本轮无新 seed 批准，业务库未写，只备材料。

## 1. 选域

候选四选一：公司行为原件小样 / 申万二级替代 /
净值第二源管理人扩样 / ETF 扩样。选 ETF：C19 仅
510300/159915 两只股票型 ETF 对账，510500 因东财 push2
限流未完成，且债券/跨境两层无样本。公司行为原件须准入
路径裁决（C24 §4.2 待裁决）、申万二/三级空返回
BLOCKED_EMPTY 无替代源证据、净值第二源扩样须逐管理人
条款核查。故 ETF 可行价值最高：补完 510500 + 扩
511010（债券层）+ 513100（跨境层）。

## 2. 工程实现：多主体批次汇总纯函数

`summarize_etf_multi_subject_sample`（cross_source_service，
纯函数无 DB）：聚合一扩样批次各主体的东财 vs 新浪对账
结果（对源锁定 akshare_em_etf/akshare_sina_etf 注册对）。
任一主体 CONFLICTED→CONFLICTED（不被其余主体掩盖）；
任一主体缺对（源 BLOCKED）/UNRESOLVED→UNRESOLVED
（缺主体不被丢弃冒充批次一致，missing_subjects 显式 +
SUBJECT_PAIR_MISSING blocker）；全主体 PENDING→
PENDING_VERIFICATION 上限。伪造 VERIFIED/verified_count/
formal 的 pair 输入、意外主体、非注册对源、非 ETF_DAILY、
未知状态、主体格式非法/重复/空全部 ValueError
fail-closed。verified_count 恒 0、formal 恒 false，
blockers 并集透传，OHLC 格计数汇总。

新测试 `test_quant2_c28_etf_expansion.py` 7 节点
（全一致上限 PENDING、冲突不被掩盖、缺主体 UNRESOLVED、
缺日 UNRESOLVED、伪造 VERIFIED 拒绝、输入契约
fail-closed+零对 UNRESOLVED、目录 26 不变 ETF 对
UNVERIFIED/UNKNOWN）。Docker 必测集 410→417，
验收脚本/计数断言全同步（5 处 exactly 417 +
rehearsal EXPECTED_NODES 417）。本地 C28+C27+C19
共 21 passed。

## 3. 低频探针（东财限流，批次 UNRESOLVED）

PC 出口 one-off 容器（lianghua-s023-api:latest，无 DB、
运行 api 未动、业务库未写、避让 21:10 NAV 批次），
AKShare 1.20.81 个人研究授权，2026-12-27T10:52:57Z–
10:53:09Z，间隔 ≥4s，失败停源、限流全停、不重试
不绕限流（不换出口）。available_at=观察时间
FIRST_OBSERVED，不倒填。证据 `evidence/c28/`
（JSON+summary+probe+SHA256SUMS，只存计数/哈希/分类，
不转载完整行情）。探针脚本 scp 传 PC 哈希一致后执行；
raw 回传 scp 用户名解析失败保留，改 SSH base64 回传。

- 新浪 3/3 OK：510500 3348 行、511010 3335 行、
  513100 3259 行，末日均 2026-12-25；窗口
  2026-09-01→2026-12-26 内各 78 行、重复日期 0、
  OHLC 合理性违例 0。列含 amount/postVol/postAmt，
  单位未声明恒 UNKNOWN 不参与比较。510500 行数/末日
  与 C19 新浪观察一致（周末无新交易日）。
- 东财首调（510500）即 **Push2RateLimitError**：
  PC 出口 IP 当前处于 push2 临时限流（上游提示首次
  约 5 分钟恢复、反复触发 40 分钟以上，等待期不要
  重复调用）。511010/513100 未调用
  （SKIPPED_SOURCE_STOPPED），未重试、未换出口绕限流。

本轮无逐格对账可做。批次汇总三主体全 MISSING_PAIR →
**UNRESOLVED**，不以新浪单源观察冒充跨源一致；
C19 两对 480/480 EXACT PENDING 结论不变。东财补探：
冷却 41 分钟后（2026-12-27T11:35:01Z，期间无 push2
调用）单次重探 510500 仍 Push2RateLimitError，余两只
未调用，本轮不再重试、不换出口绕限流。PC 出口 push2
处于延长限流期，批次维持 UNRESOLVED；两次 BLOCKED
记录均保留不改判。

## 4. VERIFIED 判定与门禁

**VERIFIED 仍 0。** 缺口未齐：①双聚合转载链未证，
全等不证独立生产；②授权 UNVERIFIED（东财/新浪条款
未核）；③修订政策 UNKNOWN；④量额单位未声明；
⑤新浪复权口径 UNKNOWN；⑥本轮东财限流无新对账样本。
CROSS_SOURCE_VERIFIED 维持 BLOCKED，
AUTHORITATIVE_CALENDAR=UNKNOWN、正式研究/A03/live
BLOCKED 不变，formal 恒 false、权重 0。ETF 日线业务库
仍 0 行，探针数据未入库、未扩大采集；谱系目录 26
不变、业务库 23 不变。23 开关全关，运行 api 未重启。

## 5. 待所有者裁决（不自授）

1. 东财 ETF 后续路径（41 分钟冷却补探仍限流；接受
   push2 限流为东财域常态约束、ETF 第二源改走其他
   已登记源评估，或隔日再探）。
2. ETF 日线正式采集准入（东财/新浪任一，条款未核）。
3. 公司行为公告原件准入路径（C24 遗留）；南方净值
   重试/seed、东财股票、Tushare、0033 仍待裁决。
4. 下一域候选：公司行为原件小样（待 3）、申万二级
   替代路径、净值第二源逐管理人扩样。

## 6. PC Docker 验收

候选 aa48167f1a6ccc7fe0b7901edce17bacc1b0728d，PC 独立
clone C:\Users\Public\lianghua-c28-20261227（业务 Compose
目录未 checkout、运行 api 未重启、业务库未写）：
W1 entry PASS（runner 以 w1_rc=0 为 Docker 前置门），
Docker 全量 **417 passed**（267.28s，JUnit tests=417
failures=0 errors=0 skipped=0，expected 417 seen 417
problems []），D02BC02_DOCKER_POSTGRESQL_ACCEPTANCE_PASS，
exit 0。manifest_sha256=
a2d71627dc5ced0a30c8cd33851e56976a2e7520cb8e748c9cdfe4aca6ca371d，
junit_sha256=
86e4edde4788c6c004ca76454a84597806baa1387112bbd9b84ba7a65e3af93b，
验收日志在 PC AppData\Local\lianghua-d02bc02\
20261227190006-806815\acceptance.log。验收后只读核验：
运行 api health 200、容器未重启（Up 2 hours），
21:10 NAV 批次未并发。保留失败：东财 push2 首调限流
（§3）、raw 回传 scp 用户名解析失败改 base64。
