# D02-B05-R1 测试报告（开发侧证据）

实现候选 `01a49dc35fc9e6798004720f55cdb1dc5f3e8b64`。
开发环境不能执行真实 Docker/PowerShell：
`WINDOWS_PREFLIGHT=NOT_RUN`、`DOCKER=NOT_RUN`、
`OWNER_ACCEPTANCE=BLOCKED`。嵌入式 PostgreSQL（pgserver）
结果不冒充 Docker 验收。

## 全量后端

- 原 519 节点全部保留（collect 清单 diff：删除 0），
  R1 新增 24 节点，全量 **543 passed / 0 failed /
  0 errors / 0 skipped**（分 9 块运行，原始日志与每块
  JUnit XML 在证据包；JUnit 合计 tests=543 failures=0
  errors=0 skipped=0）。
- 唯一历史失败 `test_b02_api_default_off_and_auth` 已在
  B04 基线与 B05 候选同条件复现（原始日志在证据包），
  修复后在原失败时段内通过，未改预期/未跳过/未靠运行时间。

## B05 专项

- 原 45 节点保留（cross_source 34 + contracts 11）+
  R1 新增 24 节点 = **69 passed**（JUnit 在证据包）。
- Schema contract **60 项**原样保留，ORM == migration 0024
  == 真实 PostgreSQL catalog（嵌入式 PG 开发侧）一致；
  全部 SQL 模板真实 PG 执行，包括 CREATE DATABASE
  建库/查验/删库。
- 六份 A02 冻结规范从 Git blob 提取原始字节 SHA256 6/6
  与冻结记录一致（证据包 `frozen-blob-sha256.txt`）。
- Alembic：heads 单一 `0024_quant2_d02b05_xsrc`；
  upgrade → check → downgrade 0023 → re-upgrade → check
  隔离 SQLite 复核通过（证据包日志）；Docker PG 往返
  待所有者验收。
- 验收脚本 LF SHA256：
  `ef3d5d109a0d11ddb8c5a3ae91414f82015c1d13043c16b1fa4e1464754ab420`
  （LF 行尾，0 CRLF）。

## R1 新增覆盖

业务日期跨日边界；10.00/10.40 与恶意精度声明；舍入证据
必需性/单位/可表示性/跨单位换算；非零容差内非 EXACT；
金额相对容差；因子前序日期/版本冲突/口径/中间阶跃/
四记录绑定/历史全 A/B04 FAIL 阻断；supersedes 校验与
伪造未来替代；治理绑定候选/严格时间/伪造链隐藏；
冲突与覆盖审计-当前分离；跨领域独立性/谱系冲突倒签；
前复权隔离；公司行为币种/状态/组成/配股/版本冲突；
证据绑定谱系版本；脚本节点/contract/manifest 引用。
