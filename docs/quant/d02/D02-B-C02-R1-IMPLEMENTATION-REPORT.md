# D02-B-C02-R1 权威日历真实证据与 coverage endpoint 局部接入整改报告

> R1-P1 表述降级：本轮仅为 coverage endpoint 局部接入，
> 无正式研究/评分消费者的真实调用链，不得称系统接入。

基线 e7e87c4c334910d180b07ede83a822f5a5d412a1，分支
feature/d02-b-c02-authoritative-calendar，Alembic head
0025_quant2_d02b06_quality（无新迁移，迁移历史未改，A02 冻结未改，
C01 已验收行为保留）。

## 六项整改

1. **Docker 兼容性**：C02 隔离库 `d02bc02_accept_<rand>_tests` 与容器
   `d02bc02-pg-<stamp>-<rand>` 此前被 C01 PG URL 守卫白名单拒绝。
   守卫改为受控阶段白名单 `d02b(c01|c02|06)`，主机/数据库/用户/
   端口/system_identifier 完整身份验证不变、不弱化；脚本容器/网络
   改 c02 命名。回归测试由脚本实际命名模板构造连接参数并验证
   正/负例（异阶段、异用户、异端口、业务库、query 覆盖、身份错配
   全部拒绝）。
2. **真实官方证据**：2026-12-20 05:28 UTC 单次低频访问三官方入口
   （预算每所每年 1 份，未绕过访问控制）。BSE 直达成功：北证公告
   〔2025〕58号，落款 2025-12-22，2026 全年休市齐全；NASDAQ 2026
   表完整；NYSE 仅脚注、表正文未取得，保持 BLOCKED。转录保存于
   docs/quant/d02/evidence/ 并登记 SHA256（见证据索引）。证据类型
   STRUCTURED_TRANSCRIPTION，动态页首次观察 ≠ 发布时间；
   evidence_verdict 分离元数据校验与原件真实性：哈希字符串单独
   不通过、转录不冒充原件、未取得原件不授予 VERIFIED；正式准入
   仍走 D01 authority_admission（BSE/US 未注册已验证 → 拒绝）。
   复用 D01 公告/快照/版本表，未建平行体系。
3. **双源治理**：独立性只来自 B05 谱系证据（independence_assessment，
   cutoff 前可见、版本绑定），调用者上游字符串忽略。B05 领域枚举
   无 TRADING_CALENDAR 且本轮不加迁移：日历谱系以 UNKNOWN 领域 +
   detail.calendar_domain 标记登记，双侧标记齐全才 honoured。
   只统计 authority_admission 合格的官方日期；未复核官方名、同源
   别名、同刻冲突版本计入 unknown 不计确认；confirmed/agree/
   conflict/unknown/missing 分开统计。
4. **逐基金政策**：policy_problems 在判定点强制校验未生效/过期/
   cutoff 不可见/无正式证据/必需市场为空/第三方日历来源；
   fund_open_decision 对直接传入政策复验，select_fund_policy 同一
   校验选版。交易所开市/基金开放/净值日/披露严格区分。未实施
   新迁移、未执行 R6 采集；R5 设计与 R6 16 只候选清单单独交付待批。
5. **coverage endpoint 局部接入**：B06 quality coverage_report 新增 calendar scope
   参数并实际调用 coverage_denominator，API 路由透传
   calendar_market/start/end。证据合格返回带证据来源与范围的局部
   分母（partial_denominator_only）；缺失/冲突/未认证保持 UNKNOWN；
   样本数不外推；局部分母不提升全局质量/研究门禁（恒 BLOCKED）。
   集成测试覆盖服务层与真实 HTTP 路由。
6. **回归**：新增 10 个 R1 节点（反例 + 生产调用链集成），保留
   713 全量与 147 Docker 节点，Docker 必测扩至 157。

## 门禁

| 门禁 | 状态 |
|---|---|
| ENGINEERING | PASS（开发侧，待独立复审/所有者验收） |
| DATA_EVIDENCE | PARTIAL（BSE/NASDAQ 转录取得；NYSE 表正文未取得 BLOCKED；原件字节未保存，无 VERIFIED） |
| HISTORICAL_PIT | PARTIAL |
| AUTHORITATIVE_CALENDAR | UNKNOWN |
| FUND_POLICY | PARTIAL（判定强制校验完成；政策落库/R6 采集待批准） |
| DOCKER_ACCEPTANCE | NOT_RUN |
| FORMAL_RESEARCH / CROSS_SOURCE_VERIFIED / LIVE | BLOCKED |

未进入 C03、未合并 main、未升级业务库、未训练模型。
