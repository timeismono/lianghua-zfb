<script setup lang="ts">
// S02 fund screener: 6 tabs (scan / rankings / analysis / compare / runs /
// coverage-exclusions). Real API only; disabled state explicit; historical
// descriptive scores, never presented as prediction or trade signal.
import { computed, onMounted, ref } from 'vue'
import { api } from '../../../api'
import NavScreeningPanel from './NavScreeningPanel.vue'

const state = ref<'checking' | 'disabled' | 'ready' | 'error'>('checking')
const tab = ref<'scan' | 'rankings' | 'analysis' | 'compare' | 'runs' | 'coverage' | 'stability' | 'validation'>('scan')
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
const coverageDetail = ref<any>(null)
const navProgress = ref<any>(null)
const confidence = ref<any>(null)
const stability = ref<any>(null)
const validation = ref<any>(null)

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
    await Promise.all([loadRankings(), loadRuns(), loadExclusions(), loadS021()])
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
async function loadS021() {
  try {
    coverageDetail.value = await api<any>('/quant2/data/coverage/detail')
    navProgress.value = await api<any>('/quant2/data/nav-batch/progress')
    confidence.value = await api<any>('/quant2/screener/confidence?limit=20')
    stability.value = await api<any>('/quant2/screener/stability')
    validation.value = await api<any>('/quant2/screener/validation')
  } catch { /* S02.1 panels show empty state */ }
}
async function runStability() {
  busy.value = 'stability'; message.value = ''
  try {
    stability.value = await api<any>('/quant2/screener/stability/run',
      { method: 'POST', body: JSON.stringify({}) })
    message.value = `稳定性分析 ${stability.value.status}`
    await loadS021()
  } catch (e: any) { message.value = `稳定性分析失败: ${e?.message || e}` }
  busy.value = ''
}
async function runValidation() {
  busy.value = 'validation'; message.value = ''
  try {
    validation.value = await api<any>('/quant2/screener/validation/run',
      { method: 'POST', body: JSON.stringify({ horizon_days: 365, lags: [2, 3, 5], bootstrap_iterations: 500 }) })
    message.value = `历史验证 ${validation.value.status}`
    await loadS021()
  } catch (e: any) { message.value = `历史验证失败: ${e?.message || e}` }
  busy.value = ''
}
async function enqueueP0(code: string) {
  busy.value = 'enqueue-' + code
  try {
    const r = await api<any>('/quant2/data/nav-batch/enqueue',
      { method: 'POST', body: JSON.stringify({ items: [{ code, priority: 'P0' }] }) })
    message.value = r.added ? `${code} 已入队 P0（队列 ${r.queue}，已完成 ${r.done}）`
      : `${code} 已在队列/已完成，未重复入队`
    await loadS021()
  } catch (e: any) { message.value = `入队失败: ${e?.message || e}` }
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
        <button v-for="t in [['scan','全市场扫描'],['rankings','基金排行榜'],['analysis','深度分析'],['compare','横向对比'],['stability','稳定性'],['validation','历史验证'],['runs','筛选记录'],['coverage','覆盖与排除']]"
          :key="t[0]" :class="{ active: tab === t[0] }" @click="tab = t[0] as any">{{ t[1] }}</button>
      </div>
      <p class="msg"><b>FORMAL_RESEARCH BLOCKED（D02-B-C01）</b>：正式筛选/排名/因子/回测已在服务端硬阻断；历史结果为 LEGACY_UNVERIFIED 档案元数据，不作正式排名或研究结果。原始净值与覆盖诊断仍可浏览。</p>
      <p v-if="message" class="msg">{{ message }}</p>

      <NavScreeningPanel />

      <section v-if="tab === 'scan'" class="panel">
        <h3>全市场基金扫描</h3>
        <div class="kpis">
          <div><span>基金档案</span><b>{{ status.coverage.total_funds }}</b></div>
          <div><span>有净值历史</span><b>{{ status.coverage.with_nav_history }}</b></div>
          <div><span>正式可评分（门禁）</span><b>{{ status.coverage.eligible_for_scoring }}</b></div>
          <div><span>数据不足</span><b>{{ status.coverage.insufficient_data }}</b></div>
          <div><span>净值记录</span><b>{{ status.coverage.nav_records }}</b></div>
          <div><span>最近筛选</span><b>{{ status.last_run ? status.last_run.status : '无' }}</b></div>
        </div>
        <p class="note">{{ status.coverage.note }} 历史描述性评分，不构成预测或买卖信号；Qlib/Chronos 权重 0。</p>
        <h4>类型分布</h4>
        <p>{{ Object.entries(status.coverage.categories).map(([k, v]) => `${k}: ${v}`).join(' · ') }}</p>
        <h4>覆盖等级</h4>
        <p>{{ Object.entries(status.coverage.grades).map(([k, v]) => `${k}: ${v}`).join(' · ') }}</p>
        <template v-if="coverageDetail">
          <h4>覆盖率总览（S02.1，A/C 按底层主体去重）</h4>
          <div class="kpis">
            <div><span>独立主体</span><b>{{ coverageDetail.independent_entities }}</b></div>
            <div><span>Legacy 覆盖主体</span><b>{{ coverageDetail.legacy_coverage_eligible ?? coverageDetail.legacy_eligible_entities }}</b></div>
            <div><span>A/B/C/D</span><b>{{ ['A','B','C','D'].map(g => coverageDetail.grades[g]).join('/') }}</b></div>
            <div><span>档案完整度</span><b>{{ pct(coverageDetail.archive_completeness_avg) }}</b></div>
            <div><span>费率完整度</span><b>{{ pct(coverageDetail.fee_completeness_avg) }}</b></div>
            <div><span>采集进度</span><b>{{ navProgress?.progress_pct ?? 'N/A' }}%（队列 {{ navProgress?.queue ?? 0 }} / 完成 {{ navProgress?.done ?? 0 }}）</b></div>
          </div>
          <p class="note">类型覆盖：{{ Object.entries(coverageDetail.categories).map(([k, v]: any) => `${k} ${v.eligible}/${v.funds}（主体 ${v.entities}）`).join(' · ') }}</p>
          <p v-if="confidence" class="note">可信度分布：{{ Object.entries(confidence.counts).map(([k, v]) => `${k}: ${v}`).join(' · ') }}{{ confidence.status === 'NOT_RUN' ? '（尚无快照，先运行筛选/稳定性）' : '' }}</p>
        </template>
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
          <thead><tr><th>同类排名</th><th>代码</th><th>名称</th><th>类别</th><th>综合</th><th>风险</th><th>收益</th><th>覆盖</th><th>可信度</th></tr></thead>
          <tbody>
            <tr v-for="r in rankings" :key="r.fund_code" @click="openAnalysis(r.fund_code)">
              <td>{{ r.category_rank }}/{{ r.category_size }}</td><td>{{ r.fund_code }}</td>
              <td>{{ r.name }}</td><td>{{ r.category }}{{ r.share_class ? '/' + r.share_class : '' }}</td>
              <td>{{ num(r.composite_score, 1) }}</td><td>{{ num(r.risk_score, 1) }}</td>
              <td>{{ num(r.return_score, 1) }}</td><td>{{ r.coverage_grade }}</td>
              <td>{{ r.confidence }}<span v-if="r.confidence_detail" class="sub">样本 {{ r.confidence_detail.samples }} · 完整 {{ pct(r.confidence_detail.completeness) }} · 同类主体 {{ r.confidence_detail.peer_entity_count }} · 验证 {{ r.confidence_detail.validation_status || 'NOT_RUN' }}</span></td>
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
          <p v-if="analysis.cost_analysis" class="note">成本：{{ analysis.cost_analysis.status }}
            · 管理/托管费已在净值中扣除不重复计
            · 申购 {{ analysis.cost_analysis.investor_paid.subscription_fee_pct ?? '缺失' }}%
            / 赎回 {{ analysis.cost_analysis.investor_paid.redemption_fee_pct ?? '缺失' }}%
            <template v-if="analysis.cost_analysis.net_return !== null && analysis.cost_analysis.net_return !== undefined">
              · 近一年毛 {{ pct(analysis.cost_analysis.gross_return) }} → 费用后模拟 {{ pct(analysis.cost_analysis.net_return) }}</template>
            （{{ analysis.cost_analysis.channel_note }}）</p>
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

      <section v-if="tab === 'stability'" class="panel">
        <h3>评分稳定性（权重扰动 / 时间窗口 / 市场阶段）</h3>
        <button :disabled="busy === 'stability'" @click="runStability">{{ busy === 'stability' ? '分析中…' : '运行稳定性分析' }}</button>
        <p v-if="!stability || stability.status === 'NOT_RUN'" class="note">尚无持久化结果，点击运行（GET 不重算）。</p>
        <template v-else-if="stability.result">
          <p>状态 {{ stability.result.status }} · 合格 {{ stability.result.eligible_funds }} 只 / 独立主体 {{ stability.result.eligible_entities }}
            · Top20% 平均重合率 {{ pct(stability.result.mean_top20_overlap) }}
            <span v-if="stability.result.reason">· {{ stability.result.reason }}</span></p>
          <div class="scroll"><table v-if="stability.result.scenarios">
            <thead><tr><th>场景</th><th>平均排名变化</th><th>最大变化</th><th>Spearman</th><th>Top10%重合</th><th>Top20%重合</th></tr></thead>
            <tbody><tr v-for="sc in stability.result.scenarios" :key="sc.name">
              <td>{{ sc.name }}</td><td>{{ num(sc.mean_abs_rank_change) }}</td><td>{{ sc.max_rank_change ?? 'N/A' }}</td>
              <td>{{ num(sc.spearman_score, 3) }}</td><td>{{ pct(sc.top10_overlap) }}</td><td>{{ pct(sc.top20_overlap) }}</td>
            </tr></tbody></table></div>
          <h4>时间窗口（截断历史重算）</h4>
          <p>{{ Object.entries(stability.result.time_windows || {}).map(([k, v]: any) =>
            v.status === 'NOT_TESTED' ? `${k}: NOT_TESTED` : `${k}: Spearman ${num(v.spearman_score, 3)} / Top20%重合 ${pct(v.top20_overlap)}`).join(' · ') }}</p>
          <h4>极端市场敏感性</h4>
          <p v-if="stability.result.market_regimes?.status === 'NOT_TESTED'" class="note">NOT_TESTED：{{ stability.result.market_regimes.reason }}</p>
          <p v-else>{{ JSON.stringify(stability.result.market_regimes?.by_regime || {}) }}</p>
          <h4>异常/缺失检查</h4>
          <p class="note">缺失费率 {{ JSON.stringify(stability.result.anomalies?.missing_fee_counts) }}
            · 极端基金 {{ stability.result.anomalies?.extreme_fund_count }} 只
            · 公司行为 WARNING {{ stability.result.anomalies?.corporate_action_warnings }} 条</p>
          <h4>排名区间最宽基金（权重敏感）</h4>
          <div class="scroll"><table>
            <thead><tr><th>代码</th><th>类别</th><th>基准排名</th><th>区间</th><th>跨度</th></tr></thead>
            <tbody><tr v-for="f in (stability.result.fund_rank_intervals || []).slice(0, 20)" :key="f.code">
              <td>{{ f.code }}</td><td>{{ f.category }}</td><td>{{ f.base_rank }}/{{ f.category_size }}</td>
              <td>{{ f.rank_min }}–{{ f.rank_max }}</td><td>{{ f.rank_span }}</td>
            </tr></tbody></table></div>
        </template>
      </section>

      <section v-if="tab === 'validation'" class="panel">
        <h3>历史验证 walk-forward（ASSUMED_AVAILABLE_AT，延迟 2/3/5 天敏感性）</h3>
        <button :disabled="busy === 'validation'" @click="runValidation">{{ busy === 'validation' ? '验证中…' : '运行历史验证' }}</button>
        <p v-if="!validation || validation.status === 'NOT_RUN'" class="note">尚无持久化结果，点击运行（GET 不重算）。样本不足将如实 BLOCKED/PARTIAL。</p>
        <template v-else-if="validation.result">
          <p>状态 {{ validation.result.status }} · 独立主体 {{ validation.result.eligible_entities }}
            <span v-if="validation.result.reason">· {{ validation.result.reason }}</span>
            <span v-if="validation.result.partial_reasons?.length">· {{ validation.result.partial_reasons.join('；') }}</span></p>
          <template v-if="validation.result.summary">
            <div class="kpis">
              <div><span>Mean Rank IC</span><b>{{ num(validation.result.summary.mean_rank_ic, 3) }}</b></div>
              <div><span>Median IC / 标准差</span><b>{{ num(validation.result.summary.median_rank_ic, 3) }} / {{ num(validation.result.summary.ic_std, 3) }}</b></div>
              <div><span>正 IC 比例</span><b>{{ pct(validation.result.summary.positive_ic_ratio) }}</b></div>
              <div><span>Top10% 后续</span><b>{{ pct(validation.result.summary.mean_top10_forward_return) }}</b></div>
              <div><span>Top20% 后续</span><b>{{ pct(validation.result.summary.mean_top20_forward_return) }}</b></div>
              <div><span>同类等权基准</span><b>{{ pct(validation.result.summary.mean_equal_weight_forward_return) }}</b></div>
              <div><span>换手率</span><b>{{ pct(validation.result.summary.mean_turnover) }}</b></div>
              <div><span>Top组合最差回撤</span><b>{{ pct(validation.result.summary.worst_top20_portfolio_drawdown) }}</b></div>
              <div><span>Bootstrap 95% CI</span><b>{{ validation.result.bootstrap?.ci_95 ? validation.result.bootstrap.ci_95.join(' ~ ') : 'NOT_TESTED' }}</b></div>
              <div><span>费用状态</span><b>{{ validation.result.cost_status }}</b></div>
            </div>
            <h4>基准对照（Top20% 后续 / Rank IC）</h4>
            <p>{{ Object.entries(validation.result.summary.benchmarks).map(([k, v]: any) =>
              `${k}: ${pct(v.mean_top20_forward_return ?? v.mean_equal_weight_forward_return)} / IC ${num(v.mean_rank_ic, 3)}`).join(' · ') }}</p>
            <h4>延迟敏感性</h4>
            <p>{{ Object.entries(validation.result.lag_sensitivity || {}).map(([k, v]: any) =>
              `T+${k}: IC ${num(v.mean_rank_ic, 3)} / Top20% ${pct(v.mean_top20_forward_return)}`).join(' · ') }}</p>
            <div class="scroll"><table>
              <thead><tr><th>截止日</th><th>主体</th><th>Rank IC</th><th>Top10%</th><th>Top20%</th><th>等权</th><th>换手</th><th>费用后</th></tr></thead>
              <tbody><tr v-for="w in validation.result.windows" :key="w.cutoff">
                <td>{{ w.cutoff }}</td><td>{{ w.entities }}</td><td>{{ num(w.rank_ic, 3) }}</td>
                <td>{{ pct(w.top10_forward_return) }}</td><td>{{ pct(w.top20_forward_return) }}</td>
                <td>{{ pct(w.equal_weight_forward_return) }}</td><td>{{ pct(w.turnover_vs_prev_top20) }}</td>
                <td>{{ w.cost.status === 'COMPLETE' ? pct(w.cost.top20_net_return) : 'COST_DATA_INCOMPLETE（毛 ' + pct(w.cost.top20_gross_return) + '）' }}</td>
              </tr></tbody></table></div>
          </template>
          <p class="note">幸存者偏差：{{ validation.result.survivorship?.status }}。{{ validation.result.interpretation || '' }} Qlib/Chronos 权重 0。</p>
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
           数据不足基金只展示档案与原因，不进正式排名；手动关注可入队 nav_batch P0 待采集。</p>
        <p v-if="coverageDetail" class="note">档案 {{ coverageDetail.total_funds }} · 有净值 {{ coverageDetail.with_nav_history }}
          · 独立主体 {{ coverageDetail.independent_entities }} · Legacy 覆盖主体 {{ coverageDetail.legacy_coverage_eligible ?? coverageDetail.legacy_eligible_entities }}
          · 采集进度 {{ navProgress?.progress_pct ?? 'N/A' }}%（队列 {{ navProgress?.queue ?? 0 }} / 完成 {{ navProgress?.done ?? 0 }}）</p>
        <table>
          <thead><tr><th>代码</th><th>名称</th><th>类别</th><th>等级</th><th>排除原因</th><th>待采集</th></tr></thead>
          <tbody>
            <tr v-for="r in exclusions" :key="r.fund_code">
              <td>{{ r.fund_code }}</td><td>{{ r.name }}</td><td>{{ r.category }}</td>
              <td>{{ r.coverage_grade }}</td><td>{{ r.exclusion_reason }}</td>
              <td><button :disabled="busy === 'enqueue-' + r.fund_code" @click.stop="enqueueP0(r.fund_code)">关注入队 P0</button></td>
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
.sub { display: block; opacity: .7; font-size: 11px; }
.scroll { overflow-x: auto; max-width: 100%; }
.scroll table { min-width: 520px; }
@media (max-width: 640px) { table { font-size: 12px; } }
</style>
