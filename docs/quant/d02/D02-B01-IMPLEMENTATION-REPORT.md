# D02-B01 实施报告（指数档案 + 宽基 PIT 行情底座）

基线：分支 `feature/d02-b-market-data-foundation`，设计基线
`818deaac`，D02-A 封版 `b4e8ee8`（tag d02-a-final），backend 基线
316。迁移 `0019_quant2_d02b01_index` 单 head。A02 冻结
六文件重算 6/6。开关默认关（QUANT2_ENABLED=false → 404）；
业务库未连接、未升级、未批量写入；采集只入隔离开发库。

## P0 纠正

`D02-B01-PIT-ALIGNMENT.md` 逐条对照冻结规范；B00 PIT 设计稿加纠正
注记：MARKET_CLOSE=A 级 16:00 上海保守只后移；四类历史行情区分；
无法区分保守隔离明阻断；境外/夜盘不套 16:00；类型补 STYLE。

## B01-1 指数档案

新表 `quant2_index_profiles`（版本化，valid_from/to、partial unique
当前版、类型/口径/D 级 CHECK）+ `quant2_index_provider_aliases`
（provider_code 当前唯一、碰撞拒绝、候选角色非权威）。
身份 `index_id=<发布机构命名空间>:<代码>`，裸代码建档拒绝；
同名异市以命名空间区分，异供应商同指数经别名对齐。
种子 8 宽基（上证/深成/沪深300/中证500/中证1000/创业板/上证50/
科创50），基期/基点/发布日为种子声明（WARNING，待发布机构核实），
不伪造跟踪关系。无档案拒绝写正式行情。

## B01-2 行情版本化

新表 `quant2_index_daily_versions` append-only：身份/trade_date/
OHLC/volume+原单位/amount+原单位/change_pct/币种/收益口径/
source/source_record_id（长度前缀）/version/raw_payload_hash
（完整 SHA256）/fetched/available/basis/level/evidence_class/
quality。缺额 NULL；量额原单位保留、异单位不直比。重复幂等、
A→B→A 保留、原始/修订分别 available、截面复现、无版本 MISSING
不回退未来、严格 <cutoff、D 恒 NULL。旧 quant2_indices/
index_daily 只读保留不升级。

## B01-3 数据源与覆盖

新浪主候选 8/8 实证（见 DATA-SOURCE-EVIDENCE）；东财备候选限流
未取得，停重试，交叉验证标 INSUFFICIENT_SINGLE_SOURCE。
采集运行表 `quant2_index_collection_runs` 记录接口/参数/观察/
原始摘要/失败；AKShare 许可与上游授权分记（上游 UNVERIFIED）。
发布前回算段 2,507 行隔离 D 级。覆盖见 DATA-COVERAGE-REPORT：
采集达十年/发布以来，门禁 PARTIAL。

## B01-4 冲突与质量

优先级注册表 `quant2_index_source_priorities`（版本化、生效区间、
对齐键、容差，默认空）。字段级容差：OHLC/change_pct 绝对、
volume/amount 相对且同单位才比；只比 close 不算一致；新时间不
定真；超容差无批准优先级 → DATA_SOURCE_CONFLICT 隔离缺失；
零填、缺失日无收益、未来修历史均禁止。指数域质量审计接口
（invalid/quarantined/revisions/D/冲突）已备，不提前 B06。

## B01-5 API

`/api/v1/quant2/index-foundation/`：profiles、profiles/{id}、
{id}/pit、coverage、{id}/quality（登录读）；seed、collect
（登录+CSRF，collect 另需 AKSHARE_ENABLED）。查询返回来源/版本/
basis/quality/冲突/研究资格。无交易能力。

## B01-6 验收

专项 17 例全过（身份碰撞别名/无档案拒绝/发布前隔离/幂等/
A→B→A/MARKET_CLOSE/cutoff/修订截面/补采不冒充/口径隔离/OHLC/
缺失单位/冲突隔离/缺失对账/泄漏整批/开关权限/嵌入式 PG 约束/
0019 非空降级阻断）。Docker 脚本复用 D02-A 机制（隔离临时 PG、
manifest、JUnit 17 节点、0018→0019 往返、清理逐项验），
VM NOT_RUN 待所有者 PC。未推进 B02–B06/A03/ML/实盘/合并。
