<script setup lang="ts">
// S08 模拟持仓 (S09): sim account API, owner-isolated (cross-user
// 404), ledger physically isolated from real holdings. T+1 rules
// server-side; unconfirmed orders never enter positions.
import { onMounted, ref } from 'vue'
import { api } from '../../../api'
import { classifyError, fmtMoney, nowLocalInput, parseJsonArray, todayInput, toIso, useProductStatus } from '../product'
import ProductMeta from './ProductMeta.vue'
import '../product.css'

const { state, status, error, switchOn, productNavOn, load } = useProductStatus('sim_ledger')
const accountId = ref(localStorage.getItem('pfm_sim_account_id') ?? '')
const accountName = ref('')
const initialCash = ref('')
const account = ref<any>(null)
const busy = ref('')
const message = ref('')
const disabledMeta = ref<any>(null)

const subCode = ref(''); const subAmount = ref(''); const subAt = ref(nowLocalInput()); const subFee = ref('0')
const redCode = ref(''); const redShares = ref(''); const redAt = ref(nowLocalInput()); const redFee = ref('0')
const confirmAsOf = ref(todayInput()); const navsText = ref('')
const settleAsOf = ref(todayInput())
const lastOrder = ref<any>(null)

async function run(key: string, fn: () => Promise<void>) {
  busy.value = key; message.value = ''; disabledMeta.value = null
  try { await fn() } catch (e: any) {
    const c = classifyError(e)
    message.value = e?.status === 404 && key !== 'create'
      ? '模拟账户不存在或不属于当前用户（404，不泄露存在性）。' : c.message
    disabledMeta.value = c.meta
    if (c.kind === 'disabled') await load()
  }
  busy.value = ''
}
const createAccount = () => run('create', async () => {
  if (!accountName.value.trim() || !Number.isFinite(Number(initialCash.value)) || Number(initialCash.value) <= 0) throw new Error('账户名与初始资金（正数）必填。')
  const r = await api<any>('/quant2/sim/accounts', {
    method: 'POST',
    body: JSON.stringify({ name: accountName.value.trim(), initial_cash_cny: initialCash.value }),
  })
  accountId.value = r.id
  localStorage.setItem('pfm_sim_account_id', r.id)
  message.value = `模拟账户已创建：${r.name}（${r.id}），账本与真实持仓物理隔离。`
  await refresh()
})
const refresh = () => run('refresh', async () => {
  if (!accountId.value.trim()) throw new Error('请先创建模拟账户或填入已有账户 ID。')
  account.value = await api<any>(`/quant2/sim/accounts/${encodeURIComponent(accountId.value.trim())}`)
  localStorage.setItem('pfm_sim_account_id', accountId.value.trim())
})
const subscribe = () => run('subscribe', async () => {
  lastOrder.value = await api<any>(`/quant2/sim/accounts/${encodeURIComponent(accountId.value.trim())}/subscribe`, {
    method: 'POST',
    body: JSON.stringify({ fund_code: subCode.value.trim(), amount_cny: subAmount.value, submitted_at: toIso(subAt.value), fee_rate: subFee.value }),
  })
  message.value = `模拟申购已提交（${lastOrder.value.status}，确认日 ${lastOrder.value.confirm_date}，未确认不入持仓）。`
  await refresh()
})
const redeem = () => run('redeem', async () => {
  lastOrder.value = await api<any>(`/quant2/sim/accounts/${encodeURIComponent(accountId.value.trim())}/redeem`, {
    method: 'POST',
    body: JSON.stringify({ fund_code: redCode.value.trim(), shares: redShares.value, submitted_at: toIso(redAt.value), fee_rate: redFee.value }),
  })
  message.value = `模拟赎回已提交（${lastOrder.value.status}，现金到账 ${lastOrder.value.cash_arrival_date ?? '待定'}）。`
  await refresh()
})
const confirm = () => run('confirm', async () => {
  const navs = parseJsonArray(navsText.value, '确认净值')
  const r = await api<any>(`/quant2/sim/accounts/${encodeURIComponent(accountId.value.trim())}/confirm`, {
    method: 'POST', body: JSON.stringify({ as_of: confirmAsOf.value, navs }),
  })
  message.value = `已确认 ${r.confirmed?.length ?? 0} 笔到期订单（净值为调用方提供的真实净值）。`
  await refresh()
})
const confirmFromNav = () => run('confirm-nav', async () => {
  const r = await api<any>(`/quant2/sim/accounts/${encodeURIComponent(accountId.value.trim())}/confirm-from-nav`, {
    method: 'POST', body: JSON.stringify({ as_of: confirmAsOf.value }),
  })
  const missing = (r.missing_nav || []).map((m: any) => `${m.fund_code}@${m.nav_date}`).join('；')
  message.value = `已用真实入库净值确认 ${r.confirmed?.length ?? 0} 笔到期订单` +
    (missing ? `；无真实净值行保持待确认：${missing}（不以其他日期净值冒充）。` : '。')
  await refresh()
})
const settle = () => run('settle', async () => {
  const r = await api<any>(`/quant2/sim/accounts/${encodeURIComponent(accountId.value.trim())}/settle-cash`, {
    method: 'POST', body: JSON.stringify({ as_of: settleAsOf.value }),
  })
  message.value = `赎回现金到账结算：${fmtMoney(r.settled_cash_cny)}。`
  await refresh()
})
onMounted(async () => { await load(); if (state.value === 'ready' && switchOn.value && accountId.value) await refresh() })
</script>

<template>
  <div class="product-page">
    <div v-if="state === 'checking'" class="panel">正在检查产品服务状态…</div>
    <div v-else-if="state === 'master-disabled'" class="banner disabled">
      <b>DISABLED</b>：QUANT2_ENABLED=false（默认），产品接口返回 404。此处不展示演示持仓。
    </div>
    <div v-else-if="state === 'error'" class="banner error">产品服务异常：{{ error }} <button @click="load">重试</button></div>
    <template v-else>
      <ProductMeta :meta="status" :status="switchOn ? 'SIM_LEDGER_ENABLED' : 'DISABLED'" />
      <div v-if="!switchOn" class="banner disabled">
        <b>DISABLED</b>：quant2_sim_enabled=false（默认关）。写操作将由服务端返回 403 DISABLED，模拟账本不产生任何记录。
      </div>
      <section class="panel">
        <h3>模拟账户（S09，与真实账本物理隔离）</h3>
        <div class="form-grid">
          <label>新账户名<input v-model="accountName" placeholder="如 模拟账户1" /></label>
          <label>初始资金（元）<input v-model="initialCash" type="number" min="0" step="0.01" /></label>
          <label>账户 ID<input v-model="accountId" placeholder="创建后自动填入" /></label>
        </div>
        <div class="row">
          <button :disabled="!!busy" @click="createAccount">创建模拟账户</button>
          <button :disabled="!!busy" @click="refresh">刷新账户状态</button>
        </div>
        <p v-if="message" class="msg">{{ message }}</p>
        <ProductMeta v-if="disabledMeta" :meta="disabledMeta" status="DISABLED" />
        <template v-if="account">
          <ProductMeta :meta="account" status="SIMULATED" />
          <div class="kpis">
            <div v-for="(v, k) in account.cash" :key="k"><span>{{ k }}</span><b>{{ fmtMoney(v) }}</b></div>
          </div>
          <h4>模拟持仓（已确认份额）</h4>
          <div class="scroll"><table>
            <thead><tr><th>基金代码</th><th>份额</th></tr></thead>
            <tbody>
              <tr v-for="(v, k) in account.positions" :key="k"><td>{{ k }}</td><td>{{ v }}</td></tr>
              <tr v-if="!Object.keys(account.positions || {}).length"><td colspan="2">暂无已确认持仓（未确认订单不入持仓）。</td></tr>
            </tbody>
          </table></div>
          <h4>模拟订单历史</h4>
          <div class="scroll"><table>
            <thead><tr><th>基金</th><th>类型</th><th>状态</th><th>金额</th><th>份额</th><th>净值</th><th>提交</th><th>确认日</th><th>现金到账</th></tr></thead>
            <tbody>
              <tr v-for="(h, i) in account.history" :key="i">
                <td>{{ h.fund_code }}</td><td>{{ h.order_type }}</td><td>{{ h.status }}</td>
                <td>{{ fmtMoney(h.amount_cny) }}</td><td>{{ h.shares ?? '—' }}</td><td>{{ h.nav ?? '—' }}</td>
                <td>{{ h.submitted_at ?? '—' }}</td><td>{{ h.confirm_date ?? '—' }}</td><td>{{ h.cash_arrival_date ?? '—' }}</td>
              </tr>
              <tr v-if="!account.history?.length"><td colspan="9">暂无模拟订单。</td></tr>
            </tbody>
          </table></div>
        </template>
        <p v-else class="note">尚未加载模拟账户：创建新账户或填入已有 ID 后刷新。空状态不填充演示持仓。</p>
      </section>

      <section class="panel">
        <h3>模拟申购 / 赎回（T+1 统一规则层）</h3>
        <div class="form-grid">
          <label>申购基金代码<input v-model="subCode" maxlength="6" placeholder="6位代码" /></label>
          <label>申购金额（元）<input v-model="subAmount" type="number" min="0" step="0.01" /></label>
          <label>提交时间<input v-model="subAt" type="datetime-local" /></label>
          <label>申购费率<input v-model="subFee" type="number" min="0" max="0.99" step="0.0001" /></label>
        </div>
        <div class="row"><button :disabled="!!busy || !accountId" @click="subscribe">提交模拟申购</button></div>
        <div class="form-grid">
          <label>赎回基金代码<input v-model="redCode" maxlength="6" placeholder="6位代码" /></label>
          <label>赎回份额<input v-model="redShares" type="number" min="0" step="0.01" /></label>
          <label>提交时间<input v-model="redAt" type="datetime-local" /></label>
          <label>赎回费率<input v-model="redFee" type="number" min="0" max="0.99" step="0.0001" /></label>
        </div>
        <div class="row"><button :disabled="!!busy || !accountId" @click="redeem">提交模拟赎回</button></div>
        <p v-if="lastOrder" class="note">最近订单：{{ lastOrder.fund_code }} {{ lastOrder.order_type }} {{ lastOrder.status }}，交易日 {{ lastOrder.trade_date }}，净值日 {{ lastOrder.nav_date }}，日历依据 {{ lastOrder.calendar_basis }}。</p>
      </section>

      <section class="panel">
        <h3>确认与现金到账</h3>
        <div class="form-grid">
          <label>确认截至日期<input v-model="confirmAsOf" type="date" /></label>
          <label>现金结算截至日期<input v-model="settleAsOf" type="date" /></label>
        </div>
        <label>确认净值 JSON 数组（真实净值：fund_code / nav_date / nav）
          <textarea v-model="navsText" style="min-height:64px" placeholder='[{"fund_code":"110011","nav_date":"2026-12-24","nav":"1.2345"}]'></textarea>
        </label>
        <div v-if="!productNavOn" class="banner disabled">
          <b>DISABLED</b>：quant2_product_nav_enabled=false（默认关），「用真实净值确认」将由服务端返回 403 DISABLED。
        </div>
        <div class="row">
          <button :disabled="!!busy || !accountId" @click="confirmFromNav">用真实入库净值确认到期订单</button>
          <span class="note">按订单净值日查 quant2_fund_nav 单位净值；无净值行保持待确认并明示，不冒充。</span>
        </div>
        <div class="row">
          <button :disabled="!!busy || !accountId" @click="confirm">以调用方净值确认到期订单</button>
          <button :disabled="!!busy || !accountId" @click="settle">结算赎回现金</button>
        </div>
      </section>
    </template>
  </div>
</template>
