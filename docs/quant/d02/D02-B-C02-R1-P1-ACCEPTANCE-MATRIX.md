# D02-B-C02-R1-P1 验收矩阵

| 项 | 修复 | 反例节点 | 状态 |
|---|---|---|---|
| P0-01 证据受控上下文 | 锁定 blob 收集四文件、manifest SHA 逐文件、精确集合、只读挂载、env 定位、Docker 缺失 fail closed、清理验证 | test_c02r1p1_docker_evidence_context_contract / test_c02r1p1_evidence_dir_docker_fail_closed / test_c02r1_real_evidence_index_hashes（改 env） | 开发侧 PASS，Docker NOT_RUN |
| P0-02 反向范围 | denominator UNKNOWN/invalid_date_range；coverage 不空分母；HTTP 422 | test_c02r1p1_reversed_range_service_and_coverage / test_c02r1p1_reversed_and_partial_range_http_422 | PASS |
| P0-02 残缺范围 | coverage incomplete_calendar_scope UNKNOWN；HTTP 422 | 同上两节点 | PASS |
| P1-1 evidence 绑定 | 自填不 verified；注册来源+已审核公告+原件哈希绑定才 verified | test_c02r1p1_evidence_verdict_requires_registered_binding / test_c02r1_hash_string_only_never_verified（语义纠正） | PASS |
| P1-2 fund_open 权威行 | 未准入行不判 OPEN；准入行判定；fund_code 绑定 | test_c02r1p1_fund_open_requires_authority_admitted_rows | PASS |
| P1-3 政策字段 | fund_code/clause/category/version/时区/区间 | test_c02r1p1_policy_field_strength | PASS |
| P1-4 lineage 阻断 | BLOCKED 零写入、不污染 UNKNOWN、独立性不 honoured | test_c02r1p1_lineage_blocked_no_unknown_pollution / test_c02_dual_source_conflict_and_pseudo_independence（语义纠正） | PASS |
| P1-5 表述降级 | 系统接入 → coverage endpoint 局部接入 | 报告文本 | PASS |
| 节点合同 | 166 = 134 + 13 + 10 + 9，精确清单 | test_c02r1p1_script_nodes_contract | PASS |

门禁保持：AUTHORITATIVE_CALENDAR=UNKNOWN、DATA_EVIDENCE=PARTIAL、
FORMAL_RESEARCH=BLOCKED、LIVE=BLOCKED、DOCKER_ACCEPTANCE=NOT_RUN。
