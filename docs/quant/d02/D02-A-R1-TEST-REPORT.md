# D02-A-R1 测试报告

## 回归（本环境实跑，嵌入式 PG 非 Docker）

- backend 全量：**306 passed** EXIT=0（基线 290 + R1 新增 16，0 删除；
  两处既有预期按审核要求修正：head 0017、TOTAL_RETURN 证据化、
  覆盖主体证据化）。
- D02-A 专项 + R1：29 passed（foundation 13 + R1 16，含 4 个真实 PG
  约束节点：exclusion 类型/关闭区间重叠拒绝/partial unique/并发）。
- 首跑失败如实记录：覆盖合格缺连续性校验（旧块+单条新数据误判合格）
  已修复为最近 252 点连续性要求；假设模式含 C 级行预期修正。
- Alembic：单 head `0017_quant2_d02a_r1`；SQLite 升 head→降 0015→
  升 head 全通，`alembic check` 无模型差异。Docker PG 往返待所有者 PC。
- A02 冻结六文件 SHA256 重算 6/6 与冻结记录全等。
- git diff --check 干净。Docker/PS 本环境 NOT_RUN 不伪造。

## 真实小样本覆盖重生成（隔离 SQLite，非业务库）

2026-12-18 AKShare 重新采集六只（间隔 1s）：110011 净值 4461/分红 4/
费率 8；012650 1272/0/8；019632 781/0/5；000001 6068/25/6；
110017 4572/31/9；510300 净值 3555 已入库、费率接口失败如实记录
（无申购费率 indicator，COST_DATA_INCOMPLETE 维持）。净值版本合计
20,709 条。`coverage_report(as_of=2026-12-18)` 新逻辑结果：
MIXED 合格 2、BOND/ETF/ETF_LINK/QDII 各 1，其余固定类别 0；
真实 PIT 与假设 PIT 主体同数（补采观察级，历史截面仍不可用）。

**20,709 条与六只基金仅为已采集证据，`DATA_COVERAGE_GATE=PARTIAL`，
目标每类 ≥50、ETF ≥20 未达，不宣称覆盖门禁通过。**
