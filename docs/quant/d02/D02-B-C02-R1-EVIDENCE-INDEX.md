# D02-B-C02-R1 真实原件证据索引（2026 年度优先）

观察时间（首次观察，非公告发布时间）：2026-12-20 05:28 UTC（13:28 CST），
经官方入口单次低频访问，未绕过任何访问控制，未重试。采集预算：每所 2026 年度 1 份。
证据类型均为 STRUCTURED_TRANSCRIPTION（官方页面文本转录），不是原件字节；
转录哈希只证明转录文件未被篡改，不授予 VERIFIED、不授予正式准入
（authority_admission 仍要求注册已验证来源 + 审核公告记录）。

| 市场 | 官方入口 | 公告身份 | 发布时间证据 | 转录文件 | SHA256 | 状态 |
|---|---|---|---|---|---|---|
| BSE | https://www.bse.cn/important_news/200027428.html | 北证公告〔2025〕58号《关于2026年部分节假日休市安排的公告》 | 公告落款 2025年12月22日 | evidence/bse-2026-notice-200027428.txt | 18b692b0b31076f637ab15a4916e6742d883428cf542c0a509ecfd86fe8e0e1a | 原件页面可达、2026 全年休市齐全；转录已保存；正式准入 BLOCKED（来源未注册已验证、未经公告审核流程） |
| NASDAQ | https://www.nasdaq.com/market-activity/stock-market-holiday-schedule | 动态日程页（无公告编号） | 无发布时间证据；2026-12-20 05:28 UTC 为首次观察时间 | evidence/nasdaq-2026-holiday-schedule.txt | 5606db16b562cd04c790b6f0dbf8a395f85a60fb1a9acd700b66d4d670b0d882 | 2026 表完整（10 休市 + 2 提前收市）；动态页；正式准入 BLOCKED |
| NYSE | https://www.nyse.com/trade/hours-calendars | 动态日程页（无公告编号） | 无发布时间证据；首次观察同上 | evidence/nyse-hours-calendars-observed.txt | 17cf1a57473ce0e9f550720d1d8c8dcbfdede9fe249735ead3fc3513808c851f | BLOCKED：检索文本仅含脚注（2026-11-27、2026-12-24 提前收市），假日表正文未取得，不推断、不以第三方汇总替代 |

说明：
- BSE 此前 403 受阻状态已变化：本次直达成功。仍不升级 BSE 权威等级；
  注册为已验证官方来源须负责人批准 + D01 公告提交/审核流程，本轮未执行。
- 动态网页首次观察时间与原公告发布时间严格区分；NASDAQ/NYSE 无发布时间证据。
- 未取得原件字节（HTML 原始字节未保存），故 authenticity 最高为
  TRANSCRIPTION_HASH_MATCH，verified=False。
