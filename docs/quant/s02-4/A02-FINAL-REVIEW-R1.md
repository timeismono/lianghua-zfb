# S02.4-A / A02 FINAL REVIEW R1 报告

- 日期：2026-12-17
- 基线：`f97c217`，分支 `feature/quant-lab-2-s02-4-a-factor-research-foundation`（本地）
- 范围：只修改 A02 文档（五份设计文件），不改代码/数据库/生产数据，
  不提交不推送，不自动进入 A03。保留原设计，仅修复交叉检查遗漏。

## 1. 修订差异（逐项）

### R1-1 PIT 查询统一严格小于

| 位置 | 修订前 | 修订后 |
|---|---|---|
| 设计 §D 验收 | 面板行 available_at 全部 ≤ cutoff 截止 | 全部 < cutoff 截止时刻（严格小于，等于亦泄漏） |
| PIT §4.3 | 输入 available 均 ≤ 截止时刻 | 均 < 截止时刻，等于不算 |
| PIT §5 泄漏检查 | available_at > as_of 截止即失败（等于漏检） | available_at >= as_of 截止时刻即整批失败 |
| 设计 §F.1 未来泄漏 | available>cutoff | available>=cutoff 截止时刻 |
| 验收 §泄漏检查 | available>cutoff 整批失败 | available>=cutoff 整批失败，并注明 PIT 统一 `available_at < cutoff` |
| PIT §5 档案查询 | `valid_from <= as_of < valid_to` 且 available 合规 | 保留半开区间并注明其为日期级版本有效区间、非 available_at 边界；available 合规明确为 `available_at < as_of 截止时刻` |

### R1-2 标签成熟阻断规则统一（PIT §3 ↔ 字典 §6）

- PIT §3 标签行：由「标签成熟时刻（窗末净值 available）」改为与字典 §6
  一致的完整规则：matured_at=全部必需依赖最晚 available_at；任一必需
  依赖 NULL/D 级/INVALID/QUARANTINED 则不成熟、禁入训练评估。
- 字典 §6：新增成熟阻断段与判定伪代码——先查缺失/阻断、再取 MAX；
  明令禁止 SQL `MAX(available_at)` 直接算成熟（MAX 忽略 NULL 误判成熟），
  SQL 须以 FILTER 计数校验阻断数为 0 且依赖行数与必需集一致。
- 字典 §6 同类成员口径收紧：删除「成员缺失超阈值以实际纳入成员计成熟」
  的事后排除口径，改为必需集在 label_version 预先声明、不得事后移出
  缺失成员促成成熟；合法排除清单入元数据；缺失率超阈值标 WARNING
  但不改变阻断规则。
- 设计 §E、验收清单同步同一阻断表述。

### R1-3 哈希时间精度

- 设计 §D.3 ⑤：UTC ISO8601 秒级 → **至少毫秒级**
  （`YYYY-MM-DDTHH:MM:SS.sssZ` 固定三位）；源精度细于毫秒保留六位
  微秒；禁止截断/四舍五入；不同毫秒（及微秒）时间戳不得同序列化；
  与 PIT §4.1 毫秒级边界对齐；无时区时间禁止入哈希。

### R1-4 哈希排序稳定键

- 设计 §D.3 ①：排序键由 (domain, entity_id, event_date) 扩展为
  (domain, entity_id, event_date, **source, source_record_id, version,
  available_at, raw_payload_hash**)；version 无版本域填空串并声明；
  仍并列以完整规范化序列化字节串字典序为最终 tie-breaker；
  NULL 排序规则固定（非 NULL 之后、显式 null 参与比较，
  不依赖数据库默认）。

### R1-5 五文件交叉检查

见 §3 核对表；本轮未发现 R1-1..4 之外的新不一致。

## 2. 全局搜索结果（grep 实测）

修订前（五份 A02 文件）：

- `available_at <=/≤ cutoff` 类命中 2 处：设计 §D「≤ cutoff」、
  PIT §4.3「≤ 截止时刻」；另 PIT §5 `valid_from <= as_of` 1 处
  （版本区间，非 available 边界）。
- `available>cutoff` 等于漏检表述 3 处：PIT §5、设计 §F.1、验收清单。

修订后复查：

- `available(_at)?\s*(<=|≤)` / `≤\s*(cutoff|as_of|截止)`：**零残留**；
  唯一 `<= as_of` 为 `valid_from <= as_of < valid_to` 版本半开区间，
  已加注记说明非 available_at 边界。
- `available>=cutoff` 三处一致（PIT §5、设计 §F.1、验收），
  等于截止时刻明确为泄漏。
- `UP_PROB`：仅 2 处改名注记（字典 §6、设计 §E），无标签类型残留；
  UP_BINARY 在字典/设计/验收一致。
- MARKET_CLOSE available 口径全为 16:00；15:00 仅存于 event_time、
  申购截止与修订理由叙述，无 available=15:00 残留。

## 3. 交叉引用检查（五文件核对表）

| 维度 | 设计 | 字典 | 数据源矩阵 | PIT 规范 | 验收 | 结论 |
|---|---|---|---|---|---|---|
| 时间口径 | MARKET_CLOSE 16:00、ASSUMED 09:00、严格 < | 同左引用 PIT §2.2 | 日历版本 as-of | §2/§4.1 权威定义 | 三点边界核对项 | 一致 |
| 标签命名 | UP_BINARY、label_version | UP_BINARY、label_version 字段行 | 不涉及 | §3 成熟规则（R1 统一） | UP_BINARY+阻断规则 | 一致 |
| 字段 | 面板/标签键引用字典 | §5/§6 字段权威 | 域字段引用字典 | 七时间字段 | 按字典落地 | 一致 |
| basis | 十枚举四级概述 | DERIVED/瓶颈等级 | sina_calendar_unverified | §2 枚举权威 | basis 分布可查 | 一致 |
| 哈希规则 | §D.3 权威（R1 毫秒+排序键） | data_snapshot_hash 引用 §D.3 | 不涉及 | §5 引用设计 §D | 哈希一致性验收 | 一致 |
| 验收标准 | 各节验收句 | 唯一约束/枚举 | 授权/覆盖 | §6 要点 | 清单汇总 | 一致 |

## 4. 未解决风险

1. MARKET_CLOSE 16:00、ASSUMED_T_PLUS_N 09:00 仍为保守设计值，
   待落地实测校准（FINAL REVIEW 风险延续）。
2. 披露日期源仍缺：持仓 disclosed_on 全空维持 D 级，标签/因子
   涉及持仓依赖时按 R1-2 阻断规则将大面积不成熟——这是正确行为，
   但研究可用样本受限，须在 A03 前置评估中量化。
3. trading_rules.py 15:00 边界与 PIT §4.1 的代码对齐未核（本阶段
   不改代码），列 A03 前置核对项。
4. 日历历史版本 published_at 多不可考，版本 as-of 查询在存量期
   只能以 fetched_at 近似并标注。
5. SCD exclusion/partial unique 约束、哈希规范化实现均未做
   PostgreSQL/代码验证（设计阶段）。
6. A01 P0（时点不可证、无权威日历、市场无底座、幸存者、样本量）
   未因文档修订改变，仍待工程落地。

## 5. 最终验收建议

- A02 设计（含 FINAL REVIEW + R1）建议**验收通过**：时间边界、
  成熟阻断、哈希确定性三处交叉遗漏已修复且 grep 零残留。
- 下一步仍为数据基础工程落地（日历/宽基底座、面板复现对账、
  PIT 唯一入口+泄漏自动化），A03 前置五条件不变；
  A03 因子开发与 A07/A08 ML 维持不批准，待负责人另行批准。
- 本报告与五份 A02 文档均未提交未推送，等待负责人验收。
