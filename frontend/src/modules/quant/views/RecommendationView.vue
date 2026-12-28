<script setup lang="ts">
// S08 操作计划 (S07): POST /quant2/recommendation/compute.
// NO_ACTION is the honest default without valid signals; every
// recommendation requires user confirmation, no auto-trading.
import { onMounted, ref } from 'vue'
import { api } from '../../../api'
import { classifyError, fmtMoney, nowLocalInput, parseJsonArray, toIso, useProductStatus } from '../product'
import ProductMeta from './ProductMeta.vue'
import '../product.css'

const { state, status, error, switchOn, productNavOn, load } = useProductStatus('recommendation')
const cutoff = ref(nowLocalInput())
const totalAmount = ref('')
const allocationStatus = ref('')
const simulationStatus = ref('')
const candidatesText = ref('')
const holdingsText = ref('')
const positionsText = ref('')
const busy = ref(false)
const message = ref('')
const result = ref<any>(null)
const disabledMeta = ref<any>(null)

async function compute() {
  message.value = ''; result.value = null; disabledMeta.value = null
  let candidates: any[] = [], holdings: any[] = [], positions: any[] = []
  try {
    if (!totalAmount.value || !Number.isFinite(Number(totalAmount.value)) || Number(totalAmount.value) <= 0) throw new Error('总金额必须为正数。')
    if (candidatesText.value.trim()) candidates = parseJsonArray(candidatesText.value, '候选信号')
    if (holdingsText.value.trim()) holdings = parseJsonArray(holdingsText.value, '当前持仓')
    if (positionsText.value.trim()) positions = parseJsonArray(positionsText.value, '配置仓位')
  } catch (e: any) { message.value = e.message; return }
  busy.value = true
  try {
    result.value = await api<any>('/quant2/recommendation/compute', {
      method: 'POST',
      body: JSON.stringify({
        cutoff: toIso(cutoff.value), total_amount: totalAmount.value,
        candidates, holdings,
        allocation_status: allocationStatus.value || null,
        allocation_positions: positions,
        simulation_status: simulationStatus.value || null,
      }),
    })
  } catch (e: any) {
    const c = classifyError(e); message.value = c.message; disabledMeta.value = c.meta
    if (c.kind === 'disabled') await load()
  }
  busy.value = false
}
const navBusy = ref(false)
const navMessage = ref('')
const navResult = ref<any>(null)
const navRisk = ref('balanced')
async function computeFromNav() {
  navMessage.value = ''; navResult.value = null
  if (!totalAmount.value || !Number.isFinite(Number(totalAmount.value)) || Number(totalAmount.value) <= 0) {
    navMessage.value = '总金额必须为正数。'; return
  }
  navBusy.value = true
  try {
    navResult.value = await api<any>('/quant2/product/nav/recommendation', {
      method: 'POST',
      body: JSON.stringify({ total_amount: totalAmount.value, risk_profile: navRisk.value }),
    })
  } catch (e: any) {
    const c = classifyError(e); navMessage.value = c.message
    if (c.kind === 'disabled') await load()
  }
  navBusy.value = false
}
onMounted(load)
</script>

<template>
  <div class="product-page">
    <div v-if="state === 'checking'" class="panel">正在检查产品服务状态…</div>
    <div v-else-if="state === 'master-disabled'" class="banner disabled">
      <b>DISABLED</b>：QUANT2_ENABLED=false（默认），产品接口返回 404。此处不展示演示操作计划。
    </div>
    <div v-else-if="state === 'error'" class="banner error">产品服务异常：{{ error }} <button @click="load">重试</button></div>
    <template v-else>
      <ProductMeta :meta="status" :status="switchOn ? 'RECOMMENDATION_ENABLED' : 'DISABLED'" />
      <div v-if="!switchOn" class="banner disabled">
        <b>DISABLED</b>：quant2_recommendation_enabled=false（默认关）。提交将由服务端返回 403 DISABLED，不产生建议。
      </div>
      <section class="panel">
        <h3>真实净值操作计划（产品层 · EXPERIMENTAL_UNVERIFIED）</h3>
        <p class="note">
          实验评分未验证 + available_at=UNKNOWN（非 PIT）+ 正式研究 BLOCKED，
          本入口恒为 <b>NO_ACTION</b>，不产生买卖建议；附带描述性配置仅作假设参考，非操作建议。
        </p>
        <div v-if="!productNavOn" class="banner disabled">
          <b>DISABLED</b>：quant2_product_nav_enabled=false（默认关）。提交将由服务端返回 403 DISABLED。
        </div>
        <div class="form-grid">
          <label>总金额（元）<input v-model="totalAmount" type="number" min="0" step="0.01" /></label>
          <label>风险偏好
            <select v-model="navRisk">
              <option value="conservative">保守</option>
              <option value="balanced">均衡</option>
              <option value="aggressive">进取</option>
            </select>
          </label>
        </div>
        <div class="row">
          <button :disabled="navBusy" @click="computeFromNav">{{ navBusy ? '评估中…' : '基于真实净值评估（默认 NO_ACTION）' }}</button>
        </div>
        <p v-if="navMessage" class="msg">{{ navMessage }}</p>
        <template v-if="navResult">
          <div class="banner noaction">
            NO_ACTION：当前无已验证信号，不产生操作建议。原因：{{ (navResult.reasons || []).join('；') }}
          </div>
          <ProductMeta :meta="navResult" :status="navResult.status" />
          <p class="note">
            假设性描述配置（非操作建议）：{{ navResult.hypothetical_allocation?.status }}
            <template v-if="navResult.hypothetical_allocation?.positions?.length">
              · {{ navResult.hypothetical_allocation.positions.map((pos: any) => `${pos.fund_code} ${pos.name} ${(pos.weight * 100).toFixed(1)}%`).join('；') }}
            </template>
          </p>
          <p class="note">{{ navResult.note }}</p>
        </template>
      </section>

      <section class="panel">
        <h3>操作计划（S07 · 调用方提供数据）</h3>
        <div class="form-grid">
          <label>数据截止 cutoff<input v-model="cutoff" type="datetime-local" /></label>
          <label>总金额（元）<input v-model="totalAmount" type="number" min="0" step="0.01" /></label>
          <label>S03 配置状态（可空）
            <select v-model="allocationStatus">
              <option value="">未提供</option><option>FEASIBLE</option><option>INFEASIBLE</option>
            </select>
          </label>
          <label>S04 模拟状态（可空）
            <select v-model="simulationStatus">
              <option value="">未提供</option><option>OK</option><option>PARTIAL</option><option>INSUFFICIENT_SAMPLE</option>
            </select>
          </label>
        </div>
        <label>候选信号 JSON 数组（真实数据：fund_code / score / data_grade / available_at / source / nav_value / nav_date / model_version；未验证模型权重 0 不得为依据）
          <textarea v-model="candidatesText" placeholder='[{"fund_code":"110011","score":0.8,"data_grade":"B","available_at":"2026-12-24T00:00:00+08:00","source":"screener","nav_value":"1.2345","nav_date":"2026-12-23"}]'></textarea>
        </label>
        <label>当前持仓 JSON 数组（可空：fund_code / shares / market_value）
          <textarea v-model="holdingsText" style="min-height:64px" placeholder='[{"fund_code":"110011","shares":"1000","market_value":"1234.50"}]'></textarea>
        </label>
        <label>S03 配置仓位 JSON 数组（可空：fund_code / weight / amount）
          <textarea v-model="positionsText" style="min-height:64px" placeholder='[{"fund_code":"110011","weight":0.5,"amount":"50000"}]'></textarea>
        </label>
        <div class="row">
          <button :disabled="busy" @click="compute">{{ busy ? '计算中…' : '生成操作计划' }}</button>
          <span class="note">无有效信号默认 NO_ACTION；建议须用户确认，无自动交易。</span>
        </div>
        <p v-if="message" class="msg">{{ message }}</p>
        <ProductMeta v-if="disabledMeta" :meta="disabledMeta" status="DISABLED" />
      </section>

      <section v-if="result" class="panel">
        <h3>操作计划结果 <span class="status-tag">{{ result.status }}</span></h3>
        <ProductMeta :meta="result" :status="result.status" />
        <div v-if="result.status === 'NO_ACTION'" class="banner noaction" style="margin-top:10px">
          NO_ACTION：当前无有效信号，不产生操作建议。原因：{{ (result.reasons || []).join('；') || '—' }}
        </div>
        <div v-else class="scroll"><table>
          <thead><tr><th>基金</th><th>动作</th><th>金额</th><th>触发条件</th><th>数据时间/来源</th><th>净值依据</th><th>有效期</th><th>失效条件</th><th>风险提示</th><th>确认</th></tr></thead>
          <tbody>
            <tr v-for="(r, i) in result.recommendations" :key="i">
              <td>{{ r.fund_code }}</td><td><b>{{ r.action }}</b></td><td>{{ fmtMoney(r.amount) }}</td>
              <td>{{ r.trigger_condition }}</td>
              <td>{{ r.data_time ?? '—' }}<br />{{ r.data_source ?? '—' }}</td>
              <td>{{ r.nav_basis ?? '—' }}</td>
              <td>{{ r.valid_from ?? '—' }} ~ {{ r.valid_until ?? '—' }}</td>
              <td>{{ r.invalidation_condition }}</td>
              <td>{{ r.risk_warning }}</td>
              <td>{{ r.requires_confirmation ? '须用户确认' : '—' }}<br /><span class="note">{{ r.model_version ?? '' }} {{ r.basis ?? '' }}</span></td>
            </tr>
            <tr v-if="!result.recommendations?.length"><td colspan="10">无建议条目。</td></tr>
          </tbody>
        </table></div>
        <p v-if="result.rejected?.length" class="note">被拒绝信号：{{ result.rejected.map((r: any) => `${r.fund_code}（${r.reason ?? ''}）`).join('；') }}</p>
        <p class="note">{{ result.note }}</p>
      </section>
    </template>
  </div>
</template>
