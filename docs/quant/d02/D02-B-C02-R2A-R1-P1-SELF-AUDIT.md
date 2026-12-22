# D02-B-C02-R2a-R1-P1 交付前对抗性自审计

- 证据自证：官方原件/官方动态快照任意域名 put 被拒
  （官方域名+机构绑定）；转录/第三方可存储但非官方
  （R2a-R1-P2 修正：原「任意域名 put 均被拒」表述过宽）；裸审核字符串/调用方时间被拒；自审（审核=提交）
  被拒；verify 五状态后两项恒 False、admissible 恒 False。
  残留：AuthenticatedPrincipal 为进程内类型，构造点必须在
  认证边界——无生产调用方，靠类型+角色+方法白名单收口，
  文档已明示；真实审核授权流程仍待批准。
- PIT 穿越：本轮未改 identity PIT/fund_code；审核时间
  服务端时钟，available_at 仍 max(首观,审核)。
- 权限绕行：第二写入者锁超时拒绝；过期实例写前刷新；
  多进程并发链完整；写入者被杀锁释放可恢复。
- Docker 挂载：新测试文件入 manifest 必含；两 PS 脚本入
  白名单+必含+证据上下文六文件只读挂载，节点 10 经
  D02BC02_EVIDENCE_DIR 读取，缺失 fail-closed 不 skip；
  子进程节点以测试文件 parents[1] 为 PYTHONPATH，
  容器内 /app 布局成立。
- 空集合假通过：空索引显式节点；业务脚本零候选/多候选/
  标签缺失均失败状态；required nodes 解析 197 唯一。
- 版本冲突：同刻政策、审核冲突、索引语义冲突均拒绝。
- 未知升级：完整性 PARTIAL、AUTHORITY_ADMITTED 恒 False、
  387,768 NOT_ACCESSIBLE、门禁全保留。
- PS 静态：三脚本自动变量赋值扫描为空、纯 ASCII；
  PS5.1 实跑 NOT_RUN（自测脚本待所有者 PC）。
- 已知未决：整链重写/尾截断不可检出（无签名锚点，
  PARTIAL 已标注）；NYSE/BSE 准入、谱系迁移、R1–R6、
  审核人名单、业务库实测、Docker 验收均待批准/复审。
