# D02-B 市场行情数据底座收口审计

- 基线：tag `d02-b06-final` → `016619e4a37c3da14bc3bec53e6578d841aaa5e1`，验收候选 `0968e3c37ce0d1961ad076d54dfb91389ed16ed1`，Alembic `0025_quant2_d02b06_quality` 单 head。
- 性质：只读审计与工程设计；不改标签/冻结规范/业务代码/迁移/测试，不合并 main，不升级业务库，不大采集，不训练模型，不启动 A03/B07，不开放实盘。
- 证据口径：开发侧代码/Git/测试收集为本轮实测；所有者 Docker 证据为终端报告固化，原始日志未入仓；模拟数据不计真实覆盖，未知记 UNKNOWN。

## 总判定
工程链闭环、数据链未闭环。B01–B06 线性继承、迁移 0001→0025 单 head、A02 冻结 6/6、658 测试节点收集一致；但真实历史 PIT 合格量个位数、跨源 VERIFIED=0、商品 MISSING、行业 BLOCKED、覆盖 PARTIAL。技术封版≠数据质量/研究许可。

## 累计完整性
- 封版链：B01 0935514→271c51a、B02 ec37cac→063c708、B03 387f6e4→617e3c2、B04 e8d6c34→fabb79d、B05 cf121df→0538e08、B06 0968e3c→016619e，每级 docs-only，未合 main（a0da1a2）。
- 71 张模型表全在 backend/app/models.py；legacy 物化表与 version 表成对双写，存在一致性面。
- PIT 无单一网关：各域入口语义一致（严格 available_at<cutoff）但分散；跨源 B05 唯一实现且 B06 复用完整校验；质量双轨（旧 quality_service.check_nav_series 仍被 sync/data_routes 调用 vs B06 evaluate_records）。
- 六检查全在 evaluate_records，经 run/coverage/section-audit 三条 API 路径；check_records/audit_research_section 无 app 调用方。
- **最大风险**：研究链绕行。screener/validation/factor_research 读 legacy Quant2FundNav，仅 nav_date<=as_of，不查 available_at/quality、不调 section audit；FORMAL_RESEARCH=BLOCKED 目前是声明而非代码强制门。解封前必须切 version PIT+section audit 或代码硬拦。
- 开关全默认关、operator 白名单默认空 fail-closed；但 B01–B04 写端点仅登录+CSRF 无白名单，权限分级不一致。
- 文档债：B05/B06 验收矩阵停封版前状态（B06 矩阵 31 节点 vs FINAL 92），须以 FINAL 为准；原始 Docker 日志/Manifest/JUnit 待归档；无修订版 B00 范围决议。
- 测试数量不推完成度：658 证明工程回归面，不证明真实覆盖/历史 PIT/跨源真实性。

## 范围调整结论
原 B04 商品、原 B05 行业未按原题实施；实际 B04 公司行为、B05 跨源治理是对 B03 阻断的纵深治理，非等价替代。商品/行业需求整体顺延未取消，A02 验收§2.2 与 A03 前置②仍挂账。详见追溯矩阵。
