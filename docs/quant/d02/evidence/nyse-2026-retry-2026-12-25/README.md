# NYSE 2026 官方日历只读探针

- 抓取时间 (UTC): 2026-12-25T02:29Z (fetch tool reported page crawled 2026-12-25 02:29 UTC; local probe start 2026-12-25T02:29:26Z)
- 方法: browser.search 定位 + browser.open 文本抓取（非 live browser、未登录、未绕验证码/限流/付费墙）
- 访问范围: 仅 NYSE 官方域名 nyse.com，2 个公开页面/文件（≤1 次公告量级、少量页面）
- 仓库: 未修改、未提交

## 结果: 可达但提取不完整 — 完整 2026 假期列表仍未取得，正式准入保持 BLOCKED

无验证码/登录墙/限流现象，抓取工具未报告 HTTP 错误状态码（无状态码字段返回）。但两份官方正文的纯文本提取均不含可用的完整 2026 假期日期列表，因此不能据此准入、不能推断日期。第三方搜索结果中的日期列表未采用、未保存为证据。

### 1. Holidays & Trading Hours
- URL: https://www.nyse.com/trade/hours-calendars
- 文件: nyse_hours_calendars_2026-12-25.txt (2199 bytes)
- SHA256: 3dc10b2b5745ae2439a95a39af08e2f5ab508a1212a3684be5bbdd15f63ea0e9
- 内容要点: 提取文本仅 23 行，标题 + 脚注 1-8，主假期表未被提取。
  - 脚注6: 2026-11-27 (Fri, day after Thanksgiving) 各市场 1:00 p.m. 早收 (eligible options 1:15 p.m.)，NYSE American/Arca/National/Texas late session 5:00 p.m. 收。
  - 脚注7: 2026-12-24 (Thu) 同上早收。
  - 其余脚注涉及 2027/2028 及 NYSE Arca Overnight Session 规则。
  - 2026 全年闭市假期日期列表: 不完整/缺失。

### 2. 2026 TRADING CALENDAR (PDF)
- URL: https://www.nyse.com/publicdocs/nyse/ICE_NYSE_2026_Yearly_Trading_Calendar.pdf
- 文件: nyse_2026_trading_calendar_pdf_2026-12-25.txt (3898 bytes)
- SHA256: 8d759271d3b02bbf5cba87fabe5650b22f5966fdc6261c0481a80bb785fc3e6e
- 内容要点: 提取文本 91 行，含 2026 全年月历网格数字、HOLIDAYS 图例、OPTIONS/INDEXES/Other 说明；落款 "*Dates are correct as of Dec. 10 2025 ut are subject to change."（原文如此，疑 "but" 提取缺字）
  - 图例: "Exchange Holiday - Market Closed"、"Bank Holidays where NYSE is open..."、"Early Market Close at 1pm eastern"。
  - 假期/早收在 PDF 中以颜色标记，纯文本提取丢失颜色，无法识别哪些日期为假期。
  - 2026 全年闭市假期日期列表: 无法从此文本提取完整得出，不推断。

## 后续建议（需父级/业主决定，本探针未执行）
- 用 live browser 打开 https://www.nyse.com/trade/hours-calendars 渲染主表后截图/转录，或下载 PDF 原件按颜色/视觉核对并保存原件哈希；在此之前 NYSE 2026 保持 BLOCKED（未准入）。
