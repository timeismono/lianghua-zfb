# S10 系统级验收框架（2026-12-25）

状态：工程实施完成，待所有者最终验收。总体判定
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
PC 实机 PASS 已归档于路线图；本轮候选须重跑 284。
