# TRADING_CALENDAR 谱系设计（R2a）
现状：B05 DATA_DOMAINS/EVIDENCE_DOMAINS 无 TRADING_CALENDAR；DB CHECK ck_q2_lineage_domain/ck_q2_xsrc_domain 同样不含；历史 UNKNOWN 记录不污染、不迁移改义。
设计：领域值 TRADING_CALENDAR 与 UNKNOWN 严格隔离；独立性绑定可核验谱系证据（provider/upstream/market/version/evidence_ref），observed_at 服务端生成、禁回填，evidenced 标志忽略，同源别名 SAME_UPSTREAM，授权与独立分别判断。
实施前置：迁移批准（CHECK 扩展+枚举）后才允许登记；本轮 register 恒 BLOCKED 零写入，assess 恒 UNKNOWN。
