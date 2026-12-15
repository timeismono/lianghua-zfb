<script setup lang="ts">
import { ref } from 'vue'
import { api, type Fund } from './api'

const props = defineProps<{ fund: Fund; disabled: boolean }>()
const emit = defineEmits<{ saved: [] }>()
type Preview = { count: number; new: number; first: string; last: string; sample: {date: string; value: string}[] }
const open = ref(false)
const exchange = ref('')
const source = ref('')
const file = ref<File>()
const pending = ref(false)
const preview = ref<Preview>()
const note = ref('')
const failure = ref('')
let content = ''

function reset() {
  preview.value = undefined
  content = ''
  failure.value = ''
  note.value = ''
}
function cancel() {
  open.value = false
  file.value = undefined
  reset()
}
function pick(event: Event) {
  reset()
  file.value = (event.target as HTMLInputElement).files?.[0]
}
async function submit() {
  if (pending.value || !file.value) return
  pending.value = true
  failure.value = ''
  try {
    if (file.value.size > 2097152) throw new Error('文件超过 2 MiB，请分批导入')
    if (!preview.value) {
      content = new TextDecoder('utf-8', { fatal: true }).decode(await file.value.arrayBuffer())
    }
    const options = { method: 'POST', body: JSON.stringify({
      fund_id: props.fund.id, code: props.fund.code, share_class: props.fund.share_class,
      source: source.value.trim(), exchange: exchange.value || null, content, confirm: !!preview.value
    }) }
    if (!preview.value) {
      preview.value = await api<Preview>('/daily-quotes/csv', options)
    } else {
      const result = await api<{imported: number}>('/daily-quotes/csv', options)
      cancel()
      note.value = '已导入 ' + result.imported + ' 条'
      emit('saved')
    }
  } catch (e) {
    preview.value = undefined
    failure.value = e instanceof TypeError ? '请检查文件是否为 UTF-8 编码及本机连接' :
      e instanceof Error ? e.message : '导入失败'
  } finally { pending.value = false }
}
</script>

<template>
  <button v-if="!open" class="ghost-button" :disabled="disabled" @click="reset(); open = true">导入 CSV</button>
  <span role="status">{{ note }}</span>
  <form v-if="open" @submit.prevent="submit">
    <strong>{{ fund.code }} · {{ fund.share_class }} 类</strong>
    <fieldset :disabled="pending || disabled">
      <label>数据类型<select v-model="exchange" @change="reset">
        <option value="">单位净值</option><option value="SSE">沪市 ETF 收盘价</option><option value="SZSE">深市 ETF 收盘价</option>
      </select></label>
      <label>数据来源<input v-model="source" maxlength="64" required placeholder="填写实际来源" @input="reset" /></label>
      <label>UTF-8 CSV · 最多 2 MiB<input type="file" accept=".csv" @change="pick" required /></label>
      <small>每份文件仅限一只基金的一个份额。必填列为{{ exchange ? '日期、收盘' : '净值日期、单位净值' }}。日期格式 YYYY-MM-DD。</small>
      <div v-if="preview" role="status">
        {{ preview.first }} 至 {{ preview.last }} · 共 {{ preview.count }} 条 · 新增 {{ preview.new }} 条
        <p v-for="row in preview.sample" :key="row.date">{{ row.date }}　¥{{ row.value }}</p>
      </div>
      <p v-if="failure" role="alert">{{ failure }}</p>
      <button class="primary-button" :disabled="!file || !source.trim() || preview?.new === 0">{{ preview ? '确认入库' : '预览数据' }}</button>
      <button type="button" class="ghost-button" @click="cancel">取消</button>
    </fieldset>
  </form>
</template>

<style scoped>
form { background: #f3f7fb; border-radius: 12px; padding: 16px; font-size: 13px; margin: 8px 0 }
fieldset { border: 0; padding: 0; min-width: 0; margin: 0 }
label, small { display: block; margin: 10px 0 }
input, select { width: 100%; box-sizing: border-box }
[role=status] { color: #165f62; font-variant-numeric: tabular-nums }
[role=alert] { color: #a32c38 }
</style>
