# D02-B04 实施报告：公司行为及复权因子验证基础

基线 `d02-b03-final`（封版 617e3c2 / Candidate 387f6e4，
所有者 Docker Run 20261218171621-177008 PASS，保留
FACTOR_VERIFICATION=BLOCKED 等门禁）。分支
`feature/d02-b04-corporate-action-foundation`。迁移
`0023_quant2_d02b04_corp_action` 单 head（新增两表，未改
历史迁移；非空降级阻断）。

## 实施
- `quant2_corporate_action_versions`：八类事件、公告/登记/
  除权/实施/派息分治、金额比例单位、证据等级/引用、三时点
  （published/observed/available）、时间精度、版本/哈希。
  未知 NULL 不填零；append-only、严格 <cutoff、D 恒 NULL、
  修订不继承、A→B→A、跨源冲突隔离。
- `quant2_factor_verification_evidence`：七维独立结果×三层
  范围（当前语义/当前可见/历史 PIT），绑定因子/事件版本与
  哈希；当前匹配不升历史；formal 仅七维全 PASS，DB CHECK
  兜底。数值核 P_ref=(P_prev−D+KQ)/(1+R+Q) 辅助比对，
  不覆盖厂商因子、不反推冒充。
- Provider：巨潮/新浪分红规范化（每10股、哨兵、纯派息说明
  显式零依据）；受控采集白名单 3 样本、限行、失败记录。
- API `/quant2/corporate-action/*` 默认关，读登录、写
  登录+CSRF（collect 另需 AKSHARE_ENABLED）。无交易。

## 样本结论
600519/000001 当前语义 PASS（数值相对差 ~1e-12），
300750 numeric FAIL（2.34e-5 未决）。三样本历史 PIT、
真实性、修订完整性 UNKNOWN → 正式研究 BLOCKED，
Qlib/Chronos 不消费。详见因子验证报告。

## 停止点
候选推送后停所有者验收：不自封 B04、不进 B05、不合并
main、不大规模采集、不解除研究/模型阻塞。
