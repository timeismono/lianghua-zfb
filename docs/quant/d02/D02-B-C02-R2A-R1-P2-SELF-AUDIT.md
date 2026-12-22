# D02-B-C02-R2a-R1-P2 交付前对抗性自审计

方法：以六 P1 原文反例逐项实测（开发环境真实服务层），
不以声称代替证据。

- P1-01：第三方 evil 域名入店+内部 VERIFIED 后
  OFFICIAL_SOURCE_BOUND=False、admissible=False、
  trust_level=THIRD_PARTY；官方原件/动态快照 evil 域名
  put 被拒；转录/第三方 http 被拒。四类正反例节点覆盖。
- P1-02：claimed 2020 + 服务端 2026 时 available_at 为
  服务端审核时点不倒填；review clock=/reviewed_at= 均
  被拒；未来声明/未来发布/naive/声明早于发布被拒；
  cutoff 相等不回可见；重启后 trusted/claimed 分离与
  available_at 不变。
- P1-03：principal_id=123、authenticated="yes"/1、
  roles 字符串子串、roles list 构造即拒；提交人尾空格/
  大小写变体自审被拒；不同审核人正常。
- P1-04：手工哈希链自洽的 evil 域名原件、自审、PENDING
  决策、倒填审核时间、naive 时间、前驱缺失、未规范化
  身份、冲突二决、无提交人审核共 13 组重放全部拒绝
  加载；重复 PUT/REVIEW 幂等；旧格式 LEGACY_UNPROVEN
  无 available_at；重启 verify 全等。
- P1-05：put 路径无只读句柄 fsync（静态断言），tmp 以
  "wb" 写+flush+fsync+原子替换、无 tmp 孤儿、重启一致；
  Windows 目录持久化明示 UNVERIFIED，未声明断电恢复
  通过（本机无 Windows，未实测）。
- P1-06：自测 13 动态场景独立计数、无写死总数、静态
  自动变量检查独立、垫片记录 exec 目标并校验、无 BOM
  UTF-8 JSON；PS5.1 实跑 NOT_RUN（本机无 PowerShell，
  静态合同节点覆盖，待所有者 PC）。
- 残留边界（诚实标注）：整链重写为语义合法伪造历史仍
  不可检出（无签名/独立锚点，PARTIAL）；Authenticated
  Principal 构造点必须在认证边界，无生产调用方；
  NYSE/BSE 准入、谱系迁移、R1–R6、审核人名单、Docker
  验收、业务库实测均待批准/复审。门禁全保留。
