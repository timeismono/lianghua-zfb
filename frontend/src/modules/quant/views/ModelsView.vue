<script setup lang="ts">
// Quant Lab page ported 1:1 from owner prototype (template verbatim, state via ctx).
defineProps<{ ctx: any }>()
</script>

<template>
<div class="section-intro"><div><h2>已接入模型</h2><p>FORMAL_RESEARCH BLOCKED：模型档案为 LEGACY_UNVERIFIED，旧指标不作当前模型正式评价。</p></div><span class="status-tag tag-blue">2 MODELS</span></div>
          <div class="model-grid">
            <article v-for="model in ctx.displayModelCards" :key="model.name" class="panel model-card" :class="'model-' + model.accent">
              <div class="model-card-top"><div class="model-logo" :class="model.accent">{{ model.accent === 'violet' ? 'C' : 'Q' }}</div><span class="status-tag" :class="model.tagClass">{{ model.tag }}</span></div>
              <div class="panel-kicker">{{ model.type }}</div><h2>{{ model.name }}</h2><p class="model-desc">{{ model.desc }}</p>
              <div class="model-stats"><div v-for="stat in model.stats" :key="stat[0]"><span>{{ stat[0] }}</span><strong>{{ stat[1] }}</strong></div></div>
              <div class="model-note"><span>i</span>{{ model.note }}<br>{{ model.versionLabel }} · {{ model.jobSummary }}</div>
              <button class="btn btn-quiet full-width" @click="ctx.notify(model.name + '：当前为只读模型档案，暂不提供训练或生产启停操作。')">查看模型档案 <span>↗</span></button>
            </article>
          </div>
          <section class="panel model-compare"><div class="panel-heading compact"><div><div class="panel-kicker">MODEL COMPARISON</div><h2>模型能力与验证状态</h2></div></div><div class="table-scroll"><table><thead><tr><th>模型</th><th>主要用途</th><th>工程状态</th><th>预测有效性</th><th>下一步</th></tr></thead><tbody><tr><td class="primary-cell">Chronos-3 Mini</td><td>时间序列预测</td><td><span class="status-tag tag-green">通过</span></td><td><span class="status-tag tag-warn">LEGACY_UNVERIFIED</span></td><td>正式研究已阻断</td></tr><tr><td class="primary-cell">Qlib + LightGBM</td><td>因子研究 / 收益预测</td><td><span class="status-tag tag-green">通过</span></td><td><span class="status-tag tag-danger">LEGACY_UNVERIFIED</span></td><td>正式研究已阻断</td></tr></tbody></table></div></section>
</template>
