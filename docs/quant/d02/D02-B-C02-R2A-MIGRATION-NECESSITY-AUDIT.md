# 迁移必要性审计（R2a）
结论：需要迁移，等待批准，本轮未实施。
- 仅服务层枚举扩展不足：quant2_source_lineage_versions.data_domain 有 DB CHECK ck_q2_lineage_domain，cross-source 证据表 ck_q2_xsrc_domain，均不含 TRADING_CALENDAR，插入必失败。
- 最小迁移范围：两 CHECK 扩展加入 TRADING_CALENDAR + 服务枚举 DATA_DOMAINS/EVIDENCE_DOMAINS 同步；无需新表。影响：历史 UNKNOWN 行不变，降级需先确认无 TRADING_CALENDAR 行（非空降级阻断）。
- 原件持久化表（若生产化）为另一独立迁移决策，本轮文件上下文不冒充 DB 持久化。
