<script setup lang="ts">
// Quant Lab module shell: 1:1 port of the owner prototype layout/interactions,
// integrated as a backend module. Real data comes from existing FastAPI
// read-only endpoints; when QUANT_ENABLED=false (default) the quant API
// answers 404 and the UI explicitly shows the disabled/demo state.
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { api, type Fund } from '../../api'
import { ACCEPTANCE, DEMO_FUND_OPTIONS, DEMO_HISTORY_VALUES, DEMO_MEDIAN_VALUES,
  DEMO_RUN_ROWS, modelCards, navGroups, pageMeta, validationRows,
  type QuantPage, type RunRow } from './data'
import OverviewView from './views/OverviewView.vue'
import ForecastView from './views/ForecastView.vue'
import FundView from './views/FundView.vue'
import RiskView from './views/RiskView.vue'
import ModelsView from './views/ModelsView.vue'
import ValidationView from './views/ValidationView.vue'
import HistoryView from './views/HistoryView.vue'
import './quant.css'

const props = defineProps<{ funds: Fund[]; username?: string }>()

const PAGES: QuantPage[] = ['overview', 'forecast', 'fund', 'risk', 'models', 'validation', 'history']
function pageFromHash(): QuantPage {
  const m = location.hash.match(/^#\/quant\/(\w+)/)
  return m && PAGES.includes(m[1] as QuantPage) ? (m[1] as QuantPage) : 'overview'
}
const activePage = ref<QuantPage>(pageFromHash())
const selectedFund = ref(props.funds[0]?.id ?? 'demo:1')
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

const selectedFundLabel = computed(() => fundOptions.value.find(o => o.value === selectedFund.value)?.label ?? selectedFund.value)
const fundOptions = computed(() => props.funds.length
  ? props.funds.map(f => ({ value: f.id, label: `${f.name} · ${f.code} ${f.share_class}` }))
  : DEMO_FUND_OPTIONS)
const selectedRealFund = computed(() => props.funds.find(f => f.id === selectedFund.value) ?? null)

async function loadQuant() {
  try {
    apiModels.value = await api<any[]>('/quant/models')
    quantEnabled.value = true
  } catch {
    quantEnabled.value = false
    apiModels.value = []; apiJobs.value = []; apiForecasts.value = []; apiForecastJob.value = null
    return
  }
  try { apiJobs.value = await api<any[]>('/quant/jobs') } catch { apiJobs.value = [] }
  await loadForecasts()
}
async function loadForecasts() {
  if (!quantEnabled.value || !selectedRealFund.value) { apiForecasts.value = []; apiForecastJob.value = null; return }
  try {
    const r = await api<{ job: any; forecasts: any[] }>(`/funds/${selectedRealFund.value.id}/forecasts`)
    apiForecastJob.value = r.job; apiForecasts.value = r.forecasts ?? []
  } catch { apiForecasts.value = []; apiForecastJob.value = null }
}
async function loadLatestQuote() {
  latestQuote.value = null
  const fund = selectedRealFund.value
  if (!fund) return
  try {
    const rows = await api<any[]>('/daily-quotes')
    const mine = rows.filter(q => q.market === fund.market && q.code === fund.code
      && q.share_class === fund.share_class && q.kind === 'nav')
    if (mine.length) latestQuote.value = { date: mine[0].date, value: mine[0].value }
  } catch { /* keep demo-labelled empty state */ }
}
watch(selectedFund, () => { void loadForecasts(); void loadLatestQuote() })
watch(() => props.funds, funds => {
  if (funds.length && !funds.some(f => f.id === selectedFund.value)) selectedFund.value = funds[0].id
})

// --- chart geometry (prototype demo series, labelled 示意) -----------------
const historyValues = DEMO_HISTORY_VALUES
const medianValues = DEMO_MEDIAN_VALUES
const lowValues = medianValues.map((v, i) => v - (9 + (i % 4) * 1.2))
const highValues = medianValues.map((v, i) => v + (7 + (i % 3) * 1.1))
function mapY(v: number) { return 232 - v * 2.15 }
function makeLine(values: number[], startX: number, endX: number) {
  const step = (endX - startX) / (values.length - 1)
  return values.map((v, i) => `${i === 0 ? 'M' : 'L'} ${(startX + i * step).toFixed(1)} ${mapY(v).toFixed(1)}`).join(' ')
}
const historyPath = computed(() => makeLine(historyValues, 28, 618))
const medianPath = computed(() => makeLine([historyValues.at(-1)!, ...medianValues], 618, 872))
const lowPath = computed(() => makeLine([historyValues.at(-1)! - 8, ...lowValues], 618, 872))
const highPath = computed(() => makeLine([historyValues.at(-1)! + 7, ...highValues], 618, 872))
const bandPath = computed(() => {
  const up = [historyValues.at(-1)! + 7, ...highValues]
  const down = [historyValues.at(-1)! - 8, ...lowValues]
  const step = (872 - 618) / (up.length - 1)
  const a = up.map((v, i) => `${i === 0 ? 'M' : 'L'} ${(618 + i * step).toFixed(1)} ${mapY(v).toFixed(1)}`)
  const b = down.map((v, i) => `L ${(618 + i * step).toFixed(1)} ${mapY(v).toFixed(1)}`).reverse()
  return [...a, ...b, 'Z'].join(' ')
})
const chartTitle = computed(() => chartRange.value === '1M' ? '近 1 个月' : chartRange.value === '6M' ? '近 6 个月' : '近 3 个月')

// --- forecast rows: real API when available, else labelled demo -----------
const hasRealForecasts = computed(() => quantEnabled.value === true && apiForecasts.value.length > 0)
const forecastRows = computed(() => {
  if (hasRealForecasts.value) {
    return apiForecasts.value.slice(0, Number(horizon.value)).map((r: any) => ({
      step: r.step, date: r.target_date ?? '待披露',
      q10: r.q10 ?? '—', q50: r.q50 ?? r.point_value ?? '—', q90: r.q90 ?? '—', status: '待验证',
    }))
  }
  return Array.from({ length: Number(horizon.value) }, (_, i) => {
    const base = 1.2568 * (1 + (medianValues[Math.min(i, medianValues.length - 1)] - 85) / 1200)
    const spread = 0.006 + i * 0.00065
    return { step: i + 1, date: `2026-12-${String(16 + i).padStart(2, '0')}`,
      q10: (base - spread).toFixed(4), q50: base.toFixed(4), q90: (base + spread * 0.9).toFixed(4), status: '待验证' }
  })
})
const forecastSourceLabel = computed(() => hasRealForecasts.value
  ? `真实 API · job ${String(apiForecastJob.value?.id ?? '').slice(0, 8)}`
  : quantEnabled.value ? '暂无真实预测 · 数值为演示占位' : '量化未启用 · 数值为演示占位')
const forecastChartNote = computed(() => hasRealForecasts.value
  ? '预测明细表为真实 API 数据；走势图仍为视觉示意。'
  : '接入真实预测后，明细表将显示对应 job 的真实 q10 / q50 / q90 数据。')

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
      const [state, cls] = STATE_LABEL[j.status] ?? [j.status, 'tag-warn']
      return { id: String(j.id).slice(0, 8), model: MODEL_LABEL[j.model_key] ?? j.model_key,
        fund: fund ? `${fund.name} · ${fund.code}` : j.fund_id,
        type: j.job_type === 'backtest' ? 'Walk-forward' : '预测任务',
        date: String(j.created_at ?? '').slice(0, 16).replace('T', ' '), state, cls,
        detail: `${j.horizon} 步 · ${j.snapshot_points} 点快照` }
    })
  }
  return DEMO_RUN_ROWS
})
const filteredRuns = computed(() => displayRuns.value.filter(r =>
  [r.id, r.model, r.fund, r.type, r.state].join(' ').toLowerCase().includes(historySearch.value.toLowerCase())))
const historySourceLabel = computed(() => quantEnabled.value && apiJobs.value.length
  ? 'REAL API · quant_jobs' : 'LOCAL DEMO SNAPSHOT')
const historyNote = computed(() => quantEnabled.value && apiJobs.value.length
  ? '当前列表来自真实 API（quant_jobs，按所有者隔离）。'
  : '当前列表为原型演示记录。量化启用后将从 quant_jobs 查询，并按权限隔离基金数据。')
const historyDetailHint = computed(() => quantEnabled.value ? '可通过任务详情 API 查询。' : '量化未启用，暂无真实任务详情。')

const filteredValidation = computed(() => validationFilter.value === '全部'
  ? validationRows : validationRows.filter(x => x.state === validationFilter.value))

// --- fund hero -------------------------------------------------------------
const fundAvatar = computed(() => selectedRealFund.value?.name?.slice(0, 1) ?? '星')
const fundProfileKicker = computed(() => selectedRealFund.value ? 'FUND PROFILE · REAL API' : 'FUND PROFILE · DEMO')
const fundHeroName = computed(() => selectedRealFund.value?.name ?? '星河成长精选')
const fundHeroCode = computed(() => selectedRealFund.value?.code ?? 'DEMO-001')
const fundHeroNote = computed(() => selectedRealFund.value
  ? '基金概况来自真实基金档案接口；部分 KPI 仍为视觉占位并已标注。'
  : '基金概况为原型展示数据，正式版从基金档案接口读取。')
const fundHeroTag = computed(() => selectedRealFund.value ? '真实档案' : '演示数据')
const fundHeroTagClass = computed(() => selectedRealFund.value ? 'tag-green' : 'tag-warn')
const fundShareLabel = computed(() => selectedRealFund.value
  ? `份额类别：${selectedRealFund.value.share_class}` : '份额类别：A（示意）')
const latestNavValue = computed(() => latestQuote.value?.value ?? '1.2568')
const latestNavLabel = computed(() => latestQuote.value ? '真实 API · 本机导入' : '示意值')
const latestNavDate = computed(() => latestQuote.value?.date ?? '非实时')

// --- shell status labels ----------------------------------------------------
const systemTitle = computed(() => quantEnabled.value ? '量化接口已启用' : '本地演示模式')
const systemSub = computed(() => quantEnabled.value
  ? '只读接口已连接 · 不触发生产任务' : 'QUANT_ENABLED=false · 未连接生产任务调度')
const apiState = computed(() => quantEnabled.value === null ? 'CHECKING' : quantEnabled.value ? 'CONNECTED' : 'OFFLINE')
const demoPill = computed(() => quantEnabled.value ? 'REAL API + DEMO CHART' : 'DEMO DATA')
const noticeText = computed(() => quantEnabled.value
  ? '量化只读接口已连接；图表曲线仍为视觉示意，模型验收指标来自 2026-12-16 已归档报告。新建预测按钮不会触发真实任务。'
  : '量化功能未启用（QUANT_ENABLED=false），当前为演示状态：图表为视觉示意，模型验收指标来自 2026-12-16 已归档报告，不代表实时推理结果。')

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
  notify('演示提示：预测任务未提交真实模型，也未产生生产任务。')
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
    label: ratio < 0.69 ? '历史净值区间' : `预测第 ${Math.max(1, Math.round((ratio - 0.69) / 0.31 * Number(horizon.value)))} 步`,
    value: ratio < 0.69 ? '历史样本示意' : '预测分位示意',
  }
}

onMounted(() => { window.addEventListener('hashchange', onHashChange); void loadQuant(); void loadLatestQuote() })
onUnmounted(() => window.removeEventListener('hashchange', onHashChange))

const ctx = reactive({
  activePage, selectedFund, selectedFundLabel, selectedModel, horizon, chartRange, historySearch,
  validationFilter, hoveredPoint, fundOptions, forecastRows, forecastSourceLabel,
  forecastChartNote, displayRuns, filteredRuns, filteredValidation, modelCards,
  historyValues, historyPath, medianPath, lowPath, highPath, bandPath, chartTitle,
  fundAvatar, fundProfileKicker, fundHeroName, fundHeroCode, fundHeroNote, fundHeroTag,
  fundHeroTagClass, fundShareLabel, latestNavValue, latestNavLabel, latestNavDate,
  systemTitle, systemSub, apiState, demoPill, noticeText, historySourceLabel,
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
          <button @click="notify('数据来源：验收指标为 2026-12-16 已归档真实结果；图表曲线为视觉示意；T+2 零点为保守披露假设。')">了解数据口径 <span>↗</span></button>
        </div>
        <OverviewView v-if="activePage === 'overview'" :ctx="ctx" />
        <ForecastView v-else-if="activePage === 'forecast'" :ctx="ctx" />
        <FundView v-else-if="activePage === 'fund'" :ctx="ctx" />
        <RiskView v-else-if="activePage === 'risk'" :ctx="ctx" />
        <ModelsView v-else-if="activePage === 'models'" :ctx="ctx" />
        <ValidationView v-else-if="activePage === 'validation'" :ctx="ctx" />
        <HistoryView v-else :ctx="ctx" />

        <footer class="page-footer"><span>QUANT LAB <i>·</i> PRIVATE FUND MANAGEMENT</span><span>RESEARCH ENVIRONMENT <b>●</b> {{ ctx.quantFooterState }}</span></footer>
      </div>
    </main>

    <transition name="toast"><div v-if="toast" class="toast-message"><span>✓</span>{{ toast }}</div></transition>
  </div>
</div>
</template>
