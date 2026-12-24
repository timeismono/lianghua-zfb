<script setup lang="ts">
// S08 分钟级市场监控 (S05/S06): no compliant minute-level data
// source, frozen. Explicit BLOCKED state, no fake real-time quotes.
import { onMounted } from 'vue'
import { useProductStatus } from '../product'
import ProductMeta from './ProductMeta.vue'
import '../product.css'

const { state, status, error, load } = useProductStatus('allocation')
onMounted(load)
</script>

<template>
  <div class="product-page">
    <div class="banner disabled">
      <b>BLOCKED</b>：分钟级行情无合规数据源，S05 分钟模型与 S06 分钟监控冻结。
      本页不展示延迟行情冒充实时、不生成分钟信号；取得合法分钟源并完成独立
      训练/样本外验证前保持阻断。
    </div>
    <section class="panel">
      <h3>分钟级市场监控（S06）</h3>
      <p class="note">
        阻断原因：无授权分钟级数据源（现有授权仅 AKShare 个人研究日频采集）；
        日频模型不得套用于分钟市场。解除条件：合规分钟源 + 存储/质量治理 +
        分钟级独立训练与滚动回测 + 成本/滑点 + 样本外验证。
      </p>
      <p v-if="state === 'checking'" class="note">正在检查产品服务状态…</p>
      <p v-else-if="state === 'master-disabled'" class="note">产品接口状态：QUANT2_ENABLED=false（404）。</p>
      <p v-else-if="state === 'error'" class="note">产品服务异常：{{ error }}</p>
      <ProductMeta v-else :meta="status" status="MINUTE_MONITOR_BLOCKED" />
    </section>
  </div>
</template>
