# D02-B05-R3-P1 最小整改报告

## 基线与所有者失败证据（所有者终端结果，未读原始日志）

- 锁定 R3 候选 `6f66005ad628e056cc103b2b41f4a33ef9720a28`，验收 HEAD
  `d77df0c7111d92504da80ef1f47929290329afd7`，分支
  `feature/d02-b05-cross-source-governance`。
- 所有者 Windows Docker PostgreSQL Run `20261219023447-473580`：
  Schema contract 60/60 PASS，专项 90 passed / 2 failed / 1 warning，
  隔离清理 PASS，最终 FAIL。
- 失败节点：
  `test_b05r1_script_nodes_contract_and_manifest_refs`、
  `test_b05r2_script_nodes_contract_and_manifest_refs`，均直接以
  `Path(__file__).resolve().parents[2] / "docs" / ...` 推导仓库脚本
  路径，容器内无 docs 目录，FileNotFoundError。验收脚本已通过
  `D02B05_ACCEPTANCE_SCRIPT=/accept-script/...` 只读挂载提供脚本，
  两测试未使用。

## 整改（仅测试基础设施，业务/migration/PIT/身份/容差零改动）

1. 统一唯一路径解析机制：`test_quant2_d02b05_contracts.py` 的
   `_script_text()`（扩展既有实现）为全部 B05 脚本读取测试的唯一入口。
   - 优先 `D02B05_ACCEPTANCE_SCRIPT`；已设置但不是可读文件直接
     AssertionError FAIL。
   - Docker 验收模式（`D02B05_DOCKER_ACCEPTANCE=1`）下该变量缺失
     直接 FAIL，禁止回退仓库路径、禁止 skip。
   - 普通开发环境（非 Docker 且未设置变量）允许回退仓库内脚本路径。
2. 同规则扩展至冻结目录 `_frozen_dir()`：Docker 模式必须用挂载的
   `D02B05_FROZEN_DIR`，缺失/不可读直接 FAIL；开发环境回退
   `docs/quant/s02-4`。冻结文件与预期哈希未改，6/6 保留。
3. 改用统一机制的调用点：R1、R2 两个失败节点；
   `test_b05_script_nodes_and_head`；`test_b05_frozen_spec_unchanged`。
   contracts 内既有调用点自动获得 Docker 硬 FAIL 语义。
4. 回归断言并入既有节点 `test_b05c_script_nodes_match_actual`
   （不新增节点）：Docker 模式缺 script/frozen 变量、script 变量
   指向不存在文件均须 AssertionError，环境变量在 finally 恢复。
5. 全 B05 硬编码仓库路径审计：剩余 `Path(__file__)` 仅
   - contracts 内两处开发回退（Docker 模式被门禁阻断）；
   - `parent.parent / "alembic"`（容器内 `/app/alembic`，有效）；
   - `Path(__file__).parent`（容器内 `/app/tests`，有效）；
   - cross_source `parent.parent`（容器内 `/app`，有效）。
   无其他 docs 仓库路径推导。

## 回归证据（开发环境，非所有者 Docker 验收）

- Docker 布局模拟：`sim/app/tests`（真实副本）+ `sim/accept-script`
  + `sim/accept-frozen`，`sim/docs` 不存在，
  `D02B05_DOCKER_ACCEPTANCE=1` 及两挂载变量指向模拟路径，执行两个
  原失败节点 + contracts/cross_source 脚本节点 + 冻结节点：
  **5 passed, 1 warning**。
- 负向模拟：同布局 Docker 模式不给 `D02B05_ACCEPTANCE_SCRIPT`，
  两原失败节点均以
  `AssertionError: D02B05_ACCEPTANCE_SCRIPT required in Docker
  acceptance; repo-path fallback is forbidden` FAIL（exit 1），
  无 fallback、无 skip。
- B05 专项：**92 passed, 1 warning**（节点数不变）。
- Backend 全量：**566 passed, 1 warning**（节点数不变）。首跑因
  开发机 /tmp（512M tmpfs）被嵌入式 PG 残留填满在 sessionfinish
  崩溃、次跑 TMPDIR 指向 workspace 触发 pgserver runtime 目录
  PermissionError（14 failed/12 errors 全为该环境问题）、三跑
  /tmp 再次填满致 3 个 PG 节点失败；三份失败日志均保留在证据包。
  最终整组重跑时并行清理已结束的嵌入式 PG 残留目录，566 全过。
  上述均为开发环境问题，不冒充所有者 Docker 验收。
- Schema contract 60 项、冻结 6/6、Alembic head
  `0024_quant2_d02b05_xsrc` 均未改；验收脚本本身未改，LF SHA256
  `d1d13a8e03beed3f49c6b29f3b49de9c822d9a74f9a11dbc4b27db25da539741`
  与 R3 一致。

## 门禁与约束

- 未删、未跳、未弱化任何测试；566 全量 / 92 专项 / 60 schema /
  冻结 6/6 保留。
- 业务逻辑、migration、PIT、事件身份、数值容差零改动；仅
  4 个 B05 测试文件 + 本报告。
- Docker/PowerShell 开发环境 NOT_RUN；停所有者重新执行 Windows
  Docker PostgreSQL 验收，不封版、不进 B06、不合并 main。
  数据质量与 PIT 门禁原样保留（真实 VERIFIED 仍为 0，
  CROSS_SOURCE_VERIFIED / FORMAL_RESEARCH BLOCKED）。
