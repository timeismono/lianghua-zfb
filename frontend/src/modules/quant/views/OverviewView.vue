<script setup lang="ts">
// Quant Lab page ported 1:1 from owner prototype (template verbatim, state via ctx).
defineProps<{ ctx: any }>()
</script>

<template>
<div class="metric-grid">
            <article class="metric-card">
              <div class="metric-top"><span>模型输入快照</span><span class="metric-icon violet-icon">▦</span></div>
              <div class="metric-value">{{ ctx.overviewKpis.snapshotPoints.toLocaleString() }}<span class="metric-unit">点</span></div>
              <div class="metric-foot"><span class="foot-neutral">{{ ctx.overviewKpis.snapshotLabel }}</span><span>{{ ctx.overviewKpis.fundCount }} 只基金 · {{ ctx.overviewKpis.succeededJobs }}/{{ ctx.overviewKpis.jobCount }} 任务成功</span></div>
              <div class="metric-spark spark-violet"><svg viewBox="0 0 120 32"><path d="M1 24 12 19 23 22 34 12 45 16 56 8 67 13 78 5 89 10 100 3 119 7"/></svg></div>
            </article>
            <article class="metric-card">
              <div class="metric-top"><span>预测步数</span><span class="metric-icon blue-icon">⌁</span></div>
              <div class="metric-value">{{ ctx.overviewKpis.horizonSteps }}<span class="metric-unit">步</span></div>
              <div class="metric-foot"><span class="foot-neutral">未来预测窗口</span><span>待前瞻验证</span></div>
              <div class="metric-spark spark-blue"><svg viewBox="0 0 120 32"><path d="M1 25 13 22 25 24 37 14 49 17 61 10 73 13 85 7 97 11 109 4 119 6"/></svg></div>
            </article>
            <article class="metric-card">
              <div class="metric-top"><span>预测中位趋势</span><span class="metric-icon amber-icon">↘</span></div>
              <div class="metric-value" :class="(ctx.overviewKpis.trendPct ?? 0) >= 0 ? 'positive' : 'negative'">{{ ctx.fmtPct(ctx.overviewKpis.trendPct) }}<span class="metric-unit">%</span></div>
              <div class="metric-foot"><span class="foot-negative">{{ ctx.formalBlocked ? 'FORMAL_RESEARCH BLOCKED' : '中位趋势' }}</span><span>{{ ctx.overviewKpis.trendLabel }}</span></div>
              <div class="metric-spark spark-red"><svg viewBox="0 0 120 32"><path d="M1 5 13 9 25 7 37 14 49 11 61 18 73 14 85 22 97 19 109 27 119 25"/></svg></div>
            </article>
            <article class="metric-card">
              <div class="metric-top"><span>q10 路径最大回撤</span><span class="metric-icon red-icon">⌁</span></div>
              <div class="metric-value negative">{{ ctx.overviewKpis.q10DrawdownPct != null ? ctx.overviewKpis.q10DrawdownPct.toFixed(1) : '—' }}<span class="metric-unit">%</span></div>
              <div class="metric-foot"><span class="foot-warn">模型悲观情景</span><span>非 VaR</span></div>
              <div class="metric-spark spark-red"><svg viewBox="0 0 120 32"><path d="M1 4 13 9 25 8 37 15 49 13 61 19 73 17 85 25 97 22 109 29 119 27"/></svg></div>
            </article>
          </div>

          <div class="content-grid overview-grid">
            <section class="panel chart-panel">
              <div class="panel-heading">
                <div><div class="panel-kicker">FUND NAV FORECAST</div><h2>基金净值与预测趋势</h2><p>{{ ctx.hasRealChart ? '真实净值 · 正式预测已阻断' : '暂无真实净值 · 正式预测已阻断' }}</p></div>
                <div class="chart-tools">
                  <div class="segmented">
                    <button v-for="r in ['1M','3M','6M']" :key="r" :class="{selected: ctx.chartRange === r}" @click="ctx.chartRange = r">{{ r }}</button>
                  </div>
                  <button class="icon-button chart-more" @click="ctx.changePage('forecast')">↗</button>
                </div>
              </div>
              <div class="chart-legend">
                <span><i class="legend-line history-line"></i>历史净值</span>
                <span><i class="legend-line forecast-line"></i>预测中位数</span>
                <span><i class="legend-band"></i>q10–q90 区间</span>
                <span class="chart-range-label">{{ ctx.chartTitle }}</span>
              </div>
              <div class="chart-wrap" @mousemove="ctx.onChartMove" @mouseleave="ctx.hoveredPoint = null">
                <svg class="main-chart" viewBox="0 0 900 270" preserveAspectRatio="none">
                  <defs>
                    <linearGradient id="forecastFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#8b83ff" stop-opacity=".23"/><stop offset="100%" stop-color="#8b83ff" stop-opacity=".015"/></linearGradient>
                    <linearGradient id="historyFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#49c9b0" stop-opacity=".12"/><stop offset="100%" stop-color="#49c9b0" stop-opacity="0"/></linearGradient>
                  </defs>
                  <g class="chart-grid">
                    <line x1="28" y1="35" x2="875" y2="35"/><line x1="28" y1="85" x2="875" y2="85"/><line x1="28" y1="135" x2="875" y2="135"/><line x1="28" y1="185" x2="875" y2="185"/><line x1="28" y1="235" x2="875" y2="235"/>
                  </g>
                  <g class="chart-axis-labels"><text v-for="(l,i) in ctx.chartAxisLabels" :key="i" x="0" :y="39 + i * 50">{{ l }}</text></g>
                  <path :d="ctx.historyPath + ' L 618 235 L 28 235 Z'" fill="url(#historyFill)"/>
                  <path :d="ctx.bandPath" fill="url(#forecastFill)"/>
                  <path :d="ctx.lowPath" class="band-edge"/>
                  <path :d="ctx.highPath" class="band-edge"/>
                  <path :d="ctx.historyPath" class="history-path"/>
                  <path :d="ctx.medianPath" class="forecast-path"/>
                  <line x1="618" y1="22" x2="618" y2="238" class="forecast-divider"/>
                  <rect x="579" y="8" width="78" height="20" rx="5" class="forecast-label-bg"/>
                  <text x="618" y="22" text-anchor="middle" class="forecast-label">预测起点</text>
                  <circle cx="618" :cy="ctx.chartLastPointY" r="4.5" class="chart-last-point"/>
                  <text v-for="(l,i) in ctx.chartXLabels" :key="i" :x="[28,220,420,610,850][i]" y="260" class="x-label" :text-anchor="i === 4 ? 'end' : 'start'">{{ l }}</text>
                </svg>
                <div v-if="ctx.hoveredPoint" class="chart-hover-card" :style="{ left: Math.min(ctx.hoveredPoint.x, 76) + '%'}">
                  <strong>{{ ctx.hoveredPoint.label }}</strong><span>{{ ctx.hoveredPoint.value }}</span>
                </div>
              </div>
              <div class="chart-footnote"><span>ⓘ</span> {{ ctx.chartNote }}</div>
            </section>

            <section class="panel model-health-panel">
              <div class="panel-heading compact"><div><div class="panel-kicker">MODEL HEALTH</div><h2>模型状态</h2></div><button class="text-link" @click="ctx.changePage('models')">全部模型 ↗</button></div>
              <div class="health-item">
                <div class="health-icon chronos-icon">C</div>
                <div class="health-main"><strong>Chronos-3 Mini</strong><span>时间序列预测</span></div>
                <span class="status-dot amber"></span>
              </div>
              <div class="health-status-row"><span>工程链路</span><b class="status-text success">已通过</b></div>
              <div class="health-status-row"><span>前瞻验证</span><b class="status-text warning">等待实际值</b></div>
              <div class="health-divider"></div>
              <div class="health-item">
                <div class="health-icon qlib-icon">Q</div>
                <div class="health-main"><strong>Qlib + LightGBM</strong><span>因子研究 / 收益预测</span></div>
                <span class="status-dot red"></span>
              </div>
              <div class="health-status-row"><span>工程状态</span><b class="status-text success">已通过</b></div>
              <div class="health-status-row"><span>模型有效性</span><b class="status-text danger">未优于基线</b></div>
              <div class="health-divider"></div>
              <div class="health-summary"><span class="summary-icon">i</span><p>模型工程可运行与预测有效性是两项独立验收。当前不建议将模型输出作为独立投资依据。</p></div>
            </section>
          </div>

          <div class="bottom-grid">
            <section class="panel table-panel">
              <div class="panel-heading compact"><div><div class="panel-kicker">RECENT RESEARCH RUNS</div><h2>最近研究任务</h2></div><button class="text-link" @click="ctx.changePage('history')">查看全部 ↗</button></div>
              <div class="table-scroll">
                <table>
                  <thead><tr><th>任务编号</th><th>模型</th><th>任务类型</th><th>运行时间</th><th>状态</th></tr></thead>
                  <tbody>
                    <tr v-for="row in ctx.displayRuns.slice(0,3)" :key="row.id">
                      <td class="mono primary-cell">{{ row.id }}</td><td>{{ row.model }}</td><td>{{ row.type }}</td><td class="muted-cell">{{ row.date }}</td><td><span class="status-tag" :class="row.cls">{{ row.state }}</span></td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>
            <section class="panel quick-panel">
              <div class="panel-heading compact"><div><div class="panel-kicker">QUICK ACCESS</div><h2>快捷入口</h2></div></div>
              <button class="quick-link" @click="ctx.changePage('forecast')"><span class="quick-icon purple">⌁</span><span><strong>基金预测中心</strong><small>查看预测路径与分位区间</small></span><b>↗</b></button>
              <button class="quick-link" @click="ctx.changePage('validation')"><span class="quick-icon teal">✓</span><span><strong>预测验证中心</strong><small>跟踪预测与实际净值偏差</small></span><b>↗</b></button>
              <button class="quick-link" @click="ctx.changePage('risk')"><span class="quick-icon orange">◇</span><span><strong>风险分析</strong><small>查看历史风险与情景路径</small></span><b>↗</b></button>
            </section>
          </div>
</template>
