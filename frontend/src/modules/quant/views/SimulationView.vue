<script setup lang="ts">
// S08 收益模拟 (S04): POST /quant2/simulation/compute. Joint
// row-wise bootstrap server-side; INSUFFICIENT_SAMPLE / PARTIAL
// rendered verbatim. Scenario quantiles are not return promises.
import { computed, onMounted, ref } from 'vue'
import { api } from '../../../api'
import { classifyError, fmtMoney, fmtPct, nowLocalInput, parseJsonArray, toIso, useProductStatus } from '../product'
import ProductMeta from './ProductMeta.vue'
import '../product.css'

const { state, status, error, switchOn, load } = useProductStatus('simulation')
const cutoff = ref(nowLocalInput())
const cashWeight = ref(0)
const amount = ref('')
const nPaths = ref(2000)
const seed = ref(20261224)
const seriesText = ref('')
const busy = ref(false)
const message = ref('')
const result = ref<any>(null)
const disabledMeta = ref<any>(null)

const horizonRows = computed(() =>
  Object.entries(result.value?.horizons ?? {})
    .map(([h, v]: [string, any]) => ({ horizon: Number(h), ...v }))
    .sort((a, b) => a.horizon - b.horizon))

async function compute() {
  message.value = ''; result.value = null; disabledMeta.value = null
  let series: any[]
  try {
    series = parseJsonArray(seriesText.value, '收益序列')
    if (!series.length) throw new Error('收益序列为空：无真实日收益数据不模拟。')
  } catch (e: any) { message.value = e.message; return }
  busy.value = true
  try {
    result.value = await api<any>('/quant2/simulation/compute', {
      method: 'POST',
      body: JSON.stringify({
        cutoff: toIso(cutoff.value), series, cash_weight: cashWeight.value,
        horizons: [7, 30, 90, 180, 365], n_paths: nPaths.value, seed: seed.value,
        amount: amount.value === '' ? null : amount.value,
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
      <b>DISABLED</b>：QUANT2_ENABLED=false（默认），产品接口返回 404。此处不展示演示模拟。
    </div>
    <div v-else-if="state === 'error'" class="banner error">产品服务异常：{{ error }} <button @click="load">重试</button></div>
    <template v-else>
      <ProductMeta :meta="status" :status="switchOn ? 'SIMULATION_ENABLED' : 'DISABLED'" />
      <div v-if="!switchOn" class="banner disabled">
        <b>DISABLED</b>：quant2_simulation_enabled=false（默认关）。提交将由服务端返回 403 DISABLED，不产生模拟结果。
      </div>
      <section class="panel">
        <h3>收益情景模拟（S04）</h3>
        <div class="form-grid">
          <label>数据截止 cutoff<input v-model="cutoff" type="datetime-local" /></label>
          <label>现金权重（0-1）<input v-model.number="cashWeight" type="number" min="0" max="0.99" step="0.01" /></label>
          <label>金额（元，可空）<input v-model="amount" type="number" min="0" step="0.01" /></label>
          <label>路径数<input v-model.number="nPaths" type="number" min="100" max="20000" step="100" /></label>
          <label>随机种子<input v-model.number="seed" type="number" /></label>
        </div>
        <label>基金日收益序列 JSON 数组（真实数据：fund_code / weight / data_grade / available_at / daily_returns[{date,daily_return}] / annual_fee_rate；D 级整单拒绝）
          <textarea v-model="seriesText" placeholder='[{"fund_code":"110011","weight":1,"data_grade":"B","available_at":"2026-12-24T00:00:00+08:00","daily_returns":[{"date":"2026-12-23","daily_return":0.001}]}]'></textarea>
        </label>
        <div class="row">
          <button :disabled="busy" @click="compute">{{ busy ? '模拟中…' : '运行模拟（7/30/90/180/365 天）' }}</button>
          <span class="note">联合 Bootstrap 保留相关性；分位数为情景分布，非收益承诺。</span>
        </div>
        <p v-if="message" class="msg">{{ message }}</p>
        <ProductMeta v-if="disabledMeta" :meta="disabledMeta" status="DISABLED" />
      </section>

      <section v-if="result" class="panel">
        <h3>模拟结果 <span class="status-tag">{{ result.status }}</span></h3>
        <ProductMeta :meta="result" :status="result.status" />
        <div class="kpis">
          <div><span>共同样本天数</span><b>{{ result.common_days }}</b></div>
          <div><span>样本区间</span><b>{{ result.sample_start ?? '—' }} ~ {{ result.sample_end ?? '—' }}</b></div>
          <div><span>年化波动</span><b>{{ fmtPct(result.annualised_volatility) }}</b></div>
        </div>
        <div v-if="result.status === 'INSUFFICIENT_SAMPLE'" class="banner infeasible">
          INSUFFICIENT_SAMPLE：共同样本不足，不产出分布。原因：{{ (result.reasons || []).join('；') || '—' }}
        </div>
        <div class="scroll"><table>
          <thead><tr><th>期限（天）</th><th>状态</th><th>费后收益 p10/p50/p90</th><th>费后均值</th><th>亏损概率</th><th>最大回撤 p50/p90</th><th>情景终值（p10/p50/p90）</th></tr></thead>
          <tbody>
            <tr v-for="r in horizonRows" :key="r.horizon">
              <td>{{ r.horizon }}</td>
              <td>{{ r.status }}<template v-if="r.status === 'INSUFFICIENT_SAMPLE'">（需 {{ r.required_days }} 天，实有 {{ r.common_days }}）</template></td>
              <td v-if="r.net_return_quantiles">{{ fmtPct(r.net_return_quantiles.p10) }} / {{ fmtPct(r.net_return_quantiles.p50) }} / {{ fmtPct(r.net_return_quantiles.p90) }}</td><td v-else>—</td>
              <td>{{ fmtPct(r.net_mean_return) }}</td>
              <td>{{ fmtPct(r.prob_loss_net) }}</td>
              <td v-if="r.max_drawdown_quantiles">{{ fmtPct(r.max_drawdown_quantiles.p50) }} / {{ fmtPct(r.max_drawdown_quantiles.p90) }}</td><td v-else>—</td>
              <td>{{ r.scenarios?.some((s: any) => s.terminal_amount) ? r.scenarios.filter((s: any) => s.terminal_amount).map((s: any) => fmtMoney(s.terminal_amount)).join(' / ') : '—' }}</td>
            </tr>
            <tr v-if="!horizonRows.length"><td colspan="7">无期限结果。</td></tr>
          </tbody>
        </table></div>
        <p v-if="result.rejected?.length" class="note">被拒绝序列：{{ result.rejected.map((r: any) => `${r.fund_code}（${r.reason ?? ''}）`).join('；') }}</p>
        <p class="note">{{ result.note }}</p>
      </section>
    </template>
  </div>
</template>
