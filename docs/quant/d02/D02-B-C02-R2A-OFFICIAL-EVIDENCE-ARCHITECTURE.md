# 官方原件证据架构（R2a）
复用 D01 announcement 审核语义（PENDING/VERIFIED/REJECTED、reviewer 白名单、authority_admission 默认拒绝）。新增 OriginalEvidenceStore 补原件二进制层：内容寻址 sha256[:2]/sha256、只读文件、不可变版本（revision_of 链）、同字节同身份去重、同字节异身份冲突拒绝。
记录字段：sha256（服务端计算）、evidence_type、market、institution、source_url、notice_no、coverage 区间、published_at、first_observed_at、review_status/by/at、revision_of、parser_version、license_scope。available_at 派生：VERIFIED 时 max(first_observed, reviewed_at)，否则 None。
四类严格区分：转录哈希≠原件哈希；动态页面首观≠发布；第三方引用≠官方原件。完整性 verify：MISSING_RECORD/MISSING_ORIGINAL/TAMPERED/INTACT；存储层 admissible 恒 False（见下方修订，正式准入只走 D01）。
生产落库（原件表/对象存储）需迁移批准，本轮为受控文件上下文实现+设计，未擅自迁移。BSE 2026 原件获取流程：官方 URL 一份预算→原件入店 PENDING→所有者指定审核人核验→注册表升级 PR→authority_admission。NASDAQ 动态页与正式公告差异、NYSE 正文/PDF 路径见 VENUE_ADMISSION_DESIGN，真实追加采集待批准。

## R2a-R1-P1 修订（2026-12-21，覆盖上文 admissible 表述）

- 存储层永不返回 `admissible=True`：五状态分离
  BYTES_INTACT / METADATA_VALID / REVIEW_RECORDED /
  AUTHORITY_ADMITTED / FORMAL_RESEARCH_ELIGIBLE，后两者恒
  False，正式准入只走 D01。审核身份只来自可信认证上下文，
  审核人与提交人分离，审核时间为服务端时间。
- 索引完整性为 tamper-evident 而非 tamper-proof：无签名、
  无独立锚点时，有根目录写权限者可整链重写或尾部截断并
  重算哈希。证据完整性等级保持 PARTIAL，不授予正式研究
  资格。生产硬化须用成熟机制（DB/对象存储 WORM、KMS 签名
  库、独立审计锚定、访问控制、备份恢复演练），不自创密码
  算法；迁移仍为设计，未批准未实施。

## R2a-R1-P2 修订（2026-12-22，六 P1 定向整改）

- 来源分类：OFFICIAL_ORIGINAL / OFFICIAL_DYNAMIC_SNAPSHOT
  必须市场+机构+官方域名绑定（OFFICIAL_SOURCE_BOUND）；
  STRUCTURED_TRANSCRIPTION / THIRD_PARTY_REFERENCE 可存储
  但明确非官方来源类别与可信等级，内部审核不授予官方
  资格。六状态分离：BYTES_INTACT / METADATA_VALID /
  OFFICIAL_SOURCE_BOUND / REVIEW_RECORDED /
  AUTHORITY_ADMITTED / FORMAL_RESEARCH_ELIGIBLE，后两者与
  admissible 存储层恒 False。METADATA_VALID 仅表示该来源
  类别下元数据格式合格，不等于官方绑定。
- 时间可信性：first_observed_at 与 reviewed_at 只取可信
  服务端时间，正式 review 入口无 clock 参数；调用方声明
  观察时间单独保存（claimed_first_observed_at）不作可信
  历史可用时间。available_at 不早于可信首观、可信审核与
  已声明发布时间，缺失时间证明保持 UNKNOWN；历史导入需
  独立来源/审核/时间证明，旧索引记录 LEGACY_UNPROVEN
  无 available_at，待批准迁移、禁止静默升级。
- 审核身份：AuthenticatedPrincipal 运行时类型约束
  （稳定唯一 ID 规范化、authenticated 严格布尔、roles
  真集合拒绝字符串冒充），提交/审核按规范化 ID 分离，
  正式审核上下文由认证层构造；无正式认证消费者时审核
  记录不自动授予准入。
- 索引重放复用在线语义校验（类型白名单、机构/域名绑定、
  决策白名单、分离、时间顺序、前驱存在、重复一致、状态
  转换），不符记录拒绝加载（隔离），重启前后语义一致。
- Windows 持久化：原件以可写句柄 write+flush+fsync 后
  原子替换；Windows 目录项持久化无等效 fsync，未实际
  验证断电恢复，不声明通过（directory_durability 明示）。
