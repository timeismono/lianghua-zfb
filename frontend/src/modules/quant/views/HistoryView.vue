<script setup lang="ts">
// Quant Lab page ported 1:1 from owner prototype (template verbatim, state via ctx).
defineProps<{ ctx: any }>()
</script>

<template>
<div class="history-toolbar"><div><div class="panel-kicker">TASK ARCHIVE</div><h2>研究任务记录</h2><p>LEGACY_UNVERIFIED 归档元数据；历史成功不代表当前研究可用。</p></div><div class="history-actions"><div class="search-box"><span>⌕</span><input v-model="ctx.historySearch" placeholder="搜索任务、模型或基金..." /></div><button class="btn btn-quiet" @click="ctx.exportRows">↓ 导出 CSV</button></div></div>
          <section class="panel table-panel history-table"><div class="table-scroll"><table><thead><tr><th>任务编号</th><th>模型</th><th>基金</th><th>任务类型</th><th>运行时间</th><th>详情</th><th>状态</th><th></th></tr></thead><tbody><tr v-for="row in ctx.filteredRuns" :key="row.id"><td class="mono primary-cell">{{ row.id }}</td><td>{{ row.model }}</td><td>{{ row.fund }}</td><td>{{ row.type }}</td><td class="muted-cell">{{ row.date }}</td><td class="muted-cell">{{ row.detail }}</td><td><span class="status-tag" :class="row.cls">{{ row.state }}</span></td><td><button class="row-action" @click="ctx.notify('任务详情：' + row.id + '。' + ctx.historyDetailHint)">↗</button></td></tr><tr v-if="ctx.filteredRuns.length===0"><td colspan="8" class="empty-cell">没有找到匹配的研究记录。</td></tr></tbody></table></div><div class="table-footer"><span>显示 {{ ctx.filteredRuns.length }} 条记录</span><span>{{ ctx.historySourceLabel }}</span></div></section>
          <div class="archive-note"><span>i</span> {{ ctx.historyNote }}</div>
</template>
