# D02-B-C02-R2a-R1-P2 最小定向整改实施报告

基线 `e8aec25ed26740aa270a11e5c993833617171a40`（763 项，
Docker 必测 197）。上一轮三 P0 主体与全部回归节点完整
保留；本轮仅六项 P1 + 文档合同修正，不扩展新业务功能、
无新迁移（head `0025_quant2_d02b06_quality`）、不合并
main、不改业务库、不采集、不训练。停独立复审，不跑
PC Docker/业务库。

## P1-01 证据来源分类

四类 ORIGINAL_DOCUMENT / DYNAMIC_PAGE_SNAPSHOT /
STRUCTURED_TRANSCRIPTION / THIRD_PARTY_REFERENCE 映射
source_class（OFFICIAL_ORIGINAL / OFFICIAL_DYNAMIC_SNAPSHOT /
STRUCTURED_TRANSCRIPTION / THIRD_PARTY_REFERENCE）与
trust_level。官方原件与官方动态快照必须市场+机构+官方
域名绑定；转录/第三方可按设计存储但明确非官方类别与
可信等级。六状态分离 BYTES_INTACT / METADATA_VALID /
OFFICIAL_SOURCE_BOUND / REVIEW_RECORDED /
AUTHORITY_ADMITTED / FORMAL_RESEARCH_ELIGIBLE；
METADATA_VALID 仅为该类别格式合格，第三方不因内部审核
自动获官方资格，后两者与 admissible 恒 False。已修正
上一轮 SELF-AUDIT「任意域名 put 均被拒」过度表述，并删
架构文档旧 admissible 描述。四种类型正反例有节点。

## P1-02 时间可信性

正式 review 入口移除 clock 参数，调用方审核时间一律
拒绝；first_observed_at 与 reviewed_at 只取可信服务端
时间（`_server_now_utc`，测试以 monkeypatch 隔离，无生产
注入参数）。外部声明观察时间单独保存
claimed_first_observed_at，不作可信历史可用时间；历史
导入保持独立来源/审核/时间证明要求，旧索引记录
LEGACY_UNPROVEN 无 available_at。available_at 不早于
可信首观、可信审核与已声明发布时间；缺失必要时间证据
保持 UNKNOWN。未来/倒填/时区缺失/cutoff 相等（严格 <）/
重启恢复均有节点。

## P1-03 审核身份

AuthenticatedPrincipal 构造时运行时校验：principal_id
稳定唯一 ID 规范化（strip+casefold，拒非字符串/空白/
内部空白），authenticated 严格布尔，roles 必须真
set/frozenset（拒字符串子串冒充与 list），角色字符串
校验。提交/审核按规范化 ID 分离，尾空格/大小写变体
不能自审。正式审核上下文由认证层构造，业务请求不得
自声明角色；无正式认证消费者时审核记录不自动授予准入。

## P1-04 索引重放语义

重放复用在线写入必要校验：证据类型白名单、来源机构/
域名绑定、审核决策白名单、提交审核分离（规范化）、
必要时间及顺序、修订前驱存在性与同市场/机构、重复
事件一致性（重复 PUT/REVIEW 幂等、冲突拒绝）、审核
状态转换合法性。历史记录不符新标准拒绝加载（隔离）或
LEGACY_UNPROVEN，禁止静默升级旧证据资格；重启前后
verify 语义一致有节点。

## P1-05 Windows 持久化兼容

原件临时文件以可写句柄（"wb"）write+flush+fsync 后
原子替换，失败清理 tmp，chmod 只读为防御性 best-effort；
修复只读句柄 fsync 在 Windows 大概率失败问题。目录
持久化边界明示：Linux fsync 目录，Windows 无等效目录
fsync、directory_durability=
WINDOWS_DIRECTORY_FSYNC_UNAVAILABLE_UNVERIFIED，未实际
验证的 Windows 断电恢复不声明通过。跨进程互斥与写前
刷新保留。

## P1-06 PowerShell 自测

13 动态场景分别执行独立统计：唯一正确/唯一错误/多个
PG/业务停止/工作目录不匹配/标签缺失/中文路径/空格
路径/中文空格组合/DB 身份不匹配/Alembic 版本不匹配/
必要表缺失/SQL 查询失败。自动变量冲突为独立静态检查，
不凑场景数；禁止写死 scenarios 数量，汇总来自实际
执行。模拟 Docker 记录并验证最终 exec 选中容器名称与
预期一致（或无 exec）；模拟 JSON 用 PS5.1 兼容无 BOM
UTF-8（UTF8Encoding($false)）。每场景输出 scenario/
expected_status/actual_status/expected_exit_code/
actual_exit_code/selected_container/result。开发环境无
Windows PS，SELFTEST=NOT_RUN，所有者 PC 自测脚本保留。
主脚本附带：日志 UTF-8 无 BOM、docker 缺失/inspect JSON
失败显式状态、quant2_funds 必要列缺失 SCHEMA_MISMATCH。

## 文档合同

EVIDENCE_FILES 合同覆盖全部六份受控文件（白名单+必含+
上下文三处）；架构文档删旧 admissible 表述并补 P2 修订；
迁移设计补可信边界；三份 PS 脚本独立 LF SHA256 见测试
报告；可信边界说明保留（整链重写仍不可检出、PARTIAL）。

## 门禁（不变）

DOCKER_ACCEPTANCE=NOT_RUN，BUSINESS_DB_AUDIT=NOT_RUN，
AUTHORITATIVE_CALENDAR=UNKNOWN，DATA_EVIDENCE=PARTIAL，
HISTORICAL_PIT=PARTIAL，FUND_POLICY=PARTIAL，
CROSS_SOURCE_VERIFIED=BLOCKED，FORMAL_RESEARCH=BLOCKED，
LIVE=BLOCKED。387,768 保持 NOT_ACCESSIBLE。ZFB01 预研，
Bayesian RESEARCH_BACKLOG 权重 0。停独立复审。
