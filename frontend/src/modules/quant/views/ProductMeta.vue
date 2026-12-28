<script setup lang="ts">
// Explicit provenance strip for S08 product pages: data time,
// source, accepted grades, D-grade policy, model weights, gate.
import type { ProductMeta } from '../product'
defineProps<{ meta: ProductMeta | null | undefined; status?: string }>()
</script>

<template>
  <div v-if="meta" class="pmeta">
    <span v-if="status">状态 <b>{{ status }}</b></span>
    <span>数据时间 <b>{{ meta.data_time ?? '—' }}</b></span>
    <span>来源 <b>{{ meta.source ?? '—' }}</b></span>
    <span>接受等级 <b>{{ (meta.accepted_data_grades ?? []).join('/') || '—' }}</b></span>
    <span>D 级 <b>{{ meta.d_grade_policy ?? '—' }}</b></span>
    <span>模型权重 <b>{{ meta.model_weights ? Object.entries(meta.model_weights).map(([k, v]) => `${k}=${v}`).join(' · ') : '—' }}</b></span>
    <span>门禁 <b>{{ meta.gate?.gate_status ?? '—' }}</b><template v-if="meta.gate?.reason_codes?.length">（{{ meta.gate.reason_codes.join(', ') }}）</template></span>
    <span v-if="meta.label">标注 <b>{{ meta.label }}</b>（实验性·未验证·非投资建议）</span>
    <span v-if="meta.available_at">available_at <b>{{ meta.available_at }}</b>（非 PIT）</span>
    <span v-if="meta.formal_research_eligible === false">正式研究 <b>BLOCKED</b></span>
  </div>
</template>

<style scoped>
.pmeta { display: flex; flex-wrap: wrap; gap: 8px 18px; padding: 10px 14px; border: 1px dashed var(--border, #445); border-radius: 10px; font-size: 12px; opacity: .92; }
.pmeta b { font-weight: 600; }
</style>
