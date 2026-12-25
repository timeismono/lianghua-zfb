# S10 系统级验收框架（2026-12-25）

状态：工程实施完成，所有者 PC 实机验收 PASS（见下），待所有者最终验收。总体判定
**NOT_READY_FOR_FORMAL_USE**（诚实结论，非失败掩盖）。

## 实施

- `backend/app/quant2/services/system_acceptance_service.py`：
  engineering/data/research/product/safety 五层检查聚合。
  状态服务端派生：live settings 开关实测、C01
  `research_gate_service.GLOBAL_GATES`、Alembic 修订图单 head
  实测 + 代码版本化证据登记表（封存阶段/数据限制）。
  `evaluate()` 无参数，调用方不能注入状态制造 PASS；
  聚合永不升级，任一 required BLOCKED/UNKNOWN →
  NOT_READY_FOR_FORMAL_USE；工程 PASS 不推导数据/研究/实盘就绪。
- API `GET /api/v1/quant2/system/acceptance`：主开关关 404、
  功能开关 `quant2_system_acceptance_enabled` 默认关 403
  DISABLED、未登录 401；响应含模型权重 qlib=0/chronos=0 与
  C01 门禁。只读，无写入、无下单路径。
- 测试 `test_quant2_s10_system_acceptance.py` 8 节点纳入
  Docker 必测集（276→284）。

## 当前判定要点

- engineering：封存阶段 PASS、Alembic 单 head 0030。
- data：覆盖 PARTIAL、跨源 VERIFIED BLOCKED（真实 0）、
  权威日历 UNKNOWN（NYSE 正文见下）。
- research：正式门禁 BLOCKED、S02.2 否定结论、新闻标签
  0/260 NOT_RUN、权重 0。
- product：页面/API PARTIAL（开关默认关）、分钟监控 BLOCKED。
- safety：开关默认关、实盘 BLOCKED。

## NYSE 2026 正文重试（2026-12-25）

官方 nyse.com 两公开页可达（无验证码/登录/限流），但文本
提取不完整：hours-calendars 主假期表未提取（仅脚注，含
2026-11-27、2026-12-24 13:00 早收）；2026 PDF 假期为颜色
标记，纯文本无法识别日期。证据存
`docs/quant/d02/evidence/nyse-2026-retry-2026-12-25/`
（SHA256 见目录文件）。结论：NYSE 2026 完整假期仍
**BLOCKED/未准入**，不推断日期、不采用第三方列表。
下一步需 live browser 渲染主表或 PDF 原件视觉核对 +
原件哈希存档，再走 D01 审核准入（不自审）。

## 门禁不变

不合并 main、业务库 0011 不升级不写、正式研究/跨源/
A03/实盘 BLOCKED、权重 0。Docker 276（f1f0349）所有者
PC 实机 PASS 已归档于路线图；本轮候选 60619366cbd149713e6ac6c1d1cd24767ce4444d
已重跑：W1 entry PASS、Docker 284 passed/0/0/0
（Run 20261225110637-238347，JUnit SHA256
5f9bc4222a817685760200fd7118b520383d3c613dee83745667904898788130，
manifest SHA256
3639f85318e551ae54336bab1ef59213c0a9a9b37e31a65118443fd7ded61757，
隔离清理 PASS）。失败史保留：首轮 283/284（S10 alembic
路径 parents 层级错，86a29c2 修）；次轮 283/284（C08
contract 未钉服务端时钟、日期滚动确定性，6061936 修，
同 300750 类）。
