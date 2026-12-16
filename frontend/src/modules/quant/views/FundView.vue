<script setup lang="ts">
// Quant Lab page ported 1:1 from owner prototype (template verbatim, state via ctx).
defineProps<{ ctx: any }>()
</script>

<template>
<section class="panel fund-hero">
            <div class="fund-avatar">{{ ctx.fundAvatar }}</div><div class="fund-title"><div class="panel-kicker">{{ ctx.fundProfileKicker }}</div><h2>{{ ctx.fundHeroName }} <span class="fund-code">{{ ctx.fundHeroCode }}</span></h2><p>{{ ctx.fundHeroNote }}</p></div><div class="fund-hero-right"><span class="status-tag" :class="ctx.fundHeroTagClass">{{ ctx.fundHeroTag }}</span><span class="small-muted">{{ ctx.fundShareLabel }}</span></div>
          </section>
          <div class="metric-grid">
            <article class="metric-card"><div class="metric-top"><span>最新单位净值</span><span class="metric-icon blue-icon">◈</span></div><div class="metric-value">{{ ctx.latestNavValue }}</div><div class="metric-foot"><span>{{ ctx.latestNavLabel }}</span><span>{{ ctx.latestNavDate }}</span></div></article>
            <article class="metric-card"><div class="metric-top"><span>近 30 日收益</span><span class="metric-icon violet-icon">↗</span></div><div class="metric-value positive">+2.34<span class="metric-unit">%</span></div><div class="metric-foot"><span>视觉占位</span><span>待接入真实数据</span></div></article>
            <article class="metric-card"><div class="metric-top"><span>历史波动率</span><span class="metric-icon amber-icon">⌁</span></div><div class="metric-value">12.8<span class="metric-unit">%</span></div><div class="metric-foot"><span>视觉占位</span><span>待计算</span></div></article>
            <article class="metric-card"><div class="metric-top"><span>历史最大回撤</span><span class="metric-icon red-icon">↘</span></div><div class="metric-value negative">−6.2<span class="metric-unit">%</span></div><div class="metric-foot"><span>视觉占位</span><span>待计算</span></div></article>
          </div>
          <div class="content-grid">
            <section class="panel chart-panel"><div class="panel-heading"><div><div class="panel-kicker">NAV HISTORY</div><h2>历史净值表现</h2><p>演示曲线 · 正式版接入基金净值历史</p></div><div class="segmented"><button :class="{selected: ctx.chartRange==='1M'}" @click="ctx.chartRange='1M'">1M</button><button :class="{selected: ctx.chartRange==='3M'}" @click="ctx.chartRange='3M'">3M</button><button :class="{selected: ctx.chartRange==='6M'}" @click="ctx.chartRange='6M'">6M</button></div></div><div class="chart-wrap"><svg class="main-chart" viewBox="0 0 900 270" preserveAspectRatio="none"><g class="chart-grid"><line x1="28" y1="35" x2="875" y2="35"/><line x1="28" y1="85" x2="875" y2="85"/><line x1="28" y1="135" x2="875" y2="135"/><line x1="28" y1="185" x2="875" y2="185"/><line x1="28" y1="235" x2="875" y2="235"/></g><path :d="ctx.historyPath" class="history-path"/></svg></div></section>
            <section class="panel insight-panel"><div class="panel-kicker">AI RESEARCH NOTE</div><h2>模型分析摘要</h2><div class="insight-status"><span class="status-dot amber"></span>前瞻验证中</div><p>Chronos-3 Mini 在当前归档快照上生成了 20 步预测。中位趋势为 −0.44%，q10 路径最大回撤为 −8.7%。</p><p>上述结果是模型情景输出，不代表实际未来收益，也尚未经过完整前瞻验证。</p><button class="btn btn-quiet full-width" @click="ctx.changePage('forecast')">查看完整预测 <span>↗</span></button></section>
          </div>
          <section class="panel detail-list"><div class="panel-heading compact"><div><div class="panel-kicker">DATA PROFILE</div><h2>数据档案</h2></div></div><div class="detail-grid"><div><span>数据截止日期</span><strong>待接入</strong></div><div><span>数据可用时间</span><strong>待接入真实披露时刻</strong></div><div><span>净值频率</span><strong>由基金数据决定</strong></div><div><span>数据质量</span><strong class="warning-text">需实时检查</strong></div></div></section>
</template>
