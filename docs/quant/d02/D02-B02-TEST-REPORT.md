# D02-B02 测试报告

- 基线：351 passed（封版 271c51a，VM 实跑 426s EXIT=0）。
- 新增：`backend/tests/test_quant2_d02b02_etf.py` 20 例全过。
- 全量：**371 passed**（351 保留 + 20 新增，0 删除），
  1 warning（既有 starlette deprecation），EXIT=0。
- 迁移：0020 单 head；隔离 SQLite 0019→0020→0019→0020
  往返 + `alembic check` 无差异；非空降级阻断自动化覆盖。
- PG 约束：嵌入式 pgserver 实跑（**非 Docker**，如实标注）；
  Docker PG 验收脚本 VM NOT_RUN，待所有者 PC。

新增 20 例覆盖（任务清单逐项）：

| 要求 | 测试 |
|---|---|
| 身份唯一/碰撞 | identity_unique_and_collision（裸码/UNKNOWN 拒绝、跨市场同码 distinct、无档案指数拒绝） |
| 关联冲突 UNKNOWN | mapping_unknown_not_guessed_and_no_backfill、mapping_conflict_isolated_and_idempotent |
| 历史映射复现 | historical_mapping_pit_reproduction（B 级历史证据、截面 MISSING→复现、D 级隔离） |
| 无效净值阻断 | premium_correct_and_invalid_nav_blockers（缺失/零/负/累计/复权/币种/日期） |
| 折溢价正确 | premium_correct（4.04/4.00−1=0.01）、premium_for_query_service |
| 未来泄漏 | premium_future_nav_leakage_blocked、premium_for 截面、daily_leakage_whole_batch |
| IOPV 隔离 | premium_iopv_isolation、IOPV_SOURCE_MISSING |
| 跨境时差币种 | cross_border_currency_and_timezone（HK 不套 16:00、币种阻断、US 身份） |
| 修订幂等 | daily_revision_idempotent_aba、映射幂等/A→B→A |
| 日历缺失 | coverage_five_bases_calendar_missing（权威 UNKNOWN 比率 withheld） |
| PG 约束迁移往返 | pg_constraints_real（嵌入式 PG 非 Docker）、0020_downgrade_blocked_nonempty |
| 业务库保护 | script_business_db_protection_and_nodes（静态：ls-tree 白名单、隔离 PG、失败不 PASS） |
| 其他 | adjustment_isolation、daily_pit_strict_cutoff_and_missing、cross_source_conflict_and_agreement、collect_records_run_and_failure（含未收盘 bar 剔除）、api_default_off_and_auth（开关/CSRF/幂等） |

探针实测（非自动化）：东财 510300 成功后限流停、新浪五类
成功，见 DATA-SOURCE-EVIDENCE；探针发现的盘中未完成 bar
问题已修复并有自动化回归（collect 未收盘 bar 剔除）。
