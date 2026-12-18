# D02-0 实施计划（待批准，批准后逐子阶段验收）

- 基线：tag `d01.2-final`（d99740b），Alembic head 0015。
  新迁移自 0016 起，只加表/加列可降级；开关默认关；
  隔离库验收，业务库升级独立批准+备份，不在本计划内。
- 通用要求（每任务）：PIT 冻结规范、append-only、冲突隔离、
  D 级不补造、质量检查入表、真实数据验收标注证据档位、
  backend 全量不低于 277 基线、diff --check、证据包。

## D02-A 档案与净值 PIT 基础

| 编号 | 任务 | 依赖 | DB 结构 | API | 测试/验收 | 阻断条件 |
|---|---|---|---|---|---|---|
| A1 | 档案 SCD 版本表+DB 约束 | — | `quant2_fund_profile_versions`（字典 §3.1/3.1.1：exclusion 区间、当前版 partial unique、valid_from_basis）迁移 0016 | 档案 as_of 查询（QUANT2 关 404） | 区间重叠 DB 拒绝、关旧开新同事务、OBSERVED 不倒填、as_of 返回当时版/缺失不回退 | btree_gist 不可用则停报（Docker PG 实测） |
| A2 | 状态事件与清盘保留 | A1 | 版本表 status/status_event_on；样本构建口径 | 状态查询 | 清盘基金历史样本按当时存续出现、转型版本链（110011 型） | 清盘全集无源→标注 BLOCKED 不伪造 |
| A3 | 档案 enrich 可复现服务 | A1 | 版本写入路径（overview 主源、雪球核对） | 同步端点（登录+CSRF、幂等） | 同输入重演完整度、registry 声明=实现测试、冲突隔离 | 上游限流→队列冷却不重试风暴 |
| A4 | 净值 append-only 版本+ PIT 物化 | 日历封版 | nav 版本行字段（source_record_id/version/raw hash/available/basis），修订不覆盖 | basis 分布查询 | 修订 PIT 选版（案例 C）、ASSUMED N 配置+敏感性、D 级零泄漏 | — |
| A5 | 分红事件表+收益口径 | A4 | `quant2_fund_dividends`（登记/除息/每份/发放） | 分红查询 | 除息日累计净值对账、return_basis 标注、口径混用拒绝 | 解析失败隔离不猜测 |
| A6 | 费率阶梯版本 | A1 | `quant2_fund_fee_tiers`（字典 §3.2） | 费率查询 | 阶梯解析、OBSERVED、原费率口径、COST 标注解除范围 | 文本解析覆盖率未达标→维持 COST_DATA_INCOMPLETE |
| A7 | 净值覆盖扩容 | A4 | nav_batch 队列复用 | 覆盖率报告 | 每类≥50 主体、ETF≥20、完整率/陈旧门禁、真实采集证据 | 限流/配额→分批低频，不降门槛 |
| A8 | 类型规范化+日历产品归属 | A1 | 映射表（原始文本+规范类别+版本） | 归属查询（标注非正式开放日） | 映射覆盖率、未映射隔离、QDII/联接分类样本 | R1/R2 未裁决→不产正式结论 |

## D02-B 市场行情底座

| 编号 | 任务 | 依赖 | DB 结构 | API | 测试/验收 | 阻断条件 |
|---|---|---|---|---|---|---|
| B1 | 指数档案种子+自动建档 | — | indices 扩展（index_type/provider_code，字典 §2.1） | 指数列表 | 种子清单建档、无档案不存行情、占位 INVALID | — |
| B2 | 宽基日线落库 | B1 | index_daily 扩展 OHLCV、MARKET_CLOSE 16:00 | 行情查询 | ≥10 年或上市以来、缺失日可解释、双源抽查冲突隔离 | 新浪授权 RESTRICTED 标注 |
| B3 | 行业指数+成员历史 | **源验证** | 同 index_daily（INDUSTRY）+`quant2_industry_membership`+taxonomy 映射 | 行业查询 | 一级全覆盖、成员 valid 区间、暴露对账 | **PC 验证/备源探针成功前 BLOCKED** |
| B4 | ETF 档案关联+日线 | B1 | etfs.tracking_index/fund_code、daily 扩展 | ETF 查询 | 占位清零或 INVALID、561980 类修复路径 | 东财限流→队列 |
| B5 | 商品种子日线 | — | `quant2_commodity_daily`（字典 §2.5） | 商品查询 | 换月标记、夜盘口径、settle 缺失处理 | — |
| B6 | 股票日线治理 | — | security_id/adjust_type（字典 §2.3） | 证券查询 | 持仓证券覆盖、复权口径一致、北交所前缀修复证明 | 范围限持仓+成分 |
| B7 | 质量检查族+隔离裁决 | A/B 各域 | quality 表阈值配置 | 质量报告 | 缺失/异常/过期/重复/泄漏/回填六族、整批失败规则 | — |

## D02-C 逐基金日历 policy（R5+R6 门禁，未裁决不实施）

| 编号 | 任务 | 依赖 | DB 结构 | API | 测试/验收 | 阻断条件 |
|---|---|---|---|---|---|---|
| C1 | R6 合同抽样取证 | R6 批准 | 证据表（仓内）+原文哈希 | — | 16 只原文/页码/SHA、表述统计 | 未批准不抓取 |
| C2 | fund_calendar_policy 表 | R5+R1/R2 | policy 版本表+暂停事件表（OWNER-DECISIONS §7） | policy as_of 查询 | PIT 选版、无 policy 回退严格交集、暂停与运算 | 公告源不存在→暂停部分 BLOCKED |
| C3 | trading_rules 逐基金接入 | C2 | — | execution 查询 | 15:00 边界、半日市、news_impact 正式执行日 | 未裁决维持 research-only |

## 顺序与门禁

A1→A2/A3/A8→A4→A5/A6/A7 与 B1→B2/B4/B5/B6/B7 可并行
（不同域）；B3 等源验证；C 等裁决。每子阶段完成停等验收，
不自动跨阶段。A03 评估仍须 A02 五条件全满足（含面板复现，
不在 D02 内）。真实环境验收：隔离 Docker PG 迁移往返+
约束实测（exclusion/partial unique 须 PG 真测，SQLite 不替代）、
真实采集小样本证据、覆盖率报告；业务库不升级、不启用开关。
