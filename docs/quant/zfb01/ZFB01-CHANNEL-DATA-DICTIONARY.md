# ZFB01 渠道数据字典（设计，未建表）

表（拟）：`quant2_channel_fund_versions`，append-only 版本行，逻辑键 (channel, fund_code)，SCD 区间 [effective_from, effective_to)，修订新行不覆盖。

| 字段 | 类型 | 语义/约束 |
|---|---|---|
|fund_code|char(6)|六位 ASCII 数字，FK 档案；份额级|
|fund_name|text|证据原文名称|
|share_class|text?|A/C/E…未知 NULL 不猜|
|fund_company|text|管理人|
|channel|enum|ALIPAY_ANT_FUND（蚂蚁（杭州）基金销售）等，精确机构身份非泛称|
|channel_product_id|text?|渠道内部 ID，无证据 NULL，禁止用 fund_code 冒充|
|channel_sale_status|enum|LISTED/DELISTED/UNKNOWN，UNKNOWN 为默认|
|purchase_status|enum|OPEN/SUSPENDED/LIMITED/CLOSED/UNKNOWN（渠道级）|
|redemption_status|enum|同上（渠道级）|
|minimum_purchase_amount|numeric?|渠道起购，未知 NULL 不填 0|
|daily_purchase_limit|numeric?|渠道日限购，未知 NULL|
|purchase_fee_rate|numeric?|渠道实际费率，未知 NULL，合同费率不得冒充|
|redemption_fee_rules|json?|持有期阶梯，注明口径来源|
|order_cutoff_time|time?+tz|渠道截止，未知 NULL 不默认 15:00|
|confirmation_rule|text?|T+1 确认等，绑定 C02 政策证据|
|nav_date_rule|text?|净值所属日规则|
|effective_from/to|date|业务生效区间，to NULL=未证终止（≠永久在售）|
|published_at|timestamptz?|公告发布时间，未知 NULL|
|first_observed_at|timestamptz|服务端首次观察，不可回填|
|available_at|timestamptz?|max(published, first_observed, 审核)；未审核 NULL|
|source_id|text|注册来源 ID（B05 谱系）|
|evidence_ref|text|原件哈希/公告编号引用（R2a 原件存储）|
|verification_status|enum|UNVERIFIED/VERIFIED/REJECTED/CONFLICTED，VERIFIED 须审核人非采集者|
|version/raw_payload_hash|text|版本与载荷哈希，同刻同版异内容拒绝|
