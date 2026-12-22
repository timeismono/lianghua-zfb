# OriginalEvidenceStore 持久化与 DB 迁移设计（R2a-R1，仅设计不执行）

## 本轮已实施（文件型索引）
- 原件：内容寻址 `sha256[:2]/sha256`，只读、不可变，服务端算哈希。
- 元数据索引：`index.jsonl` append-only 事件日志（PUT/REVIEW），
  规范 JSON + record_hash（防篡改），写入 fsync；重启重放恢复。
- 恢复语义：撕裂末行忽略、非末行损坏拒绝加载、孤儿原件不可
  采信、缺失/篡改拒绝、重复幂等、同字节异身份拒绝、审核
  身份/时间绑定。单写者假设，进程内锁。

## 生产化迁移设计（待所有者批准，本轮不执行）
拟新增表（Alembic 新 revision，additive）：
- `quant2_original_evidence`：sha256 PK、evidence_type、market、
  institution、source_url、notice_no、coverage_start/end、
  published_at、first_observed_at、revision_of FK、parser_version、
  license_scope、storage_uri、created_at；CHECK evidence_type
  枚举、coverage 区间、sha256 格式；不可变（无 UPDATE 路径，
  修订新行）。
- `quant2_original_evidence_reviews`：id、sha256 FK、decision
  (VERIFIED/REJECTED)、reviewed_by、reviewed_at、note；
  UNIQUE(sha256) 一次决定，冲突走裁决流程不覆盖。
- 对象存储：原件迁受控对象存储/文件卷，DB 只存 URI+哈希；
  读取时复核哈希，缺失/篡改 fail-closed。
- 迁移路径：文件索引事件重放导入（幂等、逐条 record_hash
  核验），导入后双读对账一轮再切读路径；降级仅删新表
  （先确认无 VERIFIED 引用）。
- 并发：DB 唯一键替代单写者锁；审核与采集者分离由服务层
  白名单强制（复用 D01 reviewer 语义）。

未批准前：文件型索引为唯一实现，不冒充 DB 持久化；正式准入
仍走 D01 authority_admission + 注册升级批准。

## R2a-R1-P1 可信边界补充

当前文件索引实际保护范围：意外损坏与粗心篡改可检出
（哈希链、非末行损坏拒绝加载、撕裂尾行恢复）；整链重写、
尾部截断、倒填 first_observed_at 在有写权限时不可检出，
因无密钥签名与独立可信审计记录。要求：独立审计锚点
（事件数/链头定期外存）、备份与恢复验证、根目录 ACL
最小权限、审核历史可追溯。未具备前完整性=PARTIAL，
AUTHORITY_ADMITTED/FORMAL_RESEARCH_ELIGIBLE 恒 False。
跨进程单写者已由文件锁+写前刷新强制（非文档声明）。

## R2a-R1-P2 可信边界补充

重放语义校验已与在线写入对齐（类型/绑定/分离/决策/
时间序/前驱/重复/转换），哈希自洽的手工索引不能再写入
在线路径会拒绝的记录；但整链重写者仍可构造语义合法的
伪造历史（无签名/独立锚点），完整性保持 PARTIAL。
可信时间只来自服务端时钟，调用方声明时间单独保存；
旧格式记录 LEGACY_UNPROVEN、无 available_at，迁移须
独立时间证明与所有者批准。Windows 目录持久化未验证
断电恢复，不作通过声明。
