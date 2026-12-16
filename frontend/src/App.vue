<script setup lang="ts">
import HistoryChart from "./HistoryChart.vue"
import Portfolio from "./Portfolio.vue"
import CsvImport from './CsvImport.vue'
import QuantLab from './modules/quant/QuantLab.vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { api, type Account, type Fund, type User } from './api'

const remote = location.protocol === 'https:'
const user = ref<User | null>(null)
const accounts = ref<Account[]>([])
const funds = ref<Fund[]>([])
const busy = ref(false)
const message = ref('')
const error = ref('')
const activeTab = ref<'accounts' | 'funds' | 'portfolio' | 'quant'>(
  location.hash.startsWith('#/quant') ? 'quant' : 'accounts')
const loginForm = ref({ username: '', password: '' })
const emptyAccount = () => ({ platform: 'manual', account_label: '', currency: 'CNY', status: 'active' })
const accountForm = ref(emptyAccount())
const accountId = ref<string | null>(null)
const editingId = ref<string | null>(null)
const emptyFund = () => ({ market: 'CN', code: '', share_class: 'A', name: '', fund_type: 'unknown', currency: 'CNY' })
const fundForm = ref(emptyFund())
const isLoggedIn = computed(() => user.value !== null)

async function loadData() {
  const [accountRows, fundRows] = await Promise.all([
    api<Account[]>('/accounts'),
    api<Fund[]>('/funds'),
  ])
  accounts.value = accountRows
  funds.value = fundRows
}

function clearSession() {
  resetFund()
  user.value = null
  accounts.value = []
  funds.value = []
  activeTab.value = 'accounts'
  editAccount()
  loginForm.value = { username: '', password: '' }
}

function expired() {
  clearSession()
  error.value = '登录已过期，请重新登录'
}

async function checkSession() {
  busy.value = true
  try {
    const current = await api<User>('/auth/me')
    await loadData()
    user.value = current
  } catch (e) {
    user.value = null
    if (e instanceof Error && !['Authentication required', 'Session is invalid or expired'].includes(e.message)) {
      error.value = '暂时无法连接本机服务，请检查主机、Docker 和网络'
    }
  } finally { busy.value = false }
}

async function login() {
  if (busy.value) return
  busy.value = true; error.value = ''; message.value = ''
  try {
    const current = await api<User>('/auth/login', { method: 'POST', body: JSON.stringify(loginForm.value) })
    loginForm.value.password = ''
    await loadData()
    user.value = current
    message.value = '已登录。持仓与行情来自手工录入和本机文件。'
  } catch (e) {
    const reason = e instanceof Error ? e.message : ''
    error.value = reason === 'Invalid username or password' ? '用户名或密码错误'
      : /^(服务暂时|登录次数)/.test(reason) ? reason : '登录失败，请检查主机连接后重试'
  } finally { busy.value = false }
}

async function logout() {
  busy.value = true
  try {
    await api<void>('/auth/logout', { method: 'POST' })
    clearSession()
    if (remote) location.replace('/')
  } catch {
    clearSession()
    error.value = '无法确认服务端退出，请清除此站点的 Cookie 后再离开'
  } finally { busy.value = false }
}
function editAccount(item?: Account) {
  accountId.value = item?.id ?? null
  accountForm.value = item ? {
    platform: item.platform, account_label: item.account_label, currency: item.currency, status: item.status
  } : emptyAccount()
  error.value = ''; message.value = ''
}

async function saveAccount(remove?: Account) {
  if (busy.value) return
  if (remove && !window.confirm('确认删除账户档案「' + remove.account_label + '」？')) return
  const id = remove?.id ?? accountId.value
  busy.value = true
  error.value = ''; message.value = ''
  try {
    const path = id ? '/accounts/' + id : '/accounts'
    if (remove) {
      await api<void>(path, { method: 'DELETE' })
      accounts.value = accounts.value.filter(a => a.id !== id)
    } else {
      const row = await api<Account>(path, {
        method: id ? 'PATCH' : 'POST', body: JSON.stringify(accountForm.value),
      })
      accounts.value = id ? accounts.value.map(a => a.id === id ? row : a) : [row, ...accounts.value]
    }
    if (!remove || accountId.value === id) editAccount()
    message.value = remove ? '账户档案已删除' : '账户档案已保存'
  } catch (e) {
    error.value = e instanceof Error ? e.message : '账户操作失败'
  } finally { busy.value = false }
}
function resetFund() {
  editingId.value = null
  fundForm.value = emptyFund()
  error.value = ''; message.value = ''
}

function editFund({ id, market, code, share_class, name, fund_type, currency }: Fund) {
  error.value = ''; message.value = ''
  editingId.value = id
  fundForm.value = { market, code, share_class, name, fund_type, currency }
}

function fundError(e: unknown) {
  const reason = e instanceof Error ? e.message : '请求失败'
  if (reason === 'Fund identity already exists') return '该市场、代码和份额类别的基金已存在'
  if (reason === 'Fund is still referenced') return '该基金已被其他记录引用，无法删除'
  if (reason === 'Fund not found') return '该基金已不存在，请刷新页面后重试'
  return reason.includes('[object Object]') ? '请检查必填字段、字段长度及三位币种代码' : reason
}

async function saveFund() {
  if (busy.value) return
  busy.value = true
  error.value = ''; message.value = ''
  const id = editingId.value
  try {
    await api<Fund>(id ? '/funds/' + id : '/funds', {
      method: id ? 'PUT' : 'POST',
      body: JSON.stringify(fundForm.value),
    })
    resetFund()
    message.value = '基金档案已保存'
    funds.value = await api<Fund[]>('/funds')
  } catch (e) {
    error.value = fundError(e)
  } finally { busy.value = false }
}

async function deleteFund(item: Fund) {
  if (busy.value || !window.confirm(`确认删除基金档案「${item.name}」（${item.market} · ${item.code} · ${item.share_class} 类）？删除后无法恢复。`)) return
  busy.value = true
  error.value = ''; message.value = ''
  try {
    await api<void>('/funds/' + item.id, { method: 'DELETE' })
    if (editingId.value === item.id) resetFund()
    message.value = '基金档案已删除'
    funds.value = await api<Fund[]>('/funds')
  } catch (e) { error.value = fundError(e) }
  finally { busy.value = false }
}

type Identity = Pick<Fund, 'market' | 'code' | 'share_class'>
type DailyQuote = Identity & {
  kind: 'nav' | 'etf'
  date: string
  value: string
  source: string
  exchange?: string | null
  accumulated_nav?: string | null
  volume?: number | null
  change_pct?: string | null
}
type Snapshot = Identity & { source: string } & (
  | { kind: 'nav'; nav: string; nav_date: string }
  | { kind: 'etf'; price: string; exchange: string; traded_at: string }
)
const daily = ref<DailyQuote[]>([])
const snapshots = ref<Snapshot[]>([])
const feedStatus = ref('')
const reading = ref(false)
const labels = { nav: '场外单位净值', etf: 'ETF 收盘价' }

function matches(f: Fund, q: Identity) {
  return f.currency === 'CNY' && f.market === q.market && f.code === q.code && f.share_class === q.share_class
}

const records = computed(() => funds.value.map(item => {
  const rows = daily.value.filter(q => matches(item, q))
  return {
    item,
    groups: (['nav', 'etf'] as const).map(kind => rows.filter(q => q.kind === kind)).filter(group => group.length),
    legacy: snapshots.value.filter(q => matches(item, q) && (q.kind === 'etf' || !rows.some(r => r.kind === 'nav'))),
  }
}))

let controller: AbortController
async function readQuotes(sync = false) {
  if (reading.value) return
  const signal = controller.signal
  reading.value = true
  feedStatus.value = sync ? '正在同步本机文件…' : '正在读取历史记录…'
  try {
    let status = ''
    if (sync) {
      const result = await api<{ imported: number }>('/daily-quotes/sync', { method: 'POST', signal })
      status = '新增 ' + result.imported + ' 条 · '
    }
    const [history, local] = await Promise.allSettled([
      api<DailyQuote[]>('/daily-quotes', { signal }),
      api<Snapshot[]>('/local-quotes', { signal }),
    ])
    if (signal.aborted) return
    if (history.status === 'fulfilled') {
      daily.value = history.value
      status += daily.value.length ? '历史共 ' + daily.value.length + ' 条' : '可在下方导入 CSV，或手动同步 daily.json'
    } else { daily.value = []; status += '历史记录读取失败' }
    snapshots.value = local.status === 'fulfilled' ? local.value : []
    feedStatus.value = status + (local.status === 'rejected' ? ' · 旧快照读取失败' : '')
  } catch (e) {
    if (!signal.aborted) feedStatus.value = e instanceof Error ? e.message : '同步失败'
  } finally {
    if (!signal.aborted) reading.value = false
  }
}

watch([isLoggedIn, activeTab], ([loggedIn, tab], _, cleanup) => {
  daily.value = []
  snapshots.value = []
  if (!loggedIn || tab !== 'funds') return
  controller = new AbortController()
  cleanup(() => {
    controller.abort()
    reading.value = false
  })
  void readQuotes()
})

watch(activeTab, () => { if (isLoggedIn.value) { message.value = ''; error.value = '' } })
function openQuant() { activeTab.value = 'quant'; location.hash = '#/quant/overview' }
function syncQuantHash() {
  if (location.hash.startsWith('#/quant')) activeTab.value = 'quant'
}
onMounted(() => {
  window.addEventListener('hashchange', syncQuantHash)
  window.addEventListener('session-expired', expired)
  void checkSession()
})
onUnmounted(() => { window.removeEventListener('session-expired', expired); window.removeEventListener('hashchange', syncQuantHash) })
</script>

<template>
  <main class="shell">
    <header class="topbar">
      <a class="brand" href="#"><span class="brand-mark">PF</span><span><strong>私人基金管理</strong><small>PRIVATE FUND MANAGER · V1</small></span></a>
      <div v-if="isLoggedIn" class="user-area"><span class="status-dot"></span>{{ user?.username }}<button class="ghost-button" :disabled="busy" @click="logout">退出</button></div>
    </header>

    <section v-if="!isLoggedIn" class="login-layout">
      <div class="intro-panel"><p class="eyebrow">PRIVATE · LOCAL FIRST</p><h1>让资产记录<br /><em>清晰、有据可查。</em></h1><p class="intro-copy">查看基金历史走势、持仓成本和定投收益。财务记录保存在你的本机数据库。</p><div class="intro-foot"><span>本地优先</span><span>本机每日数据</span><span>真实交易保持禁用</span></div></div>
      <form class="login-card" @submit.prevent="login"><p class="eyebrow">SECURE ACCESS</p><h2>欢迎回来</h2><p class="muted">使用初始化时创建的个人账号登录</p><label>用户名<input v-model="loginForm.username" autocomplete="username" required /></label><label>密码<input v-model="loginForm.password" type="password" autocomplete="current-password" required /></label><button class="primary-button" :disabled="busy">{{ busy ? '正在验证…' : '安全登录' }}</button><p v-if="error" role="alert" class="feedback failure">{{ error }}</p><p class="fine-print">没有公开注册入口。请勿在此输入第三方平台密码。</p></form>
    </section>

    <section v-else class="workspace">
      <div v-if="activeTab !== 'quant'" class="welcome-row"><div><p class="eyebrow">YOUR PRIVATE WORKSPACE</p><h1>资产档案</h1><p class="muted">管理账户与基金，查看历史走势、持仓收益和定投记录。</p></div><span class="local-badge">{{ remote ? 'CLOUDFLARE · 私有连接' : '本机访问' }}</span></div>
      <div v-if="activeTab !== 'quant'" class="notice"><strong>开发阶段提示</strong><span>仅展示手工档案与本机导入数据。未连接官方行情，无交易功能。</span></div>
      <div class="tabs"><button :class="{ selected: activeTab === 'accounts' }" @click="activeTab = 'accounts'">账户档案 <b>{{ accounts.length }}</b></button><button :class="{ selected: activeTab === 'funds' }" @click="activeTab = 'funds'">基金档案 <b>{{ funds.length }}</b></button><button :class="{ selected: activeTab === 'portfolio' }" @click="activeTab = 'portfolio'">持仓看板</button><button :class="{ selected: activeTab === 'quant' }" @click="openQuant">量化智研 Quant Lab</button></div>
      <section v-if="activeTab === 'accounts'" class="content-grid">
        <form class="form-card" @submit.prevent="saveAccount()">
          <p class="eyebrow">ACCOUNT PROFILE</p>
          <h2>{{ accountId ? '编辑账户' : '添加账户' }}</h2>
          <label>平台/来源<input v-model="accountForm.platform" maxlength="40" required /></label>
          <label>账户别名<input v-model="accountForm.account_label" maxlength="80" required /></label>
          <label>记账币种<input v-model="accountForm.currency" pattern="[A-Za-z]{3}" maxlength="3" required /></label>
          <label>账户状态<select v-model="accountForm.status"><option value="active">启用</option><option value="inactive">停用</option></select></label>
          <button class="primary-button" :disabled="busy">{{ accountId ? '保存修改' : '保存账户档案' }}</button>
          <button v-if="accountId" type="button" class="ghost-button" :disabled="busy" @click="editAccount()">取消编辑</button>
        </form>
        <div class="list-card">
          <div class="card-heading"><div><p class="eyebrow">SAVED RECORDS</p><h2>账户列表</h2></div><span class="count-pill">{{ accounts.length }} 条</span></div>
          <div v-if="accounts.length" class="record-list">
            <article v-for="item in accounts" :key="item.id" class="record">
              <span class="record-icon">A</span>
              <div><strong>{{ item.account_label }}</strong><small>{{ item.platform }} · {{ item.currency }} · {{ item.status === 'active' ? '启用' : '停用' }}</small></div>
              <button class="ghost-button" :disabled="busy" @click="editAccount(item)">编辑</button>
              <button class="ghost-button" :disabled="busy" @click="saveAccount(item)">删除</button>
            </article>
          </div>
          <div v-else class="empty-state">尚无账户档案<br /><small>添加一个内部账户别名开始使用</small></div>
        </div>
      </section>
      <Portfolio v-else-if="activeTab === 'portfolio'" :accounts="accounts" :funds="funds" />
      <QuantLab v-else-if="activeTab === 'quant'" :funds="funds" :username="user?.username" />
      <section v-else class="content-grid">
        <form class="form-card" @submit.prevent="saveFund">
          <p class="eyebrow">FUND PROFILE</p>
          <h2>{{ editingId ? '编辑基金' : '添加基金' }}</h2>
          <label>市场<input v-model="fundForm.market" maxlength="24" required /></label>
          <label>基金代码<input v-model="fundForm.code" maxlength="32" required /></label>
          <label>份额类别<select v-model="fundForm.share_class">
            <option v-if="!['A', 'C', 'DEFAULT'].includes(fundForm.share_class)">{{ fundForm.share_class }}</option>
            <option>A</option><option>C</option><option>DEFAULT</option>
          </select></label>
          <label>基金名称<input v-model="fundForm.name" maxlength="160" required /></label>
          <label>基金类型<input v-model="fundForm.fund_type" maxlength="40" required /></label>
          <label>币种<input v-model="fundForm.currency" minlength="3" maxlength="3" required /></label>
          <button class="primary-button" :disabled="busy">{{ editingId ? '保存修改' : '保存基金档案' }}</button>
          <button v-if="editingId" type="button" class="ghost-button" :disabled="busy" @click="resetFund">取消编辑</button>
        </form>
        <div class="list-card">
          <div class="card-heading"><div><p class="eyebrow">SAVED RECORDS</p><h2>基金列表</h2></div><span class="count-pill">{{ funds.length }} 条</span></div>
          <div class="feed">
            <div><strong>每日数据 · 本机导入</strong><br />未接入官方授权行情源</div>
            <button class="ghost-button" :disabled="reading" @click="readQuotes(true)">手动同步</button>
            <span role="status">{{ feedStatus }}</span>
          </div>
          <div v-if="funds.length" class="record-list">
            <article v-for="{ item, groups, legacy } in records" :key="item.id">
              <div class="record">
                <span class="record-icon fund-icon">F</span>
                <div><strong>{{ item.name }}</strong><small>{{ item.market }} · {{ item.code }} · {{ item.share_class }} 类</small></div>
                <button class="ghost-button" :disabled="busy" @click="editFund(item)">编辑</button>
                <button class="ghost-button" :disabled="busy" @click="deleteFund(item)">删除</button>
              </div>
              <CsvImport v-if="item.market === 'CN' && item.currency === 'CNY'"
                :key="JSON.stringify(item)" :fund="item" :disabled="busy || reading" @saved="readQuotes()" />
              <section v-for="group in groups" :key="group[0].kind" class="quote">
                <strong>{{ labels[group[0].kind] }}　¥{{ group[0].value }}</strong>
                <div>{{ group[0].date }} · {{ group[0].exchange }} {{ group[0].source }}</div>
                <HistoryChart :rows="group" />
                <details>
                  <summary>历史记录（{{ group.length }} 条）</summary>
                  <div class="history">
                    <div v-for="q in group" :key="q.date">
                      {{ q.date }}　¥{{ q.value }}
                      <span v-if="q.change_pct != null"> · 涨跌幅 {{ q.change_pct }}%</span>
                      <span v-if="q.accumulated_nav"> · 累计净值 {{ q.accumulated_nav }}</span>
                      <span v-if="q.volume != null"> · 成交量 {{ q.volume.toLocaleString() }}</span>
                      <br />{{ q.exchange }} {{ q.source }}
                    </div>
                  </div>
                </details>
              </section>
              <div v-if="!groups.length && !reading" class="quote">暂无匹配的人民币每日记录</div>
              <div v-for="q in legacy" :key="q.kind" class="quote">
                旧快照 ·
                <template v-if="q.kind === 'nav'">单位净值 ¥{{ q.nav }} · {{ q.nav_date }}</template>
                <template v-else>{{ q.exchange }} ETF 成交价（非收盘价）¥{{ q.price }} · {{ new Date(q.traded_at).toLocaleString('zh-CN', { timeZone: 'Asia/Shanghai' }) }} 北京时间</template>
                · {{ q.source }}
              </div>
            </article>
          </div>
          <div v-else class="empty-state">尚无基金档案<br /><small>基金档案不会自动获取净值</small></div>
        </div>
      </section>
      <p v-if="message" class="feedback success">{{ message }}</p><p v-if="error" class="feedback failure">{{ error }}</p>
    </section>
    <footer><span>PRIVATE FUND MANAGER · V1.0.0-dev</span><span>个人自用 · 本地优先 · 不提供交易服务</span></footer>
  </main>
</template>

<style scoped>
.tabs { flex-wrap: wrap }
.list-card { min-width: 0 }
.feed, .quote { font-size: 12px; color: #546782; line-height: 1.8; overflow-wrap: anywhere }
.feed { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; background: #eff5fc; border-radius: 12px; padding: 12px 16px; margin-top: 12px }
.feed span { width: 100% }
.quote { margin-bottom: 12px; font-variant-numeric: tabular-nums }
.quote strong { color: #165f62; font-size: 15px }
summary { color: #3864a1; cursor: pointer }
.history { max-height: 240px; overflow-y: auto }
.history div { padding: 6px 0; border-top: 1px solid #edf0f5 }
</style>
