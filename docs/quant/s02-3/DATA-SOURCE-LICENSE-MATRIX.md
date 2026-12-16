# S02.3 数据源授权与使用限制矩阵

- 查询日期：2026-12-17
- 范围：AKShare、新浪行情、腾讯行情、Google News RSS、GDELT、RSSHub、Baostock、Finnhub、Tushare、NewsAPI、NewsData.io，共 11 个数据源。
- 方法：优先查官方文档、官方服务条款、官方定价页与 feed 内嵌声明；官方未公开或无法确认的事项标记 `UNKNOWN`，不推断法律授权。
- 重要原则：**开源软件许可证（MIT / AGPL / BSD 等）只授权软件代码，不等于其抓取/返回数据的商业授权。** 数据权利归上游站点、交易所或新闻出版方，须单独核实。
- 本文不是法律意见。商业化、对外分发或公开发布前，应取得权利方书面授权或咨询律师。
- 本项目当前定位为个人研究（非商业、非对外分发）；状态判定以此为基准，商业场景另行标注。

## 状态定义（五选一）

| 状态 | 含义 |
|---|---|
| ALLOWED | 官方条款明确允许当前用途（含本地存储与分析），仅需履行署名等轻条件 |
| CONDITIONAL | 有条件可用：用途、部署方式或上游条款决定合规性，须逐项满足 |
| RESTRICTED | 官方条款明确限制：仅个人非商业/阅读器等窄用途，超出即未授权 |
| KEY_REQUIRED | 须注册取得 API Key / Token 后按套餐条款使用，未取得前不可用 |
| UNKNOWN | 官方授权文本无法确认，不得假定可用 |

## 总览矩阵

| # | 数据源 | 状态 | 商业使用 | API Key | 付费 | 本地存储 | AI 分析 | 再分发 |
|---|---|---|---|---|---|---|---|---|
| 1 | AKShare | CONDITIONAL | 否（数据限学术研究） | 否 | 否 | 个人研究内 UNKNOWN 偏允许* | 个人研究内* | 否 |
| 2 | 新浪行情 | RESTRICTED | 须书面许可 | 否（非开放 API） | 否 | 未授权明确 | 未授权明确 | 否 |
| 3 | 腾讯行情 | RESTRICTED | 须授权 | 否（非开放 API） | 否 | UNKNOWN | UNKNOWN | 否 |
| 4 | Google News RSS | RESTRICTED | 否 | 否 | 否 | 仅个人阅读器渲染 | 否（超出声明用途） | 否 |
| 5 | GDELT | ALLOWED | 是（须引用+链接） | 否 | 否 | 是 | 是 | 是（须引用+链接） |
| 6 | RSSHub | CONDITIONAL | 软件可，内容看上游 | 视路由 | 否（自托管） | 看上游 | 看上游 | 看上游 |
| 7 | Baostock | UNKNOWN | UNKNOWN | 否（匿名 login） | 否 | UNKNOWN | UNKNOWN | UNKNOWN |
| 8 | Finnhub | KEY_REQUIRED | 仅 Enterprise | 是 | 免费档+付费档 | 个人用途内，细则 UNKNOWN | 个人用途内，细则 UNKNOWN | 仅 Enterprise |
| 9 | Tushare | KEY_REQUIRED | 否（个人非商业许可） | 是（Token） | 积分制，部分付费 | 个人查看用途内 | 个人非商业内 | 否 |
| 10 | NewsAPI | KEY_REQUIRED | 仅付费档 | 是 | 免费开发档+付费档 | 条款未明示 UNKNOWN | UNKNOWN | 否（不得转载版权内容） |
| 11 | NewsData.io | KEY_REQUIRED | 付费档可（见细则） | 是 | 免费档+付费档 | UNKNOWN | 官方提供 AI 字段 | 受限（见细则） |

\* AKShare 本地存储/AI 分析：官方声明数据仅供学术研究，未逐项授权存储与 AI 分析；个人学术研究范围内的本地落库与规则/模型分析是本项目当前用法，但严格法律授权为 UNKNOWN，不得外推到商业或对外场景。

---

## 1. AKShare — CONDITIONAL

- 官方文档：https://akshare.akfamily.xyz/ ；仓库：https://github.com/akfamily/akshare
- 服务条款/声明：仓库 README 特别声明——所有数据仅供学术研究（academic research purpose），仅供参考、不构成投资建议；接口可能因不可控因素被移除。
- 数据使用许可：代码为 MIT License；**MIT 只覆盖代码**。AKShare 本身不生产/不存储数据，运行时实时穿透抓取东方财富、新浪财经、同花顺、巨潮、雪球、天天基金等上游公开站点，上游数据权利不因 MIT 而转移。
- 商业使用：数据明确限学术研究，不得用于商业目的。
- API Key：不需要，无账号。
- 调用频率：官方无统一配额；受上游站点限流/封 IP 约束，须自限速、退避重试。
- 数据保存：官方未逐项授权；个人学术研究本地落库为本项目用法，法律授权 UNKNOWN。禁止把落库数据对外提供。
- 新闻全文转载：不适用为主（其新闻类接口返回的上游内容仍归上游/出版方，不得转载全文）。
- 再分发：不允许（商业与数据分发均超出学术研究声明）。
- 署名：MIT 要求保留代码版权声明；数据展示建议标注上游来源。
- 本地存储：见上，个人研究 CONDITIONAL。
- AI 分析：个人研究范围内使用（如情绪规则基线）CONDITIONAL；不得把分析结果作为商业产品对外提供。
- 付费：免费。
- 理由：代码开源免费，但数据声明与上游条款双重限制；个人非商业研究可用，商业/分发不可。

## 2. 新浪行情 — RESTRICTED

- 官方文档：无面向第三方的开放行情 API 文档；`hq.sinajs.cn` 等为新浪自有网页/客户端接口，非开放 API，无 SLA。
- 服务条款：《新浪财经用户协议》（2025-09-17 版）：https://finance.sina.cn/app/SFAuser.shtml
- 数据使用许可：协议第 6 条数据使用规范——未经新浪书面许可，不得复制、读取其信息内容用于商业用途，不得擅自编辑整理后在源页面以外渠道展示，不得非法获取；经书面许可分享转发亦不得超许可范围销售/商业使用或向第三方提供。第 10 条：内容知识产权归新浪，未经许可不得以机器人/蜘蛛等程序监视、复制、传播、展示、镜像、下载。
- 商业使用：须事先书面授权。
- API Key：无（非开放 API；部分请求需 Referer 等，属站点自用机制）。
- 调用频率：官方未公布第三方配额；高频抓取可能被限流/封禁，配额 UNKNOWN。
- 数据保存：条款未授权批量抓取落库；严格口径为未授权。
- 新闻全文转载：不允许（同上知识产权与数据规范）。
- 再分发：不允许。
- 署名：署名不能替代书面许可。
- 本地存储：RESTRICTED（个人少量查看与系统性落库须区分，后者未获授权）。
- AI 分析：未获明确授权，UNKNOWN 偏 RESTRICTED。
- 付费：免费访问不等于授权。
- 理由：条款明确要求书面许可且禁止程序化复制；仅可作为个人查看/交叉核对的受限源，不得作为可分发或商业数据底座。

## 3. 腾讯行情 — RESTRICTED

- 官方文档：无面向普通第三方的公开行情 API 文档；`qt.gtimg.cn`、`ifzq.gtimg.cn`、`web.ifzq.gtimg.cn` 为腾讯财经/自选股自有前端接口，非开放 API。腾讯云市场另有付费行情产品（与免费前端接口不同）。
- 服务条款：适用《腾讯服务协议》及腾讯财经相关协议；本次查询未取得针对该前端行情接口的第三方数据授权文本，具体条款地址 UNKNOWN。
- 数据使用许可：未公开授权第三方抓取、落库或再分发；交易所行情本身亦受交易所授权链约束。
- 商业使用：须授权（付费产品或书面许可），免费前端接口不构成商业授权。
- API Key：前端接口无 Key（需 Referer 等）；这不等于开放授权。
- 调用频率：官方未公布，UNKNOWN；存在限流/封 IP 与接口变更风险。
- 数据保存：UNKNOWN，未获明确授权。
- 新闻全文转载：不适用（行情源）；腾讯新闻内容另受其版权条款约束，不得转载。
- 再分发：不允许假定。
- 署名：署名不能替代授权。
- 本地存储 / AI 分析：UNKNOWN；个人研究低频使用与系统性落库、对外展示须区分，后者未授权。
- 付费：前端接口免费访问；正规商业授权为付费产品。
- 理由：非开放 API、无公开数据授权；与新浪同级按 RESTRICTED 管理，仅作个人研究受限源。

## 4. Google News RSS — RESTRICTED

- 官方文档：Google 未发布 RSS feed 开发者文档（无官方参数/配额说明）；feed 位于 `news.google.com/rss` 域下。
- 服务条款：双层——(a) 每个 feed 的 `<copyright>` 元素内嵌声明；(b) Google 通用服务条款：https://policies.google.cn/terms?hl=en_GB （禁止以违反机器可读指令如 robots.txt 的自动化方式访问服务内容）。
- 数据使用许可（feed 内嵌原文大意）：本 XML feed 仅为在个人 feed 阅读器中渲染 Google News 结果、供个人非商业使用而提供，任何其他使用均被明确禁止（"solely for the purpose of rendering Google News results within a personal feed reader for personal, non-commercial use. Any other use of the feed is expressly prohibited."）。
- 商业使用：明确禁止。
- API Key：不需要。
- 调用频率：官方未公布，UNKNOWN；无配额承诺，可随时变更/停用。
- 数据保存：声明用途仅为个人阅读器渲染；系统性落库建新闻库超出声明用途，未授权。
- 新闻全文转载：feed 本身不含全文（标题、来源、时间、Google 重定向链接，description 为相关报道链接列表而非摘要）；出版方全文版权归出版方，不得抓取转载。
- 再分发：禁止（超出个人阅读器用途）。
- 署名：保留来源（publisher）信息是基本要求，但署名不扩大授权范围。
- 本地存储：仅个人阅读器缓存语义内；长期结构化存储 UNKNOWN 偏 RESTRICTED。
- AI 分析：对标题做情绪分析、入库聚合展示均超出"个人阅读器渲染"声明，未获授权（详见专项评估）。
- 付费：免费，但免费≠授权。
- 理由：内嵌声明把用途锁死在个人非商业阅读器；本项目若落库+情绪分析+页面展示，严格口径超出授权，须按 RESTRICTED 管理并寻求替代源或书面许可。

## 5. GDELT — ALLOWED

- 官方文档/条款：https://www.gdeltproject.org/ （Terms of Use 位于 About 页）；数据文件与 DOC 2.0 API 无需 Key。
- 数据使用许可：官方条款——所有数据集可无限制用于任何学术、商业或政府用途且不收费（"unlimited and unrestricted use for any academic, commercial, or governmental use of any kind without fee"）；任何使用或再分发须引用 GDELT Project 并链接 https://www.gdeltproject.org/ 。
- 商业使用：允许。
- API Key：不需要（BigQuery 路径需 Google 账号且查询计费，属 Google 侧费用）。
- 调用频率：DOC 2.0 API 限约 1 次/5 秒，超限返回 429；批量文件每 15 分钟更新，无正式配额。
- 数据保存：允许本地存储。
- 新闻全文转载：GDELT 提供的是事件/提及/知识图谱等元数据与分析（tone 等），不提供出版方全文；链接指向的原文版权归出版方，不得借 GDELT 授权转载全文。
- 再分发：允许（含镜像/再发布），条件是引用+链接。
- 署名：**强制**——引用 The GDELT Project 并附官网链接。
- 本地存储：允许。
- AI 分析：允许（含情绪/tone 二次分析）。
- 付费：免费（BigQuery 查询费除外）。
- 理由：11 源中授权最清晰的一家；唯一硬条件是署名引用。注意其数据为机器编码的新闻信号，质量/噪声另行评估，与授权无关。

## 6. RSSHub — CONDITIONAL

- 官方文档：https://docs.rsshub.app/guide/ ；配置：https://docs.rsshub.app/deploy/config ；仓库：https://github.com/DIYgod/RSSHub（文档内链接）。
- 服务条款：软件采用 AGPL-3.0（2025-12-28 由 MIT 变更，旧资料多仍写 MIT，以仓库当前 LICENSE 为准）；官方 demo 实例 rsshub.app 免费、缓存约 120 分钟，无 SLA，严格反爬路由在 demo 上不可靠。
- 数据使用许可：**AGPL 只授权 RSSHub 软件**。RSSHub 不生产内容，收到请求时抓取原站并输出 RSS；抓取内容版权与原站条款归原站，RSSHub 不授予任何内容许可，合规判断责任在使用者。
- 商业使用：软件可商用，但若修改后以网络服务形式向他人提供，须按 AGPL 公开修改后源码；内容商用须另获原站授权。
- API Key：RSSHub 本身无 Key（自托管可设 ACCESS_KEY 访问控制）；部分路由需使用者自备原站 Cookie/Token（如 X、YouTube、Instagram 等）。
- 调用频率：取决于自托管缓存配置与原站反爬配额；demo 实例有缓存与反爬限制，具体配额 UNKNOWN。
- 数据保存：RSSHub 仅缓存；使用者落库的合法性看原站条款。
- 新闻全文转载：部分路由可输出全文，这不改变原文版权；转载须原站授权。
- 再分发：看原站；把抓取内容再分发给第三方是使用者责任。
- 署名：AGPL 要求保留软件许可声明；内容应标注原站来源。
- 本地存储 / AI 分析：看原站条款，逐路由判定。
- 付费：软件免费；自托管有服务器成本；第三方公共实例各有其规则。
- 理由：工具本身合法可用，但它把授权问题原样转嫁给每个上游站点；本项目使用任一路由前须单独核该原站条款，公共实例 403/限流亦属预期。

## 7. Baostock — UNKNOWN

- 官方文档：http://baostock.com （证券宝，免费开源证券数据平台，无需注册，`bs.login()` 匿名登录）。
- 服务条款：本次查询未取得官方数据服务条款/数据许可文本；官网有"平台访问规则（访问统计）"页展示受限 IP，说明存在 IP 层访问约束，但规则全文未确认。
- 数据使用许可：UNKNOWN。第三方文章常称其 Python 包为 BSD-3，但**包许可证≠数据商业授权**，且本次未在官方渠道核实到数据许可声明；亦有第三方称"免费非商业"，互相矛盾，不采信为授权依据。
- 商业使用：UNKNOWN，不得假定允许。
- API Key：不需要（匿名 login/logout 会话）。
- 调用频率：官方未公布明确配额；实测存在 IP 限流/受限名单，阈值 UNKNOWN，须低频、串行、退避。
- 数据保存：UNKNOWN。
- 新闻全文转载：不适用（历史行情/财务数据）。
- 再分发：UNKNOWN，不得分发。
- 署名：UNKNOWN；建议标注来源，但不构成授权。
- 本地存储 / AI 分析：UNKNOWN；个人研究使用与授权确认须分开记录。
- 付费：免费。
- 理由：免费好用但官方数据授权文本缺失；在取得官方条款确认前按 UNKNOWN 管理，不得作为商业或对外分发的数据底座。

## 8. Finnhub — KEY_REQUIRED

- 官方文档：https://finnhub.io/docs/api （定价页内引用）；定价：https://finnhub.io/pricing?ref=alpaca.markets 、https://finnhub.io/pricing-stock-api-market-data ；条款：finnhub.io/terms-of-service（第三方引述，本次未直接取得全文）。
- 服务条款要点（官方定价页+条款引述）：所有自助套餐（含 $3,500/月 All-In-One）均为 **Personal Use** 许可；个人套餐不得被任何企业使用、哪怕内部使用，未经书面批准不得再分发数据**或其衍生结果**给第三方；商业使用与再分发权仅 Enterprise（联系销售定制报价）。
- 数据使用许可：个人用途许可；新闻等内容的上游版权另受出版方约束。
- 商业使用：仅 Enterprise 书面合同。
- API Key：必须注册取得。
- 调用频率：Free 60 次/分钟；Market Data Basic/Standard/Professional 为 150/300/900 次/分钟；Fundamental 300 次/分钟；另有全套餐 30 次/秒硬上限。超限 429。
- 数据保存：个人用途内落库的细则（保留期限、退订后删除）UNKNOWN，须查条款全文。
- 新闻全文转载：不允许假定；公司新闻等字段的转载权未明示，UNKNOWN 偏禁止。
- 再分发：自助套餐禁止（含衍生结果）；Enterprise 才有再分发权。
- 署名：官方未明示统一署名格式，UNKNOWN。
- 本地存储：个人研究范围内 CONDITIONAL，细则 UNKNOWN。
- AI 分析：个人用途内可做；把情绪/评分等衍生结果对外提供属再分发，禁止。
- 付费：Free $0；付费自 $49.99/月（行情，按季/年付）起，基本面 $50/月/市场起，All-In-One $3,500/月；Enterprise 定制。
- 理由：无 Key 不可用；有免费 Key 也只是个人用途，本项目未购 Enterprise 前不得商业/对外使用。本阶段未购买，保持 KEY_REQUIRED。

## 9. Tushare — KEY_REQUIRED

- 官方文档：https://tushare.pro ；数据服务协议：https://tushare.pro/document/1?doc_id=405
- 服务条款要点（官方协议）：服务为"个人的、不可转让的、非商业用途的、可撤销的、有期限及非排他性的许可"，仅可为非商业目的、个人查看使用；不得以营利/经营等非个人使用目的开通；账号不得转让、出租、借用、分享、出售；数据仅供参考，不构成投资建议。
- 数据使用许可：个人非商业许可；SDK 代码许可证（如 BSD-3）不等于数据授权。
- 商业使用：明确不允许（本协议范围内）。
- API Key：必须注册取得 Token；权限由积分决定。
- 调用频率：按积分分档（如 120 分约 50 次/分钟、8,000 次/日且仅不复权日线；2,000+ 分约 200 次/分钟、单接口 100,000 次/日；5,000+ 分约 500 次/分钟），以官方权限表为准，积分规则可调整。
- 数据保存：协议限定个人查看/非商业用途；长期落库建库的明确授权 UNKNOWN，不得对外提供。
- 新闻全文转载：不适用为主；其资讯类数据同样受个人非商业许可与上游版权约束，不得转载。
- 再分发：不允许（不可转让、不得分享账号与数据服务资格）。
- 署名：协议未明示统一署名格式，UNKNOWN。
- 本地存储 / AI 分析：个人非商业研究范围内 CONDITIONAL；超出个人查看的系统化使用须谨慎，商业禁用。
- 付费：注册约 120 积分免费；高校师生认证可申请 2,000/5,000 积分；付费档约 200 元/年（2,000 分）、500 元/年（5,000 分）、1,000 元/年（10,000 分），特色/分钟数据另行付费；积分有效期约一年，不退款。
- 理由：须 Token+积分才有可用权限，且许可锁死个人非商业；本阶段未购买/未认证，保持 KEY_REQUIRED，不得用他人 Token。

## 10. NewsAPI（NewsAPI.org） — KEY_REQUIRED

- 官方文档/定价：https://newsapi.org/pricing （第三方引述的官方定价页地址）；与 NewsAPI.ai（Event Registry）是不同服务，勿混淆。
- 服务条款要点：Developer 免费档仅供开发与测试，不得用于 staging/生产环境（**包括内部使用**），CORS 仅 localhost，文章延迟 24 小时，历史约 1 个月；Business 起才许生产与商业项目。条款禁止复制/再发布版权材料（"reproduce or republish copyrighted material"）。
- 数据使用许可：按套餐的 API 使用许可；文章版权归出版方，API 不转让全文转载权。`content` 字段截断至约 200 字符，官方明确不能提供全文。
- 商业使用：仅付费档（Business $449/月起）。
- API Key：必须注册取得。
- 调用频率：Developer 100 次/日；Business 250,000 次/月（超量 $0.0018/次）；Advanced 2,000,000 次/月（超量 $0.0009/次）；Enterprise 定制。单请求最多约 100 篇。
- 数据保存：条款未明示存储/保留/退订后处置，UNKNOWN；不得假定可长期建库。
- 新闻全文转载：禁止（无全文且禁转载版权内容）；标题/描述/链接的展示范围以套餐与出版方权利为准。
- 再分发：不允许把原始数据再分发为数据产品；对外展示须在付费商业许可内。
- 署名：须保留来源信息；统一署名格式 UNKNOWN。
- 本地存储：UNKNOWN（见上）。
- AI 分析：条款未明示是否允许对返回内容做 AI/情绪分析并保存结果，UNKNOWN；免费档连内部生产使用都禁止，更不得用于本项目常驻服务。
- 付费：Developer $0；Business $449/月；Advanced $1,749/月；Enterprise 定制；年付约八折。
- 理由：无 Key 不可用，免费 Key 也不能进生产/内部常驻；本阶段未购买，保持 KEY_REQUIRED。

## 11. NewsData.io — KEY_REQUIRED

- 官方文档：https://newsdata.io/documentation/get-api-key 、https://newsdata.io/documentation/api-rate-limit 、https://newsdata.io/documentation/api-credit-limits ；定价：https://newsdata.io/pricing ；条款：https://newsdata.io/terms
- 服务条款要点（官方 FAQ/条款引述）：数据可用于个人与商业用途；可发布标题、简短描述、出版方名称、作者、日期时间；**不得发布图片与全文内容**。条款另称客户可自担风险向第三方再许可/销售/辛迪加/分享数据——该表述不消除出版方版权，风险自担。免费档定位为测试与个人项目，延迟 12 小时、无全文、无历史归档。
- 数据使用许可：按套餐的 API 使用许可；全文（content）仅付费档返回，但"能返回"≠"可转载发布"，发布限制见上。
- 商业使用：付费档可（Basic $199.99/月起）；免费档按测试/个人定位管理。
- API Key：必须注册取得（免费注册无需银行卡）。
- 调用频率：Free 200 credits/日、30 请求/15 分钟、单请求最多 10 篇；付费档 1,800 请求/15 分钟、单请求最多 50 篇；credits：最新新闻 1/次、归档 5/次、计数 50/次。超限 429。
- 数据保存：条款未明示长期存储/退订后保留，UNKNOWN。
- 新闻全文转载：明确不得发布全文与图片；标题/短描述/来源/作者/时间可发布。
- 再分发：条款表述宽松但"自担风险"，出版方权利仍在；对外分发前须复核条款全文，UNKNOWN 偏 CONDITIONAL。
- 署名：发布时保留出版方/作者信息；是否强制标注 NewsData.io UNKNOWN。
- 本地存储：UNKNOWN（见数据保存）。
- AI 分析：官方各档（含免费）提供 sentiment 与 AI 标签，说明其自有 AI 字段可用；使用者自建情绪分析的保存/展示细则 UNKNOWN。
- 付费：Free $0；Basic $199.99/月（20,000 credits/月，6 个月历史）；Professional $349.99/月（50,000 credits，2 年历史）；Corporate $1,299.99/月（1,000,000 credits，10 年历史）；年付约八折；credits 月末过期。
- 理由：无 Key 不可用；免费档可评估但延迟且无全文，商业/常驻须付费。本阶段未购买，保持 KEY_REQUIRED。

---

## 专项评估：新闻标题 / 摘要 / 链接 / 情绪分析结果的保存与展示

分别评估 Google News RSS 与第三方新闻源（GDELT、RSSHub 上游、Finnhub 新闻、NewsAPI、NewsData.io）。核心区分：**标题/链接是元数据，不等于全文；但"元数据可存"仍需来源条款允许，情绪分析结果是衍生数据，是否可存可展示取决于来源许可是否覆盖衍生结果。**

### A. Google News RSS

| 对象 | 保存（落库） | 展示（页面） | 依据 |
|---|---|---|---|
| 标题 | RESTRICTED：超出"个人阅读器渲染"声明，未授权系统性落库 | RESTRICTED：仅个人阅读器内渲染 | feed `<copyright>` 内嵌声明 |
| 摘要 | feed 无真摘要（description 为相关报道链接列表）；不得把相关标题列表当摘要落库展示 | 同左 | feed 结构实测（第三方核查）+ 内嵌声明 |
| 链接 | RESTRICTED：链接为 Google 重定向 URL，批量保存建索引超出声明用途 | 个人阅读器内点击跳转属声明用途；对外页面挂链未授权 | 内嵌声明；Google 通用条款 |
| 情绪分析结果 | RESTRICTED：对标题批量打分、聚合、留存均非阅读器渲染，未授权 | RESTRICTED：展示情绪分数/趋势超出声明用途 | 内嵌声明"任何其他使用均被明确禁止" |

结论：Google News RSS 只适合个人阅读器式查看。**本项目"采集→落库→情绪分析→页面展示"链路严格口径下不被其声明覆盖**，应降级为人工核对/临时评估，或改用授权清晰的源（GDELT 或付费新闻 API）。标题本身的版权属性在各法域不一，但本合同声明已足以构成限制，不以"标题不侵权"推翻。

### B. 第三方新闻源

| 来源 | 标题保存/展示 | 摘要保存/展示 | 链接保存/展示 | 情绪结果保存/展示 |
|---|---|---|---|---|
| GDELT | ALLOWED（其元数据，须引用+链接） | 不提供出版方摘要；自有字段可用 | ALLOWED | ALLOWED（tone 为其自有分析；自建情绪亦在无限制使用内，须引用） |
| RSSHub（逐上游） | 看上游条款，默认 UNKNOWN | 看上游；全文路由不改变版权 | 看上游 | 看上游；上游禁抓取时衍生结果亦无授权基础 |
| Finnhub 新闻 | KEY_REQUIRED；个人用途内可存可看，对外展示=再分发，禁止 | 同左 | 同左 | 个人内可；对外展示衍生结果明确须书面批准 |
| NewsAPI | KEY_REQUIRED；付费档生产展示可，免费档连内部生产都禁 | description 可随付费许可展示；content 截断 200 字，不得当全文转载 | 可（付费档） | UNKNOWN：条款未明示，付费前须书面确认 |
| NewsData.io | KEY_REQUIRED；官方明示可发布标题 | 可发布简短描述；全文/图片禁发 | 可（随标题发布语义） | 官方 sentiment 字段可用；自建情绪细则 UNKNOWN |

结论：第三方源中只有 GDELT 对四类对象给出完整明确授权（附署名条件）；NewsData.io 对标题/短描述/来源的发布许可最明确但全文禁发；NewsAPI/Finnhub 的情绪衍生结果展示权未明示或明确受限，付费前必须书面确认；RSSHub 无自有内容授权，逐上游判定。

---

## 对本项目（S02.3）的执行口径

1. 可放心落库与分析：GDELT（展示处加引用与官网链接）。
2. 个人研究条件可用、禁止商业/对外分发：AKShare（学术研究声明+上游条款）、RSSHub 逐路由核上游后使用。
3. 受限源仅作个人核对、不得建可分发数据底座：新浪行情、腾讯行情、Google News RSS。
4. 授权未明、不得假定：Baostock（补官方条款确认前维持 UNKNOWN）。
5. 未取得 Key/未付费前不可用，取得后仍受个人/套餐许可约束：Finnhub、Tushare、NewsAPI、NewsData.io；其中 Tushare 与 Finnhub 自助档即使付费也不含商业/再分发权。
6. 新闻展示统一口径：只展示标题、来源、时间、原文链接与自有情绪结果（且来源许可覆盖时）；不转载全文、不搬运图片；摘要仅在来源明示可发布时展示（如 NewsData.io 短描述）。
7. 任一源条款变更、项目转商业或对外开放时，本矩阵须重新核查；UNKNOWN 项在确认前一律按不可用处理。

## 主要官方链接汇总

- AKShare：https://akshare.akfamily.xyz/ ；https://github.com/akfamily/akshare
- 新浪财经用户协议：https://finance.sina.cn/app/SFAuser.shtml
- 腾讯行情：无公开第三方 API 文档（条款地址 UNKNOWN）
- Google 条款：https://policies.google.cn/terms?hl=en_GB ；Google News RSS 无官方开发者文档，限制见 feed 内 `<copyright>` 声明
- GDELT：https://www.gdeltproject.org/
- RSSHub：https://docs.rsshub.app/guide/ ；https://docs.rsshub.app/deploy/config
- Baostock：http://baostock.com
- Finnhub：https://finnhub.io/pricing-stock-api-market-data ；https://finnhub.io/pricing?ref=alpaca.markets
- Tushare：https://tushare.pro ；https://tushare.pro/document/1?doc_id=405
- NewsAPI：https://newsapi.org/pricing
- NewsData.io：https://newsdata.io/pricing ；https://newsdata.io/terms ；https://newsdata.io/documentation/get-api-key
