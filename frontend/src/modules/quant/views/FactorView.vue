<script setup lang="ts">
// S02.2 factor research: 6 tabs (overview / single factor / correlation /
// category / ablation lab / market regime). Real API only
// (/api/v1/quant2/factors/*); GET reads persisted experiment results and
// never recomputes. Disabled (QUANT2_ENABLED=false -> 404), NOT_RUN, empty
// and error states are explicit; no demo data anywhere on this page.
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { api } from '../../../api'

type Tab = 'overview' | 'single' | 'correlation' | 'category' | 'lab' | 'regime'
const TABS: [Tab, string][] = [
  ['overview', '因子总览'], ['single', '单因子分析'], ['correlation', '因子相关性'],
  ['category', '类别内研究'], ['lab', '组合实验室'], ['regime', '市场环境'],
]
function tabFromHash(): Tab {
  const m = location.hash.match(/^#\/quant\/factors\/(\w+)/)
  return m && TABS.some(t => t[0] === m[1]) ? (m[1] as Tab) : 'overview'
}
const tab = ref<Tab>(tabFromHash())
function setTab(t: Tab) {
  tab.value = t
  const h = `#/quant/factors/${t}`
  if (location.hash !== h) location.hash = h
  if (t === 'category') void loadCategoryIcs()
}

const state = ref<'checking' | 'disabled' | 'ready' | 'error'>('checking')
const errorMsg = ref('')
const factors = ref<any>(null)        // GET /quant2/factors
const correlation = ref<any>(null)    // GET /quant2/factors/correlation
const validation = ref<any>(null)     // GET /quant2/factors/validation
const experiments = ref<any[]>([])    // GET /quant2/factors/experiments
const message = ref('')

const num = (v: any, d = 4) =>
  v === null || v === undefined || !Number.isFinite(Number(v)) ? 'N/A' : Number(v).toFixed(d)
const pct = (v: any, d = 2) =>
  v === null || v === undefined || !Number.isFinite(Number(v)) ? 'N/A' : (Number(v) * 100).toFixed(d) + '%'
const ci = (v: any) => Array.isArray(v) && v.length === 2 ? `${num(v[0], 3)} ~ ${num(v[1], 3)}` : 'N/A'

const items = computed<any[]>(() => factors.value?.items ?? [])
const researchFactors = computed<string[]>(() => factors.value?.research_factors ?? [])
const nameOf = (id: string) => items.value.find(f => f.factor_id === id)?.name ?? id
const statusCounts = computed<Record<string, number>>(() => factors.value?.status_counts ?? {})
const notRun = computed(() => !factors.value?.last_run_id)
const latestExp = computed(() => experiments.value[0] ?? null)
const registryCats = computed(() => {
  const m: Record<string, number> = {}
  for (const f of items.value) m[f.category] = (m[f.category] ?? 0) + 1
  return Object.entries(m).sort((a, b) => b[1] - a[1])
})
const verifiedCount = computed(() =>
  items.value.filter(f => f.research_status && f.research_status !== 'NOT_COMPUTABLE').length)
const pendingCount = computed(() =>
  (statusCounts.value.UNPROVEN ?? 0) + (statusCounts.value.INSUFFICIENT_SAMPLE ?? 0))

async function load() {
  state.value = 'checking'; errorMsg.value = ''
  try {
    factors.value = await api<any>('/quant2/factors')
  } catch (e: any) {
    const msg = String(e?.message || e)
    state.value = msg.includes('404') || msg.includes('请求失败') ? 'disabled' : 'error'
    errorMsg.value = msg
    return
  }
  state.value = 'ready'
  const [corr, val, exps] = await Promise.allSettled([
    api<any>('/quant2/factors/correlation'),
    api<any>('/quant2/factors/validation'),
    api<any>('/quant2/factors/experiments?limit=20'),
  ])
  correlation.value = corr.status === 'fulfilled' ? corr.value : null
  validation.value = val.status === 'fulfilled' ? val.value : null
  experiments.value = exps.status === 'fulfilled' ? (exps.value.items ?? []) : []
  if (!selectedFactor.value && researchFactors.value.length)
    selectedFactor.value = researchFactors.value.includes('return_6m') ? 'return_6m' : researchFactors.value[0]
  await loadSingle()
  if (tab.value === 'category') await loadCategoryIcs()
}

// --- single factor ---------------------------------------------------------
const selectedFactor = ref('')
const horizon = ref(365)
const singleIc = ref<any>(null)
const singleDetail = ref<any>(null)
const singleLoading = ref(false)
const pooledRows = computed<any[]>(() =>
  (singleIc.value?.items ?? []).filter((r: any) => r.scope === 'pooled')
    .sort((a: any, b: any) => a.horizon_days - b.horizon_days))
const horizonRow = computed<any>(() =>
  pooledRows.value.find(r => r.horizon_days === horizon.value) ?? null)
const icSeries = computed<any[]>(() => horizonRow.value?.window_ics ?? [])
const icPath = computed(() => {
  const rows = icSeries.value
  if (rows.length < 2) return ''
  const vals = rows.map(r => r.rank_ic)
  const max = Math.max(0.1, ...vals.map(Math.abs))
  const x = (i: number) => 30 + i / (rows.length - 1) * 540
  const y = (v: number) => 80 - v / max * 68
  return rows.map((r, i) => `${i === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${y(r.rank_ic).toFixed(1)}`).join(' ')
})
const icZeroY = 80
const icPoints = computed(() => {
  const rows = icSeries.value
  if (rows.length < 2) return []
  const max = Math.max(0.1, ...rows.map(r => Math.abs(r.rank_ic)))
  return rows.map((r, i) => ({
    cx: 30 + i / (rows.length - 1) * 540, cy: 80 - r.rank_ic / max * 68,
    label: `${r.cutoff} IC=${num(r.rank_ic, 3)} n=${r.n}`,
  }))
})
async function loadSingle() {
  if (!selectedFactor.value) return
  singleLoading.value = true
  try {
    const [ic, detail] = await Promise.all([
      api<any>(`/quant2/factors/${selectedFactor.value}/ic`),
      api<any>(`/quant2/factors/${selectedFactor.value}`),
    ])
    singleIc.value = ic; singleDetail.value = detail
  } catch (e: any) {
    singleIc.value = null; singleDetail.value = null
    message.value = `单因子加载失败: ${e?.message || e}`
  }
  singleLoading.value = false
}
watch(selectedFactor, () => { if (state.value === 'ready') void loadSingle() })

// --- correlation -----------------------------------------------------------
const corrKind = ref<'spearman_pooled' | 'pearson_pooled' | 'spearman_latest' | 'pearson_latest'>('spearman_pooled')
const corrFactors = computed<string[]>(() => correlation.value?.factors ?? [])
const corrMatrix = computed<any>(() => correlation.value?.[corrKind.value] ?? {})
function heat(v: any): string {
  if (v === null || v === undefined) return 'transparent'
  const a = Math.min(1, Math.abs(Number(v)))
  return Number(v) >= 0
    ? `rgba(85,201,177,${(a * 0.75).toFixed(2)})`
    : `rgba(240,120,133,${(a * 0.75).toFixed(2)})`
}
const vifRows = computed(() =>
  Object.entries<any>(correlation.value?.vif ?? {})
    .map(([id, v]) => ({ id, ...v }))
    .sort((a, b) => (b.vif ?? -1) - (a.vif ?? -1)))

// --- category --------------------------------------------------------------
const CATEGORIES = ['股票型', '混合型', '债券型', '指数型', 'QDII', 'ETF', 'FOF']
const category = ref('股票型')
const categoryIcs = ref<Record<string, any[]>>({})
const categoryLoading = ref(false)
async function loadCategoryIcs() {
  if (categoryLoading.value || Object.keys(categoryIcs.value).length) return
  categoryLoading.value = true
  try {
    const results = await Promise.all(researchFactors.value.map(async id => {
      const r = await api<any>(`/quant2/factors/${id}/ic`)
      return [id, r.items ?? []] as const
    }))
    categoryIcs.value = Object.fromEntries(results)
  } catch (e: any) {
    message.value = `类别 IC 加载失败: ${e?.message || e}`
  }
  categoryLoading.value = false
}
const categoryRows = computed(() => researchFactors.value.map(id => {
  const row = (categoryIcs.value[id] ?? []).find(
    (r: any) => r.scope === category.value && r.horizon_days === 365)
  return { id, name: nameOf(id), row }
}).sort((a, b) => (b.row?.mean_rank_ic ?? -9) - (a.row?.mean_rank_ic ?? -9)))
const categoryNote = computed(() => {
  const rows = categoryRows.value.map(r => r.row).filter(Boolean)
  const etf = rows.find((r: any) => r.etf_note)?.etf_note
  const insuff = rows.filter((r: any) => r.status === 'INSUFFICIENT_SAMPLE').length
  return { etf, insuff, total: rows.length }
})

// --- lab -------------------------------------------------------------------
const ablation = computed<any>(() => validation.value?.ablation ?? null)
const labHorizon = ref('365')
const ablationRows = computed(() =>
  Object.entries<any>(ablation.value?.models ?? {}).map(([key, m]) => ({
    key, definition: m.definition, factorCount: m.factor_count,
    ...(m.by_horizon?.[labHorizon.value] ?? {}),
  })))
const nested = computed<any>(() => validation.value?.nested ?? null)
const running = ref('')
async function runExperiment(kind: 'research' | 'ablation') {
  const path = kind === 'research' ? '/quant2/factors/research/run' : '/quant2/factors/ablation/run'
  if (!window.confirm(`将同步运行因子${kind === 'research' ? '研究' : '消融'}实验（真实数据约 141 秒，期间页面等待响应）。确认运行？`)) return
  running.value = kind; message.value = `实验运行中（同步执行，约 141 秒）…`
  try {
    const r = await api<any>(path, { method: 'POST', body: JSON.stringify({}) })
    message.value = `实验完成：run_id=${r.run_id ?? 'N/A'} status=${r.status ?? 'N/A'}`
    categoryIcs.value = {}
    await load()
  } catch (e: any) {
    message.value = `实验运行失败: ${e?.message || e}`
  }
  running.value = ''
}

// --- regime ----------------------------------------------------------------
const regimes = computed<any>(() => validation.value?.regimes ?? null)
function regimeFactorRows(group: any) {
  const names = Object.keys(group ?? {})
  return researchFactors.value.map(id => ({
    id, name: nameOf(id),
    cells: names.map(n => group[n]?.factor_ic_12m_pooled?.[id]),
  }))
}

function onHashChange() {
  if (location.hash.startsWith('#/quant/factors')) setTab(tabFromHash())
}
onMounted(() => { window.addEventListener('hashchange', onHashChange); void load() })
onUnmounted(() => window.removeEventListener('hashchange', onHashChange))
</script>

<template>
  <div class="factors">
    <div v-if="state === 'disabled'" class="panel">
      <h3>因子研究未启用</h3>
      <p>QUANT2_ENABLED=false（默认）时因子研究接口返回 404。隔离环境显式开启后显示真实持久化研究结果；此处不展示演示数据。</p>
    </div>
    <div v-else-if="state === 'checking'" class="panel">正在检查因子研究服务…</div>
    <div v-else-if="state === 'error'" class="panel">因子研究服务异常：{{ errorMsg }}</div>
    <template v-else>
      <div class="tabs" role="tablist">
        <button v-for="t in TABS" :key="t[0]" :class="{ active: tab === t[0] }"
          @click="setTab(t[0])">{{ t[1] }}</button>
      </div>
      <p class="msg"><b>FORMAL_RESEARCH BLOCKED（D02-B-C01）</b>：因子实验/IC/相关性/消融已在服务端硬阻断；历史实验为 LEGACY_UNVERIFIED 档案元数据。因子注册表仍可浏览。</p>
      <p v-if="message" class="msg">{{ message }}</p>
      <p v-if="notRun" class="msg warn">NOT_RUN：尚无持久化因子研究结果。GET 不重算；请在「组合实验室」运行实验后查看。</p>

      <!-- 1 总览 -->
      <section v-if="tab === 'overview'" class="panel">
        <h3>因子总览 <span class="sub">{{ factors.factor_version }} · Qlib/Chronos 权重 {{ factors.model_weights?.qlib }}/{{ factors.model_weights?.chronos }}</span></h3>
        <div class="kpis">
          <div><span>注册因子</span><b>{{ items.length }}</b></div>
          <div><span>已验证（有研究判定）</span><b>{{ verifiedCount }}</b></div>
          <div><span>有效 PROMISING</span><b>{{ statusCounts.PROMISING ?? 0 }}</b></div>
          <div><span>无效 INVALID</span><b>{{ statusCounts.INVALID ?? 0 }}</b></div>
          <div><span>待验证（UNPROVEN+样本不足）</span><b>{{ pendingCount }}</b></div>
          <div><span>不可计算 NOT_COMPUTABLE</span><b>{{ statusCounts.NOT_COMPUTABLE ?? 0 }}</b></div>
        </div>
        <p class="note">最新研究：
          <template v-if="latestExp">{{ String(latestExp.finished_at || latestExp.started_at).slice(0, 19).replace('T', ' ') }} · run {{ String(latestExp.id).slice(0, 8) }}
            · {{ latestExp.status }}/{{ latestExp.result_status }} · as_of {{ latestExp.as_of_date }}
            · 独立主体 {{ latestExp.independent_subjects }} · 样本行 {{ latestExp.sample_size }}
            · 耗时 {{ num(latestExp.execution_seconds, 1) }}s</template>
          <template v-else>暂无实验记录</template>
        </p>
        <h4>因子状态分布</h4>
        <div class="chips">
          <span v-for="(v, k) in statusCounts" :key="k" class="chip">{{ k }} <b>{{ v }}</b></span>
          <span v-if="!Object.keys(statusCounts).length" class="chip">暂无（NOT_RUN）</span>
        </div>
        <h4>注册类别分布</h4>
        <p class="note">{{ registryCats.map(([k, v]) => `${k}: ${v}`).join(' · ') }}</p>
        <template v-if="validation?.sample">
          <h4>研究样本主体类别分布（共 {{ validation.sample.subjects }} 主体 / {{ validation.sample.panel_rows }} 面板行）</h4>
          <p class="note">{{ Object.entries(validation.sample.subjects_by_category).map(([k, v]) => `${k}: ${v}`).join(' · ') }}</p>
        </template>
        <div class="scroll"><table>
          <thead><tr><th>因子</th><th>类别</th><th>研究状态</th><th>12m Mean Rank IC</th><th>BH q</th><th>正IC比例</th><th>窗口/主体</th></tr></thead>
          <tbody>
            <tr v-for="f in items" :key="f.factor_id">
              <td>{{ f.name }}<span class="sub">{{ f.factor_id }}</span></td>
              <td>{{ f.category }}</td>
              <td><span class="tag">{{ f.research_status ?? '未研究' }}</span></td>
              <td>{{ num(f.primary_12m_pooled?.mean_rank_ic, 4) }}</td>
              <td>{{ num(f.primary_12m_pooled?.q_value, 3) }}</td>
              <td>{{ pct(f.primary_12m_pooled?.positive_ic_ratio, 0) }}</td>
              <td>{{ f.primary_12m_pooled ? `${f.primary_12m_pooled.windows}/${f.primary_12m_pooled.subjects}` : 'N/A' }}</td>
            </tr>
          </tbody>
        </table></div>
        <p class="note">历史因子研究证据；不证明未来预测能力，不构成投资建议或买卖信号。</p>
      </section>

      <!-- 2 单因子 -->
      <section v-else-if="tab === 'single'" class="panel">
        <h3>单因子分析</h3>
        <div class="row">
          <label>因子
            <select v-model="selectedFactor">
              <option v-for="id in researchFactors" :key="id" :value="id">{{ nameOf(id) }}（{{ id }}）</option>
            </select>
          </label>
          <label>IC 时序周期
            <select v-model.number="horizon">
              <option v-for="h in [30, 91, 182, 365]" :key="h" :value="h">{{ h }} 天</option>
            </select>
          </label>
        </div>
        <p v-if="singleLoading" class="note">加载中…</p>
        <template v-else-if="singleDetail">
          <p class="note">{{ singleDetail.name }} · {{ singleDetail.category }} · 方向 {{ singleDetail.direction ?? 'N/A' }}
            · 状态 <b>{{ singleDetail.research?.status ?? '未研究' }}</b>
            <span v-if="singleDetail.research?.explanation" class="sub">{{ singleDetail.research.explanation }}</span></p>
          <template v-if="icSeries.length >= 2">
            <h4>Rank IC 时序（pooled，{{ horizon }} 天，{{ icSeries.length }} 窗口）</h4>
            <svg viewBox="0 0 600 160" class="chart" role="img" aria-label="IC 时序折线">
              <line x1="30" :y1="icZeroY" x2="570" :y2="icZeroY" stroke="rgba(255,255,255,.35)" stroke-dasharray="4 3" />
              <path :d="icPath" fill="none" stroke="#9187ff" stroke-width="2" />
              <circle v-for="(p, i) in icPoints" :key="i" :cx="p.cx" :cy="p.cy" r="3" fill="#55c9b1">
                <title>{{ p.label }}</title>
              </circle>
            </svg>
            <p class="note">{{ icSeries[0].cutoff }} → {{ icSeries[icSeries.length - 1].cutoff }}（半年度 cutoff，悬停圆点看数值）</p>
          </template>
          <p v-else class="note">该周期无 IC 时序（INSUFFICIENT_SAMPLE 或未运行）。</p>
          <div class="scroll"><table>
            <thead><tr><th>周期</th><th>状态</th><th>Mean Rank IC</th><th>Median</th><th>ICIR</th><th>正IC比例</th><th>p</th><th>FDR q</th><th>t 95% CI</th><th>窗口/主体</th></tr></thead>
            <tbody>
              <tr v-for="r in pooledRows" :key="r.horizon_days" :class="{ hl: r.horizon_days === horizon }">
                <td>{{ r.horizon_days }} 天</td><td>{{ r.status }}</td>
                <td>{{ num(r.mean_rank_ic) }}</td><td>{{ num(r.median_rank_ic) }}</td>
                <td>{{ num(r.icir, 3) }}</td><td>{{ pct(r.positive_ic_ratio, 0) }}</td>
                <td>{{ num(r.p_value, 3) }}</td><td>{{ num(r.q_value, 3) }}</td>
                <td>{{ ci(r.ci_95_t_approx) }}</td><td>{{ r.windows }}/{{ r.subjects }}</td>
              </tr>
              <tr v-if="!pooledRows.length"><td colspan="10">暂无 pooled IC 结果（NOT_RUN 或样本不足）。</td></tr>
            </tbody>
          </table></div>
          <p class="note">FDR：{{ singleIc?.fdr_method ?? 'N/A' }}（attempts {{ singleIc?.attempts_total ?? 'N/A' }}，含 p 值 {{ singleIc?.attempts_with_p_value ?? 'N/A' }}）。
            Bootstrap CI：单因子未持久化（API 未提供），上表为 t 近似 CI；组合模型 Bootstrap CI 见「组合实验室」。</p>
          <template v-if="horizonRow && horizonRow.status === 'COMPLETED'">
            <h4>五分组与 Top-Bottom（{{ horizon }} 天，pooled）</h4>
            <div class="kpis">
              <div><span>Top20 收益</span><b>{{ pct(horizonRow.top20_return) }}</b></div>
              <div><span>Bottom20 收益</span><b>{{ pct(horizonRow.bottom20_return) }}</b></div>
              <div><span>Top-Bottom</span><b>{{ pct(horizonRow.top_minus_bottom) }}</b></div>
              <div><span>Top20 超额（vs 等权）</span><b>{{ pct(horizonRow.top20_excess_vs_equal_weight) }}</b></div>
              <div><span>等权收益</span><b>{{ pct(horizonRow.equal_weight_return) }}</b></div>
              <div><span>Top20 平均换手</span><b>{{ pct(horizonRow.mean_top20_turnover, 1) }}</b></div>
            </div>
            <div v-if="horizonRow.quintiles?.q1_q5_mean_label" class="scroll"><table>
              <thead><tr><th>分组</th><th v-for="i in 5" :key="i">Q{{ i }}</th><th>Q5-Q1</th><th>单调性 Spearman</th><th>相邻递增</th></tr></thead>
              <tbody>
                <tr><td>平均标签收益</td>
                  <td v-for="(v, i) in horizonRow.quintiles.q1_q5_mean_label" :key="i">{{ pct(v) }}</td>
                  <td>{{ pct(horizonRow.quintiles.q5_minus_q1) }}</td>
                  <td>{{ num(horizonRow.quintiles.monotonicity_spearman, 3) }}</td>
                  <td>{{ horizonRow.quintiles.adjacent_increases }}</td></tr>
                <tr><td>中位标签收益</td>
                  <td v-for="(v, i) in horizonRow.quintiles.q1_q5_median_label" :key="i">{{ pct(v) }}</td>
                  <td colspan="3">n={{ horizonRow.quintiles.n }}</td></tr>
              </tbody>
            </table></div>
          </template>
        </template>
        <p v-else class="note">暂无单因子数据。</p>
      </section>

      <!-- 3 相关性 -->
      <section v-else-if="tab === 'correlation'" class="panel">
        <h3>因子相关性</h3>
        <p v-if="!correlation || correlation.status === 'NOT_RUN'" class="note">NOT_RUN：尚无持久化相关性结果。</p>
        <template v-else>
          <div class="row">
            <label>矩阵
              <select v-model="corrKind">
                <option value="spearman_pooled">Spearman · pooled</option>
                <option value="pearson_pooled">Pearson · pooled</option>
                <option value="spearman_latest">Spearman · 最新 cutoff</option>
                <option value="pearson_latest">Pearson · 最新 cutoff</option>
              </select>
            </label>
            <span class="note">最新 cutoff {{ correlation.latest_cutoff }} · pooled 行 {{ correlation.pooled_rows }} · 最新行 {{ correlation.latest_rows }}</span>
          </div>
          <p class="note">{{ correlation.standardization }}</p>
          <div class="scroll heat-scroll"><table class="heat">
            <thead><tr><th></th><th v-for="id in corrFactors" :key="id" :title="nameOf(id)"><span>{{ id }}</span></th></tr></thead>
            <tbody>
              <tr v-for="a in corrFactors" :key="a">
                <th :title="nameOf(a)">{{ a }}</th>
                <td v-for="b in corrFactors" :key="b"
                  :style="{ background: heat(corrMatrix[a]?.[b]) }"
                  :title="`${nameOf(a)} × ${nameOf(b)}: ${num(corrMatrix[a]?.[b], 3)}`">
                  {{ corrMatrix[a]?.[b] === null || corrMatrix[a]?.[b] === undefined ? '·' : num(corrMatrix[a][b], 2) }}
                </td>
              </tr>
            </tbody>
          </table></div>
          <h4>聚类（|ρ| ≥ 0.7）与代表因子</h4>
          <ul class="plain">
            <li v-for="(c, i) in correlation.clusters_abs_rho_ge_0_7" :key="i">
              簇 {{ i + 1 }}：{{ c.map((id: string) => nameOf(id)).join('、') }}
              <b>代表：{{ nameOf(correlation.cluster_representatives[c[0]]) }}</b>
            </li>
            <li>单例：{{ (correlation.singletons ?? []).map((id: string) => nameOf(id)).join('、') || '无' }}</li>
          </ul>
          <h4>高相关对提示（{{ correlation.high_correlation_pairs?.length ?? 0 }} 对，|ρ| ≥ 0.7）</h4>
          <div class="scroll"><table>
            <thead><tr><th>因子对</th><th>Spearman</th><th>Pearson</th><th>n</th><th>同类别</th><th>同评分维度</th></tr></thead>
            <tbody>
              <tr v-for="(p, i) in correlation.high_correlation_pairs" :key="i">
                <td>{{ nameOf(p.pair[0]) }} × {{ nameOf(p.pair[1]) }}</td>
                <td>{{ num(p.spearman_pooled, 3) }}</td><td>{{ num(p.pearson_pooled, 3) }}</td>
                <td>{{ p.n }}</td><td>{{ p.same_category ? '是' : '否' }}</td>
                <td>{{ p.same_scoring_dimension ? '是' : '否' }}</td>
              </tr>
            </tbody>
          </table></div>
          <h4>VIF（{{ correlation.vif_method }}）</h4>
          <p v-if="correlation.condition_number" class="note">
            条件数（相关矩阵）{{ num(correlation.condition_number.condition_number_corr_matrix, 1) }}
            · 设计矩阵 {{ num(correlation.condition_number.condition_number_design_sqrt, 1) }}
            · 完整案例行 {{ correlation.condition_number.complete_case_rows }}</p>
          <div class="scroll"><table>
            <thead><tr><th>因子</th><th>VIF</th><th>R²</th><th>状态</th><th>提示</th></tr></thead>
            <tbody>
              <tr v-for="r in vifRows" :key="r.id">
                <td>{{ nameOf(r.id) }}<span class="sub">{{ r.id }}</span></td>
                <td>{{ num(r.vif, 2) }}</td><td>{{ num(r.r2, 3) }}</td><td>{{ r.status }}</td>
                <td>{{ r.vif > 10 ? '⚠ VIF>10 强共线性' : r.vif > 5 ? 'VIF>5 关注' : '' }}</td>
              </tr>
            </tbody>
          </table></div>
        </template>
      </section>

      <!-- 4 类别 -->
      <section v-else-if="tab === 'category'" class="panel">
        <h3>类别内研究（12m / 365 天）</h3>
        <div class="tabs small">
          <button v-for="c in CATEGORIES" :key="c" :class="{ active: category === c }"
            @click="category = c">{{ c }}</button>
        </div>
        <p v-if="categoryLoading" class="note">加载各因子类别 IC 中…</p>
        <template v-else>
          <p v-if="categoryNote.etf" class="msg warn">EXPLORATORY：{{ categoryNote.etf }}</p>
          <p v-if="categoryNote.insuff" class="msg warn">
            {{ category }}：{{ categoryNote.insuff }}/{{ categoryNote.total }} 个因子为 INSUFFICIENT_SAMPLE（主体 &lt;10 或窗口 &lt;3），不作有效性结论。</p>
          <div class="scroll"><table>
            <thead><tr><th>因子</th><th>状态</th><th>Mean Rank IC</th><th>p</th><th>FDR q</th><th>窗口</th><th>主体</th><th>说明</th></tr></thead>
            <tbody>
              <tr v-for="r in categoryRows" :key="r.id">
                <td>{{ r.name }}<span class="sub">{{ r.id }}</span></td>
                <td><span class="tag">{{ r.row?.status ?? '无数据' }}</span></td>
                <td>{{ num(r.row?.mean_rank_ic) }}</td>
                <td>{{ num(r.row?.p_value, 3) }}</td>
                <td>{{ num(r.row?.q_value, 3) }}</td>
                <td>{{ r.row?.windows ?? 'N/A' }}</td>
                <td>{{ r.row?.subjects ?? 'N/A' }}</td>
                <td class="reason">{{ r.row?.reason ?? r.row?.etf_note ?? '' }}</td>
              </tr>
            </tbody>
          </table></div>
          <p class="note">类别内标签为未来收益（forward_return）；pooled 为同类相对收益。样本主体分布见「因子总览」。</p>
        </template>
      </section>

      <!-- 5 实验室 -->
      <section v-else-if="tab === 'lab'" class="panel">
        <h3>组合实验室（消融 A–H）</h3>
        <div class="row">
          <button :disabled="!!running" @click="runExperiment('research')">
            {{ running === 'research' ? '研究实验运行中…' : '运行因子研究实验' }}</button>
          <button :disabled="!!running" @click="runExperiment('ablation')">
            {{ running === 'ablation' ? '消融实验运行中…' : '运行消融实验' }}</button>
          <label>周期
            <select v-model="labHorizon"><option value="365">365 天</option><option value="182">182 天</option></select>
          </label>
        </div>
        <p class="note">运行为同步执行（真实数据约 141 秒），带登录 + CSRF；页面刷新只读持久化结果，不重算。</p>
        <p v-if="!ablation" class="note">NOT_RUN：尚无持久化消融结果。</p>
        <template v-else>
          <p class="note">一致样本（{{ labHorizon }} 天）：{{ ablation.consistent_sample?.[labHorizon]?.rows }} 行 /
            {{ ablation.consistent_sample?.[labHorizon]?.subjects }} 主体 /
            {{ ablation.consistent_sample?.[labHorizon]?.cutoffs }} cutoff。
            精简选择 {{ ablation.slim_selection?.mode }}：{{ (ablation.slim_selection?.selected_factors ?? []).map((id: string) => nameOf(id)).join('、') || '无' }}</p>
          <div class="scroll"><table class="lab-table">
            <thead><tr><th>模型</th><th>因子数</th><th>Mean Rank IC</th><th>Bootstrap 95% CI</th><th>Top20</th><th>超额 vs 等权</th><th>Top-Bottom</th><th>换手</th><th>最差回撤</th></tr></thead>
            <tbody>
              <tr v-for="r in ablationRows" :key="r.key">
                <td>{{ r.key }}<span class="sub">{{ r.definition }}</span></td>
                <td>{{ r.factorCount }}</td>
                <td>{{ num(r.mean_rank_ic) }}</td>
                <td>{{ r.bootstrap ? ci(r.bootstrap.ci_95) : 'N/A（基准）' }}</td>
                <td>{{ pct(r.top20_return) }}</td>
                <td>{{ pct(r.top20_excess_vs_equal_weight) }}</td>
                <td>{{ pct(r.top_minus_bottom) }}</td>
                <td>{{ pct(r.mean_top20_turnover, 1) }}</td>
                <td>{{ pct(r.worst_top20_portfolio_drawdown, 1) }}</td>
              </tr>
            </tbody>
          </table></div>
          <template v-if="nested?.segments">
            <h4>嵌套 Walk-forward（{{ nested.status }}，封存 test 选择：{{ nested.sealed_test_chosen_model }}）</h4>
            <div class="scroll"><table>
              <thead><tr><th>段</th><th>B 原多因子 IC</th><th>H 精简 IC</th><th>A 等权 Top20</th><th>费用状态</th></tr></thead>
              <tbody>
                <tr v-for="(seg, name) in nested.segments" :key="name">
                  <td>{{ name }}</td>
                  <td>{{ num((seg as any).B_original_multifactor?.mean_rank_ic) }}</td>
                  <td>{{ num((seg as any).H_slim?.mean_rank_ic) }}</td>
                  <td>{{ pct((seg as any).A_equal_weight?.top20_return) }}</td>
                  <td>{{ (seg as any).cost?.status ?? 'N/A' }}</td>
                </tr>
              </tbody>
            </table></div>
          </template>
        </template>
        <h4>实验历史（{{ experiments.length }}）</h4>
        <div class="scroll"><table>
          <thead><tr><th>开始时间</th><th>类型</th><th>状态</th><th>结果</th><th>as_of</th><th>主体/样本行</th><th>耗时</th><th>run_id</th></tr></thead>
          <tbody>
            <tr v-for="e in experiments" :key="e.id">
              <td>{{ String(e.started_at ?? '').slice(0, 19).replace('T', ' ') }}</td>
              <td>{{ e.kind }}</td><td>{{ e.status }}</td><td>{{ e.result_status }}</td>
              <td>{{ e.as_of_date }}</td>
              <td>{{ e.independent_subjects }}/{{ e.sample_size }}</td>
              <td>{{ num(e.execution_seconds, 1) }}s</td>
              <td>{{ String(e.id).slice(0, 8) }}</td>
            </tr>
            <tr v-if="!experiments.length"><td colspan="8">暂无实验记录。</td></tr>
          </tbody>
        </table></div>
      </section>

      <!-- 6 市场环境 -->
      <section v-else class="panel">
        <h3>市场环境（12m IC）</h3>
        <p v-if="!regimes || regimes.status === 'NOT_RUN'" class="note">NOT_RUN：尚无持久化市场环境结果。</p>
        <template v-else>
          <p class="msg warn">⚠ {{ regimes.proxy_note }}（内部等权代理，非市场指数）</p>
          <template v-for="groupName in ['by_trend', 'by_vol']" :key="groupName">
            <h4>{{ groupName === 'by_trend' ? '按趋势环境' : '按波动环境' }}</h4>
            <div class="scroll"><table>
              <thead><tr><th>环境</th><th>窗口</th><th>B 多因子 IC</th><th>H 精简 IC</th><th>B Top20 超额</th><th>H Top20 超额</th><th>等权收益</th></tr></thead>
              <tbody>
                <tr v-for="(g, name) in regimes[groupName]" :key="name">
                  <td>{{ name }}</td><td>{{ (g as any).windows }}</td>
                  <td>{{ num((g as any).multifactor_B?.mean_rank_ic) }}</td>
                  <td>{{ num((g as any).slim_H?.mean_rank_ic) }}</td>
                  <td>{{ pct((g as any).multifactor_B?.top20_excess_vs_equal_weight) }}</td>
                  <td>{{ pct((g as any).slim_H?.top20_excess_vs_equal_weight) }}</td>
                  <td>{{ pct((g as any).multifactor_B?.equal_weight_return) }}</td>
                </tr>
              </tbody>
            </table></div>
            <div class="scroll"><table>
              <thead><tr><th>因子</th>
                <th v-for="name in Object.keys(regimes[groupName])" :key="name">{{ name }} IC</th></tr></thead>
              <tbody>
                <tr v-for="r in regimeFactorRows(regimes[groupName])" :key="r.id">
                  <td>{{ r.name }}<span class="sub">{{ r.id }}</span></td>
                  <td v-for="(c, i) in r.cells" :key="i"
                    :style="{ background: heat(c?.mean_rank_ic) }">
                    {{ c ? num(c.mean_rank_ic, 3) : 'N/A' }}
                    <span v-if="c" class="sub">{{ c.windows }} 窗口</span></td>
                </tr>
              </tbody>
            </table></div>
          </template>
          <h4>各 cutoff 环境划分</h4>
          <div class="scroll"><table>
            <thead><tr><th>cutoff</th><th>趋势</th><th>波动</th><th>代理过去1年等权收益</th><th>中位年化波动</th><th>主体</th></tr></thead>
            <tbody>
              <tr v-for="c in regimes.cutoff_regimes" :key="c.cutoff">
                <td>{{ c.cutoff }}</td><td>{{ c.trend }}</td><td>{{ c.vol_regime ?? 'N/A' }}</td>
                <td>{{ pct(c.proxy_trailing_1y_equal_weight_return, 1) }}</td>
                <td>{{ pct(c.median_annualized_volatility, 1) }}</td><td>{{ c.subjects }}</td>
              </tr>
            </tbody>
          </table></div>
        </template>
      </section>
    </template>
  </div>
</template>

<style scoped>
.factors { display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.panel { padding: 16px; border: 1px solid var(--line, #243149); border-radius: 12px;
  background: var(--panel, #111a2a); min-width: 0; }
.panel h3 { margin: 0 0 10px; font-size: 16px; }
.panel h4 { margin: 16px 0 8px; font-size: 13px; color: var(--muted2, #aab5c8); }
.tabs { display: flex; gap: 8px; flex-wrap: wrap; }
.tabs button { padding: 7px 14px; border-radius: 999px; border: 1px solid var(--line, #243149);
  background: transparent; color: inherit; }
.tabs button.active { background: rgba(145, 135, 255, .22); border-color: var(--violet, #9187ff); font-weight: 700; }
.tabs.small button { padding: 5px 11px; font-size: 13px; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; margin: 12px 0; }
.kpis div { display: flex; flex-direction: column; gap: 4px; padding: 10px;
  border: 1px solid var(--line, #243149); border-radius: 10px; }
.kpis span { color: var(--muted, #8290a8); font-size: 12px; overflow-wrap: anywhere; }
.kpis b { font-size: 18px; }
.chips { display: flex; gap: 8px; flex-wrap: wrap; }
.chip { padding: 4px 10px; border: 1px solid var(--line, #243149); border-radius: 999px; font-size: 12px; }
.row { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin: 10px 0; }
.row select, .row button { padding: 6px 10px; border-radius: 8px;
  border: 1px solid var(--line, #243149); background: var(--panel2, #141f31); color: inherit; }
.row button:disabled { opacity: .55; cursor: wait; }
.scroll { overflow-x: auto; max-width: 100%; -webkit-overflow-scrolling: touch; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { padding: 6px 8px; text-align: left; border-bottom: 1px solid rgba(255,255,255,.07);
  white-space: nowrap; }
.lab-table td:first-child { white-space: normal; min-width: 190px; max-width: 250px; }
td.reason { white-space: normal; min-width: 160px; color: var(--muted2, #aab5c8); }
tr.hl td { background: rgba(145, 135, 255, .14); }
.sub { display: block; opacity: .65; font-size: 11px; font-weight: 400; }
.tag { font-size: 11px; padding: 2px 7px; border-radius: 999px;
  border: 1px solid var(--line, #243149); }
.msg, .note { color: var(--muted2, #aab5c8); font-size: 13px; line-height: 1.6; }
.msg.warn { color: var(--amber, #e9b76b); }
.chart { width: 100%; height: auto; max-height: 200px; }
.plain { margin: 0; padding-left: 18px; font-size: 13px; line-height: 1.8; }
.heat { font-size: 10px; }
.heat th, .heat td { padding: 3px 4px; text-align: center; }
.heat thead th span { writing-mode: vertical-rl; max-height: 110px; overflow: hidden; }
.heat tbody th { text-align: right; font-weight: 500; }
@media (max-width: 640px) {
  .panel { padding: 12px; }
  table { font-size: 12px; }
  .kpis { grid-template-columns: repeat(auto-fit, minmax(104px, 1fr)); }
  .kpis b { font-size: 15px; }
  .tabs button { padding: 6px 10px; font-size: 13px; white-space: nowrap; }
}
</style>
