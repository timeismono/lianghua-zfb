<script setup lang="ts">
// Quant Lab page ported 1:1 from owner prototype (template verbatim, state via ctx).
defineProps<{ ctx: any }>()
</script>

<template>
<section class="panel filter-panel">
            <div class="filter-control"><label>研究基金</label><select v-model="ctx.selectedFund"><option v-for="o in ctx.fundOptions" :key="o.value" :value="o.value">{{ o.label }}</option></select></div>
            <div class="filter-control"><label>预测模型</label><select v-model="ctx.selectedModel"><option>Chronos-3 Mini</option><option>Qlib + LightGBM</option></select></div>
            <div class="filter-control"><label>预测步数</label><select v-model="ctx.horizon"><option value="5">5 步</option><option value="10">10 步</option><option value="20">20 步</option></select></div>
            <div class="filter-actions"><button class="btn btn-quiet" @click="ctx.refreshDemo">重置 / 刷新</button><button class="btn btn-primary" @click="ctx.createForecast">＋ 新建预测</button></div>
          </section>
          <div class="metric-grid three">
            <article class="metric-card"><div class="metric-top"><span>预测中位趋势</span><span class="metric-icon violet-icon">↘</span></div><div class="metric-value" :class="(ctx.forecastMetrics?.trendPct ?? 0) >= 0 ? 'positive' : 'negative'">{{ ctx.forecastMetrics ? ctx.fmtPct(ctx.forecastMetrics.trendPct) : '—' }}<span class="metric-unit">%</span></div><div class="metric-foot"><span>{{ ctx.selectedModel }} q50</span><span>{{ ctx.formalBlocked ? 'FORMAL_RESEARCH BLOCKED' : '真实预测' }}</span></div></article>
            <article class="metric-card"><div class="metric-top"><span>悲观情景路径最大回撤</span><span class="metric-icon red-icon">⌁</span></div><div class="metric-value negative">{{ ctx.forecastMetrics ? ctx.forecastMetrics.q10DrawdownPct.toFixed(1) : '—' }}<span class="metric-unit">%</span></div><div class="metric-foot"><span>q10 路径</span><span>非 VaR</span></div></article>
            <article class="metric-card"><div class="metric-top"><span>预测状态</span><span class="metric-icon amber-icon">◷</span></div><div class="metric-value text-value">{{ ctx.forecastStateLabel }}</div><div class="metric-foot"><span>等待未来实际净值</span><span>{{ ctx.horizon }} 步窗口</span></div></article>
          </div>
          <section class="panel chart-panel large-chart-panel">
            <div class="panel-heading"><div><div class="panel-kicker">FORECAST DISTRIBUTION</div><h2>{{ ctx.selectedFundLabel }} · 预测路径</h2><p>{{ ctx.selectedModel }} / {{ ctx.horizon }} 步预测 / {{ ctx.hasRealChart ? '真实净值 · 正式预测已阻断' : '暂无真实净值 · 正式预测已阻断' }}</p></div><div class="chart-legend vertical-legend"><span><i class="legend-line history-line"></i>历史样本</span><span><i class="legend-line forecast-line"></i>q50 中位数</span><span><i class="legend-band"></i>q10–q90 区间</span></div></div>
            <div class="chart-wrap tall" @mousemove="ctx.onChartMove" @mouseleave="ctx.hoveredPoint = null">
              <svg class="main-chart" viewBox="0 0 900 270" preserveAspectRatio="none">
                <defs><linearGradient id="forecastFill2" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#8b83ff" stop-opacity=".25"/><stop offset="100%" stop-color="#8b83ff" stop-opacity=".02"/></linearGradient></defs>
                <g class="chart-grid"><line x1="28" y1="35" x2="875" y2="35"/><line x1="28" y1="85" x2="875" y2="85"/><line x1="28" y1="135" x2="875" y2="135"/><line x1="28" y1="185" x2="875" y2="185"/><line x1="28" y1="235" x2="875" y2="235"/></g>
                <g class="chart-axis-labels"><text v-for="(l,i) in ctx.chartAxisLabels" :key="i" x="0" :y="39 + i * 50">{{ l }}</text></g>
                <path :d="ctx.bandPath" fill="url(#forecastFill2)"/><path :d="ctx.historyPath" class="history-path"/><path :d="ctx.medianPath" class="forecast-path"/><path :d="ctx.lowPath" class="band-edge"/><path :d="ctx.highPath" class="band-edge"/>
                <line x1="618" y1="22" x2="618" y2="238" class="forecast-divider"/><text x="28" y="260" class="x-label">历史区间</text><text x="618" y="260" class="x-label" text-anchor="middle">预测起点</text><text x="870" y="260" class="x-label" text-anchor="end">未来 {{ ctx.horizon }} 步</text>
              </svg>
              <div v-if="ctx.hoveredPoint" class="chart-hover-card" :style="{ left: Math.min(ctx.hoveredPoint.x, 76) + '%'}"><strong>{{ ctx.hoveredPoint.label }}</strong><span>{{ ctx.hoveredPoint.value }}</span></div>
            </div>
            <div class="chart-footnote"><span>ⓘ</span> {{ ctx.chartNote }} {{ ctx.forecastChartNote }}</div>
          </section>
          <section class="panel table-panel forecast-table">
            <div class="panel-heading compact"><div><div class="panel-kicker">FORECAST POINTS</div><h2>预测明细</h2></div><span class="small-muted">{{ ctx.forecastSourceLabel }}</span></div>
            <div class="table-scroll"><table><thead><tr><th>预测步数</th><th>目标日期</th><th>q10 悲观</th><th>q50 中位</th><th>q90 乐观</th><th>验证状态</th></tr></thead><tbody><tr v-if="ctx.formalBlocked"><td colspan="6" class="empty-cell">FORMAL_RESEARCH BLOCKED · 无正式预测明细（LEGACY_UNVERIFIED 归档不作当前评价）</td></tr><tr v-for="row in ctx.forecastRows" :key="row.step"><td class="mono">T+{{ row.step }}</td><td>{{ row.date }}</td><td class="negative">{{ row.q10 }}</td><td class="primary-cell">{{ row.q50 }}</td><td class="positive">{{ row.q90 }}</td><td><span class="status-tag tag-warn">{{ row.status }}</span></td></tr></tbody></table></div>
          </section>
</template>
