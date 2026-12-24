// Quant Lab static data.
// ACCEPTANCE = real archived Q02/Q03 results (2026-12-16), preserved verbatim.
// DEMO_* = visual placeholder data from the owner prototype, always labelled
// as demo in the UI and never presented as real data.
export const ACCEPTANCE = {
  chronos: { snapshotPoints: 1275, horizon: 20, medianTrendPct: -0.44, q10DrawdownPct: -8.7 },
  qlib: { folds: 20, mae: 0.0286, baselineMae: 0.0273, directionalAccuracy: 0.5, gate: 'CONDITIONAL_PASS' },
  disclosureAssumption: 'T+2 零点为保守披露时间假设，不是真实披露时间',
} as const

export const navGroups = [
  { label: 'WORKSPACE', items: [
    { id: 'overview', label: '量化总览', icon: 'grid' },
    { id: 'forecast', label: '基金预测', icon: 'chart' },
    { id: 'fund', label: '基金深度分析', icon: 'layers' },
    { id: 'risk', label: '风险分析', icon: 'shield' },
  ] },
  { label: 'INTELLIGENCE', items: [
    { id: 'models', label: '模型中心', icon: 'cpu' },
    { id: 'validation', label: '预测验证', icon: 'check' },
    { id: 'history', label: '研究记录', icon: 'clock' },
    { id: 'datacenter', label: '数据中心 2.0', icon: 'layers' },
    { id: 'screener', label: '基金筛选 2.0', icon: 'check' },
    { id: 'factors', label: '因子研究', icon: 'chart' },
    { id: 'newscenter', label: '新闻资讯中心', icon: 'layers' },
  ] },
  { label: 'PRODUCT', items: [
    { id: 'allocation', label: '智能组合配置', icon: 'layers' },
    { id: 'simulation', label: '收益模拟', icon: 'chart' },
    { id: 'minutemonitor', label: '分钟级市场监控', icon: 'clock' },
    { id: 'recommendation', label: '操作计划', icon: 'check' },
    { id: 'simledger', label: '模拟持仓', icon: 'shield' },
  ] },
] as const

export type QuantPage = typeof navGroups[number]['items'][number]['id']

export const pageMeta: Record<QuantPage, [string, string, string]> = {
  overview: ['量化总览', 'QUANTITATIVE OVERVIEW', '监控模型运行、预测表现与基金风险状态。'],
  forecast: ['基金预测', 'FORECAST CENTER', '查看基金未来走势、预测分位区间与历史预测快照。'],
  fund: ['基金深度分析', 'FUND INTELLIGENCE', '从历史表现、模型预测和数据质量三个维度分析基金。'],
  risk: ['风险分析', 'RISK INTELLIGENCE', '区分历史已实现风险与模型生成的未来情景。'],
  models: ['模型中心', 'MODEL CENTER', '管理模型版本、工程状态与预测有效性。'],
  validation: ['预测验证', 'VALIDATION CENTER', '用未来真实净值逐步验证历史预测，不以回测代替前瞻验证。'],
  history: ['研究记录', 'RESEARCH HISTORY', '追踪模型训练、预测任务和回测记录。'],
  datacenter: ['数据中心 2.0', 'FUND DATA CENTER', '真实基金数据采集、清洗、存储与追溯（S01）。'],
  screener: ['基金筛选 2.0', 'FUND SCREENER', '全市场覆盖门禁、多因子评分与同类排名（S02，研究用途）。'],
  factors: ['因子研究', 'FACTOR RESEARCH', '单因子 IC、相关性、类别内研究、消融与市场环境（S02.2，真实持久化结果）。'],
  newscenter: ['金融数据与新闻资讯中心', 'NEWS INTELLIGENCE', '多源金融数据、财经新闻、情绪事件与行业基金关联（S02.3，研究层）。'],
  allocation: ['智能组合配置', 'SMART ALLOCATION', '金额/期限/风险约束下的确定性配置，INFEASIBLE 不强行产出（S03）。'],
  simulation: ['收益模拟', 'RETURN SIMULATION', '联合 Bootstrap 情景分布，样本不足不产出，非收益承诺（S04）。'],
  minutemonitor: ['分钟级市场监控', 'MINUTE MONITOR', '无合规分钟源，S05/S06 冻结阻断，不冒充实时行情。'],
  recommendation: ['操作计划', 'ACTION PLAN', '条件式建议，无有效信号默认 NO_ACTION，须用户确认（S07）。'],
  simledger: ['模拟持仓', 'SIMULATED LEDGER', '与真实账本物理隔离的模拟账户，T+1 确认规则（S09）。'],
}

// Visual placeholder series (prototype), labelled 示意 wherever rendered.
export const DEMO_HISTORY_VALUES = [54,57,55,60,58,62,59,65,63,61,67,64,69,66,71,68,73,70,74,71,76,72,78,74,77,73,79,76,81,78,82,79,84,80,85,82,86,83,88,84,87,85]
export const DEMO_MEDIAN_VALUES = [85,84,86,83,82,84,81,80,82,79,78,80,77,76,78,75,74,76,73,72]

export const modelCards = [
  {
    name: 'Chronos-3 Mini', type: 'FOUNDATION TIME-SERIES MODEL', desc: '预训练时间序列预测模型',
    tag: '前瞻验证中', tagClass: 'tag-warn', accent: 'violet',
    stats: [['输入快照', '1,275 点'], ['预测步数', '20 步'], ['中位趋势', '−0.44%'], ['q10 路径最大回撤', '−8.7%']],
    note: '工程链路已通过。预测精度需等待未来 20 个披露日实际值后评分。',
  },
  {
    name: 'Qlib + LightGBM', type: 'QUANT RESEARCH FRAMEWORK', desc: '因子研究与收益预测基准模型',
    tag: 'CONDITIONAL_PASS', tagClass: 'tag-danger', accent: 'blue',
    stats: [['Walk-forward', '20 折'], ['模型 MAE', '0.0286'], ['零收益基线', '0.0273'], ['方向准确率', '0.50']],
    note: '当前模型误差高于零收益基线，尚未证明具备增量预测价值。',
  },
]

export interface RunRow { id: string; model: string; fund: string; type: string; date: string; state: string; cls: string; detail: string }
// Demo research records (prototype), shown only when the quant API is disabled
// or returns no jobs, and always labelled as demo.
export const DEMO_RUN_ROWS: RunRow[] = [
  { id: 'QF-20261216-001', model: 'Chronos-3 Mini', fund: '星河成长精选（演示）', type: '预测任务', date: '2026-12-16 09:12', state: '已完成', cls: 'tag-green', detail: '20 步 · 1,275 点快照' },
  { id: 'QL-20261215-020', model: 'Qlib + LightGBM', fund: '星河成长精选（演示）', type: 'Walk-forward', date: '2026-12-15 18:42', state: '条件通过', cls: 'tag-warn', detail: '20 折 · CONDITIONAL_PASS' },
  { id: 'QF-20261215-019', model: 'Chronos-3 Mini', fund: '星河成长精选（演示）', type: '预测任务', date: '2026-12-15 16:20', state: '待验证', cls: 'tag-warn', detail: '20 步 · 等待实际净值' },
  { id: 'QL-20261214-018', model: 'Qlib + LightGBM', fund: '星河成长精选（演示）', type: '模型评估', date: '2026-12-14 14:06', state: '未优于基线', cls: 'tag-danger', detail: 'MAE 0.0286 / baseline 0.0273' },
  { id: 'QF-20261213-017', model: 'Chronos-3 Mini', fund: '星河成长精选（演示）', type: '预测任务', date: '2026-12-13 11:30', state: '待验证', cls: 'tag-warn', detail: '历史快照已保存' },
]

export const validationRows = [
  { id: 'VAL-001', model: 'Chronos-3 Mini', target: '未来第 1–20 步', predicted: '已生成', actual: '等待披露', error: '—', state: '待验证' },
  { id: 'VAL-002', model: 'Qlib + LightGBM', target: '20 折历史滚动验证', predicted: '已完成', actual: '历史样本', error: 'MAE 0.0286', state: '已完成' },
  { id: 'VAL-003', model: 'Chronos-3 Mini', target: '前序预测窗口', predicted: '已生成', actual: '部分披露', error: '待计算', state: '部分验证' },
]

export const DEMO_FUND_OPTIONS = [
  { value: 'demo:1', label: '星河成长精选（演示）' },
  { value: 'demo:2', label: '稳健均衡策略（演示）' },
  { value: 'demo:3', label: '中性多策略组合（演示）' },
]
