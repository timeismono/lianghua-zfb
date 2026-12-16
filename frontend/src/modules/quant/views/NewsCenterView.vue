<script setup lang="ts">
// S02.3 金融数据与新闻资讯中心: 8 tabs, real API only
// (/api/v1/quant2/news|data/providers|market/*). Disabled/empty/error
// states explicit; no mock news. Sentiment is research layer only.
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { api } from '../../../api'

type Tab = 'overview' | 'news' | 'industry' | 'company' | 'sentiment' | 'fund' | 'market' | 'providers'
const TABS: [Tab, string][] = [
  ['overview', '金融情报总览'], ['news', '财经新闻中心'], ['industry', '行业情报中心'],
  ['company', '公司情报中心'], ['sentiment', '新闻情绪分析'], ['fund', '基金关联情报'],
  ['market', '金融数据中心'], ['providers', '数据源监控中心'],
]
function tabFromHash(): Tab {
  const m = location.hash.match(/^#\/quant\/newscenter\/(\w+)/)
  return m && TABS.some(t => t[0] === m[1]) ? (m[1] as Tab) : 'overview'
}
const tab = ref<Tab>(tabFromHash())
function setTab(t: Tab) {
  tab.value = t
  const h = `#/quant/newscenter/${t}`
  if (location.hash !== h) location.hash = h
}
const state = ref<'checking' | 'disabled' | 'ready' | 'error'>('checking')
const errorMsg = ref('')
const overview = ref<any>(null)
const news = ref<any>(null)
const providers = ref<any>(null)
const industries = ref<any>(null)
const impact = ref<any>(null)
const collection = ref<any>(null)
const query = ref('')
const sentimentFilter = ref('')
const companySymbol = ref('600519')
const company = ref<any>(null)
const fundCode = ref('110011')
const fundIntel = ref<any>(null)
const message = ref('')
const num = (v: any, d = 3) => v === null || v === undefined || !Number.isFinite(Number(v)) ? 'N/A' : Number(v).toFixed(d)
const when = (v: any) => v ? String(v).replace('T', ' ').slice(0, 16) : 'UNKNOWN'

async function load() {
  try {
    overview.value = await api<any>('/quant2/news/market-overview')
    state.value = 'ready'
  } catch (e: any) {
    state.value = String(e?.message || e).includes('404') ? 'disabled' : 'error'
    errorMsg.value = String(e?.message || e)
    return
  }
  try { news.value = await api<any>('/quant2/news?limit=50') } catch { news.value = null }
  try { providers.value = await api<any>('/quant2/data/providers') } catch { providers.value = null }
  try { industries.value = await api<any>('/quant2/market/industries') } catch { industries.value = null }
  try { impact.value = await api<any>('/quant2/news/industry-impact') } catch { impact.value = null }
  try { collection.value = await api<any>('/quant2/news/collection/status') } catch { collection.value = null }
}
async function searchNews() {
  const q = new URLSearchParams({ limit: '50' })
  if (query.value) q.set('q', query.value)
  if (sentimentFilter.value) q.set('sentiment', sentimentFilter.value)
  try { news.value = await api<any>(`/quant2/news?${q}`) } catch (e: any) { message.value = String(e?.message || e) }
}
async function loadCompany() {
  try { company.value = await api<any>(`/quant2/news/company/${companySymbol.value}`) }
  catch (e: any) { message.value = String(e?.message || e) }
}
async function loadFund() {
  try { fundIntel.value = await api<any>(`/quant2/intelligence/fund/${fundCode.value}`) }
  catch (e: any) { message.value = String(e?.message || e) }
}
const items = computed<any[]>(() => news.value?.items ?? [])
function onHash() { tab.value = tabFromHash() }
onMounted(() => { load(); window.addEventListener('hashchange', onHash) })
onUnmounted(() => window.removeEventListener('hashchange', onHash))
</script>

<template>
  <div class="q2-news">
    <div class="tabs">
      <button v-for="[t, label] in TABS" :key="t" :class="{ active: tab === t }" @click="setTab(t)">{{ label }}</button>
    </div>
    <p v-if="state === 'checking'">加载中…</p>
    <div v-else-if="state === 'disabled'" class="empty">
      <h3>金融数据与新闻资讯中心未启用</h3>
      <p>QUANT2_ENABLED=false（默认）时接口返回 404。隔离环境显式启用后显示真实数据；新闻情绪为独立研究层，不产生买卖信号。</p>
    </div>
    <p v-else-if="state === 'error'" class="empty">加载失败：{{ errorMsg }}</p>
    <template v-else>
      <p v-if="message" class="msg">{{ message }}</p>
      <section v-if="tab === 'overview'">
        <div class="cards">
          <div class="card"><span>今日新闻</span><b>{{ overview?.today_news ?? 'N/A' }}</b></div>
          <div class="card"><span>新闻总数</span><b>{{ overview?.total_news ?? 'N/A' }}</b></div>
          <div class="card"><span>今日事件</span><b>{{ overview?.today_events ?? 'N/A' }}</b></div>
          <div class="card"><span>市场情绪均值</span><b>{{ num(overview?.market_sentiment_avg) }}</b></div>
        </div>
        <h4>行业情绪分布</h4>
        <table><thead><tr><th>行业</th><th>平均情绪</th><th>新闻数</th></tr></thead>
          <tbody><tr v-for="r in overview?.industry_sentiment ?? []" :key="r.industry">
            <td>{{ r.industry }}</td><td>{{ num(r.avg_score) }}</td><td>{{ r.count }}</td></tr>
            <tr v-if="!(overview?.industry_sentiment?.length)"><td colspan="3">暂无真实数据（空状态）</td></tr>
          </tbody></table>
        <h4>数据源健康</h4>
        <ul><li v-for="s in overview?.sources ?? []" :key="s.source_id">
          {{ s.source_id }} · {{ s.status }} · 最近成功 {{ when(s.last_success_at) }}
          <span v-if="s.last_error">· {{ s.last_error }}</span></li></ul>
        <p class="note">{{ overview?.disclaimer }}</p>
      </section>

      <section v-else-if="tab === 'news'">
        <div class="bar">
          <input v-model="query" placeholder="关键词搜索" @keyup.enter="searchNews" />
          <select v-model="sentimentFilter">
            <option value="">全部情绪</option><option value="positive">利好</option>
            <option value="negative">利空</option><option value="neutral">中性</option>
          </select>
          <button @click="searchNews">搜索</button>
          <span>共 {{ news?.total ?? 0 }} 条</span>
        </div>
        <article v-for="n in items" :key="n.news_id" class="news-item">
          <a :href="n.url" target="_blank" rel="noopener noreferrer">{{ n.title }}</a>
          <p v-if="n.summary">{{ n.summary }}</p>
          <small>{{ n.source_id }} · 发布 {{ when(n.published_at) }}（{{ n.published_at_basis }}）
            · 采集 {{ when(n.fetched_at) }} · 情绪 {{ num(n.sentiment?.score) }}
            （{{ n.sentiment?.label ?? 'N/A' }}，置信 {{ num(n.sentiment?.confidence, 2) }}）
            <span v-if="n.gdelt_tone !== null && n.gdelt_tone !== undefined">· GDELT Tone {{ num(n.gdelt_tone, 2) }}（独立保存）</span>
            <span v-if="n.duplicate_of">· 重复报道（{{ n.dedup_method }}）</span></small>
          <small v-if="n.events?.length">事件：{{ n.events.join(' / ') }}</small>
          <small v-if="n.links?.length">关联：{{ n.links.map((l: any) => `${l.entity_type}:${l.entity_name || l.entity_id}`).join('；') }}</small>
        </article>
        <p v-if="!items.length" class="empty">暂无真实新闻（空状态，不展示演示数据）</p>
      </section>

      <section v-else-if="tab === 'industry'">
        <table><thead><tr><th>行业</th><th>新闻关联数</th><th>平均情绪</th></tr></thead>
          <tbody><tr v-for="r in industries?.items ?? []" :key="r.industry">
            <td>{{ r.industry }}</td><td>{{ r.news_links }}</td>
            <td>{{ num((impact?.items ?? []).find((x: any) => x.industry === r.industry)?.avg_score) }}</td></tr>
          </tbody></table>
        <p class="note">单一行业分类体系；无证据时标记 UNKNOWN，不凭关键词臆测之外的关联。</p>
      </section>

      <section v-else-if="tab === 'company'">
        <div class="bar"><input v-model="companySymbol" maxlength="6" placeholder="股票代码" />
          <button @click="loadCompany">查询公司情报</button></div>
        <div v-if="company">
          <h4>{{ company.symbol }} 相关新闻 {{ company.news?.length ?? 0 }} 条</h4>
          <article v-for="n in company.news" :key="n.news_id" class="news-item">
            <a :href="n.url" target="_blank" rel="noopener noreferrer">{{ n.title }}</a>
            <small>发布 {{ when(n.published_at) }} · 情绪 {{ num(n.sentiment?.score) }}</small>
          </article>
          <h4>基金持仓证据</h4>
          <ul><li v-for="(h, i) in company.fund_holdings_evidence" :key="i">
            基金 {{ h.fund_code }} 持有 {{ h.security_name }} {{ h.weight_pct }}%
            （{{ h.report_period }}，披露 {{ h.disclosed_on ?? 'UNKNOWN' }}）</li></ul>
          <p v-if="!company.news?.length" class="empty">暂无关联新闻（空状态）</p>
        </div>
      </section>

      <section v-else-if="tab === 'sentiment'">
        <div class="cards">
          <div class="card"><span>市场情绪均值</span><b>{{ num(overview?.market_sentiment_avg) }}</b></div>
          <div class="card" v-for="(c, label) in overview?.sentiment_labels ?? {}" :key="label">
            <span>{{ label }}</span><b>{{ c }}</b></div>
        </div>
        <table><thead><tr><th>行业</th><th>平均情绪</th><th>新闻数</th></tr></thead>
          <tbody><tr v-for="r in impact?.items ?? []" :key="r.industry">
            <td>{{ r.industry }}</td><td>{{ num(r.avg_score) }}</td><td>{{ r.news_count }}</td></tr>
            <tr v-if="!(impact?.items?.length)"><td colspan="3">暂无数据</td></tr></tbody></table>
        <p class="note">规则基线情绪（-1..+1），事实/观点/AI 判断/价格反应分离；不作投资信号。</p>
      </section>

      <section v-else-if="tab === 'fund'">
        <div class="bar"><input v-model="fundCode" maxlength="6" placeholder="基金代码" />
          <button @click="loadFund">查询基金关联</button></div>
        <div v-if="fundIntel">
          <h4>{{ fundIntel.fund_code }} {{ fundIntel.fund?.name ?? '（档案未收录）' }}</h4>
          <p class="note">{{ fundIntel.note }}</p>
          <article v-for="n in fundIntel.news" :key="n.news_id" class="news-item">
            <a :href="n.url" target="_blank" rel="noopener noreferrer">{{ n.title }}</a>
            <small v-for="(l, i) in n.links.filter((x: any) => x.entity_type === 'fund')" :key="i">
              依据：{{ l.evidence }} · 置信 {{ num(l.confidence, 2) }} · {{ l.available_at_basis }}</small>
          </article>
          <p v-if="!fundIntel.news?.length" class="empty">暂无有持仓证据支持的关联新闻（空状态）</p>
          <h4>持仓披露</h4>
          <ul><li v-for="(h, i) in fundIntel.holdings" :key="i">
            {{ h.security_name }}（{{ h.security_code }}）{{ h.weight_pct }}% · {{ h.report_period }}
            · 披露 {{ h.disclosed_on ?? 'UNKNOWN' }} · {{ h.source }}</li></ul>
        </div>
      </section>

      <section v-else-if="tab === 'market'">
        <p>股票/ETF/指数/行业/宏观/基金数据经统一 Provider 层提供；交叉验证冲突标记 DATA_SOURCE_CONFLICT，不混合计算。</p>
        <table><thead><tr><th>数据源</th><th>类型</th><th>资产</th><th>状态</th></tr></thead>
          <tbody><tr v-for="p in providers?.items ?? []" :key="p.provider_id">
            <td>{{ p.provider_name }}</td><td>{{ p.provider_type }}</td>
            <td>{{ (p.supported_assets || []).join('/') }}</td><td>{{ p.availability_status }}</td></tr>
          </tbody></table>
      </section>

      <section v-else-if="tab === 'providers'">
        <p>NEWS_ENABLED={{ providers?.news_enabled }} · 调度={{ providers?.news_scheduler_enabled }}
          · Finnhub={{ providers?.finnhub_enabled }} · LLM={{ providers?.news_llm_enabled }}（默认全关）</p>
        <div class="scroll"><table>
          <thead><tr><th>Provider</th><th>状态</th><th>Key</th><th>请求/错误/限流</th>
            <th>最近成功</th><th>最近失败</th><th>数据时间</th><th>质量</th></tr></thead>
          <tbody><tr v-for="p in providers?.items ?? []" :key="p.provider_id">
            <td>{{ p.provider_name }}</td><td>{{ p.availability_status }}</td><td>{{ p.api_key_status }}</td>
            <td>{{ p.request_count }}/{{ p.error_count }}/{{ p.rate_limited_count }}</td>
            <td>{{ when(p.last_success_at) }}</td><td>{{ when(p.last_failure_at) }}</td>
            <td>{{ when(p.last_data_at) }}</td><td>{{ p.data_quality }}</td></tr></tbody>
        </table></div>
        <h4>采集运行</h4>
        <ul><li v-for="r in collection?.runs ?? []" :key="r.id">
          {{ r.source_id }} · {{ r.status }} · 抓取 {{ r.fetched }} 入库 {{ r.inserted }}
          重复 {{ r.duplicates }} <span v-if="r.error">· {{ r.error }}</span></li></ul>
      </section>
    </template>
  </div>
</template>

<style scoped>
.q2-news { padding: 4px 2px; }
.tabs { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 14px; }
.tabs button { padding: 6px 12px; border-radius: 8px; border: 1px solid var(--border, #ddd);
  background: transparent; cursor: pointer; color: inherit; }
.tabs button.active { font-weight: 700; border-color: currentColor; }
.cards { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; }
.card { border: 1px solid var(--border, #ddd); border-radius: 10px; padding: 10px 14px;
  display: flex; flex-direction: column; gap: 4px; min-width: 120px; }
.card b { font-size: 20px; }
table { border-collapse: collapse; width: 100%; margin: 8px 0 16px; }
th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--border, #eee); }
.bar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; align-items: center; }
.news-item { border-bottom: 1px solid var(--border, #eee); padding: 10px 0; display: flex;
  flex-direction: column; gap: 4px; }
.empty, .note { opacity: .75; }
.scroll { overflow-x: auto; }
@media (max-width: 480px) { .card { min-width: 44%; } table { font-size: 13px; } }
</style>
