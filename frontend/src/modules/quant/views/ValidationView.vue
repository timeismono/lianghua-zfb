<script setup lang="ts">
// Quant Lab page ported 1:1 from owner prototype (template verbatim, state via ctx).
defineProps<{ ctx: any }>()
</script>

<template>
<div class="validation-summary">
            <div class="validation-summary-copy"><div class="panel-kicker">FORWARD VALIDATION</div><h2>让每一次预测都有真实结果可追溯。</h2><p>系统将预测快照与未来实际披露净值匹配，逐步计算误差。尚未成熟的预测不会提前计入准确率。</p></div>
            <div class="validation-count"><strong>{{ ctx.validationPendingSteps }}</strong><span>待观察预测步数</span><small>{{ ctx.validationSourceLabel }}</small></div>
          </div>
          <div class="metric-grid three">
            <article class="metric-card"><div class="metric-top"><span>前瞻验证</span><span class="metric-icon amber-icon">◷</span></div><div class="metric-value text-value">待开始评分</div><div class="metric-foot"><span>等待未来披露数据</span><span>Chronos</span></div></article>
            <article class="metric-card"><div class="metric-top"><span>历史滚动验证 MAE</span><span class="metric-icon blue-icon">∿</span></div><div class="metric-value">—</div><div class="metric-foot"><span>LEGACY_UNVERIFIED</span><span>已阻断 · 不作当前评价</span></div></article>
            <article class="metric-card"><div class="metric-top"><span>零收益基线 MAE</span><span class="metric-icon violet-icon">≈</span></div><div class="metric-value">—</div><div class="metric-foot"><span class="foot-negative">基线表现更好</span><span>Qlib 对照</span></div></article>
          </div>
          <section class="panel table-panel"><div class="panel-heading compact"><div><div class="panel-kicker">VALIDATION QUEUE</div><h2>验证队列</h2></div><select class="compact-select" v-model="ctx.validationFilter"><option>全部</option><option>待验证</option><option>部分验证</option><option>归档</option></select></div><div class="table-scroll"><table><thead><tr><th>验证编号</th><th>模型</th><th>目标区间</th><th>预测状态</th><th>实际数据</th><th>误差</th><th>状态</th></tr></thead><tbody><tr v-for="row in ctx.filteredValidation" :key="row.id"><td class="mono primary-cell">{{ row.id }}</td><td>{{ row.model }}</td><td>{{ row.target }}</td><td>{{ row.predicted }}</td><td>{{ row.actual }}</td><td class="mono">{{ row.error }}</td><td><span class="status-tag" :class="row.state==='已完成'?'tag-green':row.state==='部分验证'?'tag-blue':'tag-warn'">{{ row.state }}</span></td></tr></tbody></table></div></section>
          <div class="validation-footnote">验证规则：按预测时可获得的数据时间戳进行匹配；披露时间未核实时必须保留保守假设标签；不允许用未来数据回填训练特征。</div>
</template>
