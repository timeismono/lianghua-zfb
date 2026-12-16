# S02.3 新闻情绪人工标注说明

状态：**准备完成，人工标注未开始；人工准确率 NOT_TESTED**（无任何真实人工标签，
不得以规则引擎倾向、LLM 判断或合成数据冒充）。
样本文件：`NEWS-ANNOTATION-SAMPLE.csv`（260 条真实新闻，标注列全空）。
评估方案：`NEWS-SENTIMENT-EVALUATION.md`；评估脚本：`backend/scripts/eval_news_sentiment.py`。

## 1. 标注对象与基本原则

- 每条新闻只标**一个主要目标**：新闻对「目标实体/目标行业」的情绪方向，
  不是对大盘、不是对读者的投资建议、也不是股价事后涨跌。
- 只依据标题+摘要（必要时打开 url 看原文）判断；**禁止**查股价走势、
  禁止看系统/AI 的情绪判断（见 §5 防污染）。
- 事实与观点分离：转述他人观点（「分析师称…」）按该观点对目标的方向标，
  并在 `annotation_reason` 注明「转述观点」；纯事实陈述无方向 → NEUTRAL。
- 标题党/疑问句/传闻未证实：方向不明 → UNCERTAIN，不要猜。

## 2. 字段定义（CSV 列）

只读列（勿改）：`news_id`（= sha256(canonical_url) 前 16 位，评估 join 键）、
`title`、`summary`、`source`（`provider:发布方`）、`published_at`（UTC）、`url`。

第一标注者填写：

| 列 | 必填 | 取值/说明 |
|---|---|---|
| `annotator_id` | 是 | 标注者代号（如 ann01），同一人全程一致 |
| `human_sentiment` | 是 | POSITIVE / NEGATIVE / NEUTRAL / UNCERTAIN（§3） |
| `target_entity` | 是 | 主要目标实体：公司名/机构/商品/指数等自由文本；无明确实体写「无」 |
| `target_industry` | 是 | 17 行业分类法之一（§4），或「其他」「不适用」 |
| `event_type` | 是 | 20 类事件之一（§4），或 `other` / `none`；多事件取最主要一个 |
| `impact_direction` | 是 | 该事件对目标实体/行业的预期影响：POSITIVE / NEGATIVE / NEUTRAL / UNCERTAIN |
| `confidence` | 是 | 标注者自信度：HIGH / MEDIUM / LOW |
| `annotation_reason` | 是 | 一句话依据（引用标题/摘要关键措辞）；UNCERTAIN 必须写明为何无法判断 |

第二标注者（复核子集，§5）填写 `annotator_2_id`、`human_sentiment_2`、
`target_industry_2`、`impact_direction_2`、`confidence_2`、`annotation_reason_2`。
仲裁者填写 `adjudicator_id`、`final_sentiment`、`adjudication_note`（§5）。

`human_sentiment` 与 `impact_direction` 的区别：前者是新闻文本对目标的
情绪/语气方向，后者是事件对目标基本面的预期影响方向。多数一致；
不一致时（如「利空出尽」语气负面但影响中性偏正）分别如实填并在 reason 说明。
评估主指标以 `human_sentiment`（仲裁后 `final_sentiment` 优先）为金标。

## 3. 标签定义

- **POSITIVE**：对目标实体/行业明显利好或正面语气（业绩超预期、获批、中标、
  政策扶持、需求增长等），且方向明确。
- **NEGATIVE**：明显利空或负面语气（亏损、处罚、违约、禁令、需求下滑等）。
- **NEUTRAL**：纯事实/日程/数据公布无方向，或正负信息大致抵消且语气平实。
- **UNCERTAIN**：信息不足、目标不明、传闻未证实、正负强烈冲突无法定夺。
  UNCERTAIN 是合法标签，不要为了凑分布改标；评估时单列统计、不计入主指标分母。

判定顺序：先定目标实体/行业 → 再看事件对该目标的方向 → 最后看语气是否
与方向一致。同一新闻对不同实体方向相反时，以标题主语/最主要目标为准，
在 reason 注明另一方方向（如「对新能源车利好、对燃油车利空，主目标取前者」）。

## 4. 行业与事件词表（与系统分类法一致）

行业（17）：半导体、人工智能、新能源、光伏、储能、电力设备、有色金属、
黄金、石油、化工、医药、消费、军工、银行、券商、房地产、汽车；
另可填「其他」「不适用」。

事件（20，填英文 key）：`policy_change` 政策、`industry_positive` 行业利好、
`industry_negative` 行业利空、`earnings` 业绩、`major_contract` 重大合同/中标、
`product_launch` 产品发布/上市、`tech_breakthrough` 技术突破、`supply_chain`
供应链、`commodity_price` 商品价格、`trade` 贸易/关税、`macro` 宏观数据、
`interest_rate` 利率、`central_bank` 央行、`major_risk` 重大风险（暴雷/违约/退市）、
`regulation_penalty` 监管处罚、`mna` 并购重组、`capacity` 产能、`geopolitics`
地缘、`natural_disaster` 自然灾害、`breaking` 突发；另可填 `other`、`none`。

## 5. 防污染与质量流程（强制）

1. **盲标**：标注表不含任何 AI/规则情绪分数、标签或置信度列，行序已打乱；
   标注者不得打开系统情绪页面、不得询问 AI 对样本的判断后再标。
   评估脚本检测到标注 CSV 含 AI 列会告警。
2. **双人复核 ≥20%**：至少 52 条（260 的 20%）由第二标注者**独立**复核——
   复核者标注前不得看第一标注者的结果（建议分发时隐藏第一标注列，
   回收后合并）。复核子集应随机抽取并覆盖各来源，不得只挑容易的。
3. **分歧仲裁**：两人 `human_sentiment` 不一致（或一方 UNCERTAIN 另一方
   非 UNCERTAIN）→ 第三人（仲裁者）独立判断后填 `final_sentiment` +
   `adjudication_note`；仲裁者可看双方 reason，但不得看系统判断。
   无分歧条目 `final_sentiment` 留空（评估自动用 `human_sentiment`）。
4. **一致性门槛**：双人 Cohen's Kappa < 0.6 时暂停，先修订本说明的歧义
   条款并对已标样本复标，再继续；Kappa 由评估脚本计算。
5. **禁止回填**：不得用股价涨跌、系统输出或事后新闻改标；标错只能在
   仲裁流程内修正并留痕（adjudication_note）。
6. 标注完成后文件另存为带日期版本（如 `NEWS-ANNOTATION-SAMPLE.labeled-YYYYMMDD.csv`），
   原始空表保留不动，以便复现抽样。

## 6. 已知样本限制（标注时知悉）

- Google News RSS 摘要多为标题复述，信息量低；判断依据以标题为主，
  必要时点 url 看原文（跳转链）。AKShare 摘要为正文节选，信息量较高。
- 样本为分层抽样（少数情绪倾向过采样，见评估方案），**样本内标签分布
  不代表真实新闻总体分布**，标注时不要按预期分布凑数。
- 个别新闻发布时间较早（Google RSS 返回含旧闻），按文本本身标注即可。
