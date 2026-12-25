<script setup lang="ts">
// S08 智能组合配置 (S03): POST /quant2/allocation/compute.
// Candidates are caller-supplied real data (JSON); INFEASIBLE is
// rendered as-is, never replaced by a forced portfolio.
import { onMounted, ref } from 'vue'
import { api } from '../../../api'
import { classifyError, fmtMoney, fmtNum, fmtPct, nowLocalInput, parseJsonArray, toIso, useProductStatus } from '../product'
import ProductMeta from './ProductMeta.vue'
import '../product.css'

const { state, status, error, switchOn, load } = useProductStatus('allocation')
const amount = ref('')
const horizonDays = ref(90)
const riskProfile = ref('balanced')
const cutoff = ref(nowLocalInput())
const maxFunds = ref(10)
const industryCap = ref(0.4)
const cashReserve = ref(0.05)
const maxDrawdown = ref('')
const candidatesText = ref('')
const busy = ref(false)
const message = ref('')
const result = ref<any>(null)
const disabledMeta = ref<any>(null)

async function compute() {
  message.value = ''; result.value = null; disabledMeta.value = null
  let candidates: any[]
  try {
    if (!amount.value || !Number.isFinite(Number(amount.value)) || Number(amount.value) <= 0) throw new Error('投资金额必须为正数。')
    candidates = parseJsonArray(candidatesText.value, '候选基金')
    if (!candidates.length) throw new Error('候选基金为空：无候选不产出组合。')
  } catch (e: any) { message.value = e.message; return }
  busy.value = true
  try {
    result.value = await api<any>('/quant2/allocation/compute', {
      method: 'POST',
      body: JSON.stringify({
        amount: amount.value, horizon_days: horizonDays.value,
        risk_profile: riskProfile.value, cutoff: toIso(cutoff.value),
        candidates, max_funds: maxFunds.value,
        industry_cap: industryCap.value, cash_reserve_ratio: cashReserve.value,
        max_drawdown_limit: maxDrawdown.value === '' ? null : Number(maxDrawdown.value),
      }),
    })
  } catch (e: any) {
    const c = classifyError(e); message.value = c.message; disabledMeta.value = c.meta
    if (c.kind === 'disabled') await load()
  }
  busy.value = false
}
onMounted(load)
</script>

<template>
  <div class="product-page">
    <div v-if="state === 'checking'" class="panel">正在检查产品服务状态…</div>
    <div v-else-if="state === 'master-disabled'" class="banner disabled">
      <b>DISABLED</b>：QUANT2_ENABLED=false（默认），产品接口返回 404。隔离环境显式开启后显示真实配置计算；此处不展示演示组合。
    </div>
    <div v-else-if="state === 'error'" class="banner error">产品服务异常：{{ error }} <button @click="load">重试</button></div>
    <template v-else>
      <ProductMeta :meta="status" :status="switchOn ? 'ALLOCATION_ENABLED' : 'DISABLED'" />
      <div v-if="!switchOn" class="banner disabled">
        <b>DISABLED</b>：quant2_allocation_enabled=false（默认关）。表单可填写，提交将由服务端返回 403 DISABLED，不产生任何组合。
      </div>
      <section class="panel">
        <h3>智能组合配置（S03）</h3>
        <div class="form-grid">
          <label>投资金额（元）<input v-model="amount" type="number" min="0" step="0.01" placeholder="如 100000" /></label>
          <label>投资期限（天）<input v-model.number="horizonDays" type="number" min="1" max="3650" /></label>
          <label>风险偏好
            <select v-model="riskProfile">
              <option value="conservative">保守</option>
              <option value="balanced">均衡</option>
              <option value="aggressive">进取</option>
            </select>
          </label>
          <label>数据截止 cutoff<input v-model="cutoff" type="datetime-local" /></label>
          <label>基金数量上限<input v-model.number="maxFunds" type="number" min="1" max="100" /></label>
          <label>行业集中上限（0-1）<input v-model.number="industryCap" type="number" min="0" max="1" step="0.05" /></label>
          <label>现金预留比例（0-1）<input v-model.number="cashReserve" type="number" min="0" max="1" step="0.01" /></label>
          <label>最大回撤上限（可空）<input v-model="maxDrawdown" type="number" min="0" max="1" step="0.01" placeholder="如 0.15" /></label>
        </div>
        <label>候选基金 JSON 数组（真实数据，含 fund_code / score / data_grade / available_at / industry；D 级与过期评分将被服务端拒绝）
          <textarea v-model="candidatesText" placeholder='[{"fund_code":"110011","score":0.8,"data_grade":"B","available_at":"2026-12-24T00:00:00+08:00","industry":"混合"}]'></textarea>
        </label>
        <div class="row">
          <button :disabled="busy" @click="compute">{{ busy ? '计算中…' : '计算配置' }}</button>
          <span class="note">评分 EXPERIMENTAL（S02.2），非收益预测；不下单。</span>
        </div>
        <p v-if="message" class="msg">{{ message }}</p>
        <ProductMeta v-if="disabledMeta" :meta="disabledMeta" status="DISABLED" />
      </section>

      <section v-if="result" class="panel">
        <h3>配置结果 <span class="status-tag">{{ result.status }}</span></h3>
        <ProductMeta :meta="result" :status="result.status" />
        <div v-if="result.status === 'INFEASIBLE'" class="banner infeasible" style="margin-top:10px">
          INFEASIBLE：约束下无可行组合，不强行产出。原因：{{ (result.reasons || []).join('；') || '—' }}
        </div>
        <template v-else>
          <div class="kpis">
            <div><span>现金权重</span><b>{{ fmtPct(result.cash_weight) }}</b></div>
            <div><span>现金金额</span><b>{{ fmtMoney(result.cash_amount) }}</b></div>
            <div><span>加权回撤</span><b>{{ fmtPct(result.weighted_drawdown) }}</b></div>
            <div><span>加权费率</span><b>{{ fmtPct(result.weighted_fee_rate) }}</b></div>
          </div>
          <div class="scroll"><table>
            <thead><tr><th>基金代码</th><th>权重</th><th>金额</th><th>评分</th><th>数据等级</th><th>available_at</th><th>行业</th></tr></thead>
            <tbody>
              <tr v-for="p in result.positions" :key="p.fund_code">
                <td>{{ p.fund_code }}</td><td>{{ fmtPct(p.weight) }}</td><td>{{ fmtMoney(p.amount) }}</td>
                <td>{{ fmtNum(p.score) }}</td><td>{{ p.data_grade ?? '—' }}</td>
                <td>{{ p.available_at ?? '—' }}</td><td>{{ p.industry ?? '—' }}</td>
              </tr>
              <tr v-if="!result.positions?.length"><td colspan="7">无持仓产出。</td></tr>
            </tbody>
          </table></div>
          <p v-if="Object.keys(result.industry_weights || {}).length" class="note">
            行业权重：{{ Object.entries(result.industry_weights).map(([k, v]) => `${k} ${fmtPct(v as number)}`).join(' · ') }}
          </p>
        </template>
        <p v-if="result.rejected?.length" class="note">
          被拒绝候选：{{ result.rejected.map((r: any) => `${r.fund_code}（${r.reason ?? r.reasons ?? ''}）`).join('；') }}
        </p>
        <p class="note">{{ result.note }}</p>
      </section>
    </template>
  </div>
</template>
