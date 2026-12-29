<script setup lang="ts">
// Product-layer real-NAV screening (EXPERIMENTAL_UNVERIFIED).
// Flow: filter -> detail chart -> basket -> allocation / equal-
// weight simulation, all over stored quant2_fund_nav rows via
// /quant2/product/nav/*. Descriptive metrics + transparent
// peer-percentile score only; FORMAL_RESEARCH stays BLOCKED,
// available_at UNKNOWN (non-PIT), recommendation is NO_ACTION.
// Empty/insufficient data renders honestly, never demo rows.
import { computed, onMounted, ref, watch } from 'vue'
import { api } from '../../../api'
import { classifyError, fmtMoney, fmtNum, fmtPct } from '../product'
import ProductMeta from './ProductMeta.vue'

const state = ref<'checking' | 'master-disabled' | 'disabled' | 'ready' | 'error'>('checking')
const message = ref('')
const coverage = ref<any>(null)
const result = ref<any>(null)
const busy = ref(false)
const category = ref('')
const query = ref('')
const minSamples = ref(252)
const sort = ref('score')
const pageSize = ref(20)
const offset = ref(0)
// Advanced descriptive filters; '' = not applied. Percent inputs
// are entered as percent points (20 = 20%) and converted here.
const minScore = ref('')
const maxVolPct = ref('')
const maxDdPct = ref('')
const minRet1yPct = ref('')
const maxFeePct = ref('')
const maxStaleDays = ref('')

const categories = computed<any[]>(() => coverage.value?.categories ?? [])
const pageInfo = computed(() => {
  const total = result.value?.total ?? 0
  const from = total ? offset.value + 1 : 0
  const to = Math.min(total, offset.value + (result.value?.items?.length ?? 0))
  return { total, from, to, page: result.value?.page ?? 1, pages: result.value?.pages ?? 0 }
})

function buildParams() {
  const p = new URLSearchParams({
    category: category.value, q: query.value.trim(),
    min_samples: String(minSamples.value), sort: sort.value,
    limit: String(pageSize.value), offset: String(offset.value),
  })
  const pct = (v: string) => v === '' ? null : Number(v) / 100
  const put = (k: string, v: number | null) => { if (v !== null && Number.isFinite(v)) p.set(k, String(v)) }
  put('min_score', minScore.value === '' ? null : Number(minScore.value))
  put('max_volatility', pct(maxVolPct.value))
  put('max_drawdown', pct(maxDdPct.value))
  put('min_return_1y', pct(minRet1yPct.value))
  put('max_fee_pct', maxFeePct.value === '' ? null : Number(maxFeePct.value))
  put('max_stale_days', maxStaleDays.value === '' ? null : Number(maxStaleDays.value))
  return p
}

async function loadCoverage() {
  try {
    const r = await api<any>('/quant2/product/nav/coverage')
    coverage.value = r.coverage
    state.value = 'ready'
    await loadFunds()
  } catch (e: any) {
    const c = classifyError(e)
    if (e?.status === 404) state.value = 'master-disabled'
    else if (c.kind === 'disabled') { state.value = 'disabled'; message.value = c.message }
    else { state.value = 'error'; message.value = c.message }
  }
}
let loadSeq = 0
async function loadFunds(resetPage = false) {
  if (resetPage) offset.value = 0
  const seq = ++loadSeq
  busy.value = true; message.value = ''
  try {
    const r = await api<any>(`/quant2/product/nav/funds?${buildParams()}`)
    if (seq !== loadSeq) return // stale response, a newer load owns the table
    result.value = r
    // Page past the end (filters narrowed): step back once.
    if (!result.value.items?.length && result.value.total > 0 && offset.value > 0) {
      offset.value = Math.max(0, (result.value.pages - 1) * pageSize.value)
      const r2 = await api<any>(`/quant2/product/nav/funds?${buildParams()}`)
      if (seq !== loadSeq) return
      result.value = r2
    }
  } catch (e: any) {
    if (seq !== loadSeq) return
    // Keep the previous table visible; show the failure + retry.
    message.value = `${classifyError(e).message}（下方为上一次成功结果，未刷新。）`
  }
  if (seq === loadSeq) busy.value = false
}
function prevPage() { if (offset.value > 0) { offset.value -= pageSize.value; loadFunds() } }
function nextPage() { if (result.value?.has_more) { offset.value += pageSize.value; loadFunds() } }
function resetFilters() {
  category.value = ''; query.value = ''; minSamples.value = 252; sort.value = 'score'
  minScore.value = ''; maxVolPct.value = ''; maxDdPct.value = ''
  minRet1yPct.value = ''; maxFeePct.value = ''; maxStaleDays.value = ''
  loadFunds(true)
}
function preset(name: string) {
  resetFiltersSilent()
  if (name === 'lowvol') { maxVolPct.value = '10'; maxDdPct.value = '15'; sort.value = 'volatility' }
  if (name === 'balanced') { minScore.value = '60'; maxDdPct.value = '25'; maxStaleDays.value = '10' }
  if (name === 'long') { minSamples.value = 750; sort.value = 'samples' }
  if (name === 'cheap') { maxFeePct.value = '0.6'; sort.value = 'fee' }
  loadFunds(true)
}
function resetFiltersSilent() {
  category.value = ''; query.value = ''; minSamples.value = 252; sort.value = 'score'
  minScore.value = ''; maxVolPct.value = ''; maxDdPct.value = ''
  minRet1yPct.value = ''; maxFeePct.value = ''; maxStaleDays.value = ''
}

// --- Fund detail + chart -------------------------------------------
const detail = ref<any>(null)
const detailBusy = ref(false)
const detailError = ref('')
const chartRange = ref<'3M' | '6M' | '1Y' | '3Y' | 'ALL'>('1Y')
async function openDetail(code: string) {
  detailBusy.value = true; detailError.value = ''
  try {
    detail.value = await api<any>(`/quant2/product/nav/funds/${code}?series_limit=30`)
  } catch (e: any) {
    // Keep the previous detail visible under the error banner.
    detailError.value = `${classifyError(e).message}${detail.value ? '（下方为上一次成功详情，未刷新。）' : ''}`
  }
  detailBusy.value = false
}
const chartPoints = computed<any[]>(() => {
  const all: any[] = detail.value?.chart ?? []
  if (!all.length || chartRange.value === 'ALL') return all
  const days = { '3M': 92, '6M': 183, '1Y': 366, '3Y': 1096 }[chartRange.value]
  const last = new Date(all[all.length - 1].date).getTime()
  const cut = last - days * 86400000
  const pts = all.filter(p => new Date(p.date).getTime() >= cut)
  return pts.length >= 2 ? pts : all.slice(-2)
})
function linePath(key: string, top: number, height: number, floor?: number) {
  const pts = chartPoints.value
  if (pts.length < 2) return ''
  const vals = pts.map(p => Number(p[key]))
  const min = floor !== undefined ? Math.min(floor, ...vals) : Math.min(...vals)
  const max = floor !== undefined ? 0 : Math.max(...vals)
  const span = max - min || 1
  return pts.map((p, i) =>
    `${i === 0 ? 'M' : 'L'}${(i / (pts.length - 1) * 860 + 20).toFixed(1)},${(top + (1 - (Number(p[key]) - min) / span) * height).toFixed(1)}`).join(' ')
}
// --- Single-fund on-demand viewing (data on demand) ------------------
// For a fund not yet in the stored pool: one explicit click fetches
// ONE fund via the existing AKShare path, in memory only (never
// stored, never scored, cannot enter the basket). Gated by its own
// default-off switch quant2_product_nav_ondemand_enabled; when off
// the server answers 403 DISABLED and we say so, no demo curve.
const ondemandCode = ref('')
const ondemandBusy = ref(false)
const ondemandMessage = ref('')
async function openOndemand(codeArg?: string) {
  const code = (codeArg ?? ondemandCode.value).trim()
  if (!/^\d{6}$/.test(code)) { ondemandMessage.value = '请输入 6 位基金代码。'; return }
  ondemandBusy.value = true; ondemandMessage.value = ''
  try {
    const r = await api<any>(`/quant2/product/nav/ondemand/${code}`, {
      method: 'POST', body: JSON.stringify({ series_limit: 30 }),
    })
    detail.value = { ...r, ondemand: true }
    detailError.value = ''
    if (r.status === 'INSUFFICIENT_SAMPLE') {
      ondemandMessage.value = '上游返回净值点不足 2 个，指标为空（INSUFFICIENT_SAMPLE），不补演示数据。'
    }
  } catch (e: any) {
    const d = e?.detail
    if (e?.status === 403 && d?.status === 'DISABLED') {
      ondemandMessage.value = `DISABLED：按需查看开关 ${d.switch ?? ''} 未开启（默认关，开启需所有者批准部署）。未发起上游请求。`
    } else if (e?.status === 404) {
      ondemandMessage.value = '该代码不在基金档案中（NOT_IN_DATA_CENTER），未发起上游请求。'
    } else if (e?.status === 429) {
      ondemandMessage.value = `请求过于频繁（${d?.reason ?? 'rate_limited'}）${d?.retry_after_seconds ? `，约 ${d.retry_after_seconds} 秒后可重试` : '，稍后再试'}。`
    } else if (d?.status === 'UPSTREAM_HTML_OR_NO_NAV_PAGE_UNRESOLVED') {
      ondemandMessage.value = '上游返回 HTML 页面，无法区分站点 WAF 拦截与该基金无净值页（货币型/后端收费份额常见）；未落库，稍后重试。这不表示基金不存在。'
    } else if (d?.status === 'NO_NAV_DATA_UPSTREAM') {
      ondemandMessage.value = '上游返回空净值序列（NO_NAV_DATA_UPSTREAM），不展示演示曲线。'
    } else {
      ondemandMessage.value = `按需查看失败：${d?.reason ?? classifyError(e).message}（未落库，可稍后重试。）`
    }
  }
  ondemandBusy.value = false
}
const navPath = computed(() => linePath('value', 10, 130))
const ddPath = computed(() => linePath('drawdown', 165, 70, -0.01))
const chartStats = computed(() => {
  const pts = chartPoints.value
  if (pts.length < 2) return null
  const first = pts[0], last = pts[pts.length - 1]
  return {
    from: first.date, to: last.date,
    change: first.value ? last.value / first.value - 1 : null,
    minDd: Math.min(...pts.map(p => p.drawdown ?? 0)),
  }
})

// --- Basket -> allocation / equal-weight simulation ----------------
const basket = ref<any[]>([])
const basketAmount = ref('100000')
const basketRisk = ref('balanced')
const basketBusy = ref('')
const basketMessage = ref('')
const allocResult = ref<any>(null)
const simResult = ref<any>(null)
function inBasket(code: string) { return basket.value.some(f => f.fund_code === code) }
function invalidateBasketResults() {
  // Basket changed: previous allocation/simulation results no
  // longer describe this basket and must not linger as current.
  allocResult.value = null; simResult.value = null
}
function clearBasket() { basket.value = []; invalidateBasketResults() }
function toggleBasket(f: any) {
  invalidateBasketResults()
  if (inBasket(f.fund_code)) basket.value = basket.value.filter(x => x.fund_code !== f.fund_code)
  else if (basket.value.length >= 10) basketMessage.value = '自选篮最多 10 只，先移除一只再添加。'
  else { basket.value = [...basket.value, f]; basketMessage.value = '' }
}
function validAmount(): boolean {
  if (!basket.value.length) { basketMessage.value = '自选篮为空：先在筛选表勾选基金。'; return false }
  if (!Number.isFinite(Number(basketAmount.value)) || Number(basketAmount.value) <= 0) {
    basketMessage.value = '金额必须为正数。'; return false
  }
  return true
}
async function basketAllocation() {
  if (!validAmount()) return
  basketBusy.value = 'alloc'; basketMessage.value = ''; allocResult.value = null
  try {
    allocResult.value = await api<any>('/quant2/product/nav/allocation', {
      method: 'POST',
      body: JSON.stringify({
        amount: basketAmount.value, horizon_days: 365,
        risk_profile: basketRisk.value, max_funds: basket.value.length,
        cash_reserve_ratio: 0.05, min_samples: 60, max_stale_days: 3650,
        fund_codes: basket.value.map(f => f.fund_code),
      }),
    })
  } catch (e: any) { basketMessage.value = classifyError(e).message }
  basketBusy.value = ''
}
async function basketSimulation() {
  if (!validAmount()) return
  basketBusy.value = 'sim'; basketMessage.value = ''; simResult.value = null
  const cash = 0.05
  const w = (1 - cash) / basket.value.length
  try {
    simResult.value = await api<any>('/quant2/product/nav/simulation', {
      method: 'POST',
      body: JSON.stringify({
        positions: basket.value.map(f => ({ fund_code: f.fund_code, weight: w })),
        cash_weight: cash, horizons: [30, 90, 180, 365],
        n_paths: 2000, amount: basketAmount.value,
      }),
    })
  } catch (e: any) { basketMessage.value = classifyError(e).message }
  basketBusy.value = ''
}
const simRows = computed(() =>
  Object.entries(simResult.value?.horizons ?? {})
    .map(([h, v]: [string, any]) => ({ horizon: Number(h), ...v }))
    .sort((a, b) => a.horizon - b.horizon))

watch([basketAmount, basketRisk], () => invalidateBasketResults())
watch(pageSize, () => { offset.value = 0 })
onMounted(loadCoverage)
</script>

<template>
  <section class="panel nav-screening">
    <h3>真实净值筛选（产品层 · EXPERIMENTAL_UNVERIFIED）</h3>
    <p class="note">
      基于已入库真实净值（quant2_fund_nav）的描述性指标与同类百分位实验评分；
      评分未验证、非收益预测、非投资建议，操作计划恒 NO_ACTION。available_at=UNKNOWN（非 PIT），
      正式研究门禁 FORMAL_RESEARCH 保持 BLOCKED；无净值/样本不足基金不进表、不填充演示数据。
      流程：筛选 → 点「详情」看净值/回撤图 → 勾选进自选篮 → 一键配置或等权模拟。
    </p>
    <div v-if="state === 'checking'" class="note">正在检查真实净值产品服务…</div>
    <div v-else-if="state === 'master-disabled'" class="banner disabled">
      <b>DISABLED</b>：QUANT2_ENABLED=false（默认），产品接口返回 404。此处不展示演示筛选。
    </div>
    <div v-else-if="state === 'disabled'" class="banner disabled">
      <b>DISABLED</b>：{{ message }}（quant2_product_nav_enabled 默认关，开启需所有者批准部署。）
    </div>
    <div v-else-if="state === 'error'" class="banner error">{{ message }} <button @click="loadCoverage">重试</button></div>
    <template v-else>
      <div v-if="coverage" class="kpis">
        <div><span>基金档案</span><b>{{ coverage.total_funds }}</b></div>
        <div><span>有真实净值</span><b>{{ coverage.funds_with_nav }}<span class="sub">覆盖 {{ fmtPct(coverage.coverage_pct, 1) }}</span></b></div>
        <div><span>样本≥252</span><b>{{ coverage.funds_with_252_samples ?? '—' }}</b></div>
        <div><span>净值行数</span><b>{{ coverage.nav_rows }}</b></div>
        <div><span>最新净值日</span><b>{{ coverage.latest_nav_date ?? '—' }}</b></div>
        <div><span>available_at 未知行</span><b>{{ coverage.available_at_unknown_rows }}</b></div>
      </div>

      <div class="row ondemand">
        <span class="note"><b>按需查看单只基金</b>（未同步进净值池也可看；单只实时取数、只在内存、不落库、不评分、不能进自选篮）：</span>
        <input v-model="ondemandCode" placeholder="6 位基金代码" maxlength="6" style="width:130px"
               @keyup.enter="openOndemand()" />
        <button :disabled="ondemandBusy" @click="openOndemand()">
          {{ ondemandBusy ? '取数中…' : '按需查看' }}
        </button>
        <span class="note">限频：同时 1 只、两次间隔 ≥10 秒、每日 ≤50 次；开关默认关。</span>
      </div>
      <p v-if="ondemandMessage" class="msg">{{ ondemandMessage }}</p>
      <div class="row presets">
        <span class="note">快捷预设：</span>
        <button @click="preset('lowvol')">低波动</button>
        <button @click="preset('balanced')">均衡（评分≥60）</button>
        <button @click="preset('long')">长样本</button>
        <button @click="preset('cheap')">低费率</button>
        <button @click="resetFilters">重置</button>
      </div>
      <div class="row">
        <input v-model="query" placeholder="代码/名称搜索" @keyup.enter="loadFunds(true)" />
        <select v-model="category">
          <option value="">全部类别</option>
          <option v-for="c in categories" :key="c.category" :value="c.category">
            {{ c.category }}（有净值 {{ c.funds_with_nav }} · ≥252样本 {{ c.funds_with_252_samples }}）
          </option>
        </select>
        <label>最少样本 <input v-model.number="minSamples" type="number" min="0" max="10000" style="width:80px" /></label>
        <select v-model="sort">
          <option value="score">实验评分</option>
          <option value="return_1y">近一年收益</option>
          <option value="return_3m">近三月收益</option>
          <option value="annualized_return">年化收益</option>
          <option value="sharpe">Sharpe（描述）</option>
          <option value="volatility">年化波动（低优先）</option>
          <option value="max_drawdown">最大回撤（小优先）</option>
          <option value="fee">年费率（低优先）</option>
          <option value="stale">净值新鲜度</option>
          <option value="samples">样本数</option>
        </select>
        <label>每页
          <select v-model.number="pageSize"><option :value="10">10</option><option :value="20">20</option><option :value="50">50</option></select>
        </label>
        <button :disabled="busy" @click="loadFunds(true)">{{ busy ? '计算中…' : '筛选真实净值' }}</button>
      </div>
      <div class="row filters">
        <label>评分≥<input v-model="minScore" type="number" min="0" max="100" placeholder="不限" /></label>
        <label>波动≤%<input v-model="maxVolPct" type="number" min="0" placeholder="不限" /></label>
        <label>回撤≤%<input v-model="maxDdPct" type="number" min="0" max="100" placeholder="不限" /></label>
        <label>近1年≥%<input v-model="minRet1yPct" type="number" placeholder="不限" /></label>
        <label>年费率≤%<input v-model="maxFeePct" type="number" min="0" step="0.1" placeholder="不限" /></label>
        <label>净值陈旧≤天<input v-model="maxStaleDays" type="number" min="0" placeholder="不限" /></label>
        <span class="note">指标缺失的基金不通过对应过滤（不按 0 处理）；评分在过滤前按同类百分位计算，收窄视图不改变评分基准。</span>
      </div>
      <p v-if="message" class="msg">{{ message }} <button :disabled="busy" @click="loadFunds()">重试</button></p>

      <template v-if="result">
        <ProductMeta :meta="result" :status="result.status" />
        <p class="note">
          入池 {{ result.total }} 只（全市场 {{ result.accounting?.total_funds ?? '—' }}：
          无净值 {{ result.accounting?.no_nav ?? 0 }} + 样本不足 {{ result.accounting?.below_min_samples ?? 0 }}
          + 合格池 {{ result.accounting?.eligible_pool_size ?? '—' }}；
          合格池内类别/搜索过滤 {{ result.accounting?.filtered_out ?? 0 }}、
          指标过滤 {{ result.accounting?.metric_filtered_out ?? 0 }}；
          评分基准 {{ result.accounting?.score_basis ?? '—' }}）。
          显示第 {{ pageInfo.from }}–{{ pageInfo.to }} 只 · 第 {{ pageInfo.page }}/{{ pageInfo.pages }} 页
          <button :disabled="busy || offset === 0" @click="prevPage">上一页</button>
          <button :disabled="busy || !result.has_more" @click="nextPage">下一页</button>
        </p>
        <div class="scroll"><table>
          <thead><tr>
            <th>自选</th><th>基金</th><th>类别</th><th>实验评分</th><th>近1年</th><th>年化</th>
            <th>波动</th><th>最大回撤</th><th>Sharpe（描述）</th><th>年费率</th><th>样本</th><th>最新净值</th><th>口径</th><th></th>
          </tr></thead>
          <tbody>
            <tr v-for="f in result.items" :key="f.fund_code" :class="{ picked: inBasket(f.fund_code) }">
              <td><input type="checkbox" :checked="inBasket(f.fund_code)" @change="toggleBasket(f)" /></td>
              <td>{{ f.fund_code }} {{ f.name }}<span class="sub">{{ f.company ?? '' }}</span></td>
              <td>{{ f.category }}</td>
              <td>{{ fmtNum(f.experimental_score, 1) }}<span class="sub">{{ f.score_peer_scope }}/{{ f.score_peer_count }}</span></td>
              <td>{{ fmtPct(f.return_1y) }}</td>
              <td>{{ fmtPct(f.annualized_return) }}</td>
              <td>{{ fmtPct(f.annualized_volatility) }}</td>
              <td>{{ fmtPct(f.max_drawdown) }}</td>
              <td>{{ fmtNum(f.sharpe_descriptive, 2) }}</td>
              <td>{{ f.annual_fee_pct == null ? '—' : fmtNum(f.annual_fee_pct, 2) + '%' }}</td>
              <td>{{ f.samples }}</td>
              <td>{{ f.latest_nav_date }}<span class="sub">{{ fmtNum(f.latest_unit_nav, 4) }} · 陈旧 {{ f.stale_days ?? '—' }} 天</span></td>
              <td>{{ f.nav_basis === 'accumulated_nav_total_return' ? '累计净值' : 'WARNING 单位净值' }}</td>
              <td><button :disabled="detailBusy" @click="openDetail(f.fund_code)">详情</button></td>
            </tr>
            <tr v-if="!result.items?.length">
              <td colspan="14">
                EMPTY：当前过滤下无满足要求的真实净值基金，不填充演示排名。
                <button @click="minSamples = 60; loadFunds(true)">放宽样本到 60</button>
                <button @click="resetFilters">清除全部过滤</button>
              </td>
            </tr>
          </tbody>
        </table></div>
        <p class="note">{{ result.note }}</p>
      </template>

      <section v-if="detailBusy" class="panel note">正在加载基金详情（真实净值）…</section>
      <section v-if="detailError" class="banner error">{{ detailError }}</section>
      <section v-if="detail" class="panel detail">
        <div class="row" style="justify-content:space-between">
          <h4>{{ detail.fund_code }} {{ detail.name }} <span class="status-tag">{{ detail.status }} · EXPERIMENTAL_UNVERIFIED</span></h4>
          <button @click="detail = null">关闭详情</button>
        </div>
        <template v-if="detail.status === 'NO_NAV_DATA'">
          <p class="note">NO_NAV_DATA：该基金尚无已入库真实净值（每晚批次续填中），不展示演示曲线。
            <button :disabled="ondemandBusy" @click="openOndemand(detail.fund_code)">按需查看这只（不落库）</button>
          </p>
        </template>
        <template v-else>
          <div class="kpis">
            <div><span>类别</span><b>{{ detail.category }}</b></div>
            <div><span>近1月 / 3月 / 6月 / 1年</span><b>{{ fmtPct(detail.return_1m) }} / {{ fmtPct(detail.return_3m) }} / {{ fmtPct(detail.return_6m) }} / {{ fmtPct(detail.return_1y) }}</b></div>
            <div><span>年化 / 波动</span><b>{{ fmtPct(detail.annualized_return) }} / {{ fmtPct(detail.annualized_volatility) }}</b></div>
            <div><span>最大回撤</span><b>{{ fmtPct(detail.max_drawdown) }}</b></div>
            <div><span>Sharpe / Sortino（描述）</span><b>{{ fmtNum(detail.sharpe_descriptive, 2) }} / {{ fmtNum(detail.sortino_descriptive, 2) }}</b></div>
            <div><span>样本 / 区间</span><b>{{ detail.samples }}<span class="sub">{{ detail.first_nav_date }} ~ {{ detail.latest_nav_date }}（陈旧 {{ detail.stale_days }} 天）</span></b></div>
          </div>
          <div class="row">
            <span class="note">区间：</span>
            <button v-for="r in ['3M', '6M', '1Y', '3Y', 'ALL']" :key="r"
                    :class="{ selected: chartRange === r }" @click="chartRange = r as any">{{ r === 'ALL' ? '全部' : r }}</button>
            <span v-if="chartStats" class="note">
              {{ chartStats.from }} ~ {{ chartStats.to }} · 区间变化 {{ fmtPct(chartStats.change) }} ·
              区间内最大回撤 {{ fmtPct(chartStats.minDd) }} ·
              口径 {{ detail.nav_basis === 'accumulated_nav_total_return' ? '累计净值（总回报）' : 'WARNING 单位净值（分红未调整）' }}
              <template v-if="detail.chart_downsample_step > 1">· 图表每 {{ detail.chart_downsample_step }} 点抽样（共 {{ detail.chart_total_points }} 点，已披露）</template>
            </span>
          </div>
          <svg v-if="chartPoints.length >= 2" class="detail-chart" viewBox="0 0 900 250" preserveAspectRatio="none" role="img" aria-label="真实净值与回撤图">
            <path :d="navPath" class="nav-line" />
            <line x1="20" y1="160" x2="880" y2="160" class="axis" />
            <path :d="ddPath" class="dd-line" />
          </svg>
          <p v-else class="note">净值点不足 2 个，无法绘图（不补演示点）。</p>
          <p class="note">上：净值口径值走势；下：相对历史峰值回撤。历史描述，非预测、非投资建议；available_at=UNKNOWN。<template v-if="detail.latest_nav_in_future">⚠ 最新净值日 {{ detail.latest_nav_date }} 在未来，属数据质量异常，不视为新鲜数据。</template></p>
          <p v-if="detail.ondemand" class="note">
            按需取数（来源 {{ detail.source }}，抓取时刻 {{ detail.fetched_at }}）：<b>未落库</b>、不在已入库净值池
            （库内该基金净值行 {{ detail.stored_nav_records ?? 0 }}），不给实验评分（单只无同类池），不能加入自选篮/配置/模拟。
          </p>
          <button v-if="!detail.ondemand" @click="toggleBasket(detail)">{{ inBasket(detail.fund_code) ? '移出自选篮' : '加入自选篮' }}</button>
        </template>
      </section>

      <section class="panel basket">
        <h4>自选篮（{{ basket.length }}/10）→ 配置 / 模拟</h4>
        <p v-if="!basket.length" class="note">尚未勾选基金。在上方筛选表勾选「自选」，或在详情里加入；篮子只在本页内存，不写持仓、不下单。</p>
        <div v-else class="row">
          <span v-for="f in basket" :key="f.fund_code" class="chip">
            {{ f.fund_code }} {{ f.name }} <button @click="toggleBasket(f)">×</button>
          </span>
          <button @click="clearBasket">清空</button>
        </div>
        <p class="note">篮内配置口径（已披露）：样本≥60、净值新鲜度放宽至 3650 天（你亲自选的篮子不因陈旧被整篮拒绝，被拒绝/未入选的基金会在结果里逐只列明）；单只/类别上限按篮子规模放宽，历史回撤上限不放宽。</p>
        <div class="row">
          <label>金额（元）<input v-model="basketAmount" type="number" min="0" step="0.01" style="width:120px" /></label>
          <label>风险偏好
            <select v-model="basketRisk">
              <option value="conservative">保守</option>
              <option value="balanced">均衡</option>
              <option value="aggressive">进取</option>
            </select>
          </label>
          <button :disabled="!!basketBusy" @click="basketAllocation">{{ basketBusy === 'alloc' ? '计算中…' : '篮内生成配置（实验）' }}</button>
          <button :disabled="!!basketBusy" @click="basketSimulation">{{ basketBusy === 'sim' ? '模拟中…' : '等权模拟（现金5%）' }}</button>
        </div>
        <p v-if="basketMessage" class="msg">{{ basketMessage }}</p>
        <template v-if="allocResult">
          <h5>配置结果 <span class="status-tag">{{ allocResult.status }}</span></h5>
          <div v-if="allocResult.status === 'INFEASIBLE'" class="banner infeasible">
            INFEASIBLE：篮内无可行组合，不强行产出。原因：{{ (allocResult.reasons || []).join('；') }}
            <template v-if="allocResult.rejected?.length">被拒绝：{{ allocResult.rejected.map((r: any) => `${r.fund_code}（${r.reason}）`).join('；') }}</template>
            <template v-if="allocResult.accounting?.excluded_requested?.length">篮内排除：{{ allocResult.accounting.excluded_requested.map((r: any) => `${r.fund_code}（${r.reason}）`).join('；') }}</template>
            <template v-if="allocResult.accounting?.missing_requested_codes?.length">档案缺失：{{ allocResult.accounting.missing_requested_codes.join('、') }}</template>
          </div>
          <div v-else class="scroll"><table>
            <thead><tr><th>基金</th><th>权重</th><th>金额</th><th>实验评分</th><th>历史回撤</th><th>波动</th><th>最新净值日</th><th>口径</th></tr></thead>
            <tbody>
              <tr v-for="pos in allocResult.positions" :key="pos.fund_code">
                <td>{{ pos.fund_code }} {{ pos.name }}</td><td>{{ fmtPct(pos.weight) }}</td>
                <td>{{ fmtMoney(pos.amount) }}</td><td>{{ fmtNum(pos.experimental_score, 1) }}</td>
                <td>{{ fmtPct(pos.historical_max_drawdown) }}</td><td>{{ fmtPct(pos.annualized_volatility) }}</td>
                <td>{{ pos.latest_nav_date ?? '—' }}</td>
                <td>{{ pos.nav_basis === 'accumulated_nav_total_return' ? '累计净值' : 'WARNING 单位净值' }}</td>
              </tr>
            </tbody>
          </table>
          <p class="note">现金 {{ fmtPct(allocResult.cash_weight) }}（{{ fmtMoney(allocResult.cash_amount) }}）· 加权历史回撤 {{ fmtPct(allocResult.weighted_historical_drawdown) }} / 上限 {{ fmtPct(allocResult.drawdown_limit) }}。实验配置，非操作建议（恒 NO_ACTION）。<template v-if="allocResult.cap_widened_for_explicit_basket">自选篮较小，单只上限已按篮子规模放宽至 {{ fmtPct(allocResult.per_fund_cap_effective) }}（画像上限 {{ fmtPct(allocResult.per_fund_cap_profile) }}）、类别上限 {{ fmtPct(allocResult.category_cap_effective) }}，回撤上限未放宽。</template><template v-if="allocResult.rejected?.length">被拒绝：{{ allocResult.rejected.map((r: any) => `${r.fund_code}（${r.reason}）`).join('；') }}。</template><template v-if="allocResult.not_selected_fund_codes?.length">未入选：{{ allocResult.not_selected_fund_codes.join('、') }}。</template><template v-if="allocResult.accounting?.excluded_requested?.length">篮内排除：{{ allocResult.accounting.excluded_requested.map((r: any) => `${r.fund_code}（${r.reason}）`).join('；') }}。</template><template v-if="allocResult.accounting?.missing_requested_codes?.length">档案缺失：{{ allocResult.accounting.missing_requested_codes.join('、') }}。</template></p></div>
        </template>
        <template v-if="simResult">
          <h5>等权模拟 <span class="status-tag">{{ simResult.status }}</span></h5>
          <p class="note">共同样本 {{ simResult.common_days ?? '—' }} 天（{{ simResult.sample_start ?? '—' }} ~ {{ simResult.sample_end ?? '—' }}）；情景分布非收益承诺，申赎费未计。</p>
          <div v-if="simResult.status === 'INVALID_INPUT' || simResult.status === 'INSUFFICIENT_SAMPLE'" class="banner infeasible">
            {{ simResult.status }}：{{ (simResult.reasons || []).join('；') }}
            <template v-if="simResult.rejected?.length">被拒绝：{{ simResult.rejected.map((r: any) => `${r.fund_code}（${r.reason}）`).join('；') }}</template>
          </div>
          <div class="scroll"><table>
            <thead><tr><th>期限（天）</th><th>状态</th><th>收益 p5/p50/p95</th><th>亏损概率</th><th>情景终值 p5/p50/p95</th></tr></thead>
            <tbody>
              <tr v-for="r in simRows" :key="r.horizon">
                <td>{{ r.horizon }}</td>
                <td>{{ r.status }}<template v-if="r.status === 'INSUFFICIENT_SAMPLE'">（需 {{ r.required_days }} 天，实有 {{ r.common_days }}）</template></td>
                <td>{{ r.return_quantiles ? [r.return_quantiles.p5, r.return_quantiles.p50, r.return_quantiles.p95].map((v: any) => fmtPct(v)).join(' / ') : '—' }}</td>
                <td>{{ fmtPct(r.prob_loss) }}</td>
                <td>{{ r.terminal_amounts ? [r.terminal_amounts.p5, r.terminal_amounts.p50, r.terminal_amounts.p95].map((v: any) => fmtMoney(v)).join(' / ') : '—' }}</td>
              </tr>
            </tbody>
          </table></div>
        </template>
      </section>
    </template>
  </section>
</template>

<style scoped>
.nav-screening .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; margin: 12px 0; }
.nav-screening .kpis div { display: flex; flex-direction: column; gap: 4px; }
.nav-screening .kpis span { opacity: .7; font-size: 12px; }
.nav-screening .row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin: 10px 0; }
.nav-screening .filters input { width: 72px; margin-left: 4px; }
.nav-screening .scroll { overflow-x: auto; max-width: 100%; }
.nav-screening table { width: 100%; border-collapse: collapse; font-size: 13px; min-width: 860px; }
.nav-screening th, .nav-screening td { padding: 6px 8px; text-align: left; border-bottom: 1px solid var(--border, #2a3348); vertical-align: top; }
.nav-screening tr.picked td { background: rgba(90, 140, 255, .08); }
.nav-screening .sub { display: block; opacity: .65; font-size: 11px; }
.nav-screening .banner { padding: 12px 14px; border-radius: 10px; border: 1px solid #b58900; font-size: 13px; line-height: 1.6; }
.nav-screening .note, .nav-screening .msg { opacity: .88; font-size: 13px; line-height: 1.6; }
.nav-screening .chip { border: 1px solid var(--border, #2a3348); border-radius: 999px; padding: 2px 10px; font-size: 12px; }
.nav-screening button.selected { outline: 2px solid #5a8cff; }
.detail-chart { width: 100%; height: 250px; }
.detail-chart .nav-line { fill: none; stroke: #5a8cff; stroke-width: 2; }
.detail-chart .dd-line { fill: none; stroke: #e0655a; stroke-width: 1.6; }
.detail-chart .axis { stroke: var(--border, #2a3348); stroke-width: 1; }
</style>
