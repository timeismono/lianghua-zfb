// S08 product pages shared layer: real product_routes API only.
// Master QUANT2_ENABLED off -> 404; feature switch off -> 403 with
// detail.status=DISABLED plus meta (data time/source/grades/gate).
// No demo data is ever substituted; empty input stays empty and
// INFEASIBLE / NO_ACTION / INSUFFICIENT_SAMPLE render verbatim.
import { ref } from 'vue'
import { api } from '../../api'

export type ProductState = 'checking' | 'master-disabled' | 'ready' | 'error'
export type SwitchKey = 'allocation' | 'simulation' | 'recommendation' | 'sim_ledger' | 'product_nav'

export interface ProductMeta {
  data_time?: string | null
  source?: string
  accepted_data_grades?: string[]
  d_grade_policy?: string
  model_weights?: Record<string, number>
  gate?: { gate_status?: string; category?: string; reason_codes?: string[] }
  // Real-NAV product layer (EXPERIMENTAL_UNVERIFIED, non-PIT).
  label?: string
  available_at?: string
  pit_qualified?: boolean
  formal_research_eligible?: boolean
  not_investment_advice?: boolean
}

export function useProductStatus(switchKey: SwitchKey) {
  const state = ref<ProductState>('checking')
  const status = ref<any>(null)
  const error = ref('')
  const switchOn = ref(false)
  const productNavOn = ref(false)
  async function load() {
    state.value = 'checking'; error.value = ''
    try {
      status.value = await api<any>('/quant2/product/status')
      switchOn.value = status.value?.switches?.[switchKey] === true
      productNavOn.value = status.value?.switches?.product_nav === true
      state.value = 'ready'
    } catch (e: any) {
      if (e?.status === 404) state.value = 'master-disabled'
      else { state.value = 'error'; error.value = String(e?.message || e) }
    }
  }
  return { state, status, error, switchOn, productNavOn, load }
}

/** Classify a compute/write failure; DISABLED carries server meta. */
export function classifyError(e: any): { kind: 'disabled' | 'invalid' | 'error'; message: string; meta: ProductMeta | null } {
  const detail = e?.detail
  if (e?.status === 403 && detail && typeof detail === 'object' && detail.status === 'DISABLED') {
    return { kind: 'disabled', message: `DISABLED：${detail.switch ?? ''} 未开启（${detail.reason ?? ''}）`, meta: detail as ProductMeta }
  }
  if (e?.status === 404) return { kind: 'disabled', message: 'QUANT2_ENABLED=false（默认），产品接口返回 404。', meta: null }
  if (e?.status === 422) return { kind: 'invalid', message: `输入被服务端拒绝（422）：${typeof detail === 'string' ? detail : JSON.stringify(detail ?? e?.message ?? '')}`, meta: null }
  return { kind: 'error', message: `请求失败：${e?.message || e}`, meta: null }
}

export function parseJsonArray(text: string, label: string): any[] {
  const trimmed = text.trim()
  if (!trimmed) throw new Error(`${label}为空：请粘贴真实数据 JSON 数组，本页不预填演示数据。`)
  let parsed: unknown
  try { parsed = JSON.parse(trimmed) } catch { throw new Error(`${label}不是合法 JSON。`) }
  if (!Array.isArray(parsed)) throw new Error(`${label}必须是 JSON 数组。`)
  return parsed
}

export const nowLocalInput = () => {
  const d = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}
export const toIso = (local: string) => new Date(local).toISOString()
export const todayInput = () => nowLocalInput().slice(0, 10)

export const fmtPct = (v: any, digits = 2) =>
  v === null || v === undefined || !Number.isFinite(Number(v)) ? '—' : `${(Number(v) * 100).toFixed(digits)}%`
export const fmtNum = (v: any, digits = 4) =>
  v === null || v === undefined || !Number.isFinite(Number(v)) ? '—' : Number(v).toFixed(digits)
export const fmtMoney = (v: any) =>
  v === null || v === undefined || v === '' || !Number.isFinite(Number(v)) ? '—' : `¥${Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
