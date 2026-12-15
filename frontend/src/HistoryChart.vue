<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ rows: { date: string; value: string }[] }>()
const plot = computed(() => {
  const series = [...props.rows].reverse()
  const start = Date.parse(series[0].date)
  const end = Date.parse(series[series.length - 1].date)
  const values = series.map(q => Number(q.value))
  const low = Math.min(...values), high = Math.max(...values)
  const points = series.map((q, i) => ({
    x: 5 + 390 * (Date.parse(q.date) - start) / (end - start || 1),
    y: high === low ? 48 : 90 - 84 * (values[i] - low) / (high - low),
    ...q,
  }))
  return { low, high, points, line: points.map(p => p.x + ',' + p.y).join(' ') }
})
</script>

<template>
  <figure v-if="rows.length > 1">
    <figcaption>历史走势 · 最低 {{ plot.low }}　最高 {{ plot.high }}</figcaption>
    <svg viewBox="0 0 400 96" role="img" aria-label="按日期排列的历史价格折线图">
      <path d="M5 6H395M5 48H395M5 90H395" stroke="#dfe8ee" stroke-dasharray="3 4" />
      <polyline :points="plot.line" fill="none" stroke="#157671" stroke-width="2" stroke-linejoin="round" />
      <circle v-for="p in plot.points" :key="p.date" :cx="p.x" :cy="p.y" :r="rows.length > 60 ? 1 : 3" fill="#157671">
        <title>{{ p.date }} · ¥{{ p.value }}</title>
      </circle>
    </svg>
    <span>{{ rows[rows.length - 1].date }}</span><span style="float:right">{{ rows[0].date }}</span>
  </figure>
  <div v-else>再录入一个日期即可查看走势</div>
</template>

<style scoped>
figure { margin: 10px 0; background: #f6fafb; padding: 12px; border-radius: 12px }
svg { display: block; width: 100%; margin: 6px 0 }
</style>
