# D02-B-C02-R2a-R1 测试报告

- 新增节点 12（test_quant2_d02bc02_r2ar1_calendar.py）：identity
  PIT 反例 7（未来补采不可见、available==cutoff、NULL/D/质量/
  空、失效/未生效、历史修订按 cutoff、冲突、同 cutoff 透传+
  必传）、fund_code fullmatch 统一 1、原件存储持久化 3
  （重启恢复记录/链/审核、幂等/异身份/审核绑定、崩溃撕裂/
  孤儿/篡改/缺失恢复）、脚本合同 1。
- C02 专项（C02+R1+R1-P1+R2a+R2a-R1）：53 passed（41+12）。
- 后端全量预期 753（741+12）；最终单轮全量在干净工作树锁定
  候选上执行，新 JUnit、candidate.txt、required-nodes.txt、
  脚本 LF SHA256、完整 diff、git status 为空证据入证据包
  ~/workspace/your_files/D02-B-C02-R2A-R1-EVIDENCE-PACK.zip。
  环境失败如实保留：锁定前首轮全量 724 passed / 17 failed /
  12 errors，均为 pgserver runtime 目录权限（770 须 700）环境
  失败、非代码失败；修正 TMPDIR/XDG_RUNTIME_DIR 权限后整组
  单轮重跑，不累计冒充。
- Docker 必测节点 187（175+12），DOCKER_ACCEPTANCE=NOT_RUN，
  待独立复审后所有者 PC 执行（ExpectedGitSha=候选 SHA）。
- 业务库只读核验脚本为独立交付，未在本环境运行（无所有者
  业务库），状态 NOT_RUN。
