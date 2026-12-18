# D02-B01 PIT 验证报告

规则基线：`D02-B01-PIT-ALIGNMENT.md`（对照 A02 R1.2 冻结）。
自动化证据：`backend/tests/test_quant2_d02b01_index.py` 17 例全过
（SQLite 服务/API + 嵌入式真实 PG 约束，非 Docker；Docker 验收
脚本 17 节点待所有者 PC 实跑，NOT_RUN）。

## 验证点

- MARKET_CLOSE：A 级，trade_date 16:00 Asia/Shanghai（08:00 UTC）；
  cutoff 等于 available 排除、+1s 纳入（严格小于）。
- 四类证据：及时观察/双源一致→ORIGINAL_RULE A；单源历史补采→
  BACKFILL_UNVERIFIED B（available=观察时刻，历史截面 MISSING，
  不倒填 16:00）；修订→REVISION 自身观察时刻；发布前回算→
  BACKCALC_PRE_LAUNCH D NULL 隔离（真实数据 2,507 行）。
- A→B→A：三版本保留，逐截面复现 4000→4010→4000；同载荷重采集
  幂等（仅对最新版本判重）。
- 冲突：同 close 异 high 即整条冲突隔离（不只比 close）；量单位
  不同不直比；无批准优先级时 DATA_SOURCE_CONFLICT 返回缺失，
  批准优先级后确定性选主源并标记。fetched_at 不定胜负。
- 泄漏：收盘前抓取终值日线整批拒绝零写入；`assert_no_leakage`
  等于 cutoff 即失败。
- 口径隔离：TOTAL_RETURN 行写入 PRICE 档案被拒；无档案拒绝写
  正式行情；裸代码建档被拒；别名碰撞被拒。
- 缺失：amount 缺失 NULL 不填零；工作日缺失估计单列，缺失日
  不生成零收益行。
- 旧表：quant2_indices/index_daily 未动、未升级；正式路径只读
  新版本表。

## 未验证/阻断

- 双源稳定性证据未取得（东财限流）：历史行维持 B 级，历史截面
  研究资格受限，属明示阻断范围。
- 权威日历缺失日对账未做（工作日估计替代并标注）。
- Docker PG 真实验收 NOT_RUN（脚本已备，17 节点）。
