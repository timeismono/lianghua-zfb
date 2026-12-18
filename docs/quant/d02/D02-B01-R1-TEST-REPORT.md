# D02-B01-R1 测试报告

环境：VM Python 3.12.3、pytest 9.0.2、AKShare 1.20.81（探针）；
无 PowerShell、无 Docker，相关实跑标 NOT_RUN 不伪造。

## 新增回归（backend/tests/test_quant2_d02b01_r1.py，7 例）

- 脚本零行尾反斜杠、17 节点注释与清单一致、单行断言修复。
- PS5.1 语法子集、PASS 标记唯一且仅在清理裁决后、try 内无 exit、
  单元素数组防护齐全。
- 候选锁定参数与 fail-closed 断言、锁定先于 Docker 工作。
- 白名单上下文精确集合、禁止扩展名、镜像 EXTRA/MISSING 对账、
  无全局 prune。
- 五口径覆盖：B 级补采不计历史 PIT、无日历证据 UNKNOWN、
  交叉验证不足如实标注。
- 权威日历对账：应有/休市/未知/缺失/休市日采集分别计数，
  仅 authoritative_only 证据参与。
- 跨源证据：字段级一致/冲突/单位不可比、basis 不自动升级。

专项合计：B01 17 + R1 7 = 24 passed。

## 全量回归

backend 全量：**340 passed**，1 warning，EXIT=0（208.45s；基线
333 + 新增 7，既有测试不删除、不跳过、不弱化；日志见证据包
backend-full.log）。

## 探针实测（非测试）

东财单次限流停止；中证/国证各 13 行近期样本与新浪 OHLC
字段级一致 13/13、冲突 0、volume 单位不可比；腾讯超时。
详见 DATA-SOURCE-EVIDENCE。

## NOT_RUN

- PowerShell 5.1 Parser 实跑：NOT_RUN（无 PS 环境）。
- Docker PostgreSQL 隔离验收（17 节点 JUnit、迁移往返、清理
  逐项验证）：NOT_RUN，待所有者 PC。
