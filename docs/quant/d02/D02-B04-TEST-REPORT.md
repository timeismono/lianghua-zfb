# D02-B04 测试报告

- 专项 `test_quant2_d02b04_corp_action.py`：28 passed,
  1 warning（starlette/anyio 弃用警告，同 B03，无业务影响）。
  覆盖 25 场景：身份标准化、公告/实施/available 隔离、
  等于 cutoff 阻断、未知 available 阻断、历史修订、A→B→A、
  现金数值、送转数值、配股条件、复合事件、未来事件不改旧
  cutoff、未来证据不改旧验证、日期错位、方向错误、单位
  错误、缺失不填零、跨源冲突、未验证禁正式、当前语义与
  历史 PIT 隔离、八类分类、同除权日多 subtype、受控采集
  白名单/失败记录、API 默认关/登录/CSRF、开关默认关、
  PG 约束（嵌入式真实 PG，非 Docker）、迁移往返/非空降级、
  冻结六文件、脚本节点/head。
- Backend 全量：454 passed, 1 warning, EXIT=0（426 基线保留
  + 28 新增，0 删除/跳过/弱化；3 处既有 head 断言更新至
  0023）。首跑因 /tmp 填满（嵌入式 PG 临时目录）致失败，
  清理后 TMPDIR 重定向整组重跑通过，失败记录保留证据包；
  一次重跑被运行时重启中断后再次整组重跑。
- Alembic 单 head 0023_quant2_d02b04_corp_action，升/降/升
  +check 通过，非空降级阻断且记录未丢。
- A02 冻结六文件 6/6。
- Docker 固定节点 28，JUnit expected=seen 脚本强制；
  本 VM NOT_RUN，待所有者 PC 验收。
