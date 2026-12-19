# D02-B06-R1 根因报告

基线 cbe52bc（597 测试 / B06 专项 31 / Schema 29 / 冻结 6/6）。
负责人独立审计 REWORK_REQUIRED，禁止 Docker 验收。确定性缺陷根因：

1. **P0-1 脚本复制残留**：B06 脚本由 B05 复制后机械改名，
   Preflight/Manifest/PG_TEST_URL 清单引用不存在的
   `test_quant2_d02b06_contracts.py`、`test_quant2_d02b06_cross_source.py`、
   `test_quant2_d02b06_r1/r2/r3.py` 与
   `0024_quant2_d02b05_xsrc.py`（真实文件为
   `0024_quant2_d02b05_cross_source.py`，xsrc 只是 revision id）。
   实际 B06 测试文件是 `test_quant2_d02b06_quality.py`。
   无测试解析脚本必需路径，故未被发现。
2. **P0-2 有效性口径分裂**：check 的 valid 只看
   available/basis/quality，coverage 另算一遍；零价、必需字段
   缺失、重复载荷、过期均可被计入有效；空域未知分母可 PASS。
3. **P0-3 泄漏概念混淆**：未来版本只要存在于库中即被判
   leakage 整批失败，普查/PIT 检查/截面审计未分离；未来行
   可填补历史缺失、掩盖过期；DB 适配丢失身份/绑定证据。
4. **P0-4 input_hash 过窄**：仅 domain/cutoff/config/keys/载荷
   哈希，应有集合、available_at、basis、quality、验证证据
   变化不改变哈希，幂等可错误复用旧结果。
5. **P0-5 重复/修订**：同载荷不同版本重复计数（案例 H 未执行），
   同刻冲突与真实修订未分离。
6. **P0-6 数值安全**：价格为零时 scale-jump 比例计算
   DivisionByZero；NaN/Infinity 未拦截可使检查崩溃或误判。
7. **P1**：missing_ratio_limit 未参与门禁；基金净值未适配
   daily_growth_pct 与冻结 20% 规则；B05 CONFLICTED/UNRESOLVED/
   PENDING_VERIFICATION 可被计入有效；时效依据不分域；配置
   无严格类型/有限性校验；规则注册/选择/审计不明确；历史
   问题与裁决不可追溯；裁决未绑定真实 run；PS SQL 模板未在
   真实 PG 逐字执行；Docker 缺挂载负向缺失。

修复原则：统一判定机制、三模式分离、真实 DB 端到端反例，
不改报告表面、不放宽断言、不动冻结规范与既有门禁。
