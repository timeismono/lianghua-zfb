# D02-B01 PIT 对齐（P0 实施前纠正，逐条对照 A02 R1.2 冻结规范）

本文件修订 D02-B 自身设计（`D02-B-00-PIT-DESIGN.md` 两处错误口径），
不修改 A02 六份冻结规范，不以提高覆盖率为由放松时间安全。冻结六文件
SHA256 本轮重算 6/6 与冻结记录一致。

## 纠正项

1. **MARKET_CLOSE 等级**：B00 稿误写「当日收盘后观察为 B 级」。
   冻结规范（PIT 规范 §2.1/§2.2、字典 §2）：`MARKET_CLOSE` 为
   **basis_level=A**，境内普通股票市场日线 available_at =
   trade_date **16:00 Asia/Shanghai** 保守规则（非 15:00 收盘瞬间），
   依据为收盘后汇总确定性；该时刻只允许进一步后移，不得提前。
2. **四类历史行情**（不得一律首次观察、不得一律倒填 16:00）：
   - `ORIGINAL_RULE`：满足规则与数据版本证据的原始行情——仅及时观察
     （16:00 后、次日结束前实际观察到）→ `MARKET_CLOSE`，A 级。
     （R1.2 纠正：当前双源字段一致仅为现时证据，不能证明历史时点
     可用版本，不得据此把历史补采升级 A 级。）
   - `BACKFILL_UNVERIFIED`：无法证明历史可用版本的补采行情——
     原始与观察前修订不可区分 → available_at=首次观察时刻，
     `BACKFILL_FIRST_OBSERVED`，B 级；历史截面在观察前返回 MISSING。
   - `REVISION`：后续实际发生的行情修订（同身份载荷变化，含
     A→B→A）→ 修订自身首次观察时刻为 available_at，永不继承原始
     16:00；修订披露时间无自身证据时不推测。
   - `D_UNKNOWN` / `BACKCALC_PRE_LAUNCH`：无有效来源/时间依据，或
     指数正式发布前的回算序列 → D 级，available_at 恒 NULL，隔离，
     永不进入生产 PIT。发布前回算不得伪装当时真实可用行情。
3. **无法区分时保守隔离并明示阻断范围**：单源补采即属此类，
   阻断范围=观察时刻之前的历史截面研究资格（B 级行在观察后可用，
   截面前不可用）；覆盖报告分开统计 A/B/D 与证据类，不合并宣称。
4. **特殊时段不套 16:00**：境外市场、夜盘期货、特殊交易时段
   （含港股 16:00 收盘、美股次日凌晨）按各自收盘+保守量在后续
   批次声明；B01 仅境内宽基，代码中 16:00 规则只用于境内日线。
5. **指数类型**：档案支持 `BROAD / INDUSTRY / STYLE / THEME`
   四类（B00 稿缺 STYLE，已补齐并以 CHECK 约束固定）。

## 与冻结规范逐条对照

| 冻结规则 | B01 落地 |
|---|---|
| available_at 仅证据或批准规则推导；D 级 NULL 不补保守日 | 四类证据分类；D 恒 NULL（DB CHECK） |
| PIT 严格 `available_at < cutoff`，等于即泄漏 | `index_pit` 严格小于；等号测试 |
| 生产仅 A/B；C 假设仅限定研究 | B01 无 C 级行情；生产查询排除 D/INVALID/QUARANTINED |
| append-only，修订新行不覆盖；A→B→A 保留 | 版本表无哈希唯一；去重仅对最新版本 |
| source_record_id 长度前缀编码，version 独立 | 复用 D01 编码（域+index_id+trade_date+return_basis） |
| raw_payload_hash 完整 SHA256 规范化 | 复用 D02-A `_hash` |
| 跨源冲突隔离，不以 fetched_at 定胜负 | 字段级容差+优先级注册表（默认空=隔离） |
| 同载荷多版本去重不重复计数（案例 H） | 同源最新版本胜出；同刻异载荷=冲突 |
| 时间泄漏整批失败 | 收盘前抓取终值日线整批拒绝、零写入 |
| 历史版本不被当前状态覆盖 | 档案版本 valid_from/to；行情版本链 |
| 缺失不伪造（零值/填充） | amount/change_pct 缺失 NULL；缺失日不视为无收益 |

## 旧表兼容

`quant2_indices` / `quant2_index_daily` 只读保留，不删除、不升级为
有效 PIT 数据；正式路径只读 `quant2_index_profiles` +
`quant2_index_daily_versions`。
