<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'

import BusinessResultMap from '@/components/BusinessResultMap.vue'
import OgeAssessmentPanel from '@/components/OgeAssessmentPanel.vue'
import { sampleAreaId, showNumber } from '@/lib/analysisData'
import { api } from '@/services/api'
import type { BusinessResultResponse, ReferenceAreaFeature } from '@/types/api'

const area = ref<ReferenceAreaFeature>()
const archive = ref<BusinessResultResponse[]>([])

onMounted(async () => {
  const [areas, results] = await Promise.allSettled([api.referenceAreas(), api.businessResults()])
  if (areas.status === 'fulfilled') area.value = areas.value.features.find((item) => item.properties.area_id === sampleAreaId)
  if (results.status === 'fulfilled') archive.value = results.value.items
})
</script>

<template>
  <section class="result-page">
    <div class="map-intro">
      <div><span class="section-tag">分析报告</span><h2>成果研判</h2><p>按样区查看遥感种植面积、参考需水和历史版本。</p></div>
      <RouterLink class="secondary-action" to="/tasks">分析任务</RouterLink>
    </div>
    <div class="oge-result-grid">
      <OgeAssessmentPanel />
      <BusinessResultMap v-if="area" :unit="area" />
    </div>
    <details v-if="archive.length" class="resource-card">
      <summary>其他历史成果 · {{ archive.length }} 条</summary>
      <div v-for="item in archive" :key="item.task_id" class="range-record">
        <strong>{{ item.units[0]?.unit_name ?? item.task_id }}</strong>
        <span>第 {{ item.result_version }} 版 · {{ showNumber(item.total_candidate_area_mu) }} 亩</span>
        <span v-if="item.total_reference_irrigation_demand_m3 != null">{{ showNumber(item.total_reference_irrigation_demand_m3) }} m³</span>
        <span v-else-if="item.parameter_basis?.seasonal_reference_demand_m3 != null">整季 {{ showNumber(item.parameter_basis.seasonal_reference_demand_m3) }} m³</span>
      </div>
    </details>
  </section>
</template>
