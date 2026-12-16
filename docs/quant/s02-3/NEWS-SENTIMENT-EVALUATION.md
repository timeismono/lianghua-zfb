# S02.3 新闻情绪评估方案

结论先行：**人工准确率 NOT_TESTED**。当前无任何真实人工标签，规则基线
（rule_baseline / rule-v1）情绪准确率未经人工验证，不得作为信号或评分输入
（与 `NEWS-QUALITY-REPORT.md` 一致）。本文只定义样本、指标与导入方式；
标注完成前任何「准确率」数字都不得引用。

## 1. 样本来源与抽样设计（2026-12-17 真实补采）

S02.3 隔离 PG 的 90 条实跑数据未在本机持久化、仓库内无样本文件，故用现有
采集代码受控补采（顺序请求、源间 sleep 2.5–3s 限流，无 DB 写入）：

- Google News RSS（`GoogleNewsRssProvider`）：12 个行业查询 × 50 条
  （半导体芯片/人工智能大模型/新能源锂电池/光伏太阳能/医药创新药/银行息差/
  房地产楼市/新能源汽车/黄金金价/石油原油油价/券商证券/军工国防）= 600 条。
- AKShare（`AkshareProvider`）：东财全球新闻 100 条 + 个股新闻 6 只
  （600519/300750/002594/600036/601899/688981）× 10 条 = 160 条。
- 合计原始 760 条；按系统同款去重规则（canonical_url → content_hash →
  标题相似 ≥0.92）去重 13 条，**真实池 747 条**，全部采集成功、无限流失败。

分层抽样 260 条（`NEWS-ANNOTATION-SAMPLE.csv`，标注列全空、行序打乱、
**不含任何 AI 情绪列**）：以规则引擎倾向为分层依据（仅抽样用，不展示给
标注者），少数倾向过采样以保证 NEGATIVE 类可估计；层内按
（来源 × 主行业）轮转抽取并优先含事件条目，种子 20261217 可复现。

| 规则倾向层 | 池内 | 样本 | 权重* |
|---|---|---|---|
| POSITIVE | 88 | 86 | 0.3562 |
| NEUTRAL | 635 | 150 | 1.4734 |
| NEGATIVE | 24 | 24（全取） | 0.3481 |

\* 权重 = (池占比)/(样本占比)，供总体加权准确率（§3）。注意规则倾向
只有 strong_positive/neutral/strong_negative 三档出现（词表命中即满分），
弱倾向层为空——这是规则基线本身的粒度限制，评估时如实呈现。

样本构成：来源 google_news_rss 171 / akshare_news 89（AKShare 占比高于池内
20%，源间对比样本量更均衡，但总体估计须用权重且仍为近似）；主行业覆盖
全部 17 个行业 + 无行业匹配 45 条（有色金属/化工各 1、电力设备/储能各 2，
小样本行业只作定性参考）；含规则事件 152 条、覆盖 19/20 类
（industry_negative 池内为 0）；发布时间 2026-03-04 至 2026-12-17，
中位数 2026-12-15（Google RSS 含少量旧闻）。`news_id` =
sha256(canonical_url)[:16]，可由 URL 复算。

## 2. 结果导入方式

1. 标注者按 `NEWS-ANNOTATION-GUIDE.md` 填 CSV（≥52 条双人独立复核、
   分歧仲裁填 `final_sentiment`），另存带日期版本，原空表不动。
2. 系统情绪快照导出为 CSV（每 news_id 一行，scope=overall 为主评估）：
   `news_id,system_label,system_score,confidence,scope,model_name,model_version`。
   `system_label` 接受系统五档（strong_positive…strong_negative，映射为
   POSITIVE/NEUTRAL/NEGATIVE）或三档大写。样本新闻未入生产 DB，快照需对
   样本标题+摘要跑同一规则引擎生成，`news_id` 按上式由 canonical_url 复算；
   若日后入库，导出时须携带同一 news_id 映射，不得用 DB uuid 直接 join。
3. 运行：
   `python3 backend/scripts/eval_news_sentiment.py --annotations <标注.csv> --snapshot <快照.csv> [--weights weights.json] [--out metrics.json]`
   weights.json 内容：`{"POSITIVE":0.3562,"NEUTRAL":1.4734,"NEGATIVE":0.3481}`。
4. 脚本自测（合成夹具，仅验算术）：`--self-test`。无标签/无 join 重叠时
   脚本以退出码 2 报 NOT_TESTED，绝不造数（已用当前空标注表验证）。

## 3. 指标定义

金标 = `final_sentiment`（仲裁）优先，否则 `human_sentiment`。
主任务为三分类 POSITIVE/NEUTRAL/NEGATIVE；金标 UNCERTAIN 不计入主指标
分母，单列 `uncertain_share`（过高说明样本/说明有问题，而非模型问题）。

- **Accuracy**：主样本内系统标签与金标一致比例。因过采样，原始 Accuracy
  是样本设计相关的，**主结论看 Macro 指标**；`weighted_accuracy`
  （按系统标签层权重加权）为总体近似估计，须注明近似性（权重按预测层
  而非金标层，且来源层未加权）。
- **Macro Precision/Recall/F1**：三类各自 P/R/F1 的算术平均；同时报每类
  support，support < 10 的类只作参考。
- **混淆矩阵**：金标（4 行含 UNCERTAIN）× 预测（3 列）计数原表输出。
- **Cohen's Kappa**：① 系统 vs 金标（三分类）；② 标注者1 vs 标注者2
  （四分类，含 UNCERTAIN）及原始一致率。② < 0.6 时先修标注说明再谈模型。
- **置信度校准**：系统 confidence 分箱 [0,0.5)/[0.5,0.65)/[0.65,0.8)/[0.8,1]
  报每箱 n、平均置信度、实际准确率，及 ECE（按 n 加权的 |准确率−置信度|）。
  规则基线 confidence 由命中词数决定（0.30/0.45–0.85），校准差预期较大，
  如实报告、不调参拟合标注集。
- **分类表现**：按来源 provider、人工 `target_industry`、人工 `event_type`
  分组报 n 与 Accuracy；n < 5 标 `small_n_warning`，不下结论。

## 4. 判定与后续（标注完成后）

- 报告必须同时给出：标注人数、双标条数与 Kappa、UNCERTAIN 占比、
  每类 support、Macro-F1、混淆矩阵；缺任一不下「准确率」结论。
- 评估集一经标注即冻结为回归集：规则/模型改版后用同一金标复评，
  不得针对错例逐条改词表再报同一集分数（过拟合）；扩样须新抽新标。
- 本评估只验情绪分类本身，不验对收益的预测力（那是 S02.4 增量验证，
  且须防未来函数）；情绪入评分/信号仍需单独授权。

## 5. 当前状态

| 项 | 状态 |
|---|---|
| 样本（260 条真实新闻，空标注） | 已交付 |
| 标注说明/防污染流程 | 已交付 |
| 评估脚本 + 自测 | 已交付，自测 PASS |
| 人工标签 | **无（0/260）** |
| 人工准确率 / Macro-F1 / Kappa / 校准 | **NOT_TESTED** |
