# D02-B05-R1 实现报告

实现候选 `01a49dc35fc9e6798004720f55cdb1dc5f3e8b64`
（时钟修复 `1f8ef1f` + 多源治理整改 `01a49dc`，均已推送
`feature/d02-b05-cross-source-governance` 并 ls-remote 核实）。
规则版本 `cross-source-v2`，容差 profile 升 v2
（`stock-daily-cny-v2` / `dividend-cash-per-share-v2` /
`factor-ratio-v2`，数值容差未放宽：价格 0.01、现金
0.00005/股、因子相对 1e-6 沿用 B04，300750 因子 FAIL 保留）。
迁移 head `0024_quant2_d02b05_xsrc` 不变，无新 migration，
60 项 schema contract 不变。真实小样本 VERIFIED 仍为 0，
未制造任何 VERIFIED 样本，未扩大采集，未操作业务库。

## 逐项整改

### 1. 全量回归
见根因报告 §1。确定性时钟注入点 + `business_date()` +
显式业务日期/PIT cutoff + 跨日边界测试。原 519 节点保留，
全量 543 零失败/零错误/零跳过。

### 2. 数值精度与容差
- 删除 `normalize()` 精度推断。精度只来自记录
  `detail.reported_precision[field]` 的
  `{unit, decimal_places, evidence_ref}`，且 unit 必须等于
  记录实际单位、值必须在所称精度下可表示、evidence_ref
  必填；入库时精度证据进入 payload hash 成为版本化声明。
- 舍入界 = 两侧半单位按各自原始单位换算到归一单位后求和
  （每10股→每股除以10，手→股乘100 等），且不得超过
  profile `max_rounding_bound` 上限：粗精度声明不能扩大
  容差。缺任一侧证据则无舍入解释。
- EXACT 仅 diff==0；非零依次 ROUNDING /
  WITHIN_TOLERANCE_DIFFERENCE / NUMERIC_CONFLICT，严格区分。
- 金额相对容差按 profile 文档实际生效
  （max(1 CNY, 1e-6×max|值|)），不再是死配置。
- 用例：10.00 vs 10.40 无证据与恶意 0dp 声明均 CONFLICT；
  600519 真实分红 280.2423(4dp) vs 280.242(3dp) 补精度证据
  后 ROUNDING，界 0.000055/股；无证据不制造 ROUNDING；
  单位错配/不可表示/缺 evidence_ref 均拒绝；不同原始单位
  （每10股 vs 每股）分别换算。

### 3. 因子阶跃
- `prev_effective_date` 必须严格早于 `effective_date`，
  否则 ValueError。
- 四条参与记录全部经 PIT 可见性（时点/版本/质量/basis）
  检查；当前或前序同刻版本冲突均 VERSION_CONFLICT 阻断。
- 逐源证明前序/当前同为 CUMULATIVE 且 base_date 已知相等；
  中间阶跃可见则 NOT_COMPARABLE；因子缺失/非正阻断。
- 历史 PIT 要求四条记录全部 A 级。
- 证据 detail 完整绑定四条记录 ID/版本/哈希/available_at/
  basis/quality，evidence_refs 含四条 ID，哈希覆盖 detail。
- 可见 B04 七维任一 FAIL 时 B05 结果不得 VERIFIED
  （降 PENDING_VERIFICATION + UNRESOLVED），formal 恒 False；
  300750 真实 FAIL 回归保留。

### 4. PIT 替代与治理
- 统一 `_pit_visible` 谓词覆盖原始记录、谱系、交叉验证
  证据、supersedes、治理操作、历史状态、冲突列表、覆盖率。
- supersedes 写入校验：目标存在、证券身份/数据领域/逻辑键/
  来源组合/比较范围一致、目标 cutoff 与 available_at 均
  严格早于新证据；读取时伪造/错配/未来替代行一律忽略，
  未来证据不能改变过去状态。
- 治理只能选证据实际绑定的候选（source 与 record_id 必须
  与绑定一致，缺绑定记录不可选，选中后回填绑定 ID）；
  observed_at 必须严格晚于证据可用时间与全部先前操作，
  删除时间偏移容忍；prev 链断裂/倒签操作在历史查询中隐藏。
- 冲突列表只列当前有效冲突，已替代冲突单列
  `superseded_conflicts`；覆盖率 `by_result` 为有效状态、
  `audit_by_stored_result` 为审计存储状态，分开统计，
  已替代证据不充数 VERIFIED 覆盖。
- 证据哈希绑定 comparability/independence 详情、容差详情、
  evidence_refs、supersedes、detail。

### 5. 独立性与口径
- 正向独立性证明绑定当前数据领域、上游身份与具体谱系
  版本（ID/版本/哈希/evidence_ref 进入 independence_detail
  并进入证据哈希）；跨领域谱系仅作同源负证据，永不授予
  INDEPENDENT_EVIDENCED；授权 BLOCKED 不授予。
- 同刻冲突谱系 fail-closed 为 UNKNOWN；谱系注册 available
  严格单调，倒签拒绝；谱系哈希绑定完整 detail。
- 日线比较仅 NONE 不复权，前/后复权（含同侧同口径）一律
  NOT_COMPARABLE；币种须已知一致；谱系声明价格单位与记录
  币种不一致判 UNIT_MISMATCH。
- 公司行为：现金币种已知一致、cash/ratio 单位已知、
  事件状态须全 IMPLEMENTED、送股/转增/拆股组成分别比较、
  配股比例与价格参与比较、record/implementation/payment
  日期差异判 TEMPORAL、粒度差异保留、同刻版本冲突检出。
  不可证明项保持 UNKNOWN/UNRESOLVED/PENDING_VERIFICATION。

### 6. 验收基础设施
- 保留原 45 专项节点 + 新增 24 R1 节点 = 69 必需节点，
  脚本/JUnit/契约测试三方一致；60 项 schema contract 原样。
- 全部 SQL 模板真实 PostgreSQL 执行，包括 CREATE DATABASE
  （autocommit 建库、查 pg_database、删库）。
- 六份 A02 冻结规范仍从锁定 Git blob 提取原始字节校验
  SHA256（开发侧复核 6/6，未改冻结文件/预期哈希）。
- 脚本 manifest 引用修正为真实存在的
  `test_quant2_d02b04_r3_frozen_integrity.py` 并加入 R1 测试。
- Alembic upgrade/downgrade/re-upgrade/check 开发侧隔离
  SQLite 复核通过（证据包日志）；真实 Docker PG 往返仍待
  所有者 PC 验收，NOT_RUN。

## 门禁（工程与真实数据分开）

- 工程：全量 543、专项 69、schema contract 60、冻结 6/6
  开发侧通过（嵌入式 PG 非 Docker）。
- 真实数据：VERIFIED 样本 0，300750 因子 FAIL 保留，
  `CROSS_SOURCE_VERIFIED_GATE=BLOCKED`，
  `FORMAL_RESEARCH_GATE=BLOCKED`，实盘交易能力阻断。
- `WINDOWS_PREFLIGHT=NOT_RUN`，`DOCKER=NOT_RUN`，
  `OWNER_ACCEPTANCE=BLOCKED`（待所有者本地验收）。
- 不封存 B05、不进入 B06、不合并 main。
