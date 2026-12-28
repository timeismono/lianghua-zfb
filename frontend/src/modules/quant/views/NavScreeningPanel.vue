<script setup lang="ts">
// Product-layer real-NAV screening (EXPERIMENTAL_UNVERIFIED).
// Reads stored quant2_fund_nav rows via /quant2/product/nav/*;
// descriptive metrics + transparent peer-percentile score only.
// FORMAL_RESEARCH stays BLOCKED; available_at UNKNOWN (non-PIT);
// empty/insufficient data renders honestly, never demo rows.
import { onMounted, ref } from 'vue'
import { api } from '../../../api'
import { classifyError, fmtNum, fmtPct } from '../product'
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
async function loadFunds() {
  busy.value = true; message.value = ''
  try {
    const params = new URLSearchParams({
      category: category.value, q: query.value,
      min_samples: String(minSamples.value), sort: sort.value,
      limit: '50', offset: '0',
    })
    result.value = await api<any>(`/quant2/product/nav/funds?${params}`)
  } catch (e: any) {
    message.value = classifyError(e).message
    result.value = null
  }
  busy.value = false
}
onMounted(loadCoverage)
</script>

<template>
  <section class="panel nav-screening">
    <h3>真实净值筛选（产品层 · EXPERIMENTAL_UNVERIFIED）</h3>
    <p class="note">
      基于已入库真实净值（quant2_fund_nav）的描述性指标与同类百分位实验评分；
      评分未验证、非收益预测、非投资建议。available_at=UNKNOWN（非 PIT），
      正式研究门禁 FORMAL_RESEARCH 保持 BLOCKED；无净值/样本不足基金不进表、不填充演示数据。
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
        <div><span>有真实净值</span><b>{{ coverage.funds_with_nav }}</b></div>
        <div><span>净值行数</span><b>{{ coverage.nav_rows }}</b></div>
        <div><span>最新净值日</span><b>{{ coverage.latest_nav_date ?? '—' }}</b></div>
        <div><span>available_at 未知行</span><b>{{ coverage.available_at_unknown_rows }}</b></div>
      </div>
      <div class="row">
        <input v-model="query" placeholder="代码/名称搜索" @keyup.enter="loadFunds" />
        <input v-model="category" placeholder="类别，如 混合型（留空全部）" @keyup.enter="loadFunds" />
        <label>最少样本 <input v-model.number="minSamples" type="number" min="0" max="10000" style="width:80px" /></label>
        <select v-model="sort">
          <option value="score">实验评分</option>
          <option value="return_1y">近一年收益</option>
          <option value="annualized_return">年化收益</option>
          <option value="volatility">年化波动（低优先）</option>
          <option value="max_drawdown">最大回撤（小优先）</option>
          <option value="samples">样本数</option>
        </select>
        <button :disabled="busy" @click="loadFunds">{{ busy ? '计算中…' : '筛选真实净值' }}</button>
      </div>
      <p v-if="message" class="msg">{{ message }}</p>
      <template v-if="result">
        <ProductMeta :meta="result" :status="result.status" />
        <p class="note">
          入池 {{ result.total }} 只（无净值排除 {{ result.accounting?.no_nav ?? 0 }}，
          样本不足排除 {{ result.accounting?.below_min_samples ?? 0 }}，
          类别/搜索过滤 {{ result.accounting?.filtered_out ?? 0 }}）。
        </p>
        <div class="scroll"><table>
          <thead><tr>
            <th>基金</th><th>类别</th><th>实验评分</th><th>近1年</th><th>年化</th>
            <th>波动</th><th>最大回撤</th><th>Sharpe（描述）</th><th>样本</th><th>最新净值</th><th>口径</th>
          </tr></thead>
          <tbody>
            <tr v-for="f in result.items" :key="f.fund_code">
              <td>{{ f.fund_code }} {{ f.name }}</td>
              <td>{{ f.category }}</td>
              <td>{{ fmtNum(f.experimental_score, 1) }}<span class="sub">{{ f.score_peer_scope }}/{{ f.score_peer_count }}</span></td>
              <td>{{ fmtPct(f.return_1y) }}</td>
              <td>{{ fmtPct(f.annualized_return) }}</td>
              <td>{{ fmtPct(f.annualized_volatility) }}</td>
              <td>{{ fmtPct(f.max_drawdown) }}</td>
              <td>{{ fmtNum(f.sharpe_descriptive, 2) }}</td>
              <td>{{ f.samples }}</td>
              <td>{{ f.latest_nav_date }}<span class="sub">{{ fmtNum(f.latest_unit_nav, 4) }}</span></td>
              <td>{{ f.nav_basis === 'accumulated_nav_total_return' ? '累计净值' : 'WARNING 单位净值' }}</td>
            </tr>
            <tr v-if="!result.items?.length">
              <td colspan="11">EMPTY：当前过滤下无满足样本要求的真实净值基金，不填充演示排名。</td>
            </tr>
          </tbody>
        </table></div>
        <p class="note">{{ result.note }}</p>
      </template>
    </template>
  </section>
</template>

<style scoped>
.nav-screening .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; margin: 12px 0; }
.nav-screening .kpis div { display: flex; flex-direction: column; gap: 4px; }
.nav-screening .kpis span { opacity: .7; font-size: 12px; }
.nav-screening .row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin: 10px 0; }
.nav-screening .scroll { overflow-x: auto; max-width: 100%; }
.nav-screening table { width: 100%; border-collapse: collapse; font-size: 13px; min-width: 760px; }
.nav-screening th, .nav-screening td { padding: 6px 8px; text-align: left; border-bottom: 1px solid var(--border, #2a3348); vertical-align: top; }
.nav-screening .sub { display: block; opacity: .65; font-size: 11px; }
.nav-screening .banner { padding: 12px 14px; border-radius: 10px; border: 1px solid #b58900; font-size: 13px; line-height: 1.6; }
.nav-screening .note, .nav-screening .msg { opacity: .88; font-size: 13px; line-height: 1.6; }
</style>
