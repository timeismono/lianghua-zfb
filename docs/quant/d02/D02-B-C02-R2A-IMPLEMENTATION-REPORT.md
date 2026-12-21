# D02-B-C02-R2a 实施报告
基线候选 b26ebacec9769d65d0fb62135bf2cbd5c21df833（身份保留），head 0025 无新迁移。
- P0-01 OriginalEvidenceStore：内容寻址不可变原件存储（受控根目录、工作树外使用），服务端 SHA256、四类证据（ORIGINAL_DOCUMENT/STRUCTURED_TRANSCRIPTION/DYNAMIC_PAGE_SNAPSHOT/THIRD_PARTY_REFERENCE）转录/动态/第三方永不升级原件，动态快照 published_at 必须未知，available_at=max(first_observed, reviewed_at) 且未审核为 None，补采不倒填；去重/篡改/缺失/未审核/版本链测试。
- P0-02 VENUE_ADMISSION_DESIGN：BSE/NASDAQ/NYSE 注册准入设计与待批准清单（真实采集/审核名单/注册升级/US 范围），不自审、不自授 VERIFIED。
- P0-03 谱系：迁移必要性审计（见 MIGRATION-NECESSITY-AUDIT），登记保持 BLOCKED 零写入；assess_calendar_independence 永不由 evidenced/别名/授权制造独立。
- P0-04 双源：reconciliation_executed/status 区分未执行与零冲突，second_observed_dates 独立计数，独立未证 agree/conflict=0 不解释一致；SSE 2026 闭环设计见 DUAL-SOURCE 报告（真实对账待谱系迁移+原件准入）。
- P1：fund_code 六位 ASCII 无空白、判定点身份存在+历史有效核验、coverage 跨度上限 3662（HTTP 422/服务 UNKNOWN）、unknown_days 响应上限 366+计数、同刻同版异内容拒绝、同刻异版高版胜、顺序无关。既有 3 个 OK 夹具按更严格语义补 seed_fund（节点保留）。
门禁：AUTHORITATIVE_CALENDAR=UNKNOWN DATA_EVIDENCE=PARTIAL HISTORICAL_PIT=PARTIAL FUND_POLICY=PARTIAL CROSS_SOURCE_VERIFIED=BLOCKED FORMAL_RESEARCH=BLOCKED LIVE=BLOCKED。Docker NOT_RUN，待复审后 PC 验收。
