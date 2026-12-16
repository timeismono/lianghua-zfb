<script setup lang="ts">
// Quant Lab page ported 1:1 from owner prototype (template verbatim, state via ctx).
defineProps<{ ctx: any }>()
</script>

<template>
<div class="risk-banner"><div class="risk-banner-icon">!</div><div><strong>风险口径说明</strong><p>历史风险由已观测数据计算；预测风险仅为模型情景。Chronos q10 路径最大回撤不等同于 VaR，也不是损失上限。</p></div></div>
          <div class="metric-grid">
            <article class="metric-card"><div class="metric-top"><span>q10 情景路径最大回撤</span><span class="metric-icon red-icon">↘</span></div><div class="metric-value negative">−8.7<span class="metric-unit">%</span></div><div class="metric-foot"><span>Chronos 情景输出</span><span>待验证</span></div></article>
            <article class="metric-card"><div class="metric-top"><span>历史最大回撤</span><span class="metric-icon amber-icon">⌁</span></div><div class="metric-value">—</div><div class="metric-foot"><span>等待真实净值数据</span><span>未计算</span></div></article>
            <article class="metric-card"><div class="metric-top"><span>历史波动率</span><span class="metric-icon blue-icon">∿</span></div><div class="metric-value">—</div><div class="metric-foot"><span>等待真实净值数据</span><span>未计算</span></div></article>
            <article class="metric-card"><div class="metric-top"><span>风险数据完整度</span><span class="metric-icon violet-icon">▦</span></div><div class="metric-value">待评估</div><div class="metric-foot"><span>披露时间假设 T+2</span><span>需校准</span></div></article>
          </div>
          <div class="content-grid">
            <section class="panel chart-panel"><div class="panel-heading"><div><div class="panel-kicker">SCENARIO PATH</div><h2>预测情景路径</h2><p>q10 / q50 / q90 视觉示意</p></div></div><div class="chart-wrap"><svg class="main-chart" viewBox="0 0 900 270" preserveAspectRatio="none"><g class="chart-grid"><line x1="28" y1="35" x2="875" y2="35"/><line x1="28" y1="85" x2="875" y2="85"/><line x1="28" y1="135" x2="875" y2="135"/><line x1="28" y1="185" x2="875" y2="185"/><line x1="28" y1="235" x2="875" y2="235"/></g><path :d="ctx.historyPath" class="history-path"/><path :d="ctx.medianPath" class="forecast-path"/><path :d="ctx.lowPath" class="risk-low-path"/><path :d="ctx.highPath" class="band-edge"/><line x1="618" y1="20" x2="618" y2="238" class="forecast-divider"/></svg></div><div class="chart-footnote"><span>ⓘ</span> 图表为演示占位。正式版需按基金真实披露频率与预测快照渲染。</div></section>
            <section class="panel risk-breakdown"><div class="panel-kicker">RISK DIMENSIONS</div><h2>风险维度</h2><div class="risk-row"><div><strong>市场波动</strong><span>历史指标待计算</span></div><b class="muted-pill">待接入</b></div><div class="risk-row"><div><strong>净值回撤</strong><span>历史最大回撤待计算</span></div><b class="muted-pill">待接入</b></div><div class="risk-row"><div><strong>预测区间</strong><span>模型分位数可展示</span></div><b class="warning-pill">待验证</b></div><div class="risk-row"><div><strong>披露滞后</strong><span>T+2 为保守假设</span></div><b class="warning-pill">需校准</b></div></section>
          </div>
</template>
