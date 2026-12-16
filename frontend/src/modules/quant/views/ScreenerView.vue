<script setup lang="ts">
// S02 fund screener: 6 tabs (scan / rankings / analysis / compare / runs /
// coverage-exclusions). Real API only; disabled state explicit; historical
// descriptive scores, never presented as prediction or trade signal.
import { computed, onMounted, ref } from 'vue'
import { api } from '../../../api'

const state = ref<'checking' | 'disabled' | 'ready' | 'error'>('checking')
const tab = ref<'scan' | 'rankings' | 'analysis' | 'compare' | 'runs' | 'coverage'>('scan')
const status = ref<any>(null)
const rankings = ref<any[]>([])
const rankTotal = ref(0)
const exclusions = ref<any[]>([])
const exclTotal = ref(0)
const runs = ref<any[]>([])
const analysis = ref<any>(null)
const compareResult = ref<any>(null)
const query = ref('')
const category = ref('')
const sort = ref('composite')
const analysisCode = ref('')
const compareCodes = ref('')
const busy = ref('')
const message = ref('')

const pct = (v: any) => v === null || v === undefined ? 'N/A' : (Number(v) * 100).toFixed(2) + '%'
const num = (v: any, d = 2) => v === null || v === undefined ? 'N/A' : Number(v).toFixed(d)

const navPath = computed(() => {
  const rows = analysis.value?.nav_curve || []
  if (rows.length < 2) return ''
  const vals = rows.map((r: any) => r.value)
  const min = Math.min(...vals), max = Math.max(...vals), span = max - min || 1
  return rows.map((r: any, i: number) =>
    `${i === 0 ? 'M' : 'L'}${(i / (rows.length - 1) * 560).toFixed(1)},${(150 - (r.value - min) / span * 140).toFixed(1)}`).join(' ')
})
const ddPath = computed(() => {
  const rows = analysis.value?.drawdown_curve || []
  if (rows.length < 2) return ''
  const min = Math.min(...rows.map((r: any) => r.drawdown), -0.01)
  return rows.map((r: any, i: number) =>
    `${i === 0 ? 'M' : 'L'}${(i / (rows.length - 1) * 560).toFixed(1)},${(10 + (r.drawdown / min) * 130).toFixed(1)}`).join(' ')
})

async function load() {
  try {
    status.value = await api<any>('/quant2/screener/status')
    state.value = 'ready'
    await Promise.all([loadRankings(), loadRuns(), loadExclusions()])
  } catch (e: any) {
    state.value = String(e?.message || e).includes('404') ? 'disabled' : 'error'
  }
}
async function loadRankings() {
  const r = await api<any>(`/quant2/screener/rankings?q=${encodeURIComponent(query.value)}&category=${encodeURIComponent(category.value)}&sort=${sort.value}&limit=100`)
  rankings.value = r.items; rankTotal.value = r.total
}
async function loadExclusions() {
  const r = await api<any>('/quant2/screener/exclusions?limit=50')
  exclusions.value = r.items; exclTotal.value = r.total
}
async function loadRuns() {
  runs.value = (await api<any>('/quant2/screener/runs?limit=20')).items
}
async function runScreening() {
  busy.value = 'run'; message.value = ''
  try {
    const criteria: any = {}
    if (category.value) criteria.category = category.value
    const r = await api<any>('/quant2/screener/run', { method: 'POST', body: JSON.stringify({ criteria }) })
    message.value = `筛选 ${r.status}：参与评分 ${r.scored}，排除 ${r.excluded}，配置 ${r.config_version}`
    await load()
  } catch (e: any) { message.value = `筛选失败: ${e?.message || e}` }
  busy.value = ''
}
async function openAnalysis(code: string) {
  analysisCode.value = code
  analysis.value = await api<any>(`/quant2/screener/funds/${code}/analysis`)
  tab.value = 'analysis'
}
async function runCompare() {
  const codes = compareCodes.value.split(/[\s,，]+/).filter(Boolean)
  if (codes.length < 2 || codes.length > 10) { message.value = '对比需 2-10 只基金代码'; return }
  busy.value = 'compare'
  try {
    compareResult.value = await api<any>('/quant2/screener/compare',
      { method: 'POST', body: JSON.stringify({ codes }) })
  } catch (e: any) { message.value = `对比失败: ${e?.message || e}` }
  busy.value = ''
}
onMounted(load)
</script>

<template>
  <div class="screener">
    <div v-if="state === 'disabled'" class="panel">
      <h3>基金筛选 2.0 未启用</h3>
      <p>QUANT2_ENABLED=false（默认），筛选接口返回 404。隔离环境显式开启后显示真实筛选结果；此处不展示演示排名。</p>
    </div>
    <div v-else-if="state === 'checking'" class="panel">正在检查筛选服务…</div>
    <div v-else-if="state === 'error'" class="panel">筛选服务异常，请检查后端日志。</div>
    <template v-else>
      <div class="tabs">
        <button v-for="t in [['scan','全市场扫描'],['rankings','基金排行榜'],['analysis','深度分析'],['compare','横向对比'],['runs','筛选记录'],['coverage','覆盖与排除']]"
          :key="t[0]" :class="{ active: tab === t[0] }" @click="tab = t[0] as any">{{ t[1] }}</button>
      </div>
      <p v-if="message" class="msg">{{ message }}</p>

      <section v-if="tab === 'scan'" class="panel">
        <h3>全市场基金扫描</h3>
        <div class="kpis">
          <div><span>基金档案</span><b>{{ status.coverage.total_funds }}</b></div>
          <div><span>有净值历史</span><b>{{ status.coverage.with_nav_history }}</b></div>
          <div><span>符合评分条件</span><b>{{ status.coverage.eligible_for_scoring }}</b></div>
          <div><span>数据不足</span><b>{{ status.coverage.insufficient_data }}</b></div>
          <div><span>净值记录</span><b>{{ status.coverage.nav_records }}</b></div>
          <div><span>最近筛选</span><b>{{ status.last_run ? status.last_run.status : '无' }}</b></div>
        </div>
        <p class="note">{{ status.coverage.note }} 历史描述性评分，不构成预测或买卖信号；Qlib/Chronos 权重 0。</p>
        <h4>类型分布</h4>
        <p>{{ Object.entries(status.coverage.categories).map(([k, v]) => `${k}: ${v}`).join(' · ') }}</p>
        <h4>覆盖等级</h4>
        <p>{{ Object.entries(status.coverage.grades).map(([k, v]) => `${k}: ${v}`).join(' · ') }}</p>
        <label>限定类别 <input v-model="category" placeholder="如 混合型（留空全市场）" /></label>
        <button :disabled="busy === 'run'" @click="runScreening">{{ busy === 'run' ? '筛选中…' : '开始全市场筛选' }}</button>
      </section>

      <section v-if="tab === 'rankings'" class="panel">
        <h3>基金排行榜（同类横向标准化，共 {{ rankTotal }} 只入选）</h3>
        <div class="row">
          <input v-model="query" placeholder="代码搜索" @keyup.enter="loadRankings" />
          <input v-model="category" placeholder="类别" @keyup.enter="loadRankings" />
          <select v-model="sort" @change="loadRankings">
            <option value="composite">综合评分</option><option value="risk">风险控制</option>
            <option value="return">收益表现</option><option value="stability">稳定性</option>
            <option value="cost">成本</option>
          </select>
          <button @click="loadRankings">搜索</button>
        </div>
        <table>
          <thead><tr><th>同类排名</th><th>代码</th><th>名称</th><th>类别</th><th>综合</th><th>风险</th><th>收益</th><th>覆盖</th><th>置信</th></tr></thead>
          <tbody>
            <tr v-for="r in rankings" :key="r.fund_code" @click="openAnalysis(r.fund_code)">
              <td>{{ r.category_rank }}/{{ r.category_size }}</td><td>{{ r.fund_code }}</td>
              <td>{{ r.name }}</td><td>{{ r.category }}{{ r.share_class ? '/' + r.share_class : '' }}</td>
              <td>{{ num(r.composite_score, 1) }}</td><td>{{ num(r.risk_score, 1) }}</td>
              <td>{{ num(r.return_score, 1) }}</td><td>{{ r.coverage_grade }}</td><td>{{ r.confidence }}</td>
            </tr>
            <tr v-if="!rankings.length"><td colspan="9">暂无入选基金：先运行筛选，或数据覆盖不足（INSUFFICIENT_DATA 不进正式排名）。</td></tr>
          </tbody>
        </table>
      </section>

      <section v-if="tab === 'analysis'" class="panel">
        <h3>基金深度分析</h3>
        <div class="row">
          <input v-model="analysisCode" placeholder="基金代码，如 110011" @keyup.enter="openAnalysis(analysisCode)" />
          <button @click="openAnalysis(analysisCode)">分析</button>
        </div>
        <template v-if="analysis">
          <p><b>{{ analysis.code }} {{ analysis.name }}</b> · {{ analysis.category }}
            {{ analysis.share_class ? '/' + analysis.share_class + '类' : '' }} · 来源 {{ analysis.source }}
            · 净值口径 {{ analysis.nav_basis }} · 覆盖 {{ analysis.coverage.grade }}
            （样本 {{ analysis.coverage.samples }}，最新 {{ analysis.coverage.latest_nav_date }}）</p>
          <svg viewBox="0 0 560 160" class="chart"><path :d="navPath" fill="none" stroke="currentColor" /></svg>
          <svg viewBox="0 0 560 160" class="chart dd"><path :d="ddPath" fill="none" stroke="currentColor" /></svg>
          <div v-if="analysis.factors" class="kpis">
            <div><span>年化收益</span><b>{{ pct(analysis.factors.annualized_return) }}</b></div>
            <div><span>年化波动</span><b>{{ pct(analysis.factors.annualized_volatility) }}</b></div>
            <div><span>最大回撤</span><b>{{ pct(analysis.factors.max_drawdown) }}</b></div>
            <div><span>Sharpe</span><b>{{ num(analysis.factors.sharpe) }}</b></div>
            <div><span>Sortino</span><b>{{ num(analysis.factors.sortino) }}</b></div>
            <div><span>Calmar</span><b>{{ num(analysis.factors.calmar) }}</b></div>
            <div><span>近一年</span><b>{{ pct(analysis.factors.return_1y) }}</b></div>
            <div><span>近三年</span><b>{{ pct(analysis.factors.return_3y) }}</b></div>
          </div>
          <pre v-if="analysis.research_report" class="report">{{ analysis.research_report.report }}</pre>
        </template>
      </section>

      <section v-if="tab === 'compare'" class="panel">
        <h3>基金横向对比（2-10 只）</h3>
        <div class="row">
          <input v-model="compareCodes" placeholder="代码，空格分隔，如 110011 000001" />
          <button :disabled="busy === 'compare'" @click="runCompare">对比</button>
        </div>
        <template v-if="compareResult">
          <p v-if="compareResult.category_warning" class="msg">{{ compareResult.category_warning }}</p>
          <table>
            <thead><tr><th>代码</th><th>类别</th><th>年化</th><th>波动</th><th>回撤</th><th>Sharpe</th><th>覆盖</th></tr></thead>
            <tbody>
              <tr v-for="f in compareResult.funds" :key="f.code">
                <td>{{ f.code }} {{ f.name }}</td><td>{{ f.category }}</td>
                <td>{{ pct(f.factors?.annualized_return) }}</td>
                <td>{{ pct(f.factors?.annualized_volatility) }}</td>
                <td>{{ pct(f.factors?.max_drawdown) }}</td>
                <td>{{ num(f.factors?.sharpe) }}</td><td>{{ f.coverage.grade }}</td>
              </tr>
            </tbody>
          </table>
          <p>相关性：{{ JSON.stringify(compareResult.correlations) }}</p>
        </template>
      </section>

      <section v-if="tab === 'runs'" class="panel">
        <h3>筛选记录</h3>
        <table>
          <thead><tr><th>时间</th><th>状态</th><th>as_of</th><th>配置</th><th>总数</th><th>入选</th><th>排除</th></tr></thead>
          <tbody>
            <tr v-for="r in runs" :key="r.id">
              <td>{{ r.started_at }}</td><td>{{ r.status }}</td><td>{{ r.as_of_date }}</td>
              <td>{{ r.config_version }}</td><td>{{ r.total_funds }}</td>
              <td>{{ r.scored }}</td><td>{{ r.excluded }}</td>
            </tr>
            <tr v-if="!runs.length"><td colspan="7">暂无筛选记录。</td></tr>
          </tbody>
        </table>
      </section>

      <section v-if="tab === 'coverage'" class="panel">
        <h3>数据覆盖与排除中心（排除 {{ exclTotal }} 只，节选）</h3>
        <p>覆盖等级：{{ Object.entries(status.coverage.grades).map(([k, v]) => `${k}: ${v}`).join(' · ') }}。
           数据不足基金只展示档案与原因，不进正式排名；待补全走 nav_batch P0-P3 队列。</p>
        <table>
          <thead><tr><th>代码</th><th>名称</th><th>类别</th><th>等级</th><th>排除原因</th></tr></thead>
          <tbody>
            <tr v-for="r in exclusions" :key="r.fund_code">
              <td>{{ r.fund_code }}</td><td>{{ r.name }}</td><td>{{ r.category }}</td>
              <td>{{ r.coverage_grade }}</td><td>{{ r.exclusion_reason }}</td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>
  </div>
</template>

<style scoped>
.screener { display: flex; flex-direction: column; gap: 12px; }
.panel { padding: 16px; border: 1px solid var(--border, #ddd); border-radius: 12px; overflow-x: auto; }
.tabs { display: flex; gap: 8px; flex-wrap: wrap; }
.tabs button.active { font-weight: 700; text-decoration: underline; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; margin: 12px 0; }
.kpis div { display: flex; flex-direction: column; gap: 4px; }
.kpis span { opacity: .7; font-size: 12px; }
.row { display: flex; gap: 8px; flex-wrap: wrap; margin: 10px 0; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
th, td { padding: 6px 8px; text-align: left; border-bottom: 1px solid var(--border, #eee); }
tbody tr { cursor: pointer; }
.chart { width: 100%; height: 160px; }
.chart.dd { color: #c0392b; }
.report { white-space: pre-wrap; font-size: 13px; }
.msg, .note { opacity: .85; font-size: 13px; }
@media (max-width: 640px) { table { font-size: 12px; } }
</style>
