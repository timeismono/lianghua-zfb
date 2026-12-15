<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, type Account, type Fund } from './api'

type Key = { account_id: string; fund_id: string; kind: 'nav' | 'etf' }
type Totals = { cost: string; value: string | null; profit: string | null }
type Position = Key & Totals & {
  shares: string; average: string; price: string | null; date: string | null
}
type Entry = Key & {
  id: string; date: string; shares: string; cost: string; recurring: boolean; profit: string | null
}
type Portfolio = { positions: Position[]; totals: Totals; entries: Entry[] }
const props = defineProps<{ accounts: Account[]; funds: Fund[] }>()
const accountsCN = computed(() => props.accounts.filter(a => a.currency === 'CNY' && a.status === 'active'))
const fundsCN = computed(() => props.funds.filter(f => f.market === 'CN' && f.currency === 'CNY'))
const data = ref<Portfolio>()
const busy = ref(false)
const error = ref('')
const onlyRecurring = ref(false)
const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' })
const draft = ref({ account_id: '', fund_id: '', kind: 'nav', date: today, shares: '', cost: '', recurring: false })
const labels = { nav: '场外单位净值', etf: 'ETF 收盘价' }
function fundName(f: Fund) {
  return [f.name, f.code, f.share_class].join(' · ')
}
function title(row: Key) {
  const f = props.funds.find(x => x.id === row.fund_id)
  const a = props.accounts.find(x => x.id === row.account_id)
  return [a?.account_label, f && fundName(f), labels[row.kind]].join(' / ')
}
function money(value: string | null) {
  return value === null ? '待估值' : '¥' + value
}
function rate(profit: string | null, cost: string) {
  return profit === null || !Number(cost) ? '—' : (100 * Number(profit) / Number(cost)).toFixed(2) + '%'
}
const basis = computed(() => Number(data.value?.totals.value) > 0 ? 'value' : 'cost')
const recurring = computed(() => {
  const rows = data.value?.entries.filter(e => e.recurring) ?? []
  function sum(field: 'cost' | 'profit') {
    const cents = rows.reduce((acc, e) => acc + BigInt((e[field] ?? '0').replace('.', '')), 0n)
    const digits = String(cents < 0n ? -cents : cents).padStart(3, '0')
    return (cents < 0n ? '-' : '') + digits.slice(0, -2) + '.' + digits.slice(-2)
  }
  return { rows, cost: sum('cost'), profit: rows.some(e => e.profit === null) ? null : sum('profit') }
})

async function refresh(write?: () => Promise<unknown>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  let saved = false
  try {
    if (write) {
      await write()
      saved = true
      data.value = undefined
    }
    data.value = await api<Portfolio>('/portfolio')
  } catch (e) {
    data.value = undefined
    const reason = e instanceof Error ? e.message : '请求失败'
    error.value = (saved ? '已更改，请刷新看板。' : '') +
      (reason.includes('[object Object]') ? '请检查日期、份额和成本精度' : reason)
  } finally { busy.value = false }
}
function save() {
  void refresh(async () => {
    await api('/portfolio/entries', { method: 'POST', body: JSON.stringify(draft.value) })
    draft.value.shares = ''; draft.value.cost = ''
    onlyRecurring.value = false
  })
}
function remove(e: Entry) {
  if (window.confirm('确认删除本机记录？' + title(e) + ' · ' + e.date + ' · ' + money(e.cost))) {
    void refresh(() => api('/portfolio/entries/' + e.id, { method: 'DELETE' }))
  }
}
onMounted(() => refresh())
</script>

<template>
  <section class="dashboard">
    <div class="list-card">
      <div class="card-heading">
        <div><p class="eyebrow">PORTFOLIO · CNY</p><h2>持仓总览</h2></div>
        <button class="ghost-button" :disabled="busy" @click="refresh()">{{ busy ? '处理中…' : '刷新看板' }}</button>
      </div>
      <p v-if="error" class="feedback failure" role="alert">{{ error }}</p>
      <template v-if="data">
        <div class="metrics">
          <div>总成本（含费）<strong>{{ money(data.totals.cost) }}</strong></div>
          <div>总市值<strong>{{ money(data.totals.value) }}</strong></div>
          <div>浮动收益<strong>{{ money(data.totals.profit) }}</strong></div>
          <div>持有收益率<strong>{{ rate(data.totals.profit, data.totals.cost) }}</strong></div>
        </div>
        <p v-if="!data.positions.length">尚无持仓，请先建立人民币账户和境内基金档案，再录入剩余份额。</p>
        <template v-else>
          <h3>资产分布 · 按{{ basis === 'value' ? '市值' : '成本' }}</h3>
          <p v-if="data.totals.value === null">部分持仓缺价或价格早于最后一笔记录，暂不计算总市值和总收益。</p>
          <article v-for="p in data.positions" :key="p.account_id + p.fund_id + p.kind">
            <b>{{ title(p) }}</b>
            <span class="weight">{{ rate(p[basis], data.totals[basis]!) }}</span>
            <progress :value="Number(p[basis])" :max="Number(data.totals[basis])" aria-label="持仓占比" />
            {{ p.shares }} 份 · 平均成本 {{ money(p.average) }} · 总成本 {{ money(p.cost) }}<br />
            {{ p.date ? p.date + ' · ' + money(p.price) : '缺少每日价格' }}
            <span v-if="p.date && p.value === null"> · 价格过早</span><br />
            市值 {{ money(p.value) }}　浮动收益 {{ money(p.profit) }}　{{ rate(p.profit, p.cost) }}
          </article>
        </template>
      </template>
    </div>
    <div class="content-grid">
      <form class="form-card" @submit.prevent="save">
        <h2>手工记录持仓</h2>
        <p>请选择启用的账户，只记录剩余份额及对应成本。不会下单或扣款。</p>
        <fieldset :disabled="busy">
          <label>人民币账户<select v-model="draft.account_id" required>
            <option disabled value="">选择账户</option>
            <option v-for="a in accountsCN" :key="a.id" :value="a.id">{{ a.account_label }} · {{ a.platform }}</option>
          </select></label>
          <label>境内人民币基金<select v-model="draft.fund_id" required>
            <option disabled value="">选择基金</option>
            <option v-for="f in fundsCN" :key="f.id" :value="f.id">{{ fundName(f) }}</option>
          </select></label>
          <label>估值依据<select v-model="draft.kind"><option v-for="(text,key) in labels" :key="key" :value="key">{{ text }}</option></select></label>
          <label>记录日期<input v-model="draft.date" type="date" :max="today" required /></label>
          <label>份额<input v-model="draft.shares" inputmode="decimal" pattern="[0-9]+([.][0-9]{1,6})?" placeholder="最多 6 位小数" required /></label>
          <label>含费总成本（元）<input v-model="draft.cost" inputmode="decimal" pattern="[0-9]+([.][0-9]{1,2})?" placeholder="最多 2 位小数" required /></label>
          <label><input type="checkbox" v-model="draft.recurring" /> 计入定投分析</label>
          <button class="primary-button">保存本机记录</button>
        </fieldset>
      </form>
      <section v-if="data" class="list-card">
        <p class="eyebrow">RECURRING</p><h2>定投分析 · {{ recurring.rows.length }} 笔</h2>
        <div class="metrics">
          <div>定投成本<strong>{{ money(recurring.cost) }}</strong></div>
          <div>浮动收益<strong>{{ money(recurring.profit) }}</strong></div>
          <div>收益率<strong>{{ rate(recurring.profit, recurring.cost) }}</strong></div>
        </div>
        <p>逐笔按分舍入后汇总，可能与合并估值相差几分。收益率为浮动收益除以成本，未年化。</p>
        <div class="card-heading"><h3>记录明细</h3><label><input v-model="onlyRecurring" type="checkbox" /> 仅定投</label></div>
        <article v-for="e in onlyRecurring ? recurring.rows : data.entries" :key="e.id">
          <button class="ghost-button" :disabled="busy" @click="remove(e)">删除</button>
          <b>{{ e.date }} · {{ e.recurring ? '定投' : '普通' }}</b><br />
          {{ title(e) }}<br />
          {{ e.shares }} 份 · 成本 {{ money(e.cost) }} · 收益 {{ money(e.profit) }} · {{ rate(e.profit, e.cost) }}
        </article>
      </section>
    </div>
  </section>
</template>

<style scoped>
.dashboard { display:grid; gap:20px; font-size:13px; color:#536780; font-variant-numeric:tabular-nums; overflow-wrap:anywhere }
.dashboard > *, .content-grid > * { min-width:0 }
.metrics { display:grid; grid-template-columns:repeat(auto-fit,minmax(125px,1fr)); gap:10px; margin:16px 0 }
.metrics div { background:#f1f7fa; border-radius:12px; padding:14px }
.metrics strong { display:block; color:#165f62; font-size:18px; margin-top:6px }
article { line-height:1.9; padding:14px 0; border-top:1px solid #edf0f5 }
article b, h2, h3 { color:#25395b }
article button, .weight { float:right }
progress { width:100%; display:block; margin:8px 0; height:9px; accent-color:#197b77 }
fieldset { border:0; margin:0; padding:0; min-width:0 }
.form-card input[type=checkbox] { display:inline; width:auto; margin:0; vertical-align:middle }
</style>
