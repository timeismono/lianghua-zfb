# C02 R1-R6 裁决矩阵
基线 d02-b-c01-final (5d3cfc8)，分支 feature/d02-b-c02-authoritative-calendar，head 0025，无新迁移，冻结 6/6。

R1-R6 原定义见 D01.2-OWNER-DECISIONS，负责人仍未裁决，本轮不代裁决。代码 rule_decision 安全默认：R1 BLOCKED、R2 BLOCKED、R3 CONDITIONAL、R4 BLOCKED、R5 DESIGN_ONLY（policy 表迁移待批准）、R6 NOT_APPROVED。裁决字符串本身不升级数据证据，formal_use_allowed 恒 False 直至证据齐备。逐项正常/异常/冲突/UNKNOWN 降级由专项测试覆盖（test_c02_r1_r6_ruled_a_safe_defaults_kept 等）。
