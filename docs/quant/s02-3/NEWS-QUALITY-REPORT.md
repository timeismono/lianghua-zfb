# S02.3 新闻质量报告（2026-12-17 隔离真实采集）

## 实际采集量（隔离嵌入式 PG，非生产）

| 源 | 拉取 | 入库 | 重复标记 | 状态 |
|---|---|---|---|---|
| Google News RSS「半导体 芯片」 | 50 | 50 | 0 | ACTIVE |
| Google News RSS「贵州茅台」 | 30 | 30 | 0 | ACTIVE |
| AKShare 东财个股新闻 600519 | 10 | 10 | 2（与 Google 同题） | ACTIVE |
| GDELT | — | 0 | — | 429 限流 BLOCKED（探针曾 200/5 条） |
| RSSHub /cls/telegraph | — | 0 | — | 403 BLOCKED |
| 合计 | 90 | 90 | 2 | 事件 16、情绪快照 144 |

## 去重

四级：canonical URL（去 utm/追踪参数）→ content_hash → 标题相似 ≥0.92 → 摘要相似 ≥0.90；
事件聚类 event_cluster_id 保留全部原始记录不删除，duplicate_of/similarity/dedup_method 可追溯。
实跑 2 条跨源重复正确标记；幂等重跑不重复入库（唯一约束 source+canonical_url，单测覆盖）。

## 三时间

published_at（源提供，未知为 NULL+basis=unknown，不伪造）/ fetched_at（采集）/
available_at（=fetched，basis 标注；持仓关联 ASSUMED_AVAILABLE_AT）。统一 UTC 存储、前端本地展示。

## 情绪与事件（规则基线 v1）

- 情绪 -1..+1 + label/confidence/impact_direction/reasoning/model=rule-baseline-v1；
  利好措辞不当上涨证据；事实/观点/AI 判断分离（reasoning 只述命中词）。
- 多实体反向：新能源利好词命中时燃油链行业给负向影响（单测覆盖）。
- 事件 20 类多标签 + confidence/method/evidence；实跑 16 条事件记录。
- GDELT Tone 独立列 gdelt_tone，与自有情绪分开（本次 GDELT 限流无 tone 数据）。
- LLM 可选（NEWS_LLM_ENABLED 默认关）；无模型时采集/去重/分类照常。
- 新闻文本为不可信输入：HTML/脚本清洗、长度截断、SSRF 白名单+私网拦截、防 Prompt Injection
  （LLM 不执行新闻指令，只分析不改持仓/配置/生产）。

## 已知质量限制

- Google News 链接为跳转链，原文 URL 不可得；摘要常为标题复述。
- GDELT 中文相关性差（探针样本与关键词不相关、9–10 月旧闻），需相关性过滤后才可用。
- 规则情绪未做人工标注评估，准确率未验证——不得作为信号，仅研究层；S02.4 再验增量。
- 只存标题/摘要/来源/URL/时间，不批量复制分发全文。
