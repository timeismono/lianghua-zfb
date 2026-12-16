<script setup lang="ts">
// Quant Lab 2.0 S01 data center. Real API only (/quant2/data/*); when
// QUANT2_ENABLED=false the API answers 404 and this page shows the
// explicit disabled state. No demo data is ever shown as real.
import { computed, onMounted, ref } from 'vue'
import { api } from '../../../api'

const state = ref<'checking' | 'disabled' | 'ready' | 'error'>('checking')
const status = ref<any>(null)
const funds = ref<any[]>([])
const total = ref(0)
const query = ref('')
const selected = ref<any>(null)
const navRows = ref<any[]>([])
const syncHistory = ref<any[]>([])
const quality = ref<any[]>([])
const busy = ref('')
const message = ref('')

const navPath = computed(() => {
  const rows = navRows.value.slice(-180)
  if (rows.length < 2) return ''
  const vals = rows.map(r => Number(r.accumulated_nav ?? r.unit_nav))
  const min = Math.min(...vals), max = Math.max(...vals), span = max - min || 1
  return rows.map((_r, i) => `${i === 0 ? 'M' : 'L'}${(i / (rows.length - 1) * 560).toFixed(1)},${(150 - (vals[i] - min) / span * 140).toFixed(1)}`).join(' ')
})

async function load() {
  try {
    status.value = await api<any>('/quant2/data/status')
    state.value = 'ready'
    await search(); await loadPanels()
  } catch (e: any) {
    state.value = String(e?.message || e).includes('404') ? 'disabled' : 'error'
  }
}
async function search() {
  const r = await api<any>(`/quant2/data/funds?q=${encodeURIComponent(query.value)}&limit=30`)
  funds.value = r.items; total.value = r.total
}
async function loadPanels() {
  syncHistory.value = (await api<any>('/quant2/data/sync/history?limit=10')).items
  quality.value = (await api<any>('/quant2/data/quality?limit=20')).items
}
async function openFund(code: string) {
  selected.value = await api<any>(`/quant2/data/funds/${code}`)
  navRows.value = (await api<any>(`/quant2/data/funds/${code}/nav?limit=2000`)).items
}
async function runSync(kind: string, body: any) {
  busy.value = kind; message.value = ''
  try {
    const r = await api<any>(`/quant2/data/sync/${kind}`, { method: 'POST', body: JSON.stringify(body) })
    message.value = `${kind}: ${r.status} fetched=${r.fetched} inserted=${r.inserted} invalid=${r.invalid}${r.error ? ' error=' + r.error : ''}`
    await load()
  } catch (e: any) { message.value = `${kind} 失败: ${e?.message || e}` }
  busy.value = ''
}
onMounted(load)
</script>

<template>
  <div class="q2dc">
    <div v-if="state === 'checking'" class="card">正在检查数据中心状态…</div>
    <div v-else-if="state === 'disabled'" class="card">
      <h3>数据中心未启用</h3>
      <p>QUANT2_ENABLED=false（默认）。启用需在隔离环境显式设置 QUANT2_ENABLED=true 与 AKSHARE_ENABLED=true；此处不展示任何演示数据冒充真实数据。</p>
    </div>
    <div v-else-if="state === 'error'" class="card">数据中心接口异常，请检查后端日志。</div>
    <template v-else>
      <div class="kpis">
        <div class="card"><span>已收录基金</span><b>{{ status.funds }}</b></div>
        <div class="card"><span>ETF</span><b>{{ status.etfs }}</b></div>
        <div class="card"><span>指数</span><b>{{ status.indices }}</b></div>
        <div class="card"><span>历史净值记录</span><b>{{ status.nav_records }}</b></div>
        <div class="card"><span>失败任务</span><b>{{ status.failed_runs }}</b></div>
        <div class="card"><span>质量评分</span><b>{{ status.quality_score ?? '—' }}</b></div>
      </div>
      <div class="card">
        <h3>数据源状态</h3>
        <p v-for="s in status.sources" :key="s.provider">
          {{ s.provider }}：{{ s.status }}<span v-if="s.version"> v{{ s.version }}</span>
          <span v-if="s.detail"> · {{ s.detail }}</span>
        </p>
        <p v-if="status.last_sync">最后同步：{{ status.last_sync.job_type }} {{ status.last_sync.status }} {{ status.last_sync.started_at }}</p>
        <div class="actions">
          <button :disabled="!!busy" @click="runSync('funds', {})">同步基金列表</button>
          <button :disabled="!!busy || !selected" @click="runSync('nav', { codes: [selected.code] })">增量同步所选基金净值</button>
          <button :disabled="!!busy" @click="runSync('market', { etf_codes: ['510300'], index_codes: ['000300'], days: 365 })">同步 ETF/指数样本</button>
        </div>
        <p v-if="message" class="msg">{{ message }}</p>
      </div>
      <div class="cols">
        <div class="card">
          <h3>基金档案（共 {{ total }}）</h3>
          <input v-model="query" placeholder="代码或名称搜索" @keyup.enter="search" />
          <button @click="search">搜索</button>
          <table>
            <tr v-for="f in funds" :key="f.code" @click="openFund(f.code)">
              <td>{{ f.code }}</td><td>{{ f.name }}</td><td>{{ f.fund_type || '—' }}</td>
              <td>{{ f.share_class || '—' }}</td><td>{{ f.source }}</td>
            </tr>
          </table>
          <p v-if="!funds.length">暂无数据，请先同步基金列表。</p>
        </div>
        <div class="card" v-if="selected">
          <h3>{{ selected.code }} {{ selected.name }}</h3>
          <p>类型 {{ selected.fund_type || '—' }} · 公司 {{ selected.company || '未采集' }} ·
             份额 {{ selected.share_class || '—' }} · 来源 {{ selected.source }} ·
             抓取 {{ selected.fetched_at }} · 净值记录 {{ selected.nav_records }}</p>
          <svg v-if="navPath" viewBox="0 0 560 160" class="chart"><path :d="navPath" fill="none" stroke="#4f8cff" stroke-width="2" /></svg>
          <table>
            <tr><th>日期</th><th>单位净值</th><th>累计净值</th><th>日增长率%</th><th>来源</th><th>质量</th></tr>
            <tr v-for="n in navRows.slice(-10).reverse()" :key="n.nav_date">
              <td>{{ n.nav_date }}</td><td>{{ n.unit_nav }}</td><td>{{ n.accumulated_nav || '—' }}</td>
              <td>{{ n.daily_growth_pct || '—' }}</td><td>{{ n.source }}</td><td>{{ n.quality_status }}</td>
            </tr>
          </table>
          <p>available_at：{{ selected.latest_nav?.available_at || '未知（上游未提供真实披露时间，不伪造）' }}</p>
        </div>
      </div>
      <div class="cols">
        <div class="card">
          <h3>同步中心</h3>
          <table>
            <tr v-for="r in syncHistory" :key="r.id">
              <td>{{ r.job_type }}</td><td>{{ r.status }}</td>
              <td>抓取 {{ r.fetched }} 入库 {{ r.inserted }} 异常 {{ r.invalid }}</td>
              <td>{{ r.error || '' }}</td>
            </tr>
          </table>
          <p v-if="!syncHistory.length">暂无同步记录。</p>
        </div>
        <div class="card">
          <h3>数据质量中心</h3>
          <table>
            <tr v-for="(q, i) in quality" :key="i">
              <td>{{ q.entity_key }}</td><td>{{ q.check_name }}</td><td>{{ q.status }}</td><td>{{ q.detail }}</td>
            </tr>
          </table>
          <p v-if="!quality.length">暂无质量异常记录。</p>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.q2dc { display: grid; gap: 14px; }
.kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; }
.cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 14px; }
.card { border: 1px solid var(--q-border, #2a3348); border-radius: 12px; padding: 14px; }
.kpis b { display: block; font-size: 24px; margin-top: 6px; }
table { width: 100%; border-collapse: collapse; font-size: 13px; }
td, th { padding: 5px 6px; text-align: left; border-bottom: 1px solid rgba(128,140,170,.18); }
tr { cursor: pointer; }
.chart { width: 100%; height: 160px; }
.actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 10px; }
.msg { word-break: break-all; }
</style>
