<script setup lang="ts">
// Quant Lab module shell: 1:1 port of the owner prototype layout/interactions,
// integrated as a backend module. Real data comes from existing FastAPI
// read-only endpoints; when QUANT_ENABLED=false (default) the quant API
// answers 404 and the UI explicitly shows the disabled/demo state.
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { api, type Fund } from '../../api'
import { ACCEPTANCE, DEMO_HISTORY_VALUES,
  modelCards, navGroups, pageMeta,
  type QuantPage, type RunRow } from './data'
import OverviewView from './views/OverviewView.vue'
import ForecastView from './views/ForecastView.vue'
import FundView from './views/FundView.vue'
import RiskView from './views/RiskView.vue'
import ModelsView from './views/ModelsView.vue'
import ValidationView from './views/ValidationView.vue'
import HistoryView from './views/HistoryView.vue'
import DataCenterView from './views/DataCenterView.vue'
import ScreenerView from './views/ScreenerView.vue'
import FactorView from './views/FactorView.vue'
import NewsCenterView from './views/NewsCenterView.vue'
import AllocationView from './views/AllocationView.vue'
import SimulationView from './views/SimulationView.vue'
import MinuteMonitorView from './views/MinuteMonitorView.vue'
import RecommendationView from './views/RecommendationView.vue'
import SimLedgerView from './views/SimLedgerView.vue'
import { archiveRunState, chartScaleValues, forecastChartSeries, ForecastGateSession, gatedForecastNums, gatedForecastRows, gatedMetric, isFormalBlocked, BLOCKED_EMPTY, BLOCKED_LABEL } from './gate'
import './quant.css'

const props = defineProps<{ funds: Fund[]; username?: string }>()

const PAGES: QuantPage[] = ['overview', 'forecast', 'fund', 'risk', 'models', 'validation', 'history', 'datacenter', 'screener', 'factors', 'newscenter', 'allocation', 'simulation', 'minutemonitor', 'recommendation', 'simledger']
function pageFromHash(): QuantPage {
  const m = location.hash.match(/^#\/quant\/(\w+)/)
  return m && PAGES.includes(m[1] as QuantPage) ? (m[1] as QuantPage) : 'overview'
}
const activePage = ref<QuantPage>(pageFromHash())
const selectedFund = ref(props.funds[0]?.id ?? '')
const selectedModel = ref('Chronos-3 Mini')
const horizon = ref('20')
const chartRange = ref('3M')
const toast = ref('')
const historySearch = ref('')
const validationFilter = ref('全部')
const hoveredPoint = ref<{ x: number; label: string; value: string } | null>(null)

// --- real API state -------------------------------------------------------
const quantEnabled = ref<boolean | null>(null) // null=checking, false=404 disabled
const apiModels = ref<any[]>([])
const apiJobs = ref<any[]>([])
const apiForecasts = ref<any[]>([])
const apiForecastJob = ref<any>(null)
const latestQuote = ref<{ date: string; value: string } | null>(null)
const navStats = ref<any>(null)
const navSeries = ref<any[]>([])
const validationJobs = ref<any[]>([])
const researchGate = ref<any>(null)  // server gate (authoritative)
const formalBlocked = computed(() => isFormalBlocked(researchGate.value, quantEnabled.value))
// R1-P2: one async session owns gate+forecasts for the selected
// fund/model. begin() synchronously resets to unknown/BLOCKED and
// clears held forecasts; version token + AbortController make
// stale responses unable to overwrite current fund/model/gate.
const forecastSession = new ForecastGateSession()
function syncForecastGateState() {
  researchGate.value = forecastSession.state.gate
  apiForecasts.value = forecastSession.state.forecasts
  apiForecastJob.value = forecastSession.state.job
}
let loadQuantSeq = 0
let navSeq = 0
let quoteSeq = 0

const selectedFundLabel = computed(() => fundOptions.value.find(o => o.value === selectedFund.value)?.label ?? selectedFund.value)
const fundOptions = computed(() => props.funds.length
  ? props.funds.map(f => ({ value: f.id, label: `${f.name} · ${f.code} ${f.share_class}` }))
  : [])  // R1: no demo funds auto-fill the real research pages
const selectedRealFund = computed(() => props.funds.find(f => f.id === selectedFund.value) ?? null)

async function loadQuant() {
  // Request start: gate immediately unknown/BLOCKED, old forecasts
  // cleared; a stale loadQuant round can never overwrite a newer one.
  const seq = ++loadQuantSeq
  forecastSession.invalidate(); syncForecastGateState()
  try {
    const models = await api<any[]>('/quant/models')
    if (seq !== loadQuantSeq) return
    apiModels.value = models
    quantEnabled.value = true
  } catch {
    if (seq !== loadQuantSeq) return
    quantEnabled.value = false
    forecastSession.invalidate(); syncForecastGateState()
    apiModels.value = []; apiJobs.value = []
    validationJobs.value = []
    await loadNavStats()  // fund NAV stats still real via daily-quotes fallback
    return
  }
  // Jobs/validation are archive metadata only: they never capture
  // or overwrite the formal gate (owned by the forecast session).
  try {
    const jobs = await api<any[]>('/quant/jobs')
    if (seq !== loadQuantSeq) return
    apiJobs.value = jobs
  } catch { if (seq === loadQuantSeq) apiJobs.value = [] }
  try {
    const v = await api<any>('/quant/validation')
    if (seq !== loadQuantSeq) return
    validationJobs.value = v.jobs ?? []
  } catch { if (seq === loadQuantSeq) validationJobs.value = [] }
  await loadForecasts(); await loadNavStats()
}
const MODEL_KEY: Record<string, string> = { 'Chronos-3 Mini': 'chronos3_mini', 'Qlib + LightGBM': 'qlib_lgbm' }
async function loadForecasts() {
  // Synchronous, before any await: fund/model switch or a new
  // request immediately blocks the gate and hides old forecasts.
  // Historical NAV (navSeries) is untouched and stays displayed.
  const fund = selectedRealFund.value
  const key = MODEL_KEY[selectedModel.value] ?? null
  const token = forecastSession.begin(fund?.id ?? null, key)
  syncForecastGateState()
  if (!quantEnabled.value || !fund || !key) {
    forecastSession.settle(token); syncForecastGateState(); return
  }
  const job = apiJobs.value.find((j: any) => j.fund_id === fund.id
    && j.model_key === key && j.status === 'succeeded' && j.job_type === 'forecast')
  try {
    const q = job ? `?job_id=${job.id}` : ''
    const r = await api<{ job: any; forecasts: any[]; gate?: any }>(
      `/funds/${fund.id}/forecasts${q}`, { signal: token.signal })
    // Without a matching-model job the endpoint returns another model's
    // latest job; never present it under the selected model name.
    const acceptForecasts = !(!job && r.job && r.job.model_key !== key)
    if (forecastSession.applyResponse(
      token, r, quantEnabled.value, { acceptForecasts })) {
      syncForecastGateState()
    } // stale response: current fund/model/gate state untouched
  } catch {
    if (forecastSession.applyError(token)) syncForecastGateState()
  }
}
function computeNavStats(points: any[]) {
  // Client-side mirror of /quant/funds/{id}/nav-stats for the
  // QUANT_ENABLED=false state (daily-quotes is a basic fund endpoint).
  const basis = points.length && points.every(p => p.accumulated_nav != null) ? 'total_return' : 'unit_nav'
  for (const p of points) p.value = basis === 'total_return' ? p.accumulated_nav : p.unit_nav
  const stats: any = { points: points.length, nav_basis: points.length ? basis : null,
    first_date: points[0]?.date ?? null, latest_date: points.at(-1)?.date ?? null,
    latest_unit_nav: points.at(-1)?.unit_nav ?? null, latest_value: points.at(-1)?.value ?? null,
    latest_available_at: points.at(-1)?.available_at ?? null, source: points.at(-1)?.source ?? null,
    return_30d_pct: null, return_30d_from: null, volatility_annual_pct: null,
    max_drawdown_pct: null, drawdown_peak_date: null, drawdown_trough_date: null,
    disclosed_points: points.filter(p => p.available_at).length }
  if (points.length >= 2) {
    const latest = points.at(-1)
    const anchorDate = new Date(latest.date); anchorDate.setDate(anchorDate.getDate() - 30)
    const anchor = [...points].reverse().find(p => new Date(p.date) <= anchorDate)
    if (anchor) { stats.return_30d_pct = (latest.value / anchor.value - 1) * 100; stats.return_30d_from = anchor.date }
    const rets = points.slice(1).map((p, i) => Math.log(p.value / points[i].value))
    if (rets.length >= 2) {
      const mean = rets.reduce((a, b) => a + b, 0) / rets.length
      const sd = Math.sqrt(rets.reduce((a, b) => a + (b - mean) ** 2, 0) / rets.length)
      stats.volatility_annual_pct = sd * Math.sqrt(252) * 100
    }
    let peak = points[0], worst = 0, wp: any = null, wt: any = null
    for (const p of points) {
      if (p.value > peak.value) peak = p
      const dd = p.value / peak.value - 1
      if (dd < worst) { worst = dd; wp = peak.date; wt = p.date }
    }
    stats.max_drawdown_pct = worst * 100; stats.drawdown_peak_date = wp; stats.drawdown_trough_date = wt
  }
  return stats
}
async function loadNavStats() {
  const seq = ++navSeq
  navStats.value = null; navSeries.value = []
  const fund = selectedRealFund.value
  if (!fund) return
  if (quantEnabled.value) {
    try {
      const r = await api<any>(`/quant/funds/${fund.id}/nav-stats?limit=2000`)
      if (seq !== navSeq) return // stale fund response: ignore
      navStats.value = r.stats; navSeries.value = r.series ?? []
      return
    } catch { if (seq !== navSeq) return /* else fall through */ }
  }
  try {
    const rows = await api<any[]>('/daily-quotes')
    if (seq !== navSeq) return
    const mine = rows.filter(q => q.market === fund.market && q.code === fund.code
      && q.share_class === fund.share_class && q.kind === 'nav')
      .map(q => ({ date: q.date, unit_nav: Number(q.value),
        accumulated_nav: q.accumulated_nav != null ? Number(q.accumulated_nav) : null,
        available_at: q.available_at ?? null, source: q.source ?? null }))
      .sort((a, b) => a.date.localeCompare(b.date))
    navSeries.value = mine
    navStats.value = computeNavStats(mine)
  } catch { /* empty state */ }
}
async function loadLatestQuote() {
  const seq = ++quoteSeq
  latestQuote.value = null
  const fund = selectedRealFund.value
  if (!fund) return
  try {
    const rows = await api<any[]>('/daily-quotes')
    if (seq !== quoteSeq) return // stale fund response: ignore
    const mine = rows.filter(q => q.market === fund.market && q.code === fund.code
      && q.share_class === fund.share_class && q.kind === 'nav')
    if (mine.length) latestQuote.value = { date: mine[0].date, value: mine[0].value }
  } catch { /* keep demo-labelled empty state */ }
}
// flush:'sync' so a fund/model switch blocks the gate and clears
// old forecasts synchronously, before any re-render can show them
// under the newly selected fund/model.
watch(selectedFund, () => { void loadForecasts(); void loadLatestQuote(); void loadNavStats() }, { flush: 'sync' })
watch(selectedModel, () => { void loadForecasts() }, { flush: 'sync' })
watch(() => props.funds, funds => {
  if (funds.length && !funds.some(f => f.id === selectedFund.value)) selectedFund.value = funds[0].id
})

// --- chart geometry: real NAV + forecast when available, else demo ------
// NOTE: hasRealForecasts is declared below; chart computeds evaluate lazily.
const RANGE_POINTS: Record<string, number> = { '1M': 22, '3M': 66, '6M': 132 }
const chartHistory = computed(() => navSeries.value.slice(-(RANGE_POINTS[chartRange.value] ?? 66)))
const hasRealChart = computed(() => chartHistory.value.length >= 2)
// R1-P1 P0-03: unless formal research is explicitly allowed the
// numeric forecast series is empty, even if a non-empty historical
// forecast response is still held client-side. Every chart path,
// band and coordinate range below derives from this gated series.
const forecastNums = computed(() => gatedForecastNums(
  formalBlocked.value, apiForecasts.value, Number(horizon.value)))
const chartScale = computed(() => {
  const values = chartScaleValues(
    chartHistory.value.map((p: any) => Number(p.value)), forecastNums.value)
  if (!values.length) return { min: 0, max: 1 }
  let min = Math.min(...values), max = Math.max(...values)
  const pad = (max - min) * 0.08 || max * 0.01 || 0.01
  return { min: min - pad, max: max + pad }
})
function scaleY(v: number) {
  const { min, max } = chartScale.value
  return 235 - (v - min) / (max - min) * 200
}
function linePath(values: (number | null)[], startX: number, endX: number, y: (v: number) => number) {
  const pts = values.map((v, i) => v == null ? null
    : `${(startX + i * (endX - startX) / Math.max(1, values.length - 1)).toFixed(1)} ${y(v).toFixed(1)}`)
    .filter(Boolean) as string[]
  return pts.map((pt, i) => `${i === 0 ? 'M' : 'L'} ${pt}`).join(' ')
}
const historyValues = DEMO_HISTORY_VALUES
function mapY(v: number) { return 232 - v * 2.15 }
const lastActual = computed(() => chartHistory.value.at(-1)?.value != null
  ? Number(chartHistory.value.at(-1).value) : null)
const historyPath = computed(() => hasRealChart.value
  ? linePath(chartHistory.value.map((p: any) => Number(p.value)), 28, 618, scaleY)
  : '')  // R1: no demo curve fills a real/empty fund page
const forecastSeries = computed(() => forecastChartSeries(
  formalBlocked.value, lastActual.value, forecastNums.value))
const medianPath = computed(() => hasRealChart.value && forecastSeries.value.median.length
  ? linePath(forecastSeries.value.median, 618, 872, scaleY)
  : '')  // blocked: no median line
const lowPath = computed(() => hasRealChart.value && forecastSeries.value.low.length
  ? linePath(forecastSeries.value.low, 618, 872, scaleY)
  : '')  // blocked: no lower bound
const highPath = computed(() => hasRealChart.value && forecastSeries.value.high.length
  ? linePath(forecastSeries.value.high, 618, 872, scaleY)
  : '')  // blocked: no upper bound
const bandPath = computed(() => {
  if (hasRealChart.value) {
    if (!forecastSeries.value.bandUp.length) return ''  // blocked: no band
    const up = forecastSeries.value.bandUp
    const down = forecastSeries.value.bandDown
    const step = (872 - 618) / (up.length - 1)
    const a = up.map((v, i) => `${i === 0 ? 'M' : 'L'} ${(618 + i * step).toFixed(1)} ${scaleY(v!).toFixed(1)}`)
    const b = down.map((v, i) => `L ${(618 + i * step).toFixed(1)} ${scaleY(v!).toFixed(1)}`).reverse()
    return [...a, ...b, 'Z'].join(' ')
  }
  return ''  // R1: no demo band
})
const chartTitle = computed(() => chartRange.value === '1M' ? '近 1 个月' : chartRange.value === '6M' ? '近 6 个月' : '近 3 个月')
const chartAxisLabels = computed(() => {
  if (!hasRealChart.value) return ['—', '—', '—', '—', '—']
  const { min, max } = chartScale.value
  return [0, 1, 2, 3, 4].map(i => (max - (max - min) * i / 4).toFixed(2))
})
const chartXLabels = computed(() => {
  const h = chartHistory.value
  if (!hasRealChart.value) return ['—', '—', '—', '—', '—']
  const pick = (f: number) => String(h[Math.min(h.length - 1, Math.floor(h.length * f))].date).slice(5)
  return [pick(0), pick(0.25), pick(0.5), pick(0.75),
    forecastNums.value.length ? `未来 ${horizon.value} 步` : pick(1)]
})
const chartLastPointY = computed(() => hasRealChart.value && lastActual.value != null
  ? scaleY(lastActual.value) : 235)
const chartNote = computed(() => hasRealChart.value
  ? (forecastNums.value.length
      ? `真实净值序列（${navStats.value?.nav_basis === 'total_return' ? '累计净值/总回报口径' : '单位净值口径'}）+ 真实预测 q10/q50/q90。`
      : formalBlocked.value
        ? '真实净值序列；FORMAL_RESEARCH BLOCKED，预测曲线/区间不渲染，坐标范围仅含历史净值。'
        : '真实净值序列；当前基金/模型暂无真实预测任务，预测区为空。')
  : '暂无真实净值数据；正式预测已阻断，不以演示曲线填充。')

// --- forecast rows: real API when available, else labelled demo -----------
const hasRealForecasts = computed(() => !formalBlocked.value
  && quantEnabled.value === true && apiForecasts.value.length > 0)
const forecastRows = computed(() => gatedForecastRows(formalBlocked.value,
  apiForecasts.value.slice(0, Number(horizon.value)).map((r: any) => ({
    step: r.step, date: r.target_date ?? '待披露',
    q10: r.q10 ?? '—', q50: r.q50 ?? r.point_value ?? '—',
    q90: r.q90 ?? '—', status: '待验证',
  }))))
const forecastSourceLabel = computed(() => formalBlocked.value
  ? BLOCKED_LABEL : `真实 API · job ${String(apiForecastJob.value?.id ?? '').slice(0, 8)}`)
const forecastChartNote = computed(() => formalBlocked.value
  ? BLOCKED_EMPTY : '明细表与走势图均为真实 API 数据。')


// --- real metrics from forecasts / nav stats -------------------------------
const fmtPct = (v: number | null | undefined, digits = 2) =>
  v == null || !Number.isFinite(v) ? '—' : `${v > 0 ? '+' : ''}${v.toFixed(digits)}`
const forecastMetrics = computed(() => {
  if (formalBlocked.value) return null  // old output != current evaluation
  const rows = forecastNums.value
  const base = lastActual.value
  if (!rows.length || !base) return null
  const last = rows.at(-1)!
  let peak = base, worstQ10 = 0
  for (const r of rows) {
    const v = r.q10 ?? r.q50
    if (v > peak) peak = v
    worstQ10 = Math.min(worstQ10, v / peak - 1)
  }
  const widths = rows.filter(r => r.q10 != null && r.q90 != null)
    .map(r => (r.q90! - r.q10!) / r.q50 * 100)
  return {
    trendPct: (last.q50 / base - 1) * 100,
    q10DrawdownPct: worstQ10 * 100,
    finalWidthPct: widths.at(-1) ?? null,
    avgWidthPct: widths.length ? widths.reduce((a, b) => a + b, 0) / widths.length : null,
    steps: rows.length,
  }
})
const currentValidation = computed(() => validationJobs.value.find(
  (j: any) => j.job_id === apiForecastJob.value?.id) ?? null)
const forecastStateLabel = computed(() => {
  const v = currentValidation.value
  if (formalBlocked.value) return '已阻断 · LEGACY_UNVERIFIED'
  if (!hasRealForecasts.value) return '待验证'
  if (!v) return '待验证'
  return v.state === 'scored' ? '已评分' : v.state === 'partial' ? `部分验证 ${v.matured_steps}/${v.forecast_steps}` : '待验证'
})
const overviewKpis = computed(() => {
  const latestJob = apiJobs.value.find((j: any) => j.status === 'succeeded')
  const succeeded = apiJobs.value.filter((j: any) => j.status === 'succeeded').length
  return {
    snapshotPoints: latestJob ? latestJob.snapshot_points : 0,
    snapshotLabel: latestJob ? `${MODEL_LABEL[latestJob.model_key] ?? latestJob.model_key} · LEGACY_UNVERIFIED 归档` : '无归档任务',
    horizonSteps: latestJob ? latestJob.horizon : 0,
    trendPct: gatedMetric(formalBlocked.value, forecastMetrics.value?.trendPct),
    trendLabel: formalBlocked.value ? BLOCKED_LABEL : '真实预测 q50',
    q10DrawdownPct: gatedMetric(formalBlocked.value, forecastMetrics.value?.q10DrawdownPct),
    fundCount: props.funds.length, jobCount: apiJobs.value.length, succeededJobs: succeeded,
  }
})
const riskMetrics = computed(() => ({
  q10DrawdownPct: forecastMetrics.value?.q10DrawdownPct ?? null,
  finalWidthPct: forecastMetrics.value?.finalWidthPct ?? null,
  avgWidthPct: forecastMetrics.value?.avgWidthPct ?? null,
  histDrawdownPct: navStats.value?.max_drawdown_pct ?? null,
  histVolatilityPct: navStats.value?.volatility_annual_pct ?? null,
  completeness: navStats.value?.points
    ? Math.round(navStats.value.disclosed_points / navStats.value.points * 100) : null,
}))
const displayModelCards = computed(() => modelCards.map(card => {
  const key = MODEL_KEY[card.name]
  const apiModel = apiModels.value.find((m: any) => m.model_key === key)
  const jobs = apiJobs.value.filter((j: any) => j.model_key === key)
  const latest = jobs[0]
  const succeeded = jobs.filter((j: any) => j.status === 'succeeded').length
  // R1: legacy evaluation is never consumed as current model quality.
  return { ...card,
    stats: card.stats.map(([k]: any) => [k, formalBlocked.value ? '— · 已阻断' : '—']),
    tag: formalBlocked.value ? 'LEGACY_UNVERIFIED' : card.tag,
    versionLabel: apiModel?.versions?.at(-1)?.version_label ?? apiModel?.version_label ?? '归档版本',
    jobSummary: quantEnabled.value
      ? `归档任务 ${jobs.length} 个 · 历史成功 ${succeeded}（不代表当前可用）${latest ? ` · 最近 ${STATE_LABEL[latest.status]?.[0] ?? latest.status}` : ''}${latest?.duration_seconds != null ? ` · 耗时 ${Number(latest.duration_seconds).toFixed(1)}s` : ''}`
      : '量化未启用 · 归档指标',
  }
}))
const displayValidation = computed(() => validationJobs.value.map((j: any) => {
  const fund = props.funds.find(f => f.id === j.fund_id)
  return { id: String(j.job_id).slice(0, 8),
    model: MODEL_LABEL[j.model_key] ?? j.model_key,
    target: `${fund ? fund.code + ' · ' : ''}未来第 1–${j.horizon} 步`,
    predicted: '归档', actual: 'LEGACY_UNVERIFIED',
    error: '— · 已阻断', state: '归档' }
}))

// --- research history: real jobs when available, else labelled demo -------
const MODEL_LABEL: Record<string, string> = { chronos3_mini: 'Chronos-3 Mini', qlib_lgbm: 'Qlib + LightGBM' }
const STATE_LABEL: Record<string, [string, string]> = {
  succeeded: ['已完成', 'tag-green'], failed: ['失败', 'tag-danger'],
  pending: ['待执行', 'tag-warn'], running: ['运行中', 'tag-blue'],
}
const displayRuns = computed<RunRow[]>(() => {
  if (quantEnabled.value && apiJobs.value.length) {
    return apiJobs.value.map((j: any) => {
      const fund = props.funds.find(f => f.id === j.fund_id)
      const [state, cls] = archiveRunState(j.status)
      return { id: String(j.id).slice(0, 8), model: MODEL_LABEL[j.model_key] ?? j.model_key,
        fund: fund ? `${fund.name} · ${fund.code}` : j.fund_id,
        type: j.job_type === 'backtest' ? 'Walk-forward' : '预测任务',
        date: String(j.created_at ?? '').slice(0, 16).replace('T', ' '), state, cls,
        detail: `${j.horizon} 步 · ${j.snapshot_points} 点快照` }
    })
  }
  return []  // R1: no demo runs fill real history
})
const filteredRuns = computed(() => displayRuns.value.filter(r =>
  [r.id, r.model, r.fund, r.type, r.state].join(' ').toLowerCase().includes(historySearch.value.toLowerCase())))
const historySourceLabel = computed(() => quantEnabled.value && apiJobs.value.length
  ? 'REAL API · quant_jobs · LEGACY_UNVERIFIED' : '无归档记录')
const historyNote = computed(() => '历史任务均为 LEGACY_UNVERIFIED 归档元数据，不代表当前研究可用；正式研究 BLOCKED。')
const historyDetailHint = computed(() => quantEnabled.value ? '可通过任务详情 API 查询。' : '量化未启用，暂无真实任务详情。')

const filteredValidation = computed(() => validationFilter.value === '全部'
  ? displayValidation.value : displayValidation.value.filter(x => x.state === validationFilter.value))
const validationPendingSteps = computed(() => validationJobs.value.length
  ? 0 : 0)  // R1: no re-scoring queue while blocked
const validationSourceLabel = computed(() => 'LEGACY_UNVERIFIED 归档 · FORMAL_RESEARCH BLOCKED')

// --- fund hero -------------------------------------------------------------
const fundAvatar = computed(() => selectedRealFund.value?.name?.slice(0, 1) ?? '—')
const fundProfileKicker = computed(() => selectedRealFund.value ? 'FUND PROFILE · REAL API' : 'FUND PROFILE · EMPTY')
const fundHeroName = computed(() => selectedRealFund.value?.name ?? '暂无基金档案')
const fundHeroCode = computed(() => selectedRealFund.value?.code ?? '—')
const fundHeroNote = computed(() => selectedRealFund.value
  ? navStats.value?.points ? `基金概况与 KPI 来自真实接口（${navStats.value.points} 点净值，${navStats.value.nav_basis === 'total_return' ? '累计净值口径' : '单位净值口径'}）。` : '基金概况来自真实基金档案接口；暂无净值历史，KPI 显示空状态。'
  : '暂无真实基金档案；不以演示基金填充。')
const fundHeroTag = computed(() => selectedRealFund.value ? '真实档案' : '无数据')
const fundHeroTagClass = computed(() => selectedRealFund.value ? 'tag-green' : 'tag-warn')
const fundShareLabel = computed(() => selectedRealFund.value
  ? `份额类别：${selectedRealFund.value.share_class}` : '份额类别：—')
const latestNavValue = computed(() => latestQuote.value?.value ?? '—')
const latestNavLabel = computed(() => latestQuote.value ? '真实 API · 本机导入' : '暂无净值')
const latestNavDate = computed(() => latestQuote.value?.date ?? '非实时')

// --- shell status labels ----------------------------------------------------
const systemTitle = computed(() => quantEnabled.value ? '量化接口已启用' : '本地演示模式')
const systemSub = computed(() => quantEnabled.value
  ? '只读接口已连接 · 不触发生产任务' : 'QUANT_ENABLED=false · 未连接生产任务调度')
const apiState = computed(() => quantEnabled.value === null ? 'CHECKING' : quantEnabled.value ? 'CONNECTED' : 'OFFLINE')
const isQuant2Page = computed(() => ['datacenter', 'screener', 'factors', 'newscenter', 'allocation', 'simulation', 'minutemonitor', 'recommendation', 'simledger'].includes(activePage.value))
const demoPill = computed(() => isQuant2Page.value ? 'QUANT2 · REAL API'
  : quantEnabled.value ? (hasRealChart.value ? 'REAL API' : 'REAL API · NO NAV DATA') : (hasRealChart.value ? 'REAL NAV · QUANT OFF' : 'DEMO DATA'))
const noticeText = computed(() => formalBlocked.value && !isQuant2Page.value
  ? 'FORMAL_RESEARCH BLOCKED：历史任务/预测/评价均为 LEGACY_UNVERIFIED 归档，不作当前基金或模型正式评价；原始净值与基金档案浏览可用。'
  : isQuant2Page.value
  ? '本页为 Quant Lab 2.0（QUANT2_ENABLED 独立开关）：数据来自真实 API 持久化结果，未启用时明确显示未启用状态，不展示演示数据。'
  : quantEnabled.value
  ? '量化只读接口已连接；净值与预测曲线为真实落库数据，无数据处显示空状态。新建预测按钮不会触发真实任务。'
  : '量化功能未启用（QUANT_ENABLED=false）：基金净值 KPI/曲线仍为真实导入数据，正式预测已阻断，历史为 LEGACY_UNVERIFIED 归档。')

const currentMeta = computed(() => pageMeta[activePage.value])

let toastTimer: number | undefined
function notify(message: string) {
  toast.value = message
  window.clearTimeout(toastTimer)
  toastTimer = window.setTimeout(() => toast.value = '', 2600)
}
function changePage(id: QuantPage) {
  activePage.value = id
  hoveredPoint.value = null
  if (location.hash !== `#/quant/${id}`) location.hash = `#/quant/${id}`
}
function onHashChange() {
  if (location.hash.startsWith('#/quant')) activePage.value = pageFromHash()
}
async function refreshDemo() {
  await loadQuant(); await loadLatestQuote()
  notify(quantEnabled.value
    ? '已刷新真实只读 API 数据（未触发任何量化任务）。'
    : '量化未启用（QUANT_ENABLED=false）：已刷新本地演示状态，未连接生产任务。')
}
function createForecast() {
  notify('FORMAL_RESEARCH BLOCKED：未提交预测任务，未产生正式研究结果。')
}
function exportRows() {
  const csv = ['任务编号,模型,基金,类型,时间,状态', ...filteredRuns.value.map(r => [r.id, r.model, r.fund, r.type, r.date, r.state].join(','))].join('\n')
  const blob = new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = quantEnabled.value && apiJobs.value.length ? 'quant-lab-research-history.csv' : 'quant-lab-research-history-demo.csv'
  a.click()
  URL.revokeObjectURL(url)
  notify(quantEnabled.value && apiJobs.value.length ? '已导出当前筛选的真实记录。' : '已导出当前筛选的演示记录。')
}
function onChartMove(event: MouseEvent) {
  const rect = (event.currentTarget as HTMLElement).getBoundingClientRect()
  const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width))
  hoveredPoint.value = {
    x: Math.round(ratio * 100),
    label: formalBlocked.value ? '历史净值区间 · 正式预测已阻断'
      : ratio < 0.69 ? '历史净值区间' : `预测第 ${Math.max(1, Math.round((ratio - 0.69) / 0.31 * Number(horizon.value)))} 步`,
    value: formalBlocked.value ? 'LEGACY_UNVERIFIED 归档不渲染'
      : ratio < 0.69 ? '历史样本示意' : '预测分位示意',
  }
}

onMounted(() => { window.addEventListener('hashchange', onHashChange); void loadQuant(); void loadLatestQuote() })
onUnmounted(() => {
  window.removeEventListener('hashchange', onHashChange)
  forecastSession.invalidate() // abort in-flight forecast request
})

const ctx = reactive({
  activePage, selectedFund, selectedFundLabel, selectedModel, horizon, chartRange, historySearch,
  validationFilter, hoveredPoint, fundOptions, forecastRows, forecastSourceLabel,
  forecastChartNote, displayRuns, filteredRuns, filteredValidation, modelCards,
  historyValues, historyPath, medianPath, lowPath, highPath, bandPath, chartTitle,
  fundAvatar, fundProfileKicker, fundHeroName, fundHeroCode, fundHeroNote, fundHeroTag,
  fundHeroTagClass, fundShareLabel, latestNavValue, latestNavLabel, latestNavDate,
  systemTitle, systemSub, apiState, demoPill, noticeText, historySourceLabel,
  navStats, hasRealChart, chartAxisLabels, chartXLabels, chartLastPointY, chartNote,
  forecastMetrics, forecastStateLabel, overviewKpis, riskMetrics, displayModelCards,
  validationPendingSteps, validationSourceLabel, fmtPct, formalBlocked, researchGate,
  fundCount: computed(() => props.funds.length),
  historyNote, historyDetailHint, acceptance: ACCEPTANCE,
  quantFooterState: computed(() => quantEnabled.value ? 'READ-ONLY API CONNECTED' : 'DEMO / QUANT DISABLED'),
  mapY, changePage, notify, refreshDemo, createForecast, exportRows, onChartMove,
})
</script>

<template>
<div class="quant-lab">
<div class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-mark"><span></span><span></span><span></span></div>
        <div>
          <div class="brand-name">NORTHSTAR<span> / PFM</span></div>
          <div class="brand-sub">PRIVATE FUND MANAGEMENT</div>
        </div>
      </div>

      <div class="workspace-switch">
        <div class="workspace-icon">Q</div>
        <div class="workspace-copy">
          <strong>Quant Lab</strong>
          <span>研究工作空间</span>
        </div>
        <span class="chevron">⌄</span>
      </div>

      <nav class="nav">
        <section v-for="group in navGroups" :key="group.label" class="nav-group">
          <div class="nav-label">{{ group.label }}</div>
          <button
            v-for="item in group.items"
            :key="item.id"
            class="nav-item"
            :class="{ active: activePage === item.id }"
            @click="changePage(item.id)"
          >
            <span class="nav-icon" :class="'icon-' + item.icon">
              <svg v-if="item.icon === 'grid'" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></svg>
              <svg v-else-if="item.icon === 'chart'" viewBox="0 0 24 24"><path d="M3 18.5 8.2 13l3.7 3.2L20.8 6"/><path d="M15.5 6h5.3v5.3"/></svg>
              <svg v-else-if="item.icon === 'layers'" viewBox="0 0 24 24"><path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 12 9 5 9-5M3 16l9 5 9-5"/></svg>
              <svg v-else-if="item.icon === 'shield'" viewBox="0 0 24 24"><path d="M12 3 20 6v5.5c0 4.8-3.4 8-8 9.5-4.6-1.5-8-4.7-8-9.5V6l8-3Z"/><path d="m8.5 12 2.2 2.2 4.8-5"/></svg>
              <svg v-else-if="item.icon === 'cpu'" viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4"/></svg>
              <svg v-else-if="item.icon === 'check'" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="m8 12 2.5 2.5L16.5 9"/></svg>
              <svg v-else viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/></svg>
            </span>
            <span>{{ item.label }}</span>
            <span v-if="item.id === 'validation'" class="nav-count">2</span>
          </button>
        </section>
      </nav>

      <div class="sidebar-bottom">
        <div class="system-card">
          <div class="system-card-head"><span class="pulse-dot"></span>研究环境</div>
          <div class="system-card-title">{{ ctx.systemTitle }}</div>
          <div class="system-card-sub">{{ ctx.systemSub }}</div>
          <div class="system-progress"><span></span></div>
          <div class="system-card-foot"><span>API CONNECTION</span><b>{{ ctx.apiState }}</b></div>
        </div>
        <button class="sidebar-link" @click="notify('设置页面将在正式集成阶段接入。')">
          <span>⚙</span> 工作空间设置 <span class="side-arrow">↗</span>
        </button>
        <div class="user-row">
          <div class="avatar">PF</div>
          <div class="user-info"><strong>{{ username || '基金研究员' }}</strong><span>Personal Workspace</span></div>
          <span class="more">···</span>
        </div>
      </div>
    </aside>

    <main class="main-area">
      <header class="topbar">
        <div class="breadcrumbs"><span>WORKSPACE</span><i>/</i><strong>QUANT LAB</strong></div>
        <div class="topbar-right">
          <div class="demo-pill"><span></span> {{ ctx.demoPill }}</div>
          <button class="icon-button" title="刷新演示状态" @click="refreshDemo">
            <svg viewBox="0 0 24 24"><path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.6 9a7 7 0 0 1 11.8-2L20 12M4 12l2.6 5a7 7 0 0 0 11.8-2"/></svg>
          </button>
          <button class="icon-button notification" title="通知" @click="notify('目前没有新的系统通知。')">
            <svg viewBox="0 0 24 24"><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/></svg><i></i>
          </button>
          <div class="top-avatar">PF</div>
        </div>
      </header>

      <div class="page-content">
        <div class="page-heading">
          <div>
            <div class="eyebrow"><span class="eyebrow-line"></span>{{ currentMeta[1] }}</div>
            <h1>{{ currentMeta[0] }}<span class="title-dot">.</span></h1>
            <p>{{ currentMeta[2] }}</p>
          </div>
          <div class="heading-actions">
            <div class="last-updated"><span class="tiny-dot"></span><span>报告快照 · 2026.12.16</span></div>
            <button class="btn btn-quiet" @click="refreshDemo"><span class="refresh-symbol">↻</span> 刷新数据</button>
            <button v-if="activePage === 'forecast' || activePage === 'overview'" class="btn btn-primary" @click="createForecast"><span>＋</span> 新建预测</button>
          </div>
        </div>

        <div class="notice-strip">
          <span class="notice-icon">i</span>
          <span><strong>研究环境提示</strong> {{ ctx.noticeText }}</span>
          <button @click="notify('数据来源：净值/预测/任务来自真实只读 API；归档验收指标为 2026-12-16 结果；T+2 零点为保守披露假设。')">了解数据口径 <span>↗</span></button>
        </div>
        <OverviewView v-if="activePage === 'overview'" :ctx="ctx" />
        <ForecastView v-else-if="activePage === 'forecast'" :ctx="ctx" />
        <FundView v-else-if="activePage === 'fund'" :ctx="ctx" />
        <RiskView v-else-if="activePage === 'risk'" :ctx="ctx" />
        <ModelsView v-else-if="activePage === 'models'" :ctx="ctx" />
        <ValidationView v-else-if="activePage === 'validation'" :ctx="ctx" />
        <DataCenterView v-else-if="activePage === 'datacenter'" />
        <ScreenerView v-else-if="activePage === 'screener'" />
        <FactorView v-else-if="activePage === 'factors'" />
        <NewsCenterView v-else-if="activePage === 'newscenter'" />
        <AllocationView v-else-if="activePage === 'allocation'" />
        <SimulationView v-else-if="activePage === 'simulation'" />
        <MinuteMonitorView v-else-if="activePage === 'minutemonitor'" />
        <RecommendationView v-else-if="activePage === 'recommendation'" />
        <SimLedgerView v-else-if="activePage === 'simledger'" />
        <HistoryView v-else :ctx="ctx" />

        <footer class="page-footer"><span>QUANT LAB <i>·</i> PRIVATE FUND MANAGEMENT</span><span>RESEARCH ENVIRONMENT <b>●</b> {{ ctx.quantFooterState }}</span></footer>
      </div>
    </main>

    <transition name="toast"><div v-if="toast" class="toast-message"><span>✓</span>{{ toast }}</div></transition>
  </div>
</div>
</template>
